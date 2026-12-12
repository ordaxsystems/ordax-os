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

    def test_adapter_refuses_garbage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "run").mkdir()
            bad = self.run_adapter(root, ["-a", "casa"], "nameserver $(id)\n")
            self.assertNotEqual(bad.returncode, 0)
            bad_iface = self.run_adapter(root, ["-a", "../x"], "nameserver 1.1.1.1\n")
            self.assertNotEqual(bad_iface.returncode, 0)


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

    def test_dev_init_provisions_swap_fail_soft_before_surface(self):
        dev_init = self.read("bootstrap/dev-base/ordax-dev-init")
        self.assertIn("provision_swap_resume()", dev_init)
        for needle in (
            "fallocate -l", "mkswap", "swapon", "ordax-resume.tsv",
            "LABEL=ORDAX-ESP", "/resume_offset", "PARTUUID",
        ):
            self.assertIn(needle, dev_init)
        call = dev_init.index("provision_swap_resume || true")
        self.assertLess(call, dev_init.index("start_local_surface pinned-graphical"))
        # Only the real boot PID 1 provisions.
        self.assertIn('if [ "$boot_pid" -eq 1 ]; then\n    provision_swap_resume', dev_init)


if __name__ == "__main__":
    unittest.main()
