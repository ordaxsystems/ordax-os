"""Regression tests for the five named network/host defects.

1. snapshot stale after carrier down
2. connect timeout does not clear pending (host side; adapter/UI in .mjs)
3. empty scan erases a good list
4. old IP after DHCP failure
5. rfkill alert disappears on refresh
"""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "native_network_management_harness",
    ROOT / "tests" / "test_native_network_management.py",
)
harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harness)
native_host = harness.native_host
SERVER = harness.SERVER


def run_broker(root, body, **variables):
    return subprocess.run(
        ["/bin/sh", "-c", harness._broker_script(root, body, **variables)],
        text=True, capture_output=True, timeout=20, check=False,
        env={**os.environ},
    )


@unittest.skipUnless(harness.NATIVE_HOST_AVAILABLE, "requires POSIX fcntl")
class NetworkHostDefectsTests(unittest.TestCase):
    def test_carrier_down_downgrades_stale_connected_link_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = native_host.network_broker_paths(temporary)
            Path(paths["link"]).write_text(
                "Connected to aa:bb (on wlan0)\n\tSSID: Casa\n", encoding="utf-8")
            Path(paths["linkState"]).write_text(
                "state=connected\nauth_failures=0\nwpa_state=COMPLETED\nrfkill=blocked\n",
                encoding="utf-8")
            Path(paths["scan"]).write_text(
                "BSS aa:aa:aa:aa:aa:01(on wlan0)\n\tsignal: -40.00 dBm\n"
                "\tSSID: Casa\n\tRSN:\n\t\tAuthentication suites: PSK\n",
                encoding="utf-8")
            with mock.patch.object(native_host, "read_network_status", return_value={
                "interfaces": [{"name": "wlan0", "kind": "wifi", "state": "disconnected"}],
            }), mock.patch.object(
                native_host, "interface_addresses",
                return_value=("192.168.0.42", "2804::1"),
            ):
                snapshot = native_host.read_network_management_snapshot(paths)
            self.assertIsNone(snapshot["currentSsid"])
            self.assertIsNone(snapshot["ipAddress"])
            self.assertEqual(snapshot["linkState"]["state"], "disconnected")
            self.assertEqual(snapshot["linkState"]["wpaState"], "DISCONNECTED")
            # rfkill alert survives the carrier-down refresh too.
            self.assertTrue(snapshot["linkState"]["rfkillBlocked"])
            self.assertFalse(snapshot["networks"][0]["connected"])

    def test_dhcp_failed_snapshot_does_not_present_old_ip(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = native_host.network_broker_paths(temporary)
            Path(paths["link"]).write_text(
                "Connected to aa:bb (on wlan0)\n\tSSID: Casa\n", encoding="utf-8")
            Path(paths["linkState"]).write_text(
                "state=dhcp-failed\nauth_failures=0\nwpa_state=COMPLETED\n",
                encoding="utf-8")
            with mock.patch.object(
                native_host, "interface_addresses",
                return_value=("192.168.0.42", "2804::1"),
            ):
                snapshot = native_host.build_network_management_snapshot(paths, "wlan0")
            self.assertEqual(snapshot["currentSsid"], "Casa")
            self.assertIsNone(snapshot["ipAddress"])
            self.assertIsNone(snapshot["ipv6Address"])

    def test_empty_scan_keeps_previous_good_list(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            good = ("BSS aa:aa:aa:aa:aa:01(on wlan0)\n\tsignal: -40.00 dBm\n"
                    "\tSSID: Casa\n")
            (root / "network-scan.raw").write_text(good, encoding="utf-8")
            iw = root / "iw"
            iw.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")  # empty scan
            iw.chmod(0o700)
            result = run_broker(root, "capture_scan wlan0\n", IW_BIN=str(iw))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                (root / "network-scan.raw").read_text(encoding="utf-8"), good)
            self.assertIn("scan-empty-kept-previous", result.stderr)
            # A non-empty scan still replaces the kept list.
            iw.write_text(
                "#!/bin/sh\nprintf 'BSS bb:bb:bb:bb:bb:01(on wlan0)\\n"
                "\\tSSID: Nova\\n'\n", encoding="utf-8")
            result = run_broker(root, "capture_scan wlan0\n", IW_BIN=str(iw))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Nova", (root / "network-scan.raw").read_text())

    def test_rfkill_is_reread_on_every_refresh(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sysfs = root / "sysfs"
            node = sysfs / "wlan0" / "phy80211" / "rfkill0"
            node.mkdir(parents=True)
            (sysfs / "wlan0" / "carrier").write_text("0\n", encoding="utf-8")
            (node / "soft").write_text("1\n", encoding="utf-8")
            (node / "hard").write_text("0\n", encoding="utf-8")
            # LINK_RFKILL starts clear (stale global); refresh must re-read.
            body = (
                "LINK_RFKILL=clear\n"
                "wpa_ping() { return 1; }\n"
                "refresh_link_state wlan0\n"
                "cat \"$LINK_STATE\"\n"
            )
            result = run_broker(root, body, SYSFS_NET=str(sysfs))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("rfkill=blocked", result.stdout)
            # And clearing the block clears the alert on the next refresh.
            (node / "soft").write_text("0\n", encoding="utf-8")
            body = body.replace("LINK_RFKILL=clear", "LINK_RFKILL=blocked")
            result = run_broker(root, body, SYSFS_NET=str(sysfs))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("rfkill=clear", result.stdout)

    def test_broker_refresh_carrier_down_wins_over_completed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sysfs = root / "sysfs"
            (sysfs / "wlan0").mkdir(parents=True)
            (sysfs / "wlan0" / "carrier").write_text("0\n", encoding="utf-8")
            body = (
                "wpa_ping() { return 0; }\n"
                "wpa_status() { printf 'wpa_state=COMPLETED\\nssid=Casa\\n'; }\n"
                "refresh_link_state wlan0\n"
                "cat \"$LINK_STATE\"\n"
            )
            result = run_broker(root, body, SYSFS_NET=str(sysfs))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("state=disconnected", result.stdout)

    def test_dhcp_failure_flushes_old_address(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "udhcpc.script").write_text("#!/bin/sh\n", encoding="utf-8")
            (root / "udhcpc.script").chmod(0o700)
            events = root / "events"
            ip = root / "ip"
            ip.write_text(
                "#!/bin/sh\n"
                f'printf "ip %s\\n" "$*" >> {events}\n'
                'case "$*" in *"addr show"*) exit 1;; esac\n'
                "exit 0\n", encoding="utf-8")
            ip.chmod(0o700)
            result = run_broker(
                root,
                "if try_dhcp wlan0; then exit 3; fi\n",
                IP_BIN=str(ip), UDHCPC_BIN="/bin/false",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("addr flush dev wlan0", events.read_text())

    def test_host_overlay_preserves_rfkill_and_expires_pending(self):
        host = SERVER.read_text(encoding="utf-8")
        get_status = host.split("if parsed_path == NETWORK_MANAGEMENT_PATH:", 1)[1]
        get_status = get_status.split("if parsed_path == DISPLAY_OUTPUTS_PATH:", 1)[0]
        self.assertIn('"rfkillBlocked": bool(', get_status)
        self.assertIn("age > 55", get_status)
        self.assertIn('"generation": generation', host)
        # Scan failure also republishes link state in the broker.
        broker = harness.BROKER.read_text(encoding="utf-8")
        scan_error = broker.split('respond "$request_id" error "$wifi" scan-failed')[0]
        self.assertIn('refresh_link_state "$wifi"', scan_error.rsplit("else", 1)[1])


if __name__ == "__main__":
    unittest.main()
