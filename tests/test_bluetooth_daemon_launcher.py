"""Bluetooth needs a daemon, not just a client.

Root cause pinned here: the runtime shipped bluetoothctl + dbus, but
nothing ever started a system bus or bluetoothd (the custom boot runs
no init scripts), so the owner Bluetooth endpoint could only ever
report unavailable. The launcher now owns both daemons inside the
verified runtime chroot, fail-soft, with pairing state persisted.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from bluetooth_devices import BluetoothProvider  # noqa: E402

LAUNCHER = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")


def function_source(name):
    return LAUNCHER.split(f"{name}() {{", 1)[1].split("\n}\n", 1)[0]


class Result:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class LauncherContractTests(unittest.TestCase):
    def test_launcher_starts_system_bus_then_bluetoothd_in_chroot(self):
        fn = function_source("start_system_bus_and_bluetooth")
        self.assertIn("/usr/bin/dbus-daemon --system --nofork", fn)
        self.assertIn("/usr/libexec/bluetooth/bluetoothd", fn)
        self.assertIn('"$bluetoothd_path" -n', fn)
        self.assertLess(fn.index("dbus-daemon --system"),
                        fn.index('"$bluetoothd_path" -n'))
        # Bounded readiness: socket poll, never an unbounded wait.
        self.assertIn("[ -S /run/dbus/system_bus_socket ]", fn)
        self.assertIn("remaining=20", fn)

    def test_start_is_fail_soft_and_before_host_server(self):
        self.assertIn(
            'start_system_bus_and_bluetooth || echo "ordax-surface: '
            'Bluetooth stack unavailable; continuing Surface startup"',
            LAUNCHER)
        self.assertLess(LAUNCHER.index("bind_runtime_mounts ||"),
                        LAUNCHER.index("start_system_bus_and_bluetooth ||"))
        self.assertLess(LAUNCHER.index("start_system_bus_and_bluetooth ||"),
                        LAUNCHER.index("--bind 127.0.0.1 --port 8765"))

    def test_pairing_state_persists_and_unmounts(self):
        fn = function_source("start_system_bus_and_bluetooth")
        self.assertIn('BLUETOOTH_STATE_DIR=$STATE_ROOT/bluetooth', LAUNCHER)
        self.assertIn('mount -o bind "$BLUETOOTH_STATE_DIR" '
                      '"$RUNTIME_ROOT/var/lib/bluetooth"', fn)
        cleanup = function_source("cleanup")
        self.assertIn('umount "$RUNTIME_ROOT/var/lib/bluetooth"', cleanup)
        clear = function_source("clear_runtime_mounts_at")
        self.assertIn('"$runtime_root/var/lib/bluetooth"', clear)

    def test_daemons_are_owned_children(self):
        quiesce = function_source("quiesce_surface_children")
        self.assertIn('"$BLUETOOTH_DAEMON_PID"', quiesce)
        self.assertIn('"$DBUS_SYSTEM_PID"', quiesce)

    def test_machine_id_and_stale_socket_handling(self):
        fn = function_source("ensure_machine_id")
        self.assertIn("machine-id", fn)
        self.assertIn("/proc/sys/kernel/random/uuid", fn)
        start = function_source("start_system_bus_and_bluetooth")
        self.assertIn("runtime_process_running dbus-daemon", start)
        self.assertIn("rm -f /run/dbus/system_bus_socket", start)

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
