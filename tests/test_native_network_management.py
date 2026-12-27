import errno
import hashlib
import importlib.util
import json
import os
import re
import select
import shlex
import threading
import time
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "system" / "surface" / "runtime" / "native_host_server.py"
BROKER = ROOT / "system" / "surface" / "runtime" / "network_broker.sh"
BOOT_NETWORK = ROOT / "bootstrap" / "dev-base" / "ordax-network"
WIRED_BOOTSTRAP = ROOT / "bootstrap" / "network" / "bring-up"
SURFACE_LAUNCHER = ROOT / "system" / "surface" / "bin" / "ordax-surface"
CONTRACT = ROOT / "system" / "contracts" / "network-management.mjs"
ADAPTER = ROOT / "system" / "adapters" / "native" / "network-management.mjs"
COMPOSITION = ROOT / "system" / "composition" / "native" / "main.mjs"
RUNTIME = ROOT / "system" / "adapters" / "native" / "runtime.mjs"
SETTINGS_CONTROLS = ROOT / "system" / "surface" / "ui" / "settings-overview-controls.mjs"
QUICK_CONTROLS = ROOT / "system" / "surface" / "ui" / "network-quick-panel.mjs"
NETWORK_RUNTIME = ROOT / "system" / "services" / "network" / "management-runtime.mjs"
CAPABILITIES = ROOT / "docs" / "contracts" / "product-capabilities.json"

# The native host uses POSIX file locks. Keep the test module loadable on
# Windows developer machines; Linux CI still runs the full integration suite.
NATIVE_HOST_AVAILABLE = importlib.util.find_spec("fcntl") is not None
if NATIVE_HOST_AVAILABLE:
    spec = importlib.util.spec_from_file_location("ordax_native_network_management_test", SERVER)
    native_host = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(native_host)
else:
    native_host = None


def _busybox_shim(root):
    """BusyBox applet shim for developer machines without /bin/busybox.

    The broker targets the Base rootfs where /bin/busybox exists; behavior
    tests substitute coreutils equivalents (sleep is shortened so poll
    loops stay fast without changing their logic).
    """
    shim = root / "busybox"
    shim.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = sleep ]; then exec sleep 0.05; fi\n'
        'exec "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o700)
    return shim


def _broker_script(root, body, **variables):
    """Checked-in broker functions with fake-tool variables, ready to run."""
    text = BROKER.read_text(encoding="utf-8")
    section = text.split("# --- broker functions ---", 1)[1].split(
        "# --- broker main ---", 1
    )[0]
    section = section.replace("/bin/busybox", str(_busybox_shim(root)))
    defaults = {
        "WPA_CTRL_DIR": root / "wpa-ctrl",
        "WPA_CLIENT_DIR": root,
        "WPA_PID_FILE": root / "wpa.pid",
        "WPA_CONF": root / "wpa.conf",
        "AUTO_CONNECT_PAUSED": root / "autoconnect-paused",
        "REQUEST": root / "network-request",
        "RESPONSE": root / "network-response",
        "LINK_RAW": root / "network-link.raw",
        "SCAN_RAW": root / "network-scan.raw",
        "SAVED_SSID_LINE": root / "network-saved-ssid",
        "LINK_STATE": root / "network-link-state",
        "LINK_STATE_SUMMARY": root / "link-state-summary",
        "LAST_LINK_SUMMARY": "",
        "CANDIDATE": root / "wpa.conf.candidate",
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
        "RESOLVER_HOST_FILE": root / "host-resolv.conf",
        "LAST_RESOLVER_SYNC_TOKEN": "",
        "AUTO_RECOVERY_ACTIVE": "0",
        "RUNTIME_PAUSED": "0",
        "AUTO_AUTH_FAILURES": "0",
        "AUTO_PREV_WPA_STATE": "",
        "AUTO_NUDGE_CYCLE": "0",
        "AUTO_AUTH_BACKOFF_CYCLES": "0",
        "LAST_AUTO_REASON": "",
        "LAST_WIRED_REASON": "",
        "LAST_LINK_REASON": "",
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


@unittest.skipUnless(NATIVE_HOST_AVAILABLE, "native network host tests require POSIX fcntl")
class NativeNetworkManagementTests(unittest.TestCase):
    def test_wpa_psk_is_derived_locally_without_returning_password(self):
        expected = hashlib.pbkdf2_hmac(
            "sha1",
            b"password",
            b"IEEE",
            4096,
            dklen=32,
        ).hex()
        self.assertEqual(native_host.derive_wpa_psk("IEEE", "password"), expected)
        self.assertEqual(
            expected,
            "f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e",
        )

    def test_wifi_input_limits_match_real_ssid_and_passphrase_bounds(self):
        self.assertTrue(native_host.valid_wifi_ssid("Rede de casa"))
        self.assertTrue(native_host.valid_wifi_ssid("á" * 16))
        self.assertFalse(native_host.valid_wifi_ssid("á" * 17))
        self.assertFalse(native_host.valid_wifi_ssid("x" * 33))
        self.assertFalse(native_host.valid_wifi_ssid("rede\nquebrada"))
        self.assertTrue(native_host.valid_wifi_password(""))  # open network
        self.assertTrue(native_host.valid_wifi_password("12345678"))
        self.assertTrue(native_host.valid_wifi_password("x" * 63))
        self.assertFalse(native_host.valid_wifi_password("x" * 7))
        self.assertFalse(native_host.valid_wifi_password("x" * 64))
        self.assertFalse(native_host.valid_wifi_password("senha\nindevida"))
        # 64 hex digits = raw PSK, used verbatim (never re-derived).
        raw = "AB" * 32
        self.assertTrue(native_host.valid_wifi_password(raw))
        self.assertEqual(native_host.derive_wpa_psk("Casa", raw), raw.lower())
        self.assertFalse(native_host.valid_wifi_password("g" * 64))

    def test_scan_parser_keeps_psk_and_open_networks_and_strongest_bss(self):
        scan = (
            "BSS aa:aa:aa:aa:aa:01(on wlan0)\n"
            "\tsignal: -68.00 dBm\n"
            "\tSSID: Casa\n"
            "\tRSN:\n"
            "\t\tAuthentication suites: PSK\n"
            "BSS aa:aa:aa:aa:aa:02(on wlan0)\n"
            "\tsignal: -41.00 dBm\n"
            "\tSSID: Casa\n"
            "\tRSN:\n"
            "\t\tAuthentication suites: PSK\n"
            "BSS bb:bb:bb:bb:bb:01(on wlan0)\n"
            "\tsignal: -55.00 dBm\n"
            "\tSSID: Aberta\n"
            "BSS cc:cc:cc:cc:cc:01(on wlan0)\n"
            "\tsignal: -60.00 dBm\n"
            "\tSSID: Empresa\n"
            "\tRSN:\n"
            "\t\tAuthentication suites: 802.1X\n"
        )
        networks = native_host.parse_iw_scan(
            scan,
            current_ssid="Casa",
            saved_ssid="Casa",
        )
        self.assertEqual(
            networks,
            [
                {
                    "ssid": "Casa",
                    "signalDbm": -41,
                    "security": "wpa-psk",
                    "connected": True,
                    "saved": True,
                },
                {
                    "ssid": "Aberta",
                    "signalDbm": -55,
                    "security": "open",
                    "connected": False,
                    "saved": False,
                },
            ],
        )

    def test_connected_signal_is_associated_bss_not_strongest_same_ssid(self):
        # Sticky roaming: associated to the weak AP (-82) while another
        # AP with the same SSID scans at -41. The connected entry must
        # report the associated/live signal, never the strongest BSS.
        scan = (
            "BSS aa:aa:aa:aa:aa:01(on wlan0)\n"
            "\tsignal: -82.00 dBm\n"
            "\tSSID: Casa\n"
            "\tRSN:\n"
            "\t\tAuthentication suites: PSK\n"
            "BSS aa:aa:aa:aa:aa:02(on wlan0)\n"
            "\tsignal: -41.00 dBm\n"
            "\tSSID: Casa\n"
            "\tRSN:\n"
            "\t\tAuthentication suites: PSK\n"
        )
        ssid, bssid, signal = native_host.parse_iw_link_info(
            "Connected to aa:aa:aa:aa:aa:01 (on wlan0)\n"
            "\tSSID: Casa\n"
            "\tsignal: -79 dBm\n"
        )
        self.assertEqual((ssid, bssid, signal), ("Casa", "aa:aa:aa:aa:aa:01", -79))
        networks = native_host.parse_iw_scan(
            scan,
            current_ssid=ssid,
            saved_ssid="Casa",
            current_bssid=bssid,
            current_signal_dbm=signal,
        )
        self.assertEqual(networks[0]["signalDbm"], -79)
        self.assertTrue(networks[0]["connected"])
        # Without a live link signal, the associated BSS scan value wins.
        networks = native_host.parse_iw_scan(
            scan,
            current_ssid="Casa",
            saved_ssid="Casa",
            current_bssid="aa:aa:aa:aa:aa:01",
        )
        self.assertEqual(networks[0]["signalDbm"], -82)
        # Not connected: strongest BSS still represents the SSID.
        networks = native_host.parse_iw_scan(
            scan, current_ssid=None, saved_ssid="Casa"
        )
        self.assertEqual(networks[0]["signalDbm"], -41)

    def test_snapshot_reads_only_ssid_state_and_never_secret_material(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = native_host.network_broker_paths(str(root))
            Path(paths["link"]).write_text(
                "Connected to aa:bb:cc:dd:ee:ff (on wlan0)\n"
                "\tSSID: Casa\n"
                "\tsignal: -44 dBm\n",
                encoding="utf-8",
            )
            Path(paths["saved"]).write_text(
                "ssid=" + "Casa".encode("utf-8").hex() + "\n",
                encoding="utf-8",
            )
            Path(paths["scan"]).write_text(
                "BSS aa:bb:cc:dd:ee:ff(on wlan0)\n"
                "\tsignal: -44.00 dBm\n"
                "\tSSID: Casa\n"
                "\tRSN:\n"
                "\t\tAuthentication suites: PSK\n",
                encoding="utf-8",
            )
            snapshot = native_host.build_network_management_snapshot(paths, "wlan0")
            self.assertEqual(snapshot["currentSsid"], "Casa")
            self.assertEqual(snapshot["savedSsid"], "Casa")
            flattened = json.dumps(snapshot).lower()
            for forbidden in ("password", "passphrase", "psk=", "secret"):
                self.assertNotIn(forbidden, flattened)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO requires POSIX")
    def test_busy_initial_status_requires_real_wlan_before_recoverable_reason(self):
        with mock.patch.object(native_host, "read_network_status", return_value={
            "interfaces": [{"name": "wlan0", "kind": "wifi", "state": "disconnected"}],
        }):
            self.assertEqual(
                native_host.network_management_timeout_reason(),
                "network-broker-timeout",
            )
        with mock.patch.object(native_host, "read_network_status", return_value={
            "interfaces": [{"name": "eth0", "kind": "ethernet", "state": "connected"}],
        }):
            self.assertEqual(
                native_host.network_management_timeout_reason(),
                "no-wifi-interface",
            )
        with mock.patch.object(native_host, "read_network_status", side_effect=ValueError("private")):
            self.assertEqual(
                native_host.network_management_timeout_reason(),
                "network-native-response-invalid",
            )
        host = SERVER.read_text(encoding="utf-8")
        get_status = host.split("if parsed_path == NETWORK_MANAGEMENT_PATH:", 1)[1].split(
            "if parsed_path == DISPLAY_OUTPUTS_PATH:", 1
        )[0]
        # Status is lock-free: sysfs + published snapshot, never queued
        # behind a connect/scan holding the broker lock.
        self.assertIn('read_network_management_snapshot(self.server.network_paths)', get_status)
        self.assertNotIn('with self.server.network_lock:', get_status)
        self.assertNotIn('queue_network_broker_request(', get_status)

    def test_cold_boot_broker_restart_exposes_port_only_for_verified_wlan(self):
        for interfaces, expected in (
            ([{"name": "wlan0", "kind": "wifi"}], "network-broker-unavailable"),
            ([{"name": "eth0", "kind": "ethernet"}], "no-wifi-interface"),
            ([], "no-wifi-interface"),
        ):
            with self.subTest(expected=expected, interfaces=interfaces):
                with mock.patch.object(native_host, "read_network_status", return_value={
                    "interfaces": interfaces,
                }):
                    self.assertEqual(
                        native_host.network_management_unavailable_reason(), expected
                    )
        for malformed in ({"interfaces": "wifi"}, {"interfaces": [None]}):
            with mock.patch.object(native_host, "read_network_status", return_value=malformed):
                self.assertEqual(
                    native_host.network_management_unavailable_reason(),
                    "network-native-response-invalid",
                )
        source = SERVER.read_text(encoding="utf-8")
        get_status = source.split("if parsed_path == NETWORK_MANAGEMENT_PATH:", 1)[1].split(
            "if parsed_path == DISPLAY_OUTPUTS_PATH:", 1
        )[0]
        self.assertIn('read_network_management_snapshot(self.server.network_paths)', get_status)
        self.assertIn('{"reason": network_management_unavailable_reason()}', get_status)
        self.assertNotIn("queue_network_broker_request(\n", source.split("def network_management_unavailable_reason()", 1)[1].split("\ndef network_broker_paths(", 1)[0])

    def test_broker_liveness_requires_private_fifo_with_real_reader(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = native_host.network_broker_paths(temporary)
            os.mkfifo(paths["control"], 0o600)
            self.assertFalse(native_host.network_broker_available(paths))
            reader = os.open(paths["control"], os.O_RDONLY | os.O_NONBLOCK)
            try:
                self.assertTrue(native_host.network_broker_available(paths))
                self.assertEqual(os.read(reader, 32), b"")
            finally:
                os.close(reader)
            self.assertFalse(native_host.network_broker_available(paths))
            linked = root / "network-linked"
            linked.symlink_to(paths["control"])
            self.assertFalse(native_host.network_broker_available(
                {**paths, "control": str(linked)}
            ))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX FIFO")
    def test_connect_survives_broker_reader_restart_without_replaying_post(self):
        # Emulate the real FIFO protocol in a Linux process. No WLAN, real
        # password, on-disk WPA configuration or physical device is involved.
        with tempfile.TemporaryDirectory() as temporary:
            paths = native_host.network_broker_paths(temporary)
            received: list[list[str]] = []
            failures: list[Exception] = []
            release_broker = threading.Event()
            def serve_once():
                descriptor = None
                try:
                    time.sleep(0.15)
                    os.mkfifo(paths["control"], 0o600)
                    # Production broker uses exec 9<>"$CONTROL" (O_RDWR).
                    # O_RDONLY alone reports persistent HUP before writer
                    # attaches, which is not the real broker's lifecycle.
                    descriptor = os.open(paths["control"], os.O_RDWR | os.O_NONBLOCK)
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        if not select.select([descriptor], [], [], 0.08)[0]:
                            continue
                        signal = os.read(descriptor, 256)
                        if b"request\n" not in signal:
                            continue
                        request = Path(paths["request"]).read_text(encoding="ascii").splitlines()
                        received.append(request)
                        Path(paths["response"]).write_text(
                            f"{request[0]}\tok\twlan0\tconnected\n",
                            encoding="ascii",
                        )
                        Path(paths["response"]).chmod(0o600)
                        # The real broker holds its FIFO open for the session.
                        # Avoid closing the reader before the writer completes.
                        release_broker.wait(timeout=3)
                        return
                    raise TimeoutError("mock broker did not receive a native request")
                except Exception as exc:
                    failures.append(exc)
                finally:
                    if descriptor is not None:
                        os.close(descriptor)
            thread = threading.Thread(target=serve_once, daemon=True)
            thread.start()
            try:
                snapshot = native_host.queue_network_broker_request(
                    paths, "connect", ssid="LabNet",
                    password="lab-strong-passphrase", timeout_seconds=3,
                )
            finally:
                release_broker.set()
                thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(failures, [])
            self.assertEqual(snapshot["wifiInterface"], "wlan0")
            self.assertEqual(len(received), 1, "a Wi-Fi POST must never replay")
            self.assertEqual(received[0][1], "connect")
            self.assertEqual(len(received[0][3]), 64)
            self.assertNotIn("lab-strong-passphrase", str(received))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX FIFO")
    def test_status_does_not_wait_for_unavailable_broker(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = native_host.network_broker_paths(temporary)
            began = time.monotonic()
            with self.assertRaises(FileNotFoundError):
                native_host.queue_network_broker_request(
                    paths, "status", timeout_seconds=2,
                )
            self.assertLess(time.monotonic() - began, 1,
                            "status should return a typed unavailable response promptly")

    def test_broker_exits_between_liveness_and_fifo_write_without_replaying_action(self):
        # Simulate a supervisor restart between the checked reader and FIFO
        # delivery. No real networking, physical devices or credentials.
        with tempfile.TemporaryDirectory() as temporary:
            paths = native_host.network_broker_paths(temporary)
            original_open = os.open
            for code in (errno.ENXIO, errno.ENOENT, errno.EACCES, errno.EIO):
                with self.subTest(errno=code):
                    def fail_control_open(path, flags, *args, **kwargs):
                        if path == paths["control"]:
                            raise OSError(code, "simulated FIFO open failure")
                        return original_open(path, flags, *args, **kwargs)

                    with mock.patch.object(native_host, "network_broker_available", return_value=True):
                        with mock.patch.object(native_host.os, "open", side_effect=fail_control_open):
                            with self.assertRaises(OSError) as caught:
                                native_host.queue_network_broker_request(
                                    paths, "status", timeout_seconds=0.1,
                                )
                    if code in (errno.ENXIO, errno.ENOENT):
                        self.assertIsInstance(caught.exception, FileNotFoundError)
                        self.assertEqual(str(caught.exception), "network broker unavailable")
                    else:
                        self.assertNotIsInstance(caught.exception, FileNotFoundError)
                        self.assertEqual(caught.exception.errno, code)
                    self.assertFalse(Path(paths["request"]).exists(),
                                     "failed FIFO open must clear its private request")

    def test_first_run_wifi_handoff_has_one_wpa_owner_and_broker_recovery(self):
        broker = BROKER.read_text(encoding="utf-8")
        boot = BOOT_NETWORK.read_text(encoding="utf-8")
        surface = SURFACE_LAUNCHER.read_text(encoding="utf-8")
        for assignment in (
            "WPA_CTRL_DIR=/run/ordax-wpa-supplicant",
            "WPA_PID_FILE=/run/ordax-wpa-supplicant.pid",
        ):
            self.assertIn(assignment, boot)
            self.assertIn(assignment, broker)
        self.assertIn("WPA_CONF=$STATE_DIR/wpa.conf", boot)
        self.assertIn("WPA_CONF=$STATE_DIR/wpa.conf", broker)
        self.assertNotIn("killall wpa_supplicant", broker)
        self.assertNotIn("killall wpa_supplicant", boot)
        self.assertIn("wifi_connect_result=owner-unavailable", boot)
        self.assertIn('if ! stop_wifi_client; then', boot)
        self.assertIn('wpa_cli -p "$WPA_CTRL_DIR" -i "$wifi" terminate', boot)
        self.assertIn("controlador WPA existente nao responde", boot)
        self.assertIn('"$WPA_CLI_BIN" -s "$WPA_CLIENT_DIR" -p "$WPA_CTRL_DIR" -i "$wifi" terminate', broker)
        self.assertIn('if ! stop_wifi "$wifi"; then', broker)
        self.assertIn("supervise_network_broker() {", surface)
        self.assertIn('wait "$broker_pid" || broker_exit=$?', surface)
        self.assertIn('kill -TERM "$broker_pid"', surface)
        self.assertIn("trap 'exit 0' HUP INT TERM", broker)
        self.assertNotIn('rm -f "$WPA_CONF"\n', broker.split("        disconnect)", 1)[1].split("        forget)", 1)[0])

    def test_saved_wifi_reconnects_after_boot_and_recovers_dhcp_without_replacing_wpa(self):
        # Execute the checked-in connection policy, not an independent mock
        # implementation. No real networking, credentials or host state touched.
        broker = BROKER.read_text(encoding="utf-8")
        self.assertIn('read -r -t "$RECONNECT_INTERVAL" signal <&9', broker)
        # Recovery logs its bounded reason instead of vanishing into /dev/null.
        self.assertNotIn("restore_saved_network_if_needed >/dev/null", broker)
        self.assertNotIn("restore_wired_network_if_needed >/dev/null", broker)
        self.assertIn("CANDIDATE=$STATE_DIR/wpa.conf.candidate.$$", broker)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            saved = root / "wpa.conf"
            saved.write_text("network={\nssid=43617361\npsk=0\n}\n")
            paused = root / "autoconnect-paused"
            actions = root / "events"
            wpa = root / "wpa-cli"
            wpa.write_text(
                "#!/bin/sh\n"
                'if [ "$NETWORK_TEST_WPA" = online ]; then\n'
                '  case "$*" in\n'
                '    *status*) printf "%s\\n" "wpa_state=COMPLETED" "ssid=Casa" ;;\n'
                "    *ping*) echo PONG ;;\n"
                "  esac\n"
                "else exit 1; fi\n"
            )
            wpa.chmod(0o700)
            body = (
                'find_wifi_interface() { printf "%s\\n" wlan0; }\n'
                'have_ipv4() { [ "$NETWORK_TEST_IP" = 1 ]; }\n'
                'live_udhcpc_pid() { printf "%s" 4242; }\n'
                'try_dhcp() { printf "dhcp\\n" >>"$NETWORK_TEST_EVENTS"; }\n'
                'restore_saved_network() { printf "restore\\n" >>"$NETWORK_TEST_EVENTS"; }\n'
                'sync_runtime_resolver() { printf "dns\\n" >>"$NETWORK_TEST_EVENTS"; }\n'
                "restore_saved_network_if_needed\n"
            )
            script = _broker_script(root, body, WPA_CLI_BIN=str(wpa))
            base = dict(
                os.environ,
                NETWORK_TEST_EVENTS=str(actions), NETWORK_TEST_IP="0",
                NETWORK_TEST_WPA="offline",
            )
            for wpa_state, has_ip, paused_by_user, expected in (
                ("offline", "0", False, "restore\n"),
                ("online", "0", False, "dhcp\ndns\n"),
                ("online", "1", False, "dns\n"),
                ("offline", "0", True, ""),
            ):
                actions.unlink(missing_ok=True)
                if paused_by_user:
                    paused.touch()
                else:
                    paused.unlink(missing_ok=True)
                env = dict(base, NETWORK_TEST_WPA=wpa_state, NETWORK_TEST_IP=has_ip)
                result = subprocess.run(
                    ["/bin/sh", "-c", script], env=env, text=True,
                    capture_output=True, timeout=10, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(actions.read_text() if actions.exists() else "", expected)

    def test_guest_dns_resyncs_when_host_resolver_changes_without_connect_event(self):
        # udhcpc renewals rewrite the host resolver with no broker connect
        # event (lease renewal, new router DNS, waking on another network
        # after suspend). The broker main loop must propagate a content
        # change to the guest snapshot, and only a content change.
        sync = ROOT / "system" / "surface" / "runtime" / "resolver_sync.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / "runtime"
            etc = runtime / "etc"
            etc.mkdir(parents=True)
            guest = etc / "resolv.conf"
            guest.write_text("nameserver 10.0.2.3\n", encoding="utf-8")
            host = root / "host-resolv.conf"
            host.write_text("nameserver 192.168.1.1\n", encoding="utf-8")
            body = (
                "resync_guest_dns_if_host_changed\n"
                "resync_guest_dns_if_host_changed\n"
                'printf \'nameserver 8.8.8.8\\n\' >"$RESOLVER_HOST_FILE"\n'
                "resync_guest_dns_if_host_changed\n"
                "resync_guest_dns_if_host_changed\n"
                'printf \'nameserver 127.0.0.53\\n\' >"$RESOLVER_HOST_FILE"\n'
                "resync_guest_dns_if_host_changed\n"
            )
            script = _broker_script(
                root, body,
                RESOLVER_SYNC_SCRIPT=str(sync),
                RESOLVER_ROOT=str(runtime),
                RESOLVER_LOG=str(root / "resolver.log"),
                RESOLVER_HOST_FILE=str(host),
            )
            result = subprocess.run(
                ["/bin/sh", "-c", script], text=True,
                capture_output=True, timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            # Priming + unchanged polls never touch the guest; the renew
            # change lands; the later stub-only host resolver is refused
            # by resolver_sync and the last known-good guest DNS stays.
            self.assertEqual(guest.read_text(encoding="utf-8"),
                             "nameserver 8.8.8.8\n")
            self.assertIn("guest-dns-resync reason=host-resolver-changed",
                          result.stderr)
        broker = BROKER.read_text(encoding="utf-8")
        self.assertIn("resync_guest_dns_if_host_changed() {", broker)
        main_loop = broker.split("# --- broker main ---", 1)[1]
        self.assertIn("resync_guest_dns_if_host_changed || true", main_loop)

    def test_same_broker_restores_wired_dhcp_without_wifi_tools(self):
        broker = BROKER.read_text(encoding="utf-8")
        self.assertIn("restore_wired_network_if_needed() {", broker)
        self.assertIn('have_any_ipv4 && return 0', broker)
        self.assertIn('for netpath in "${SYSFS_NET:-/sys/class/net}"/*; do', broker)
        self.assertIn('[ -d "$netpath/wireless" ] && continue', broker)
        self.assertIn('[ "$net_type" = 1 ] || continue', broker)
        self.assertIn('[ "$carrier" = 1 ] || continue', broker)
        self.assertIn('if try_dhcp "$iface"; then', broker)
        wired_reconnect = broker.split('restore_wired_network_if_needed() {', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('sync_runtime_resolver', wired_reconnect)
        self.assertNotIn('restore_wired_network_if_needed >/dev/null', broker)
        self.assertIn('WIFI_TOOLS_READY=0', broker)
        self.assertIn('wifi-tools-unavailable', broker)
        self.assertIn('DHCP_WAIT_SECONDS=8', broker)
        self.assertIn('timeout -k 1 "${DHCP_WAIT_SECONDS:-8}" "$UDHCPC_BIN"', broker)
        # The lease owner is a renewing daemon with a pidfile, never the
        # one-shot -q client whose lease silently expires.
        self.assertNotIn('"$UDHCPC_BIN" -n -q', broker)
        self.assertIn('-p "$_dhcp_pidfile"', broker)
        self.assertIn('live_udhcpc_pid() {', broker)
        self.assertIn('stop_udhcpc_client() {', broker)
        self.assertIn("DHCP_SCRIPT=/ordax/bootstrap/network/udhcpc.script", broker)
        self.assertIn('-i "$_dhcp_iface" -s "$DHCP_SCRIPT"', broker)
        self.assertIn('[ -x "$DHCP_SCRIPT" ] || {', broker)

    def test_best_wifi_radio_wins_and_radio_ready_is_fail_soft(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sysfs = root / "sys" / "class" / "net"
            for name, carrier, operstate in (
                ("wlan0", "0", "down"),
                ("wlan1", "1", "up"),
            ):
                iface = sysfs / name
                (iface / "wireless").mkdir(parents=True)
                (iface / "carrier").write_text(carrier + "\n", encoding="utf-8")
                (iface / "operstate").write_text(operstate + "\n", encoding="utf-8")
            rfkill_node = sysfs / "wlan1" / "phy80211" / "rfkill0"
            rfkill_node.mkdir(parents=True)
            (rfkill_node / "soft").write_text("1\n", encoding="utf-8")
            (rfkill_node / "hard").write_text("0\n", encoding="utf-8")
            log = root / "tools.log"
            iw = root / "iw"
            iw.write_text(
                "#!/bin/sh\n"
                f'printf "iw %s\\n" "$*" >> {log}\n'
                'case "$*" in *"dev wlan1 link"*) echo "signal: -40 dBm";; esac\n',
                encoding="utf-8",
            )
            iw.chmod(0o700)
            rfkill = root / "rfkill"
            rfkill.write_text(
                "#!/bin/sh\n"
                f'printf "rfkill %s\\n" "$*" >> {log}\n',
                encoding="utf-8",
            )
            rfkill.chmod(0o700)
            ip = root / "ip"
            ip.write_text(
                "#!/bin/sh\n"
                f'printf "ip %s\\n" "$*" >> {log}\n'
                'case "$*" in\n'
                '  *"addr show dev wlan1"*) echo "2: wlan1 inet 192.168.0.2/24";;\n'
                '  *"route show default dev eth0"*) echo "default via 192.168.0.1 dev eth0 proto dhcp metric 0";;\n'
                "esac\n",
                encoding="utf-8",
            )
            ip.chmod(0o700)
            body = (
                "find_wifi_interface\n"
                "ensure_radio_ready wlan1 || echo radio-blocked\n"
                "apply_route_metric eth0 100\n"
                "cat \"$LINK_STATE\"\n"
            )
            script = _broker_script(
                root, body,
                SYSFS_NET=str(sysfs), IW_BIN=str(iw), IP_BIN=str(ip),
                RFKILL_BIN=str(rfkill),
            )
            result = subprocess.run(
                ["sh", "-c", script], text=True, capture_output=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("wlan1", result.stdout.splitlines()[0])
            self.assertIn("radio-blocked", result.stdout)
            self.assertIn("rfkill=blocked", result.stdout)
            summary = (root / "link-state-summary").read_text()
            self.assertIn("schema=ordax.link-state-summary/1", summary)
            self.assertIn("state=disconnected", summary)
            self.assertIn("rfkill=blocked", summary)
            calls = log.read_text(encoding="utf-8")
            self.assertIn("iw reg set BR", calls)
            self.assertIn("rfkill unblock wifi", calls)
            self.assertIn(
                "ip route replace default via 192.168.0.1 dev eth0 metric 100",
                calls,
            )

    def test_early_bootstrap_never_dhcps_unassociated_wifi(self):
        # This boot helper previously tried DHCP on *all* NICs, including the
        # Wi-Fi radio before its canonical WPA owner had authenticated.
        # Keep this wired/USB-only bootstrap consistent with the live broker.
        boot = WIRED_BOOTSTRAP.read_text(encoding="utf-8")
        subprocess.run(["sh", "-n", str(WIRED_BOOTSTRAP)], check=True)
        broker = BROKER.read_text(encoding="utf-8")
        wired = broker.split("restore_wired_network_if_needed() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('[ -d "$path/wireless" ] && continue', boot)
        self.assertIn('[ "$net_type" = 1 ] || continue', boot)
        self.assertIn('wait_for_carrier "$path" || continue', boot)
        self.assertIn('[ -d "$netpath/wireless" ] && continue', wired)
        self.assertIn('[ "$net_type" = 1 ] || continue', wired)
        self.assertLess(
            boot.index('[ -d "$path/wireless" ] && continue'),
            boot.index('"$NETBOX" udhcpc '),
        )
        self.assertLess(
            boot.index('[ "$net_type" = 1 ] || continue'),
            boot.index('"$NETBOX" ifconfig "$iface" up'),
        )
        self.assertLess(
            boot.index('"$NETBOX" ifconfig "$iface" up'),
            boot.index('wait_for_carrier "$path" || continue'),
        )
        self.assertLess(
            boot.index('wait_for_carrier "$path" || continue'),
            boot.index('"$NETBOX" udhcpc '),
        )

    def test_wired_carrier_is_read_only_after_interface_is_raised(self):
        # A DOWN NIC can expose an unreadable or 0 carrier. Skipping it
        # before 'ip link set up' strands wired NAT/USB tether indefinitely.
        broker = BROKER.read_text(encoding="utf-8")
        cli = BOOT_NETWORK.read_text(encoding="utf-8")
        broker_wired = broker.split("restore_wired_network_if_needed() {", 1)[1].split("\n}\n", 1)[0]
        cli_wired = cli.split("# Only Ethernet-like", 1)[1].split('wifi=""', 1)[0]
        for name, block, up, carrier_gate in (
            ("native-broker", broker_wired, '"$IP_BIN" link set "$iface" up', '[ "$carrier" = 1 ] || continue'),
            ("dev-base-cli", cli_wired, 'ip link set "$iface" up', 'wait_for_carrier "$netpath" || continue'),
        ):
            with self.subTest(owner=name):
                self.assertIn('[ "$net_type" = 1 ] || continue', block)
                self.assertIn('[ -d "$netpath/wireless" ] && continue', block)
                self.assertIn(carrier_gate, block)
                self.assertLess(block.index('[ "$net_type" = 1 ] || continue'), block.index(up))
                self.assertLess(block.index(up), block.index(carrier_gate))
                self.assertLess(block.index(carrier_gate), block.index('if try_dhcp "$iface"; then'))

    def test_manual_disconnect_remains_paused_and_saved_network_is_never_deleted(self):
        broker = BROKER.read_text(encoding="utf-8")
        disconnect = broker.split("        disconnect)", 1)[1].split("        forget)", 1)[0]
        reconnect = broker.split("        reconnect)", 1)[1].split("        *)", 1)[0]
        self.assertIn('AUTO_CONNECT_PAUSED=$STATE_DIR/autoconnect-paused', broker)
        self.assertIn("pause_tmp=$AUTO_CONNECT_PAUSED.tmp.$$", disconnect)
        self.assertNotIn("pause_tmp=$AUTO_CONNECT_PAUSED.tmp.$\n", disconnect)
        self.assertIn('"$AUTO_CONNECT_PAUSED"', disconnect)
        # The durable pause is recorded only after the stop is confirmed:
        # pausing first would strand auto-connect disabled while a failed
        # stop leaves the network running. A runtime pause covers the
        # broker lifetime if the durable receipt itself fails.
        self.assertLess(
            disconnect.index('if ! stop_wifi "$wifi"; then'),
            disconnect.index('mv -f "$pause_tmp" "$AUTO_CONNECT_PAUSED"'),
        )
        self.assertLess(
            disconnect.index('if ! stop_wifi "$wifi"; then'),
            disconnect.index('/bin/busybox sync'),
        )
        self.assertIn("RUNTIME_PAUSED=1", disconnect)
        self.assertNotIn('rm -f "$WPA_CONF"', disconnect)
        self.assertIn('rm -f "$AUTO_CONNECT_PAUSED"', reconnect)
        self.assertIn('rm -f "$WPA_CONF" "$AUTO_CONNECT_PAUSED"', broker)

    def test_reconnect_with_no_saved_network_returns_without_killing_broker(self):
        # Run the checked-in reconnect branch with safe fake network operations.
        # Missing WPA state used to reference an unset shell variable with set -u,
        # terminating the sole IPC broker instead of reporting a bounded cause.
        broker = BROKER.read_text(encoding="utf-8")
        reconnect = broker.split("        reconnect)\n", 1)[1].split("            ;;\n", 1)[0]
        self.assertLess(
            reconnect.index('if [ ! -s "$WPA_CONF" ] || [ -L "$WPA_CONF" ]; then'),
            reconnect.index('rm -f "$AUTO_CONNECT_PAUSED"'),
        )
        self.assertIn('connect_failure_reason=reconnect-failed', reconnect)
        # Only replace global filesystem sync inside this isolated fixture;
        # the real policy still retains the original /bin/busybox sync.
        shim = _busybox_shim(Path(tempfile.mkdtemp()))
        reconnect_fixture = reconnect.replace("/bin/busybox", str(shim))
        script = "\n".join((
            "set -eu",
            "bounded() { shift; \"$@\"; }",
            "request_id=fixture",
            "wifi=wlan0",
            'respond() { printf "%s\\n" "$4" >>"$NETWORK_TEST_RECEIPTS"; }',
            'capture_link() { :; }',
            'capture_saved_ssid() { :; }',
            'restore_saved_network_if_needed() { printf "restore\\n" >>"$NETWORK_TEST_EVENTS"; return 1; }',
            "reconnect_once() {",
            "case reconnect in",
            "reconnect)",
            reconnect_fixture,
            ";;",
            "esac",
            "}",
            "reconnect_once",
            "",
        ))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            saved = root / "wpa.conf"
            paused = root / "autoconnect-paused"
            receipts = root / "receipts"
            events = root / "events"
            env = dict(
                os.environ,
                WPA_CONF=str(saved), AUTO_CONNECT_PAUSED=str(paused),
                NETWORK_TEST_RECEIPTS=str(receipts),
                NETWORK_TEST_EVENTS=str(events),
            )
            paused.touch()
            missing = subprocess.run(
                ["/bin/sh", "-c", script], env=env, text=True,
                capture_output=True, timeout=6, check=False,
            )
            self.assertEqual(missing.returncode, 0, missing.stderr)
            self.assertEqual(receipts.read_text(), "saved-network-unavailable\n")
            self.assertTrue(paused.exists(), "no saved state must preserve user pause")
            self.assertFalse(events.exists(), "no WPA owner action without a saved network")

            # A saved credential with failed reconnection still emits a reason
            # and does not exit due to an unset connect_failure_reason.
            saved.write_text("network={\\nssid=43617361\\npsk=0123456789\\n}\\n")
            receipts.unlink()
            retry = subprocess.run(
                ["/bin/sh", "-c", script], env=env, text=True,
                capture_output=True, timeout=6, check=False,
            )
            self.assertEqual(retry.returncode, 0, retry.stderr)
            self.assertEqual(receipts.read_text(), "reconnect-failed\n")
            self.assertEqual(events.read_text(), "restore\n")

    def test_shared_surface_clock_retry_waits_for_ip_before_ntp(self):
        surface = SURFACE_LAUNCHER.read_text(encoding="utf-8")
        section = surface.split("supervise_time_sync_agent() {", 1)[1].split(
            "\n}\n\nstart_time_sync_agent()", 1
        )[0]
        self.assertLess(
            section.index('/sbin/ip -4 -o addr show scope global'),
            section.index('/bin/busybox ntpd -n'),
        )
        self.assertIn('wait "$ntp_pid"', section)
        self.assertIn('trap \'stop_clock_supervisor\' HUP INT TERM', section)
        self.assertIn('kill -TERM "$ntp_pid"', section)
        self.assertIn('supervise_time_sync_agent &', surface)
        for token in ("waiting-network", "stepped", "step-failed",
                      "daemon-exited"):
            self.assertIn(f"write_time_sync_summary {token}", section)
        self.assertIn("time-sync-summary", surface)
        self.assertIn("schema=ordax.time-sync-summary/1", surface)
        self.assertEqual(surface.count("start_time_sync_agent() {"), 1)

    def test_broker_is_shell_valid_private_and_has_no_secret_logging(self):
        subprocess.run(["sh", "-n", str(BROKER)], check=True)
        text = BROKER.read_text(encoding="utf-8")
        self.assertIn('chmod 600 "$CONTROL"', text)
        self.assertIn('chmod 600 "$CANDIDATE"', text)
        self.assertIn('psk=%s', text)
        self.assertIn('rm -f "$CANDIDATE"', text)
        self.assertIn('restore_saved_network "$wifi"', text)
        self.assertNotIn("set -x", text)
        self.assertNotIn('echo "$psk_hex"', text)
        self.assertNotIn('echo "$ssid_hex"', text)
        self.assertNotIn("logger", text)

    def test_dhcp_timeout_reports_lost_wpa_link_as_authentication_failure(self):
        # Exercise the checked-in connect_conf with fake WPA/DHCP commands.
        # No host interface or credentials are changed.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("udhcpc.script", "netbox"):
                path = root / name
                path.write_text("fixture\n", encoding="utf-8")
                path.chmod(0o700)
            candidate = root / "candidate.conf"
            candidate.write_text(
                "network={\nssid=43617361\npsk=0\n}\n", encoding="utf-8"
            )
            candidate.chmod(0o600)
            wpa_cli = root / "fake-wpa-cli"
            wpa_cli.write_text(
                "#!/bin/sh\n"
                'if [ "$NETWORK_TEST_WPA_COMPLETED" = 1 ]; then\n'
                '  printf "%s\\n" "wpa_state=COMPLETED" "ssid=Casa"\n'
                "else\n"
                '  printf "%s\\n" "wpa_state=DISCONNECTED"\n'
                "fi\n",
                encoding="utf-8",
            )
            wpa_cli.chmod(0o700)
            body = (
                "stop_wifi() { :; }\n"
                "wait_for_wifi_link() { return 0; }\n"
                "try_dhcp() { return 1; }\n"
                "sync_runtime_resolver() { :; }\n"
                f'connect_conf wlan0 {shlex.quote(str(candidate))} || '
                'printf "%s\\n" "$connect_failure_reason"\n'
            )
            script = _broker_script(root, body, WPA_CLI_BIN=str(wpa_cli))
            for completed, expected, state in (
                ("1", "dhcp-failed\n", "state=dhcp-failed"),
                ("0", "authentication-failed\n", "state=authentication-failed"),
            ):
                env = {**os.environ, "NETWORK_TEST_WPA_COMPLETED": completed}
                result = subprocess.run(
                    ["/bin/sh", "-c", script],
                    env=env, text=True, capture_output=True,
                    timeout=10, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)
                # The bounded link state is published for the UI to surface.
                self.assertIn(state, (root / "network-link-state").read_text())

    def test_unattended_wpa_recovery_yields_to_pending_first_use_request(self):
        # Execute the checked-in WPA wait and auto-restoration wrapper with
        # fake commands. Requests from the Native host must outrank automatic
        # reconnection, without interrupting the user's own connect attempt.
        broker = BROKER.read_text(encoding="utf-8")
        self.assertIn("auto_restore_saved_network_if_needed", broker.split('exec 9<>"$CONTROL"', 1)[1])
        connect_action = broker.split("        connect)\n", 1)[1].split("        disconnect)", 1)[0]
        # A failed connect restores the previous network before replying and
        # reports both outcomes, instead of recovering after the response.
        self.assertIn("previous-restored", connect_action)
        self.assertIn('failure_reason="$failure_reason+$restore_result"', connect_action)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            request = root / "network-request"
            wpa = root / "wpa-cli"
            wpa.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' 'wpa_state=COMPLETED' 'ssid=Casa'\n",
                encoding="utf-8",
            )
            wpa.chmod(0o700)
            wait_script = _broker_script(
                root, "wait_for_wifi_link wlan0\n", WPA_CLI_BIN=str(wpa)
            )
            for active, pending, expected_rc in (
                ("1", True, 1),
                ("0", True, 0),
                ("1", False, 0),
            ):
                request.write_text("pending\n" if pending else "", encoding="utf-8")
                result = subprocess.run(
                    ["/bin/sh", "-c", wait_script],
                    env={**os.environ, "AUTO_RECOVERY_ACTIVE": active},
                    capture_output=True, text=True, timeout=10, check=False,
                )
                # AUTO_RECOVERY_ACTIVE is a broker global, not environment:
                # rerun with it set in the script when it must be active.
                if active == "1":
                    script = _broker_script(
                        root,
                        "AUTO_RECOVERY_ACTIVE=1\nwait_for_wifi_link wlan0\n",
                        WPA_CLI_BIN=str(wpa),
                    )
                    result = subprocess.run(
                        ["/bin/sh", "-c", script],
                        capture_output=True, text=True, timeout=10, check=False,
                    )
                self.assertEqual(expected_rc, result.returncode, result.stderr)

            restored = root / "restored"
            wrapper_script = _broker_script(
                root,
                'restore_saved_network_if_needed() { printf "restored\\n" >>"$NETWORK_TEST_RESTORED"; }\n'
                "auto_restore_saved_network_if_needed\n"
                'test "$AUTO_RECOVERY_ACTIVE" -eq 0\n',
            )
            for pending in (True, False):
                request.write_text("pending\n" if pending else "", encoding="utf-8")
                restored.unlink(missing_ok=True)
                result = subprocess.run(
                    ["/bin/sh", "-c", wrapper_script],
                    env={**os.environ, "NETWORK_TEST_RESTORED": str(restored)},
                    capture_output=True, text=True, timeout=10, check=False,
                )
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual(restored.exists(), not pending)

    def test_broker_failure_reasons_are_bounded_and_have_enough_wpa_time(self):
        broker = BROKER.read_text(encoding="utf-8")
        host = SERVER.read_text(encoding="utf-8")
        for reason in ("authentication-failed", "dhcp-failed", "supplicant-start-failed",
                       "network-owner-unavailable"):
            self.assertIn(reason, broker)
            self.assertIn(reason, host)
        self.assertIn("WIFI_HANDSHAKE_ATTEMPTS=18", broker)
        self.assertIn('failure_reason=$connect_failure_reason', broker)
        self.assertIn('respond "$request_id" error "$wifi" "$failure_reason"', broker)
        self.assertIn('body = {"reason": base}', host)
        self.assertIn('self._write_json(503, {"reason": "network-broker-unavailable"})', host)
        self.assertIn('self._write_json(503, {"reason": "network-broker-timeout"})', host)
        self.assertIn('self._write_json(503, {"reason": "network-broker-io-failed"})', host)
        # Connect/reconnect answer "connecting" at once; the 42s broker
        # budget runs in a background thread observed via status.
        self.assertIn('timeout_seconds=42.0,', host)
        self.assertIn('"state": "connecting"', host)
        self.assertIn('"dhcp-runtime-unavailable", "scan-failed"', host)
        self.assertIn('DHCP_NETBOX=/ordax/bootstrap/network/bin/netbox', broker)
        connect = broker.split("connect_conf() {", 1)[1].split("\n}", 1)[0]
        self.assertLess(
            connect.index('if [ ! -x "$DHCP_SCRIPT" ] || [ ! -x "$DHCP_NETBOX" ]; then'),
            connect.index('if ! stop_wifi "$wifi"; then'),
            "A missing native DHCP dependency must not terminate an existing WPA connection",
        )
        self.assertIn("connect_failure_reason=dhcp-runtime-unavailable", connect)

    def test_broker_persistence_failures_are_preserved_across_native_http(self):
        broker = BROKER.read_text(encoding="utf-8")
        host = SERVER.read_text(encoding="utf-8")
        exposed = host.rsplit("known = {", 1)[1].split("}", 1)[0]
        for reason in ("disconnect-state-failed", "credential-delete-failed",
                       "reconnect-state-failed"):
            self.assertIn(f'respond "$request_id" error "$wifi" {reason}', broker)
            self.assertIn(f'"{reason}"', exposed,
                          f"Native must retain the broker reason: {reason}")

    def test_native_connect_rejects_bad_http_inputs_before_wpa_with_bounded_reason(self):
        host = SERVER.read_text(encoding="utf-8")
        post = host.rsplit("if self.path == NETWORK_MANAGEMENT_PATH:", 1)[1].split(
            "if parsed_path == KEYBOARD_LAYOUT_APPLY_PATH:", 1
        )[0]
        self.assertIn('self._write_json(400, {"reason": "network-request-invalid"})', post)
        self.assertIn('self._write_json(400, {"reason": "invalid-credentials"})', post)
        self.assertIn('self._write_json(503, {"reason": "network-native-response-invalid"})', post)
        self.assertIn('expected = {"action", "ssid", "password"} if action == "connect" else {"action"}', post)
        self.assertIn('if set(payload) != expected:', post)
        self.assertLess(
            post.index('if set(payload) != expected:'),
            post.index('with self.server.network_lock:'),
        )
        self.assertLess(
            post.index('not valid_wifi_password(payload.get("password"))'),
            post.index('with self.server.network_lock:'),
        )
        self.assertNotIn('{"reason": payload', post)
        self.assertNotIn('{"password":', post)

    def test_first_run_wifi_waits_for_wpa_handshake_and_bounded_scan(self):
        text = BROKER.read_text(encoding="utf-8")
        self.assertIn('WPA_CLI_BIN=$(command -v wpa_cli || true)', text)
        self.assertIn('[ -n "$WPA_CLI_BIN" ]', text)
        self.assertIn('WPA_CTRL_DIR=/run/ordax-wpa-supplicant', text)
        self.assertIn('-O"$WPA_CTRL_DIR" -i "$wifi" -c "$conf"', text)
        self.assertIn('[ "$_wait_state" = COMPLETED ]', text)
        self.assertIn('ssid_matches_expected', text)
        self.assertIn('/bin/busybox timeout -k 1 15 "$IW_BIN" dev "$wifi" scan', text)
        host = SERVER.read_text(encoding="utf-8")
        # Native must outlast the broker's own bounded 15s scan + cleanup.
        self.assertIn('45.0 if action == "scan" else 12.0', host)
        self.assertLess(
            text.index('if ! wait_for_wifi_link "$wifi" "$_connect_expected"'),
            text.index('    if ! try_dhcp "$wifi"; then', text.index('connect_conf()')),
        )
        self.assertNotIn("grep -q '^Connected to '", text)

    def test_native_api_is_loopback_tokenized_serialized_and_no_shell_endpoint(self):
        server = SERVER.read_text(encoding="utf-8")
        get_section = server.split("def do_GET", 1)[1].split("def do_POST", 1)[0]
        post_section = server.split("def do_POST", 1)[1]
        self.assertIn('NETWORK_MANAGEMENT_PATH = "/__ordax/native/network-management"', server)
        self.assertIn('NETWORK_TOKEN_HEADER = "X-OrdaX-Network-Token"', server)
        self.assertIn("self.network_token = secrets.token_urlsafe(32)", server)
        self.assertIn("self.network_lock = threading.Lock()", server)
        self.assertIn("SESSION_PATH", get_section)
        self.assertIn("NETWORK_MANAGEMENT_PATH", get_section)
        self.assertIn("networkToken", get_section)
        self.assertIn("read_network_management_snapshot", get_section)
        self.assertIn("if self.path == NETWORK_MANAGEMENT_PATH", post_section)
        self.assertIn("with self.server.network_lock:", post_section)
        # The Native Host may legitimately use subprocess in unrelated,
        # separately authorized features. The Wi-Fi IPC must never gain
        # shell/terminal execution authority; verify the actual boundary.
        network_queue = server.split("def queue_network_broker_request(", 1)[1].split(
            "\ndef _bounded_history_lines(", 1
        )[0]
        for forbidden in ("subprocess", "os.system", "/bin/sh -c", "Popen("):
            self.assertNotIn(forbidden, network_queue)
        self.assertIn('os.open(', network_queue)
        self.assertIn('O_NOFOLLOW', network_queue)
        self.assertIn('os.fstat(descriptor)', network_queue)

    def test_capability_is_native_only_and_composition_probes_fail_soft(self):
        capabilities = json.loads(CAPABILITIES.read_text(encoding="utf-8"))
        entries = {entry["id"]: entry for entry in capabilities["capabilities"]}
        self.assertEqual(
            entries["network.management"]["security_boundary"],
            "loopback-token-host-network-broker",
        )
        modes = {mode["id"]: mode for mode in capabilities["modes"]}
        self.assertIn("network.management", modes["usb"]["baseline_capabilities"])
        self.assertIn("network.management", modes["native-disk"]["baseline_capabilities"])
        for mode in ("web", "mobile", "desktop"):
            self.assertNotIn("network.management", modes[mode]["baseline_capabilities"])

        composition = COMPOSITION.read_text(encoding="utf-8")
        runtime = RUNTIME.read_text(encoding="utf-8")
        self.assertIn("createNativeNetworkManagement", composition)
        self.assertIn("optionalNativeProbe", composition)
        self.assertIn("() => createNativeNetworkManagement(window)", composition)
        self.assertIn("networkManagementAvailable", composition)
        self.assertIn('"network.management"', runtime)

    def test_settings_ui_consumes_neutral_port_and_keeps_password_ephemeral(self):
        controls = SETTINGS_CONTROLS.read_text(encoding="utf-8")
        composition = COMPOSITION.read_text(encoding="utf-8")
        self.assertIn("contracts/network-management.mjs", controls)
        self.assertIn("assertNetworkManagementPort", controls)
        self.assertIn('"network.quick.action.scan"', controls)
        self.assertIn('"network.quick.action.connect"', controls)
        self.assertIn('"network.quick.action.disconnect"', controls)
        self.assertIn('"settings.network.action.forget"', controls)
        self.assertIn('"network.quick.action.reconnect"', controls)
        self.assertIn('input.type = "password"', controls)
        self.assertIn('input.autocomplete = "off"', controls)
        self.assertIn('input.value = ""', controls)
        self.assertIn('let password = input.value', controls)
        self.assertNotIn("localStorage", controls)
        self.assertNotIn("sessionStorage", controls)
        self.assertNotIn("/__ordax/native/network-management", controls)
        self.assertNotIn("networkPassword", controls)
        self.assertIn("captureInteractionState", controls)
        self.assertIn("restoreInteractionState", controls)
        self.assertIn('slot.closest(".ordax-window-body")', controls)
        self.assertIn("passwordInput.value", controls)
        self.assertIn("passwordInput.setSelectionRange", controls)
        self.assertIn("focusTarget.focus({ preventScroll: true })", controls)
        self.assertNotIn("passwordSnapshot", controls)
        self.assertIn("networkManagement,", composition)

    def test_settings_live_refresh_preserves_only_transient_interaction_state(self):
        controls = SETTINGS_CONTROLS.read_text(encoding="utf-8")
        capture = controls.split("const captureInteractionState = (slot) => {", 1)[1].split(
            "\n  };", 1
        )[0]
        restore = controls.split("const restoreInteractionState = (slot, snapshot) => {", 1)[1].split(
            "\n  };", 1
        )[0]

        self.assertIn("documentObject.activeElement", capture)
        self.assertIn("scrollTop", capture)
        self.assertIn("scrollLeft", capture)
        self.assertIn("passwordInput.value", capture)
        self.assertIn("selectionStart", capture)
        self.assertIn("selectionEnd", capture)
        self.assertIn("snapshot.password?.ssid", restore)
        self.assertIn("passwordInput.value = snapshot.password.value", restore)
        self.assertIn("focusTarget.focus({ preventScroll: true })", restore)

        combined = capture + restore
        for forbidden in ("localStorage", "sessionStorage", "fetch(", "preferences.set"):
            self.assertNotIn(forbidden, combined)
        self.assertNotIn("networkManagementMessageId =", capture)
        self.assertNotIn("selectedNetworkSsid =", capture)

    def test_quick_wifi_panel_reuses_neutral_owner_and_keeps_password_ephemeral(self):
        controls = QUICK_CONTROLS.read_text(encoding="utf-8")
        runtime = NETWORK_RUNTIME.read_text(encoding="utf-8")
        settings = SETTINGS_CONTROLS.read_text(encoding="utf-8")
        composition = COMPOSITION.read_text(encoding="utf-8")
        self.assertIn("contracts/network-management.mjs", controls)
        self.assertIn("contracts/network-status.mjs", controls)
        self.assertIn("services/network/management-runtime.mjs", controls)
        self.assertIn("services/network/management-runtime.mjs", settings)
        self.assertIn("networkManagementActionMessageId", settings)
        self.assertIn("networkManagementFailureMessageId", settings)
        self.assertIn("assertNetworkManagementPort", controls)
        self.assertIn("assertNetworkStatusPort", controls)
        self.assertIn("assertSurfaceRenderLifecycle", controls)
        self.assertIn("networkManagementActionMessageId", controls)
        self.assertIn("networkManagementFailureMessageId", controls)
        for action in ("scan", "connect", "disconnect", "forget", "reconnect"):
            self.assertIn(f'case "{action}"', runtime)
        self.assertNotIn('data-quick-network-action="forget"', controls)
        self.assertIn('input.type = "password"', controls)
        self.assertIn('input.autocomplete = "off"', controls)
        self.assertIn('input.value = ""', controls)
        self.assertNotIn("localStorage", controls)
        self.assertNotIn("sessionStorage", controls)
        self.assertNotIn("/__ordax/native/", controls)
        self.assertIn("mountNetworkQuickPanel(root, networkStatus, networkManagement, surface)", composition)
        self.assertIn('reportClientDiagnostic("network-quick-panel", error)', composition)

    def test_native_composition_recovers_if_optional_wifi_settings_mount_fails(self):
        composition = COMPOSITION.read_text(encoding="utf-8")
        self.assertIn("createNativeClientDiagnostics", composition)
        # Settings is a deferred screen: declared empty, dynamically imported
        # and mounted only after first paint, so mounting it (or failing to)
        # cannot block the shell health acknowledgement.
        self.assertIn(
            "let settingsOverviewControls = null; // lazy: mounted after first paint",
            composition,
        )
        self.assertIn(
            'import("../../surface/ui/settings-overview-controls.mjs")', composition
        )
        self.assertIn("void mountDeferredScreens()", composition)
        self.assertLess(
            composition.index("scheduleAfterFirstPaint(window, () => {"),
            composition.index("void updateWatcher.markHealthy()"),
        )
        # First attempt wires the optional Wi-Fi management port; on failure
        # the composition reports it and retries Settings without that port.
        self.assertEqual(
            composition.count("settingsModule.mountSettingsOverviewControls("), 2
        )
        self.assertRegex(
            composition,
            r"mountSettingsOverviewControls\([^)]*?networkStatus,\s+networkManagement,",
        )
        self.assertRegex(
            composition,
            r'reportClientDiagnostic\("settings-network-management", error\);\s+'
            r"settingsOverviewControls = settingsModule\.mountSettingsOverviewControls"
            r"\([^)]*?networkStatus,\s+null,",
        )

    def test_contract_and_adapter_do_not_expose_generic_command_execution(self):
        contract = CONTRACT.read_text(encoding="utf-8")
        adapter = ADAPTER.read_text(encoding="utf-8")
        self.assertIn('ordax.network-management/1', contract)
        for action in ("status", "scan", "connect", "disconnect", "forget", "reconnect"):
            self.assertIn(action, contract)
        self.assertIn('X-OrdaX-Network-Token', adapter)
        self.assertIn('/__ordax/native/network-management', adapter)
        for forbidden in ("shell", "command", "exec(", "terminal"):
            self.assertNotIn(forbidden, (contract + adapter).lower())


    def test_dhcp_daemon_is_single_renewing_owner_per_interface(self):
        # Real try_dhcp/stop_udhcpc_client with a fake daemonizing udhcpc:
        # the first call starts one renewing owner, the second reuses it
        # (no deconfig over the live lease), stop kills exactly that pid,
        # a malformed pidfile fails closed and a stale pid is replaced.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "udhcpc.script").write_text("fixture\n")
            (root / "udhcpc.script").chmod(0o700)
            lease = root / "lease"
            events = root / "udhcpc-events"
            ip = root / "ip"
            ip.write_text(
                "#!/bin/sh\n"
                'case "$*" in\n'
                f'  *addr*) [ -e {shlex.quote(str(lease))} ] && '
                'echo "2: wlan0    inet 192.168.1.50/24 scope global wlan0" ;;\n'
                "esac\n"
                "exit 0\n",
                encoding="utf-8",
            )
            ip.chmod(0o700)
            udhcpc = root / "udhcpc"
            udhcpc.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys, time\n"
                f"open({str(events)!r}, 'a').write('start\\n')\n"
                "pidfile = sys.argv[sys.argv.index('-p') + 1]\n"
                "if os.fork():\n"
                "    sys.exit(0)\n"
                "open(pidfile, 'w').write(str(os.getpid()) + '\\n')\n"
                f"open({str(lease)!r}, 'w').write('lease\\n')\n"
                "time.sleep(30)\n",
                encoding="utf-8",
            )
            udhcpc.chmod(0o700)
            pidfile = root / "ordax-udhcpc-wlan0.pid"
            body = (
                "try_dhcp wlan0\n"
                "try_dhcp wlan0\n"
                'live_pid=$(live_udhcpc_pid wlan0)\n'
                '[ -n "$live_pid" ]\n'
                "stop_udhcpc_client wlan0\n"
                f'[ ! -e {shlex.quote(str(pidfile))} ]\n'
                # Malformed pidfile: fail closed, never start a second client.
                f'printf "garbage\\n" >{shlex.quote(str(pidfile))}\n'
                "if try_dhcp wlan0; then exit 3; fi\n"
                # Stale pidfile (dead owner): replaced by a fresh daemon.
                f'printf "999999\\n" >{shlex.quote(str(pidfile))}\n'
                "try_dhcp wlan0\n"
                "stop_udhcpc_client wlan0\n"
            )
            script = _broker_script(
                root, body, IP_BIN=str(ip), UDHCPC_BIN=str(udhcpc)
            )
            result = subprocess.run(
                ["/bin/sh", "-c", script], text=True, capture_output=True,
                timeout=20, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            # Exactly two daemon starts: initial + stale replacement. The
            # reuse and the malformed-pidfile attempt started nothing.
            self.assertEqual(events.read_text(), "start\nstart\n")
            self.assertIn("dhcp-owner-unavailable", result.stderr)

    def test_every_wpa_cli_call_keeps_its_client_socket_off_the_stick(self):
        # Without -s, wpa_cli creates and removes /tmp/wpa_ctrl_* on each call;
        # /tmp is on the USB, so an idle computer journalled 150-230 KB/min.
        text = BROKER.read_text(encoding="utf-8")
        calls = re.findall(r'"\$WPA_CLI_BIN" (.*)', text.split("# --- broker functions ---", 1)[1])
        calls = [call for call in calls if call.startswith("-")]
        self.assertGreaterEqual(len(calls), 6)
        for call in calls:
            self.assertTrue(call.startswith('-s "$WPA_CLIENT_DIR" '), call)
        self.assertIn("WPA_CLIENT_DIR=${ORDAX_WPA_CLIENT_DIR:-/run}", text)

    def test_wpa_wait_nudges_idle_and_counts_auth_rejections(self):
        # Fake wpa_cli replaying a status sequence: idle states get one
        # bounded reassociate push, repeated 4WAY drops are counted as
        # authentication rejections and fail early, and COMPLETED on the
        # wrong SSID does not satisfy the wait.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sequence = root / "sequence"
            counter = root / "counter"
            events = root / "wpa-events"
            wpa = root / "wpa-cli"
            wpa.write_text(
                "#!/bin/sh\n"
                'case "$*" in\n'
                '  *reassociate*|*reconnect*) printf "%s\\n" "$*" >>"$NETWORK_TEST_EVENTS" ;;\n'
                "  *status*)\n"
                '    n=0; [ -s "$NETWORK_TEST_COUNTER" ] && n=$(cat "$NETWORK_TEST_COUNTER")\n'
                '    n=$((n + 1)); printf "%s" "$n" >"$NETWORK_TEST_COUNTER"\n'
                '    line=$(sed -n "${n}p" "$NETWORK_TEST_SEQUENCE")\n'
                '    [ -n "$line" ] || line=$(tail -n 1 "$NETWORK_TEST_SEQUENCE")\n'
                '    printf "wpa_state=%s\\n" "${line%% *}"\n'
                '    case "$line" in *" "*) printf "ssid=%s\\n" "${line#* }" ;; esac\n'
                "    ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            wpa.chmod(0o700)
            env = {
                **os.environ,
                "NETWORK_TEST_SEQUENCE": str(sequence),
                "NETWORK_TEST_COUNTER": str(counter),
                "NETWORK_TEST_EVENTS": str(events),
            }
            cases = (
                # (sequence, expected rc, expected reason, reassociates)
                ("DISCONNECTED\nDISCONNECTED\nDISCONNECTED\nCOMPLETED Casa\n",
                 0, "", 1),
                ("4WAY_HANDSHAKE\nDISCONNECTED\n4WAY_HANDSHAKE\nDISCONNECTED\n"
                 "COMPLETED Casa\n",
                 1, "authentication-failed", 0),
                ("COMPLETED Outra\nCOMPLETED Casa\n", 0, "", 1),
                ("SCANNING\nSCANNING\nSCANNING\nSCANNING\nSCANNING\n"
                 "SCANNING\nSCANNING\nSCANNING\n",
                 1, "handshake-timeout", 2),
            )
            for states, expected_rc, expected_reason, nudges in cases:
                sequence.write_text(states, encoding="utf-8")
                counter.unlink(missing_ok=True)
                events.unlink(missing_ok=True)
                attempts = "8" if expected_reason == "handshake-timeout" else "18"
                body = (
                    "wait_rc=0\n"
                    f"wait_for_wifi_link wlan0 43617361 {attempts} || wait_rc=$?\n"
                    'printf "rc=%s reason=%s failures=%s\\n" '
                    '"$wait_rc" "$wifi_wait_reason" "$wifi_auth_failures"\n'
                )
                script = _broker_script(root, body, WPA_CLI_BIN=str(wpa))
                result = subprocess.run(
                    ["/bin/sh", "-c", script], env=env, text=True,
                    capture_output=True, timeout=15, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"rc={expected_rc} reason={expected_reason} ",
                              result.stdout, states)
                recorded = events.read_text() if events.exists() else ""
                self.assertEqual(recorded.count("reassociate"), nudges, states)
                if expected_reason == "authentication-failed":
                    self.assertIn("failures=2", result.stdout)
                    # Early exit: the COMPLETED line was never consumed.
                    self.assertLessEqual(int(counter.read_text()), 4)

    def test_failed_connect_restores_previous_and_reports_both_outcomes(self):
        # handle_request with a stubbed connect_conf: candidate failure must
        # restore the previous saved network before replying and report
        # "<reason>+<previous-result>" in the existing detail field. A
        # user-paused previous network is not resurrected.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "wpa.conf").write_text("network={\nssid=43617361\npsk=0\n}\n")
            request = root / "network-request"
            response = root / "network-response"
            events = root / "connect-events"
            paused = root / "autoconnect-paused"
            request.write_text(
                "req1\nconnect\n4e6f7661\n" + "a" * 64 + "\n", encoding="utf-8"
            )
            body = (
                'find_wifi_interface() { printf "%s\\n" wlan0; }\n'
                'wpa_completed() { [ "$NETWORK_TEST_WAS_CONNECTED" = 1 ]; }\n'
                "connect_conf() {\n"
                '  printf "%s\\n" "$2" >>"$NETWORK_TEST_EVENTS"\n'
                '  case "$2" in\n'
                '    *candidate*) connect_failure_reason=authentication-failed; return 1 ;;\n'
                '    *) [ "$NETWORK_TEST_RESTORE_OK" = 1 ] ;;\n'
                "  esac\n"
                "}\n"
                "capture_link() { :; }\n"
                "capture_saved_ssid() { :; }\n"
                "handle_request\n"
            )
            script = _broker_script(root, body)
            cases = (
                # (was_connected, restore_ok, paused, expected detail, calls)
                ("1", "1", False, "authentication-failed+previous-restored", 2),
                ("1", "0", False, "authentication-failed+previous-restore-failed", 2),
                ("0", "1", True, "authentication-failed+previous-paused", 1),
                ("0", "1", False, "authentication-failed+previous-restored", 2),
            )
            for was_connected, restore_ok, is_paused, detail, calls in cases:
                events.unlink(missing_ok=True)
                response.unlink(missing_ok=True)
                if is_paused:
                    paused.touch()
                else:
                    paused.unlink(missing_ok=True)
                env = {
                    **os.environ,
                    "NETWORK_TEST_EVENTS": str(events),
                    "NETWORK_TEST_WAS_CONNECTED": was_connected,
                    "NETWORK_TEST_RESTORE_OK": restore_ok,
                }
                result = subprocess.run(
                    ["/bin/sh", "-c", script], env=env, text=True,
                    capture_output=True, timeout=15, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                fields = response.read_text().rstrip("\n").split("\t")
                self.assertEqual(fields[1], "error")
                self.assertEqual(fields[3], detail)
                self.assertEqual(len(events.read_text().splitlines()), calls)

    def test_disconnect_records_pause_only_after_confirmed_stop(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "wpa.conf").write_text("network={\nssid=43617361\npsk=0\n}\n")
            request = root / "network-request"
            response = root / "network-response"
            paused = root / "autoconnect-paused"
            seen = root / "pause-at-stop"
            request.write_text("req1\ndisconnect\n", encoding="utf-8")
            body = (
                'find_wifi_interface() { printf "%s\\n" wlan0; }\n'
                "stop_wifi() {\n"
                '  if [ -e "$AUTO_CONNECT_PAUSED" ]; then echo present >"$NETWORK_TEST_SEEN";'
                ' else echo absent >"$NETWORK_TEST_SEEN"; fi\n'
                '  [ "$NETWORK_TEST_STOP_OK" = 1 ]\n'
                "}\n"
                "capture_link() { :; }\n"
                "capture_saved_ssid() { :; }\n"
                "handle_request\n"
                'printf "runtime-paused=%s\\n" "$RUNTIME_PAUSED"\n'
            )
            script = _broker_script(root, body)
            for stop_ok, detail, pause_exists, runtime in (
                ("1", "disconnected", True, "runtime-paused=1"),
                ("0", "network-owner-unavailable", False, "runtime-paused=0"),
            ):
                paused.unlink(missing_ok=True)
                response.unlink(missing_ok=True)
                env = {
                    **os.environ,
                    "NETWORK_TEST_SEEN": str(seen),
                    "NETWORK_TEST_STOP_OK": stop_ok,
                }
                result = subprocess.run(
                    ["/bin/sh", "-c", script], env=env, text=True,
                    capture_output=True, timeout=15, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                # The pause never existed while the stop was in flight.
                self.assertEqual(seen.read_text().strip(), "absent")
                self.assertEqual(paused.exists(), pause_exists)
                self.assertEqual(
                    response.read_text().rstrip("\n").split("\t")[3], detail
                )
                self.assertIn(runtime, result.stdout)

    def test_every_external_broker_call_is_time_bounded(self):
        # No wpa_cli/iw/ip/udhcpc/supplicant or busybox applet invocation
        # may run without a timeout: one wedged call would stall the single
        # IPC owner and every queued user request behind it.
        broker = BROKER.read_text(encoding="utf-8")
        offenders = []
        for number, line in enumerate(broker.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            invokes_tool = (
                '_BIN"' in line or "/bin/busybox" in line
            ) and "command -v" not in line and "_BIN=" not in line
            if not invokes_tool:
                continue
            if "timeout -k 1" in line or "bounded " in line:
                continue
            # sleep is self-bounded by its argument; assignments and tests
            # of the variable are not invocations.
            if "/bin/busybox sleep" in line or stripped.startswith(("[", "if [")):
                continue
            offenders.append(f"{number}: {stripped}")
        self.assertEqual(offenders, [])
        # Recovery is never silenced wholesale again.
        self.assertNotIn("restore_saved_network_if_needed >/dev/null", broker)
        self.assertNotIn("restore_wired_network_if_needed >/dev/null", broker)
        self.assertIn("log_auto_reason", broker)
        self.assertIn("network-link-state", broker)


class RegulatoryDatabaseReloadTests(unittest.TestCase):
    """The existing Native broker owns late cfg80211 regulatory reload."""

    def test_regdb_reload_is_single_broker_boot_action_before_wifi_work(self):
        broker = BROKER.read_text(encoding="utf-8")
        source = broker.split("exec 9<>\"$CONTROL\"", 1)[1]
        self.assertEqual(broker.count("reload_regulatory_db_after_rootfs() {"), 1)
        self.assertEqual(source.count("reload_regulatory_db_after_rootfs\n"), 1)
        self.assertLess(
            source.index("reload_regulatory_db_after_rootfs\n"),
            source.index("auto_restore_saved_network_if_needed\n"),
        )
        self.assertLess(
            source.index("reload_regulatory_db_after_rootfs\n"),
            source.index("while :; do"),
        )

    def test_regdb_reload_requires_signed_files_and_does_not_guess_a_country(self):
        broker = BROKER.read_text(encoding="utf-8")
        body = broker.split("reload_regulatory_db_after_rootfs() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("/lib/firmware/regulatory.db.p7s", body)
        self.assertIn("/lib/firmware/regulatory.db", body)
        self.assertIn('[ ! -s "$file" ] || [ -L "$file" ]', body)
        self.assertIn('/bin/busybox timeout -k 1 3 "$IW_BIN" reg reload', body)
        self.assertNotIn("reg set", body)
        self.assertNotIn("country=", body)
        self.assertNotIn("export COUNTRY", body)
        self.assertIn("retaining kernel default", body)

    def test_snapshot_surfaces_auth_failure_link_state_without_secret(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = native_host.network_broker_paths(temporary)
            Path(paths["linkState"]).write_text(
                "state=authentication-failed\nauth_failures=3\nwpa_state=DISCONNECTED\n",
                encoding="utf-8",
            )
            Path(paths["saved"]).write_text(
                "ssid=" + "Casa".encode("utf-8").hex() + "\n", encoding="utf-8")
            snapshot = native_host.build_network_management_snapshot(paths, "wlan0")
            self.assertEqual(snapshot["linkState"]["state"], "authentication-failed")
            self.assertEqual(snapshot["linkState"]["authFailures"], 3)
            self.assertNotIn("psk", json.dumps(snapshot).lower())

    def test_status_snapshot_is_lock_free_and_carrier_wins_over_stale_link(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = native_host.network_broker_paths(temporary)
            Path(paths["link"]).write_text(
                "Connected to aa:bb (on wlan0)\n\tSSID: Casa\n", encoding="utf-8")
            with mock.patch.object(native_host, "read_network_status", return_value={
                "interfaces": [{"name": "wlan0", "kind": "wifi", "state": "disconnected"}],
            }):
                snapshot = native_host.read_network_management_snapshot(paths)
            self.assertIsNone(snapshot["currentSsid"])
            host = SERVER.read_text(encoding="utf-8")
            get_status = host.split("if parsed_path == NETWORK_MANAGEMENT_PATH:", 1)[1].split(
                "if parsed_path == DISPLAY_OUTPUTS_PATH:", 1)[0]
            self.assertNotIn("network_lock", get_status.replace(
                "network_action_state_lock", ""))

    def test_open_and_hidden_networks_are_accepted_end_to_end(self):
        broker = BROKER.read_text(encoding="utf-8")
        self.assertIn("key_mgmt=NONE", broker)
        self.assertIn("scan_ssid=1", broker)
        host = SERVER.read_text(encoding="utf-8")
        self.assertIn('"scan_ssid=1"', host)
        panel = QUICK_CONTROLS.read_text(encoding="utf-8")
        self.assertNotIn("network.quick.passwordRequired", panel)

    def test_wpa3_sae_scan_detection_and_psk_fallback(self):
        # Scan suites decide the candidate: SAE-only -> key_mgmt=SAE,
        # transition -> WPA-PSK SAE, and a refused SAE candidate retries
        # once as plain PSK before any previous-network restore. The PSK
        # never reaches the broker log.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            scan = root / "network-scan.raw"
            scan.write_text(
                "BSS 00:11:22:33:44:01(on wlan0)\n"
                "\tSSID: Casa3\n"
                "\tRSN:\t * Version: 1\n"
                "\t\t * Authentication suites: SAE\n"
                "BSS 00:11:22:33:44:02(on wlan0)\n"
                "\tSSID: CasaT\n"
                "\tRSN:\t * Version: 1\n"
                "\t\t * Authentication suites: PSK SAE\n"
                "BSS 00:11:22:33:44:03(on wlan0)\n"
                "\tSSID: Casa2\n"
                "\tRSN:\t * Version: 1\n"
                "\t\t * Authentication suites: PSK\n",
                encoding="utf-8",
            )
            request = root / "network-request"
            response = root / "network-response"
            events = root / "candidate-events"
            # CasaT = 4361736154
            request.write_text(
                "req1\nconnect\n4361736154\n" + "a" * 64 + "\nscan_ssid=1\n",
                encoding="utf-8",
            )
            body = (
                'printf "sae=%s\\n" "$(scan_key_mgmt_for_ssid 4361736133)"\n'
                'printf "transition=%s\\n" "$(scan_key_mgmt_for_ssid 4361736154)"\n'
                'printf "psk=%s\\n" "$(scan_key_mgmt_for_ssid 4361736132)"\n'
                'printf "unknown=%s\\n" "$(scan_key_mgmt_for_ssid 4e6f7661)"\n'
                'find_wifi_interface() { printf "%s\\n" wlan0; }\n'
                "wpa_completed() { return 1; }\n"
                "connect_conf() {\n"
                '  cat "$2" >>"$NETWORK_TEST_EVENTS"\n'
                '  printf "%s\\n" ---candidate--- >>"$NETWORK_TEST_EVENTS"\n'
                '  if grep -q "key_mgmt=" "$2"; then\n'
                "    connect_failure_reason=authentication-failed; return 1\n"
                "  fi\n"
                "  return 0\n"
                "}\n"
                "capture_link() { :; }\n"
                "capture_saved_ssid() { :; }\n"
                "handle_request\n"
            )
            result = subprocess.run(
                ["/bin/sh", "-c", _broker_script(root, body)],
                env={**os.environ, "NETWORK_TEST_EVENTS": str(events)},
                text=True, capture_output=True, timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("sae=sae", result.stdout)
            self.assertIn("transition=transition", result.stdout)
            self.assertIn("psk=psk", result.stdout)
            self.assertIn("unknown=\n", result.stdout)
            self.assertNotIn("a" * 64, result.stderr)
            candidates = events.read_text().split("---candidate---")
            self.assertIn("key_mgmt=WPA-PSK SAE", candidates[0])
            self.assertIn("ieee80211w=1", candidates[0])
            self.assertNotIn("key_mgmt=", candidates[1])
            fields = response.read_text().rstrip("\n").split("\t")
            self.assertEqual(fields[1], "ok")
            self.assertEqual(fields[3], "connected")
            # The saved config is the working PSK candidate, not the
            # refused SAE one.
            self.assertNotIn("key_mgmt=", (root / "wpa.conf").read_text())

    def test_wpa3_scan_detection_decodes_iw_escaped_ssid(self):
        # iw escapes every non-printable SSID byte (UTF-8 bytes, the
        # backslash itself) as literal \xNN text in the scan. Comparing
        # that escaped text against the real SSID bytes never matched,
        # so an accented WPA3 network silently degraded to the plain
        # PSK candidate. The broker decodes the escapes before comparing.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            scan = root / "network-scan.raw"
            scan.write_text(
                "BSS 00:11:22:33:44:01(on wlan0)\n"
                "\tSSID: Casa Jo\\xc3\\xa3o\n"
                "\tRSN:\t * Version: 1\n"
                "\t\t * Authentication suites: SAE\n"
                "BSS 00:11:22:33:44:02(on wlan0)\n"
                "\tSSID: Rede\\x5cCasa\n"
                "\tRSN:\t * Version: 1\n"
                "\t\t * Authentication suites: PSK SAE\n",
                encoding="utf-8",
            )
            body = (
                # "Casa João" in UTF-8, "Rede\Casa" verbatim.
                'printf "accented=%s\\n" "$(scan_key_mgmt_for_ssid 43617361204a6fc3a36f)"\n'
                'printf "backslash=%s\\n" "$(scan_key_mgmt_for_ssid 526564655c43617361)"\n'
                'printf "unknown=%s\\n" "$(scan_key_mgmt_for_ssid 4e6f7661)"\n'
            )
            result = subprocess.run(
                ["/bin/sh", "-c", _broker_script(root, body)],
                text=True, capture_output=True, timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("accented=sae", result.stdout)
            self.assertIn("backslash=transition", result.stdout)
            self.assertIn("unknown=\n", result.stdout)

    def test_snapshot_exposes_rfkill_and_bounded_addresses(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = native_host.network_broker_paths(temporary)
            Path(paths["linkState"]).write_text(
                "state=disconnected\nauth_failures=0\nwpa_state=INACTIVE\nrfkill=blocked\n",
                encoding="utf-8",
            )
            inet6 = Path(temporary) / "if_inet6"
            inet6.write_text(
                "fe800000000000000000000000000001 03 40 20 80 wlan0\n"
                "28040000000000000000000000000001 03 40 00 80 wlan0\n"
                "28040000000000000000000000000002 03 40 00 80 eth0\n",
                encoding="utf-8",
            )
            _ipv4, ipv6 = native_host.interface_addresses(
                "wlan0", proc_net_if_inet6=str(inet6))
            self.assertEqual(ipv6, "2804::1")
            with mock.patch.object(
                native_host, "interface_addresses",
                return_value=("192.168.0.42", "2804::1"),
            ):
                snapshot = native_host.build_network_management_snapshot(paths, "wlan0")
            self.assertTrue(snapshot["linkState"]["rfkillBlocked"])
            self.assertEqual(snapshot["ipAddress"], "192.168.0.42")
            self.assertEqual(snapshot["ipv6Address"], "2804::1")
            panel = QUICK_CONTROLS.read_text(encoding="utf-8")
            self.assertIn("rfkillBlocked", panel)
            self.assertIn("network.quick.rfkillBlocked", panel)
            self.assertIn("ipv6Address", panel)

    def test_sae_only_candidate_carries_sae_password_not_raw_psk(self):
        # Host puts passphrase hex on line 6 of the 0600 request; broker
        # writes sae_password= (escaped) only in the SAE candidate and
        # never logs it. Transition/PSK keep the derived PSK (covered
        # by the WPA3 test above, whose request has no line 6).
        host = SERVER.read_text(encoding="utf-8")
        self.assertIn("not is_raw_wpa_psk(password)", host)
        passphrase = 'senha"com\\barra'
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "network-scan.raw").write_text(
                "BSS 00:11:22:33:44:01(on wlan0)\n"
                "\tSSID: Casa3\n"
                "\tRSN:\t * Version: 1\n"
                "\t\t * Authentication suites: SAE\n",
                encoding="utf-8",
            )
            (root / "network-request").write_text(
                "req1\nconnect\n4361736133\n" + "a" * 64
                + "\nscan_ssid=1\n" + passphrase.encode("utf-8").hex() + "\n",
                encoding="utf-8",
            )
            events = root / "candidate-events"
            body = (
                'find_wifi_interface() { printf "%s\\n" wlan0; }\n'
                "wpa_completed() { return 1; }\n"
                'connect_conf() { cat "$2" >>"$NETWORK_TEST_EVENTS"; return 0; }\n'
                "capture_link() { :; }\n"
                "capture_saved_ssid() { :; }\n"
                "handle_request\n"
            )
            result = subprocess.run(
                ["/bin/sh", "-c", _broker_script(root, body)],
                env={**os.environ, "NETWORK_TEST_EVENTS": str(events)},
                text=True, capture_output=True, timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            candidate = events.read_text(encoding="utf-8")
            self.assertIn("key_mgmt=SAE", candidate)
            self.assertIn('sae_password="senha\\"com\\\\barra"', candidate)
            self.assertNotIn("psk=", candidate)
            self.assertNotIn(passphrase, result.stderr)
            self.assertNotIn(passphrase, result.stdout)
            fields = (root / "network-response").read_text().rstrip("\n").split("\t")
            self.assertEqual(fields[1], "ok")

    def test_panel_read_failure_and_async_connect_are_not_barriers(self):
        panel = QUICK_CONTROLS.read_text(encoding="utf-8")
        self.assertNotIn("managementReadFailed && action", panel)
        self.assertNotIn("pending || managementReadFailed", panel)
        self.assertIn("connecting = { action", panel)
        self.assertIn("isNetworkConnectTerminalFailure(linkState?.state)", panel)
        self.assertIn('addAction("forget"', panel)
        self.assertIn('addAction("retry"', panel)


if __name__ == "__main__":
    unittest.main()
