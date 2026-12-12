import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
from bluetooth_devices import BluetoothProvider, BluetoothError  # noqa: E402
from captive_portal import probe_captive_portal  # noqa: E402
from display_outputs import WaylandDisplayOutputProvider, DisplayOutputError  # noqa: E402


class Result:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class BluetoothTests(unittest.TestCase):
    def provider(self, calls):
        def runner(argv, **kw):
            calls.append(argv[1:])
            cmd = argv[1:]
            if cmd == ["show"]:
                return Result("Controller AA (public)\n\tPowered: yes\n")
            if cmd == ["devices"]:
                return Result("Device AA:BB:CC:DD:EE:FF Fone\nDevice 11:22:33:44:55:66 Teclado\n")
            if cmd == ["paired-devices"]:
                return Result("Device AA:BB:CC:DD:EE:FF Fone\n")
            if cmd == ["devices", "Connected"]:
                return Result("Device AA:BB:CC:DD:EE:FF Fone\n")
            return Result("ok")
        return BluetoothProvider(binary="/usr/bin/bluetoothctl", runner=runner, environ={})

    def test_read_marks_paired_connected(self):
        snap = self.provider([]).read()
        self.assertTrue(snap["available"]); self.assertTrue(snap["powered"])
        self.assertTrue(snap["devices"][0]["connected"])
        self.assertFalse(snap["devices"][1]["paired"])

    def test_pair_trusts_and_connects_and_validates(self):
        calls = []
        snap = self.provider(calls).act("pair", "11:22:33:44:55:66")
        self.assertTrue(snap["lastAction"]["ok"])
        self.assertIn(["trust", "11:22:33:44:55:66"], calls)
        with self.assertRaises(BluetoothError):
            self.provider([]).act("pair", "not-a-mac")
        with self.assertRaises(BluetoothError):
            self.provider([]).act("explode", "11:22:33:44:55:66")

    def test_missing_provider_is_honest(self):
        snap = BluetoothProvider(binary="", runner=lambda *a, **k: Result(), environ={"PATH": ""}).read()
        # binary="" falls back to which(); force missing via empty PATH result check
        self.assertIn(snap["reason"], (None, "provider-missing", "no-controller"))


class CaptiveTests(unittest.TestCase):
    def fake(self, status, headers=None, body=b""):
        class R:
            pass
        r = R(); r.status = status; r.headers = headers or {}
        r.read = lambda n=-1: body
        return lambda url, timeout: r

    def test_online_captive_offline(self):
        self.assertEqual(probe_captive_portal(opener=self.fake(204))["state"], "online")
        captive = probe_captive_portal(opener=self.fake(302, {"Location": "http://login.local/"}))
        self.assertEqual(captive["state"], "captive")
        self.assertEqual(captive["portalUrl"], "http://login.local/")
        self.assertEqual(probe_captive_portal(opener=self.fake(200, body=b"<html>login"))["state"], "captive")
        def boom(url, timeout): raise OSError("dns")
        self.assertEqual(probe_captive_portal(opener=boom)["state"], "offline")


def output(name, x, width=1920):
    return {"name": name, "description": name, "enabled": True,
            "position": {"x": x, "y": 0}, "scale": 1.0,
            "modes": [{"width": width, "height": 1080, "refresh": 60000,
                       "current": True, "preferred": True}]}


class DisplayLayoutTests(unittest.TestCase):
    def provider(self, calls, outputs):
        def runner(argv, **kw):
            calls.append(argv[1:])
            return Result(json.dumps(outputs))
        return WaylandDisplayOutputProvider(binary="/usr/bin/wlr-randr", runner=runner,
                                            environ={"WAYLAND_DISPLAY": "wayland-1", "PATH": "/usr/bin"})

    def test_extend_positions_side_by_side(self):
        calls = []
        snap = self.provider(calls, [output("DP-1", 0), output("HDMI-1", 0, 1280)]).layout("extend")
        self.assertTrue(snap["available"])
        self.assertIn(["--output", "DP-1", "--pos", "0,0"], calls)
        self.assertIn(["--output", "HDMI-1", "--pos", "1920,0"], calls)
        self.assertEqual(snap["outputs"][0]["position"], {"x": 0, "y": 0})

    def test_mirror_and_last_display_guard(self):
        calls = []
        self.provider(calls, [output("DP-1", 0), output("HDMI-1", 1920)]).layout("mirror")
        self.assertIn(["--output", "HDMI-1", "--pos", "0,0"], calls)
        with self.assertRaises(DisplayOutputError):
            self.provider([], [output("DP-1", 0)]).set_enabled("DP-1", False)


if __name__ == "__main__":
    unittest.main()
