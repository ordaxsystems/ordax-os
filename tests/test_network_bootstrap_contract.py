#!/usr/bin/env python3
"""Clean-room network bootstrap regressions."""

import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
NETWORK = ROOT / "bootstrap" / "network"
SOURCE = json.loads((NETWORK / "source.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((ROOT / "docs" / "contracts" / "minimal-bootstrap.json").read_text(encoding="utf-8"))
KERNEL_FRAGMENT = (ROOT / "bootstrap" / "kernel" / "config" / "ordax.fragment").read_text(encoding="utf-8")


class NetworkBootstrapContractTest(unittest.TestCase):
    def test_network_scope_is_small_and_wifi_not_imported(self):
        self.assertEqual(SOURCE["$schema"], "prototype-ordax.network-bootstrap-source/1")
        self.assertEqual(SOURCE["prototype_scope"], "ethernet-and-usb-tether-dhcp")
        self.assertFalse(SOURCE["wifi_in_bootstrap"])
        self.assertTrue(SOURCE["consumer_wifi_required_before_promotion"])
        self.assertFalse(SOURCE["build"]["physical_artifact_authorized"])

    def test_network_builder_is_repository_owned(self):
        self.assertEqual(SOURCE["build"]["canonical_entrypoint"], "bootstrap/network/build.py")
        self.assertTrue((ROOT / SOURCE["build"]["canonical_entrypoint"]).is_file())
        self.assertEqual(SOURCE["build"]["static_userspace"], "busybox-musl")

    def test_network_userspace_is_bounded(self):
        self.assertEqual(SOURCE["busybox"]["multicall_binary"], "busybox")
        self.assertEqual(
            SOURCE["busybox"]["required_applets"],
            ["ifconfig", "route", "udhcpc"],
        )
        text = (NETWORK / "bring-up").read_text(encoding="utf-8").lower()
        dhcp = (NETWORK / "udhcpc.script").read_text(encoding="utf-8").lower()
        builder = (NETWORK / "build.py").read_text(encoding="utf-8")
        builder_lower = builder.lower()
        for forbidden in ("wpa_supplicant", "sshd", "dropbear", "remote-core", "control-plane", "codex"):
            self.assertNotIn(forbidden, text)
            self.assertNotIn(forbidden, dhcp)
        self.assertNotIn('"CONFIG_IP": "y"', builder)
        self.assertNotIn('"CONFIG_HTTPD": "y"', builder)
        self.assertNotIn('"CONFIG_TELNETD": "y"', builder)
        self.assertIn('"CONFIG_SH_IS_NONE": "y"', builder)
        self.assertIn('"CONFIG_BASH_IS_NONE": "y"', builder)
        self.assertIn("unexpected applets expanded netbox surface", builder_lower)

    def test_dhcp_script_clears_stale_lease_state(self):
        dhcp = (NETWORK / "udhcpc.script").read_text(encoding="utf-8")
        bound = dhcp.split("bound|renew)", 1)[1].split(";;", 1)[0]
        deconfig = dhcp.split("deconfig)", 1)[1].split(";;", 1)[0]
        self.assertIn('"$NETBOX" ifconfig "$interface" 0.0.0.0', bound)
        self.assertLess(
            bound.index('"$NETBOX" ifconfig "$interface" 0.0.0.0'),
            bound.index('"$NETBOX" ifconfig "$interface" "$ip"'),
        )
        self.assertIn('while "$NETBOX" route del default dev "$interface"', deconfig)
        # Resolver publication is atomic (temp beside the real target +
        # rename), never an in-place truncation readers can observe.
        # Each lease owns a fragment; deconfig removes only its own and
        # republishes the merge, never wiping another interface's DNS.
        self.assertIn('rm -f "$fragment"', deconfig)
        self.assertIn("publish_merged_resolver", deconfig)
        self.assertIn("publish_merged_resolver", bound)
        self.assertIn('mv -f "$resolver_tmp" "$resolver_target"', dhcp)
        self.assertIn("chmod 0644", dhcp)
        self.assertNotIn(": > /etc/resolv.conf", dhcp)
        self.assertIn('metric "$metric"', dhcp)
        self.assertNotIn("break", bound)

    def test_resolver_backing_file_created_after_run_tmpfs(self):
        # etc/resolv.conf -> ../run/resolv.conf dangles once a tmpfs covers
        # /run unless the handoff recreates the backing file empty 0644.
        for relative in (
            "bootstrap/initramfs/root/init",
            "bootstrap/initramfs/portable_init.sh",
            "bootstrap/dev/entrypoint",
        ):
            text = (ROOT / relative).read_text(encoding="utf-8")
            tmpfs = text.index("mount -t tmpfs")
            # printf, never `: > file`: `:` is a POSIX special builtin and a
            # redirection error on it kills a non-interactive shell (PID 1).
            create = text.index("printf ''", tmpfs)
            self.assertIn("run/resolv.conf", text[create:create + 80], relative)
            self.assertIn("chmod 0644", text[create:create + 300], relative)
        dev_init = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(
            encoding="utf-8"
        )
        # Re-exec into the versioned rootfs must not truncate a live lease.
        self.assertIn("if [ ! -f /run/resolv.conf ]; then", dev_init)
        self.assertIn("chmod 0644 /run/resolv.conf", dev_init)

    def test_runtime_sources_match_source_contract_hashes(self):
        runtime = SOURCE["runtime"]
        for path_key, hash_key in (("bring_up", "bring_up_sha256"), ("dhcp_script", "dhcp_script_sha256")):
            path = ROOT / runtime[path_key]
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(runtime[hash_key], digest)

    def test_network_payload_is_resolved_with_pinned_netbox_candidate(self):
        groups = {g["id"]: g for g in MANIFEST["artifact_groups"]}
        group = groups["bootstrap-network"]
        self.assertTrue(group["resolved"])
        artifacts = {a["source_path"]: a for a in group["artifacts"]}
        for relative in ("bootstrap/network/bring-up", "bootstrap/network/udhcpc.script"):
            path = ROOT / relative
            self.assertIn(relative, artifacts)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(artifacts[relative]["sha256"], digest)

        netbox = artifacts["bootstrap/network/bin/netbox"]
        self.assertEqual(
            netbox["sha256"],
            "0b8eb465f533d13ebcbc4275c5d4beafddb75f04c9a86930db3bc66d6ce243ba",
        )
        self.assertEqual(netbox["target_path"], "/ordax/bootstrap/network/bin/netbox")
        self.assertEqual(netbox["mode"], "0755")

    def test_kernel_has_builtin_first_acquisition_network_paths(self):
        required = (
            "CONFIG_NET=y",
            "CONFIG_INET=y",
            "CONFIG_E1000E=y",
            "CONFIG_USB_USBNET=y",
            "CONFIG_USB_NET_CDCETHER=y",
            "CONFIG_USB_NET_CDC_NCM=y",
            "CONFIG_USB_NET_RNDIS_HOST=y",
        )
        for selector in required:
            self.assertIn(selector + "\n", KERNEL_FRAGMENT, selector)


if __name__ == "__main__":
    unittest.main()
