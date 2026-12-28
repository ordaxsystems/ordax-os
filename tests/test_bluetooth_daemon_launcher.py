"""Bluetooth and printing need daemons, started only when used.

The custom boot runs no init scripts. The launcher prepares persistent
state in the runtime chroot; the first Bluetooth or printing request
starts the daemon (on_demand_services.py), so boot pays nothing.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
import on_demand_services as services  # noqa: E402
from bluetooth_devices import BluetoothProvider  # noqa: E402

LAUNCHER = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")


def function_source(name):
    return LAUNCHER.split(f"{name}() {{", 1)[1].split("\n}\n", 1)[0]


class Result:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class LauncherContractTests(unittest.TestCase):
    def test_boot_starts_neither_daemon(self):
        self.assertFalse("/usr/bin/dbus-daemon" in LAUNCHER)
        self.assertFalse("chroot \"$RUNTIME_ROOT\" /usr/sbin/cupsd" in LAUNCHER)
        for step in ("prepare_bluetooth_state ||", "prepare_printing_state ||"):
            self.assertLess(LAUNCHER.index("bind_runtime_mounts ||"), LAUNCHER.index(step))
            self.assertLess(LAUNCHER.index(step),
                            LAUNCHER.index("--bind 127.0.0.1 --port 8765"))

    def test_pairing_state_persists_and_unmounts(self):
        fn = function_source("prepare_bluetooth_state")
        self.assertIn('BLUETOOTH_STATE_DIR=$STATE_ROOT/bluetooth', LAUNCHER)
        self.assertIn('mount -o bind "$BLUETOOTH_STATE_DIR" '
                      '"$RUNTIME_ROOT/var/lib/bluetooth"', fn)
        self.assertIn("ensure_machine_id", fn)
        cleanup = function_source("cleanup")
        self.assertIn('umount "$RUNTIME_ROOT/var/lib/bluetooth"', cleanup)
        clear = function_source("clear_runtime_mounts_at")
        self.assertIn('"$runtime_root/var/lib/bluetooth"', clear)

    def test_printing_never_listens_on_the_network(self):
        fn = function_source("prepare_printing_state")
        listeners = [line for line in fn.splitlines() if line.startswith("Listen ")]
        self.assertEqual(listeners, ["Listen /run/cups/cups.sock"])
        self.assertNotIn("\nPort ", fn)
        self.assertIn("Browsing No", fn)
        # CUPS 2.4 reads its directories from cups-files.conf only.
        files = fn.split("cups-files.conf\" <<", 1)[1].split("\nCUPS_CONF\n", 1)[0]
        self.assertIn("RequestRoot /var/lib/cups/spool", files)
        # cupsd gives lp the temporary directory only inside RequestRoot.
        self.assertIn("TempDir /var/lib/cups/spool/tmp", files)
        # Filters run as lp and cannot cross native-state (mode 700).
        self.assertIn("cups_state=$STATE_ROOT/cups", fn)
        self.assertIn('umount "$RUNTIME_ROOT/var/lib/cups"', function_source("cleanup"))
        self.assertIn('"$runtime_root/var/lib/cups"', function_source("clear_runtime_mounts_at"))

    def test_machine_id_is_a_persistent_random_id(self):
        fn = function_source("ensure_machine_id")
        self.assertIn("machine-id", fn)
        self.assertIn("/proc/sys/kernel/random/uuid", fn)

    def test_webcam_gets_udev_properties(self):
        self.assertIn("--subsystem-match=video4linux", function_source("prepare_input_stack"))

    def test_runtime_payload_gates_daemon_and_client(self):
        # Lean profile (2026-12-14): the Bluetooth daemon/client are
        # NOT in the boot-critical runtime (they return with the full
        # profile layer); the provider code in system/ stays and
        # reports provider-missing honestly. D-Bus stays (GTK/WebKit).
        build = (ROOT / "bootstrap/surface-runtime/build.py").read_text(
            encoding="utf-8")
        self.assertNotIn('"BR2_PACKAGE_BLUEZ5_UTILS=y"', build)
        self.assertNotIn('"BR2_PACKAGE_BLUEZ5_UTILS_CLIENT=y"', build)
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/"
                     "ordax_surface_defconfig").read_text(encoding="utf-8")
        self.assertNotIn("BR2_PACKAGE_BLUEZ5_UTILS=y", defconfig)
        self.assertIn("BR2_PACKAGE_DBUS=y", defconfig)
        full = (ROOT / "bootstrap/surface-runtime/configs/"
                "ordax_surface_full_defconfig.txt").read_text(encoding="utf-8")
        self.assertIn("BR2_PACKAGE_BLUEZ5_UTILS=y", full)
        source = json.loads((ROOT / "bootstrap/surface-runtime/"
                             "source.json").read_text(encoding="utf-8"))
        self.assertIn("usr/bin/dbus-daemon", source["required_runtime_paths"])
        for path in ("usr/bin/bluetoothctl",
                     "usr/libexec/bluetooth/bluetoothd"):
            self.assertNotIn(path, source["required_runtime_paths"])


class OnDemandTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        services._daemons.clear()
        self.addCleanup(services._daemons.clear)

    def test_missing_daemons_start_nothing(self):
        with mock.patch.object(services, "BLUETOOTHD", self.root / "none"), \
                mock.patch.object(services, "CUPSD", self.root / "none"), \
                mock.patch.object(services.subprocess, "Popen") as popen:
            self.assertFalse(services.ensure_bluetooth())
            self.assertFalse(services.ensure_printing())
        popen.assert_not_called()

    def test_a_dead_daemons_socket_is_replaced_and_one_daemon_serves_all(self):
        sock = self.root / "run" / "cups.sock"
        sock.parent.mkdir()
        sock.touch()
        daemon = [sys.executable, "-c",
                  "import socket,sys,time\ns=socket.socket(socket.AF_UNIX)\n"
                  "s.bind(sys.argv[1]);s.listen();time.sleep(30)", str(sock)]
        self.assertTrue(services._spawn_listening("fake", daemon, sock))
        first = services._daemons["fake"]
        self.addCleanup(first.wait)
        self.addCleanup(first.kill)
        self.assertTrue(services._spawn_listening("fake", daemon, sock))
        self.assertIs(services._daemons["fake"], first)

    def test_a_daemon_that_exits_is_a_failure_not_a_wait(self):
        started = services.time.monotonic()
        self.assertFalse(services._spawn_listening("fake", ["/bin/false"], self.root / "s"))
        self.assertLess(services.time.monotonic() - started, 3)

    def test_only_a_paired_device_brings_bluetooth_back(self):
        with mock.patch.object(services, "BONDS", self.root), \
                mock.patch.object(services.threading, "Timer") as timer:
            self.assertFalse(services.resume_paired_bluetooth())
            timer.assert_not_called()
            bond = self.root / "AA:BB:CC:DD:EE:FF" / "11:22:33:44:55:66"
            bond.mkdir(parents=True)
            (bond / "info").touch()
            self.assertTrue(services.resume_paired_bluetooth())
        timer.assert_called_once_with(services.RESUME_DELAY_SECONDS, services.ensure_bluetooth)


class ProviderClassificationTests(unittest.TestCase):
    def provider(self, show):
        def runner(argv, **kw):
            return show if argv[1:] == ["show"] else Result("")
        return BluetoothProvider(binary="/usr/bin/bluetoothctl",
                                 runner=runner, environ={})

    def test_dead_daemon_is_host_unavailable_not_no_controller(self):
        for text in ("Failed to connect to bluetoothd...\n",
                     "Waiting to connect to bluetoothd...\n",
                     "Failed to connect to bus: No such file\n"):
            snap = self.provider(Result(text, returncode=1)).read()
            self.assertEqual(snap["reason"], "host-unavailable", text)
            self.assertFalse(snap["available"])

    def test_a_daemon_that_cannot_run_answers_at_once(self):
        def runner(argv, **kw):
            raise AssertionError("bluetoothctl must not wait for a dead daemon")
        snap = BluetoothProvider(binary="/usr/bin/bluetoothctl", runner=runner,
                                 environ={}, ensure_daemon=lambda: False).read()
        self.assertEqual(snap["reason"], "host-unavailable")

    def test_no_controller_stays_no_controller(self):
        snap = self.provider(
            Result("No default controller available\n", returncode=1)).read()
        self.assertEqual(snap["reason"], "no-controller")

    def test_system_bus_address_reaches_client(self):
        seen = {}

        def runner(argv, **kw):
            seen.update(kw.get("env") or {})
            return Result("Controller AA (public)\n\tPowered: yes\n")

        provider = BluetoothProvider(
            binary="/usr/bin/bluetoothctl", runner=runner,
            environ={"DBUS_SYSTEM_BUS_ADDRESS": "unix:path=/run/dbus/system_bus_socket",
                     "SECRET": "never-passed"})
        provider.read()
        self.assertEqual(seen.get("DBUS_SYSTEM_BUS_ADDRESS"),
                         "unix:path=/run/dbus/system_bus_socket")
        self.assertNotIn("SECRET", seen)


if __name__ == "__main__":
    unittest.main()
