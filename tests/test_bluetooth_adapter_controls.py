import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from bluetooth_devices import BluetoothError, BluetoothProvider  # noqa: E402


class Result:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class FakeAdapter:
    """Stateful bluetoothctl: setters flip state unless blocked (rfkill),
    where bluetoothctl still exits 0 with an error line."""

    def __init__(self, blocked=False):
        self.state = {"power": False, "discoverable": False, "pairable": True}
        self.blocked = blocked
        self.calls = []

    def runner(self, argv, **kw):
        cmd = argv[1:]
        self.calls.append(cmd)
        if cmd == ["show"]:
            yn = lambda v: "yes" if v else "no"  # noqa: E731
            return Result(
                "Controller AA:BB:CC:DD:EE:FF (public)\n\tName: ordax\n"
                f"\tPowered: {yn(self.state['power'])}\n"
                f"\tDiscoverable: {yn(self.state['discoverable'])}\n"
                f"\tPairable: {yn(self.state['pairable'])}\n")
        if cmd == ["devices"]:
            return Result("Device 11:22:33:44:55:66 Fone\n")
        if cmd == ["paired-devices"]:
            return Result("Device 11:22:33:44:55:66 Fone\n")
        if cmd == ["devices", "Connected"]:
            return Result("")
        if cmd == ["devices", "Trusted"]:
            return Result("Device 11:22:33:44:55:66 Fone\n")
        if len(cmd) == 2 and cmd[0] in self.state and cmd[1] in {"on", "off"}:
            if self.blocked:
                return Result(f"Failed to set {cmd[0]} {cmd[1]}: "
                              "org.bluez.Error.Blocked\n")
            self.state[cmd[0]] = cmd[1] == "on"
            return Result("ok\n")
        return Result("", 1)

    def provider(self):
        return BluetoothProvider(binary="/usr/bin/bluetoothctl",
                                 runner=self.runner, environ={"PATH": "/usr/bin"})


class BluetoothAdapterTests(unittest.TestCase):
    def test_read_exposes_adapter_state_and_trusted(self):
        fake = FakeAdapter()
        fake.state["power"] = True
        snap = fake.provider().read()
        self.assertTrue(snap["powered"])
        self.assertFalse(snap["discoverable"])
        self.assertTrue(snap["pairable"])
        self.assertEqual(snap["adapterName"], "ordax")
        self.assertEqual(snap["adapterAddress"], "AA:BB:CC:DD:EE:FF")
        self.assertTrue(snap["devices"][0]["trusted"])

    def test_power_and_discoverable_flip_with_readback(self):
        fake = FakeAdapter()
        provider = fake.provider()
        snap = provider.set_adapter("power", True)
        self.assertTrue(snap["lastAction"]["ok"])
        self.assertTrue(snap["powered"])
        snap = provider.set_adapter("discoverable", True)
        self.assertTrue(snap["lastAction"]["ok"])
        self.assertTrue(snap["discoverable"])
        snap = provider.set_adapter("power", False)
        self.assertTrue(snap["lastAction"]["ok"])
        self.assertFalse(snap["powered"])

    def test_discoverable_powers_adapter_first(self):
        fake = FakeAdapter()
        snap = fake.provider().set_adapter("discoverable", True)
        self.assertTrue(snap["lastAction"]["ok"])
        self.assertIn(["power", "on"], fake.calls)

    def test_blocked_power_on_is_named_failure_not_success(self):
        fake = FakeAdapter(blocked=True)
        snap = fake.provider().set_adapter("power", True)
        self.assertFalse(snap["lastAction"]["ok"])
        self.assertFalse(snap["powered"])

    def test_invalid_setting_and_value_refused(self):
        provider = FakeAdapter().provider()
        with self.assertRaises(BluetoothError):
            provider.set_adapter("alias", True)
        with self.assertRaises(BluetoothError):
            provider.set_adapter("power", "yes")

    def test_ui_and_port_wire_adapter_and_failure(self):
        ui = (ROOT / "system/surface/ui/bluetooth-controls.mjs").read_text()
        self.assertIn('port.adapter("power"', ui)
        self.assertIn('port.adapter("discoverable"', ui)
        self.assertIn("bluetoothControls.actionFailed", ui)
        composition = (ROOT / "system/composition/native/owner-direct.mjs").read_text()
        self.assertIn('action: "adapter", setting, enabled', composition)
        host = (ROOT / "system/surface/runtime/native_host_server.py").read_text()
        self.assertIn("provider.set_adapter(", host)


if __name__ == "__main__":
    unittest.main()
