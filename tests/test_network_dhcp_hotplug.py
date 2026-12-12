#!/usr/bin/env python3
"""DHCP resolver merge, wired hotplug and SLAAC ordering regressions.

Root causes covered:
- resolv.conf is global but leases are per-interface: a deconfig/bound
  on one interface wiped or replaced the other interface's DNS.
- The broker returned early when any IPv4 existed, so Ethernet plugged
  in while Wi-Fi was connected never acquired a lease (hotplug).
- SLAAC writes happened after link-up and after accept_ra, so the
  router solicitation could be missed and addrconf reinit dropped them.
"""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DHCP_SCRIPT = ROOT / "bootstrap" / "network" / "udhcpc.script"
BROKER = ROOT / "system" / "surface" / "runtime" / "network_broker.sh"
CLI = ROOT / "bootstrap" / "dev-base" / "ordax-network"


def _run_dhcp(root, sysfs, netbox, action, **env):
    full = dict(
        os.environ,
        ORDAX_DHCP_ROOT=str(root),
        ORDAX_DHCP_NETBOX=str(netbox),
        ORDAX_DHCP_SYSFS_NET=str(sysfs),
        **env,
    )
    return subprocess.run(
        ["sh", str(DHCP_SCRIPT), action], env=full,
        text=True, capture_output=True, timeout=10,
    )


class DhcpResolverMergeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        (root / "etc").mkdir()
        (root / "run").mkdir()
        (root / "etc" / "resolv.conf").symlink_to("../run/resolv.conf")
        (root / "run" / "resolv.conf").write_text("", encoding="utf-8")
        self.sysfs = root / "sys" / "class" / "net"
        (self.sysfs / "eth0").mkdir(parents=True)
        (self.sysfs / "wlan0" / "wireless").mkdir(parents=True)
        self.log = root / "netbox.log"
        self.netbox = root / "netbox"
        self.netbox.write_text(
            "#!/bin/sh\n"
            f'printf "%s\\n" "$*" >> {self.log}\n'
            'case "$*" in "route del"*) exit 1;; esac\n'
            "exit 0\n",
            encoding="utf-8",
        )
        self.netbox.chmod(0o700)

    def tearDown(self):
        self.tmp.cleanup()

    def resolver(self):
        return (self.root / "run" / "resolv.conf").read_text(encoding="utf-8")

    def bound(self, iface, ip, dns, **extra):
        result = _run_dhcp(
            self.root, self.sysfs, self.netbox, "bound",
            interface=iface, ip=ip, subnet="255.255.255.0",
            broadcast="192.168.0.255", router="192.168.0.1", dns=dns, **extra,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wired_dns_wins_and_deconfig_keeps_other_interface(self):
        self.bound("wlan0", "192.168.0.20", "8.8.8.8 9.9.9.9",
                   search="wifi.local")
        self.assertIn("nameserver 8.8.8.8", self.resolver())
        # Cable plugged in later: wired nameservers come first, the
        # shared server is deduplicated, wired search wins.
        self.bound("eth0", "192.168.0.10", "1.1.1.1 8.8.8.8",
                   search="lan.local home.local")
        self.assertEqual(
            self.resolver(),
            "nameserver 1.1.1.1\nnameserver 8.8.8.8\n"
            "nameserver 9.9.9.9\nsearch lan.local home.local\n",
        )
        # Cable unplugged: only the wired fragment goes away; Wi-Fi DNS
        # is republished instead of an empty resolver.
        result = _run_dhcp(self.root, self.sysfs, self.netbox, "deconfig",
                           interface="eth0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.resolver(),
            "nameserver 8.8.8.8\nnameserver 9.9.9.9\nsearch wifi.local\n",
        )
        # Last lease gone: resolver empties, no stale nameserver.
        result = _run_dhcp(self.root, self.sysfs, self.netbox, "deconfig",
                           interface="wlan0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.resolver(), "")

    def test_hostile_dhcp_options_cannot_inject_resolver_directives(self):
        self.bound(
            "eth0", "192.168.0.10",
            "1.1.1.1 not-an-ip 999.1.1.1",
            domain="lan.local\noptions ndots:5",
            search="ok.local bad:token",
        )
        text = self.resolver()
        self.assertIn("nameserver 1.1.1.1\n", text)
        self.assertNotIn("not-an-ip", text)
        self.assertNotIn("options", text)
        self.assertNotIn("domain", text)
        self.assertIn("search ok.local\n", text)

    def test_invalid_lease_address_is_refused(self):
        result = _run_dhcp(
            self.root, self.sysfs, self.netbox, "bound",
            interface="eth0", ip="999.1.1.1", dns="1.1.1.1",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.resolver(), "")


def _broker_harness(root, body, **variables):
    text = BROKER.read_text(encoding="utf-8")
    section = text.split("# --- broker functions ---", 1)[1].split(
        "# --- broker main ---", 1
    )[0]
    shim = root / "busybox"
    shim.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = sleep ]; then exec sleep 0.05; fi\n'
        'exec "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o700)
    section = section.replace("/bin/busybox", str(shim))
    defaults = {
        "WPA_CTRL_DIR": root / "wpa-ctrl",
        "WPA_PID_FILE": root / "wpa.pid",
        "WPA_CONF": root / "wpa.conf",
        "AUTO_CONNECT_PAUSED": root / "paused",
        "REQUEST": root / "request",
        "RESPONSE": root / "response",
        "LINK_RAW": root / "link.raw",
        "SCAN_RAW": root / "scan.raw",
        "SAVED_SSID_LINE": root / "saved-ssid",
        "LINK_STATE": root / "link-state",
        "LINK_STATE_SUMMARY": root / "summary",
        "LAST_LINK_SUMMARY": "",
        "CANDIDATE": root / "candidate",
        "DHCP_PID_DIR": root,
        "DHCP_SCRIPT": root / "udhcpc.script",
        "DHCP_NETBOX": root / "netbox",
        "IP_BIN": "/bin/true",
        "IW_BIN": "/bin/true",
        "WPA_BIN": "/bin/true",
        "WPA_CLI_BIN": "/bin/false",
        "UDHCPC_BIN": "/bin/false",
        "WIFI_TOOLS_READY": "1",
        "RESOLVER_SYNC_SCRIPT": "",
        "RESOLVER_ROOT": "",
        "RESOLVER_LOG": root / "broker.log",
        "AUTO_RECOVERY_ACTIVE": "0",
        "RUNTIME_PAUSED": "0",
        "AUTO_AUTH_FAILURES": "0",
        "AUTO_PREV_WPA_STATE": "",
        "AUTO_NUDGE_CYCLE": "0",
        "AUTO_AUTH_BACKOFF_CYCLES": "0",
        "LAST_AUTO_REASON": "",
        "LAST_WIRED_REASON": "",
        "LAST_LINK_REASON": "",
        "WIRED_DHCP_BACKOFF_IFACE": "",
        "WIRED_DHCP_BACKOFF_CYCLES": "0",
        "SSID_CHECK_WARNED": "0",
        "DHCP_WAIT_SECONDS": "3",
        "WIFI_HANDSHAKE_ATTEMPTS": "18",
        "AUTH_FAILURE_THRESHOLD": "2",
        "connect_failure_reason": "",
        "wifi_wait_reason": "",
        "wifi_auth_failures": "0",
    }
    defaults.update(variables)
    assignments = "\n".join(
        f"{name}={shlex.quote(str(value))}" for name, value in defaults.items()
    )
    return "set -eu\n" + assignments + "\n" + section + "\n" + body + "\n"


class WiredHotplugTest(unittest.TestCase):
    def _fixture(self, root):
        sysfs = root / "sys" / "class" / "net"
        for name, wireless, physical in (
            ("eth0", False, True),
            ("wlan0", True, True),
            ("docker0", False, False),
        ):
            iface = sysfs / name
            iface.mkdir(parents=True)
            if wireless:
                (iface / "wireless").mkdir()
            if physical:
                (iface / "device").mkdir()
            (iface / "type").write_text("1\n", encoding="utf-8")
            (iface / "carrier").write_text("1\n", encoding="utf-8")
        log = root / "calls.log"
        ip = root / "ip"
        ip.write_text(
            "#!/bin/sh\n"
            f'printf "ip %s\\n" "$*" >> {log}\n'
            'case "$*" in\n'
            '  *"addr show dev wlan0"*) echo "3: wlan0 inet 192.168.0.20/24";;\n'
            '  *"addr show scope global"*) echo "3: wlan0 inet 192.168.0.20/24";;\n'
            "esac\n"
            "exit 0\n",
            encoding="utf-8",
        )
        ip.chmod(0o700)
        return sysfs, ip, log

    def test_cable_hotplug_acquires_lease_while_wifi_connected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sysfs, ip, log = self._fixture(root)
            body = (
                f'try_dhcp() {{ printf "dhcp %s\\n" "$1" >> {log}; '
                '[ "$1" = eth0 ]; }\n'
                "restore_wired_network_if_needed\n"
                'echo "rc=$?"\n'
            )
            script = _broker_harness(
                root, body, SYSFS_NET=str(sysfs), IP_BIN=str(ip))
            result = subprocess.run(
                ["sh", "-c", script], text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("rc=0", result.stdout)
            calls = log.read_text(encoding="utf-8")
            self.assertIn("dhcp eth0", calls)
            # A container bridge with carrier is never a DHCP candidate.
            self.assertNotIn("dhcp docker0", calls)
            self.assertNotIn("dhcp wlan0", calls)

    def test_wired_dhcp_failure_backs_off_instead_of_hammering(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sysfs, ip, log = self._fixture(root)
            body = (
                f'try_dhcp() {{ printf "dhcp %s\\n" "$1" >> {log}; return 1; }}\n'
                "n=0\n"
                "while [ $n -lt 6 ]; do\n"
                "  restore_wired_network_if_needed || true\n"
                "  n=$((n + 1))\n"
                "done\n"
            )
            script = _broker_harness(
                root, body, SYSFS_NET=str(sysfs), IP_BIN=str(ip))
            result = subprocess.run(
                ["sh", "-c", script], text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            attempts = log.read_text(encoding="utf-8").count("dhcp eth0")
            # First failure + one retry after the backoff cycles, not 6.
            self.assertEqual(attempts, 2)


class SlaacOrderingTest(unittest.TestCase):
    def test_broker_and_cli_enable_slaac_in_safe_order(self):
        for path in (BROKER, CLI):
            text = path.read_text(encoding="utf-8")
            self.assertIn("enable_ipv6_slaac()", text, path)
            function = text.split("enable_ipv6_slaac() {", 1)[1].split("\n}\n", 1)[0]
            self.assertLess(
                function.index("/disable_ipv6"),
                function.index("/accept_ra"),
                path,
            )
            self.assertIn("printf '2\\n'", function, path)

    def test_broker_slaac_writes_expected_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            conf = root / "ipv6" / "eth0"
            conf.mkdir(parents=True)
            for name in ("disable_ipv6", "accept_ra", "autoconf"):
                (conf / name).write_text("9\n", encoding="utf-8")
            script = _broker_harness(
                root, "enable_ipv6_slaac eth0\n",
                IPV6_CONF_ROOT=str(root / "ipv6"))
            result = subprocess.run(
                ["sh", "-c", script], text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((conf / "disable_ipv6").read_text().strip(), "0")
            self.assertEqual((conf / "accept_ra").read_text().strip(), "2")
            self.assertEqual((conf / "autoconf").read_text().strip(), "1")


if __name__ == "__main__":
    unittest.main()
