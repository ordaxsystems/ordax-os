"""Stock swap+resume hibernate and WireGuard rootfs/activation contract.

Behavior where it can run here (activation with a fake runner,
resolvconf adapter against a temp root, swap-offset helper compiled
and run on a real file); source contract where it cannot (initramfs
resume ordering, dev-init provisioning, Buildroot/kernel symbols
verified against the pinned upstream sources).
"""

from __future__ import annotations

import base64
import importlib.util
import os
from pathlib import Path
import subprocess
import concurrent.futures
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


net = load_module("owner_network_extras_swap_wg", RUNTIME / "owner_network_extras.py")


def wg_key(byte: int) -> str:
    return base64.b64encode(bytes([byte]) * 32).decode("ascii")


CONFIG = f"""[Interface]
PrivateKey = {wg_key(1)}
Address = 10.8.0.2/32
DNS = 10.8.0.1

[Peer]
PublicKey = {wg_key(2)}
AllowedIPs = 0.0.0.0/0
Endpoint = vpn.example.com:51820
"""


class WireGuardActivationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dest = Path(self.temp.name) / "wireguard"
        result = net.import_wireguard_config(
            self.dest, config_text=CONFIG, name="casa"
        )
        self.assertTrue(result["ok"], result)
        self.calls: list[list[str]] = []
        self.interfaces = ""

    def runner(self, argv):
        self.calls.append(list(argv))
        if argv[1:] == ["show", "interfaces"]:
            return 0, self.interfaces
        if argv[1] in ("up", "down"):
            self.interfaces = "casa" if argv[1] == "up" else ""
            return 0, "[#] ip link add casa type wireguard\n"
        return 1, ""

    def switch(self, up: bool):
        fn = net.activate_wireguard if up else net.deactivate_wireguard
        return fn(
            self.dest, "casa", runner=self.runner,
            wg_binary="/usr/bin/wg", wg_quick_binary="/usr/bin/wg-quick",
        )

    def test_up_runs_wg_quick_with_config_path_and_is_idempotent(self):
        result = self.switch(True)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["active"])
        self.assertIn(
            ["/usr/bin/wg-quick", "up", str(self.dest / "casa.conf")],
            self.calls,
        )
        # Raw wg-quick output and key material never surface.
        self.assertNotIn("ip link", str(result))
        self.assertNotIn(wg_key(1), str(result))
        again = self.switch(True)
        self.assertTrue(again["ok"])
        self.assertTrue(again["alreadyActive"])

    def test_down_is_idempotent(self):
        self.interfaces = "casa"
        result = self.switch(False)
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["active"])
        again = self.switch(False)
        self.assertTrue(again["ok"])
        self.assertTrue(again["alreadyInactive"])

    def test_up_refuses_missing_or_invalid_config_without_running(self):
        missing = net.activate_wireguard(
            self.dest, "nope", runner=self.runner,
            wg_binary="/usr/bin/wg", wg_quick_binary="/usr/bin/wg-quick",
        )
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["errors"][0]["code"], "wg_config_not_found")
        bad = net.activate_wireguard(
            self.dest, "../etc", runner=self.runner,
            wg_binary="/usr/bin/wg", wg_quick_binary="/usr/bin/wg-quick",
        )
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["errors"][0]["code"], "wg_invalid_name")
        self.assertEqual(self.calls, [])

    def test_activation_failure_is_named_and_output_free(self):
        def failing(argv):
            if argv[1:] == ["show", "interfaces"]:
                return 0, ""
            return 1, f"secret {wg_key(1)}"

        result = net.activate_wireguard(
            self.dest, "casa", runner=failing,
            wg_binary="/usr/bin/wg", wg_quick_binary="/usr/bin/wg-quick",
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "wg_activation_failed")
        self.assertNotIn(wg_key(1), str(result))


class ResolvconfAdapterTests(unittest.TestCase):
    def run_adapter(self, root: Path, args: list[str], stdin: str = ""):
        env = dict(os.environ, ORDAX_RESOLVCONF_ROOT=str(root))
        return subprocess.run(
            ["/bin/sh", str(ROOT / "bootstrap/dev-base/ordax-resolvconf"), *args],
            input=stdin, capture_output=True, text=True, env=env, check=False,
        )

    def test_add_publishes_tunnel_dns_and_delete_restores_dhcp(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "run").mkdir()
            resolver = root / "run" / "resolv.conf"
            resolver.write_text("nameserver 192.168.0.1\n", encoding="ascii")
            added = self.run_adapter(
                root, ["-a", "casa", "-m", "0", "-x"],
                "nameserver 10.8.0.1\nsearch lan\n",
            )
            self.assertEqual(added.returncode, 0, added.stderr)
            self.assertEqual(
                resolver.read_text(encoding="ascii"),
                "nameserver 10.8.0.1\nsearch lan\n",
            )
            listed = self.run_adapter(root, ["-l", "casa"])
            self.assertIn("10.8.0.1", listed.stdout)
            removed = self.run_adapter(root, ["-d", "casa", "-f"])
            self.assertEqual(removed.returncode, 0, removed.stderr)
            self.assertEqual(
                resolver.read_text(encoding="ascii"),
                "nameserver 192.168.0.1\n",
            )

    def make_root(self, temp, resolver_text="nameserver 192.168.0.1\n"):
        root = Path(temp)
        (root / "run").mkdir(exist_ok=True)
        resolver = root / "run" / "resolv.conf"
        if resolver_text is not None:
            resolver.write_text(resolver_text, encoding="ascii")
        return root, resolver

    def test_multi_tunnel_merge_and_delete_republishes_survivor(self):
        with tempfile.TemporaryDirectory() as temp:
            root, resolver = self.make_root(temp)
            self.assertEqual(self.run_adapter(
                root, ["-a", "casa", "-m", "0", "-x"],
                "nameserver 10.8.0.1\nsearch casa.lan\n").returncode, 0)
            self.assertEqual(self.run_adapter(
                root, ["-a", "trabalho", "-m", "0", "-x"],
                "nameserver 10.9.0.1\nnameserver 10.8.0.1\n"
                "nameserver 10.9.0.2\nnameserver 10.9.0.3\n"
                "search corp.lan casa.lan\n").returncode, 0)
            # Newest tunnel first, deduped, capped at glibc MAXNS=3,
            # search domains merged.
            self.assertEqual(
                resolver.read_text(encoding="ascii"),
                "nameserver 10.9.0.1\nnameserver 10.8.0.1\n"
                "nameserver 10.9.0.2\nsearch corp.lan casa.lan\n")
            # Deleting the newest republishes the survivor instead of
            # leaving the dead tunnel's DNS in place.
            self.assertEqual(
                self.run_adapter(root, ["-d", "trabalho", "-f"]).returncode, 0)
            self.assertEqual(
                resolver.read_text(encoding="ascii"),
                "nameserver 10.8.0.1\nsearch casa.lan\n")
            self.assertEqual(
                self.run_adapter(root, ["-d", "casa", "-f"]).returncode, 0)
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 192.168.0.1\n")

    def test_missing_resolver_snapshots_empty_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root, resolver = self.make_root(temp, resolver_text=None)
            self.assertEqual(self.run_adapter(
                root, ["-a", "casa"], "nameserver 10.8.0.1\n").returncode, 0)
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 10.8.0.1\n")
            self.assertEqual(
                self.run_adapter(root, ["-d", "casa", "-f"]).returncode, 0)
            # No backup existed before the tunnel: tunnel DNS must not
            # be stranded; the honest pre-tunnel state is empty.
            self.assertEqual(resolver.read_text(encoding="ascii"), "")

    def test_delete_without_backup_never_strands_tunnel_dns(self):
        with tempfile.TemporaryDirectory() as temp:
            root, resolver = self.make_root(
                temp, resolver_text="nameserver 10.8.0.1\n")
            state = root / "run" / "ordax-resolvconf"
            state.mkdir(parents=True)
            (state / "iface.casa").write_text(
                "nameserver 10.8.0.1\n", encoding="ascii")
            # Temp leftovers from killed runs are not tunnels.
            (state / ".entry.tmp.123").write_text("junk", encoding="ascii")
            (state / "casa.tmp.123").write_text("junk", encoding="ascii")
            self.assertEqual(
                self.run_adapter(root, ["-d", "casa", "-f"]).returncode, 0)
            self.assertEqual(resolver.read_text(encoding="ascii"), "")

    def test_nameserver_ip_validation_is_real(self):
        with tempfile.TemporaryDirectory() as temp:
            root, resolver = self.make_root(temp)
            for bad in ("999.999.999.999", "1.2.3.256", "01.2.3.4",
                        "1.2.3", "1.2.3.4.5", "0.0.0.0", "224.0.0.1",
                        "255.255.255.255", "::", "ff02::1", "1::2::3",
                        "12345::1", "1:2:3:4:5:6:7:8:9", "fe80::1%",
                        "::ffff:999.1.1.1", "1.2.3.4%eth0"):
                result = self.run_adapter(
                    root, ["-a", "casa"], f"nameserver {bad}\n")
                self.assertNotEqual(result.returncode, 0, bad)
                self.assertEqual(resolver.read_text(encoding="ascii"),
                                 "nameserver 192.168.0.1\n", bad)
            for good in ("1.1.1.1", "127.0.0.53", "10.8.0.1",
                         "2606:4700:4700::1111", "fe80::1%eth0",
                         "::ffff:1.2.3.4", "1:2:3:4:5:6:7:8"):
                result = self.run_adapter(
                    root, ["-a", "casa"], f"nameserver {good}\n")
                self.assertEqual(result.returncode, 0, (good, result.stderr))
                self.assertEqual(
                    self.run_adapter(root, ["-d", "casa", "-f"]).returncode, 0)

    def test_dhcp_renewal_during_tunnel_updates_restore_not_resolver(self):
        with tempfile.TemporaryDirectory() as temp:
            root, resolver = self.make_root(temp)
            self.assertEqual(self.run_adapter(
                root, ["-a", "casa"], "nameserver 10.8.0.1\n").returncode, 0)
            # Renewal with a new lease (and one garbage server the DHCP
            # server handed out): resolver stays tunnel DNS.
            renewed = self.run_adapter(
                root, ["--dhcp-update"],
                "nameserver 999.1.1.1\nnameserver 192.168.0.53\n"
                "search lan\n")
            self.assertEqual(renewed.returncode, 0, renewed.stderr)
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 10.8.0.1\n")
            self.assertEqual(
                self.run_adapter(root, ["-d", "casa", "-f"]).returncode, 0)
            # Restore is the current lease, not the pre-tunnel one.
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 192.168.0.53\nsearch lan\n")
            # No tunnel: DHCP publishes directly; deconfig empties.
            self.assertEqual(self.run_adapter(
                root, ["--dhcp-update"],
                "nameserver 8.8.8.8\n").returncode, 0)
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 8.8.8.8\n")
            self.assertEqual(self.run_adapter(
                root, ["--dhcp-update"], "").returncode, 0)
            self.assertEqual(resolver.read_text(encoding="ascii"), "")

    def test_concurrent_add_delete_and_dhcp_are_serialized(self):
        with tempfile.TemporaryDirectory() as temp:
            root, resolver = self.make_root(temp)
            jobs = []
            for index in range(6):
                jobs.append((["-a", f"wg{index}"],
                             f"nameserver 10.8.{index}.1\n"))
            jobs.append((["--dhcp-update"], "nameserver 192.168.0.53\n"))
            with concurrent.futures.ThreadPoolExecutor(7) as pool:
                results = list(pool.map(
                    lambda job: self.run_adapter(root, job[0], job[1]), jobs))
            self.assertTrue(all(r.returncode == 0 for r in results),
                            [r.stderr for r in results])
            published = resolver.read_text(encoding="ascii")
            self.assertNotIn("192.168.0.53", published)  # no DNS leak
            self.assertEqual(published.count("nameserver"), 3)
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                results = list(pool.map(
                    lambda i: self.run_adapter(root, ["-d", f"wg{i}", "-f"]),
                    range(6)))
            self.assertTrue(all(r.returncode == 0 for r in results),
                            [r.stderr for r in results])
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 192.168.0.53\n")

    def test_leftover_lock_dir_does_not_wedge_updates(self):
        with tempfile.TemporaryDirectory() as temp:
            root, resolver = self.make_root(temp)
            lock = root / "run" / "ordax-resolvconf" / ".lock"
            lock.mkdir(parents=True)
            (lock / "pid").write_text("999999\n", encoding="ascii")
            result = self.run_adapter(
                root, ["-a", "casa"], "nameserver 10.8.0.1\n")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 10.8.0.1\n")

    def test_adapter_refuses_garbage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "run").mkdir()
            bad = self.run_adapter(root, ["-a", "casa"], "nameserver $(id)\n")
            self.assertNotEqual(bad.returncode, 0)
            bad_iface = self.run_adapter(root, ["-a", "../x"], "nameserver 1.1.1.1\n")
            self.assertNotEqual(bad_iface.returncode, 0)


class DhcpDelegationTests(unittest.TestCase):
    def test_udhcpc_bound_delegates_resolver_to_adapter(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "run").mkdir()
            netbox = root / "netbox"
            netbox.write_text(
                "#!/bin/sh\n[ \"$1 $2\" = \"route del\" ] && exit 1\nexit 0\n",
                encoding="ascii")
            netbox.chmod(0o755)
            env = dict(
                os.environ,
                ORDAX_NETBOX=str(netbox),
                ORDAX_RESOLVCONF_BIN=str(
                    ROOT / "bootstrap/dev-base/ordax-resolvconf"),
                ORDAX_RESOLVCONF_ROOT=str(root),
                interface="eth0", ip="192.168.0.10",
                subnet="255.255.255.0", broadcast="192.168.0.255",
                router="192.168.0.1", dns="999.1.1.1 192.168.0.53",
                domain="lan", search="",
            )
            script = str(ROOT / "bootstrap/network/udhcpc.script")
            bound = subprocess.run(
                ["/bin/sh", script, "bound"], capture_output=True,
                text=True, env=env, check=False)
            self.assertEqual(bound.returncode, 0, bound.stderr)
            resolver = root / "run" / "resolv.conf"
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 192.168.0.53\ndomain lan\n")
            # Tunnel up, then a renewal: published resolver stays the
            # tunnel's; the lease waits as the restore snapshot.
            adapter_env = dict(os.environ, ORDAX_RESOLVCONF_ROOT=str(root))
            added = subprocess.run(
                ["/bin/sh", str(ROOT / "bootstrap/dev-base/ordax-resolvconf"),
                 "-a", "casa"], input="nameserver 10.8.0.1\n",
                capture_output=True, text=True, env=adapter_env, check=False)
            self.assertEqual(added.returncode, 0, added.stderr)
            env["dns"] = "192.168.0.99"
            renewed = subprocess.run(
                ["/bin/sh", script, "renew"], capture_output=True,
                text=True, env=env, check=False)
            self.assertEqual(renewed.returncode, 0, renewed.stderr)
            self.assertEqual(resolver.read_text(encoding="ascii"),
                             "nameserver 10.8.0.1\n")


class SwapOffsetHelperTests(unittest.TestCase):
    def test_helper_reports_page_offset_or_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "ordax-swap-offset"
            built = subprocess.run(
                ["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-o", str(binary),
                 str(ROOT / "bootstrap/dev-base/ordax_swap_offset.c")],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(built.returncode, 0, built.stderr)
            swap = Path(temp) / "swapfile"
            with swap.open("wb") as handle:
                handle.write(b"\0" * (1024 * 1024))
            result = subprocess.run(
                [str(binary), str(swap)], capture_output=True, text=True,
                check=False,
            )
            if result.returncode == 0:
                self.assertTrue(result.stdout.strip().isdigit(), result.stdout)
            else:
                # Overlay/tmpfs may not support FIEMAP: fail-closed with
                # nothing on stdout is the contract, never a guess.
                self.assertEqual(result.stdout, "")
            missing = subprocess.run(
                [str(binary), str(Path(temp) / "absent")],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(missing.returncode, 0)
            self.assertEqual(missing.stdout, "")


class BootProvisioningContractTests(unittest.TestCase):
    def read(self, relative: str) -> str:
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_kernel_fragment_pins_swap_hibernate_and_wg_quick_netfilter(self):
        fragment = self.read("bootstrap/kernel/config/ordax.fragment")
        for symbol in (
            "CONFIG_SWAP=y", "CONFIG_HIBERNATION=y", "CONFIG_WIREGUARD=y",
            "CONFIG_NETFILTER_ADVANCED=y", "CONFIG_IP_NF_RAW=y",
            "CONFIG_IP6_NF_RAW=y", "CONFIG_NETFILTER_XT_MATCH_COMMENT=y",
            "CONFIG_NETFILTER_XT_TARGET_CONNMARK=y",
            "CONFIG_NETFILTER_XT_TARGET_MARK=y",
        ):
            self.assertIn(symbol, fragment)

    def test_owner_rootfs_pins_wg_wg_quick_and_dependencies(self):
        fragment = self.read(
            "bootstrap/independent-base/configs/owner-development.fragment"
        )
        for symbol in (
            "BR2_PACKAGE_BUSYBOX_SHOW_OTHERS=y", "BR2_PACKAGE_BASH=y",
            "BR2_PACKAGE_WIREGUARD_TOOLS=y", "BR2_PACKAGE_IPTABLES=y",
        ):
            self.assertIn(symbol, fragment)
        busybox = self.read(
            "bootstrap/independent-base/configs/owner-development.busybox.fragment"
        )
        for symbol in (
            "CONFIG_FALLOCATE=y", "CONFIG_MKSWAP=y", "CONFIG_SWAPON=y",
            "CONFIG_SWAPOFF=y", "CONFIG_FINDFS=y", "CONFIG_BB_SYSCTL=y",
        ):
            self.assertIn(symbol, busybox)
        build = self.read("bootstrap/independent-base/build.py")
        for path in ('"usr/bin/wg"', '"usr/bin/wg-quick"', '"bin/bash"',
                     '"usr/sbin/iptables"', '"usr/local/bin/ordax-swap-offset"'):
            self.assertIn(path, build)

    def test_initramfs_resumes_before_mounting_or_discovering_root(self):
        init = self.read("bootstrap/initramfs/root/init")
        self.assertIn("attempt_hibernate_resume()", init)
        call = init.index("\nattempt_hibernate_resume\n")
        # Resume is attempted before the ORDAX discovery/probe mounts
        # and before the read-write mount: a hibernated ext4 must never
        # be touched by the fresh kernel first.
        self.assertLess(call, init.index("discover_owner_development_device() {"))
        self.assertLess(call, init.index('mount -t ext4 -o rw'))
        self.assertIn("ordax.hibernate-resume/1", init)
        self.assertIn("/sys/power/resume_offset", init)
        # Recovery never resumes.
        self.assertIn('case "$OWNER_DEVELOPMENT:$RECOVERY_MODE"', init)
        # Record and resume partition must be siblings on one disk,
        # and the offset must land inside the described swapfile.
        self.assertIn("resume record is not on the resume disk", init)
        self.assertIn("offset * 4096 < size", init)

    def test_dev_init_provisions_swap_fail_soft_before_surface(self):
        dev_init = self.read("bootstrap/dev-base/ordax-dev-init")
        self.assertIn("provision_swap_resume()", dev_init)
        for needle in (
            "fallocate -l", "mkswap", "swapon", "ordax-resume.tsv",
            'LABEL="ORDAX-ESP"', "/resume_offset", "PARTUUID",
            # ESP is the sibling partition of this disk, never the
            # first ORDAX-ESP findfs happens to see.
            "esp_name=${device_name%p2}p1",
            "17179869184",
        ):
            self.assertIn(needle, dev_init)
        call = dev_init.index("provision_swap_resume || true")
        self.assertLess(call, dev_init.index("start_local_surface pinned-graphical"))
        # Only the real boot PID 1 provisions.
        self.assertIn('if [ "$boot_pid" -eq 1 ]; then\n    provision_compressed_swap || true\n    provision_swap_resume', dev_init)


if __name__ == "__main__":
    unittest.main()
