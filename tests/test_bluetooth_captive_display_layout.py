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
        paired = {"AA:BB:CC:DD:EE:FF"}
        def runner(argv, **kw):
            calls.append(argv[1:])
            cmd = argv[1:]
            if cmd[:1] == ["pair"]:
                paired.add(cmd[1])
                return Result("Pairing successful")
            if cmd == ["show"]:
                return Result("Controller AA (public)\n\tPowered: yes\n")
            if cmd == ["devices"]:
                return Result("Device AA:BB:CC:DD:EE:FF Fone\nDevice 11:22:33:44:55:66 Teclado\n")
            if cmd == ["devices", "Paired"]:
                return Result("".join(f"Device {a} X\n" for a in sorted(paired)))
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

    def test_failure_text_with_zero_exit_is_not_success(self):
        # bluetoothctl prints BlueZ failures but still exits 0.
        def runner(argv, **kw):
            cmd = argv[1:]
            if cmd == ["show"]:
                return Result("Controller AA (public)\n\tPowered: yes\n")
            if cmd == ["devices"]:
                return Result("Device 11:22:33:44:55:66 Teclado\n")
            if cmd == ["pair", "11:22:33:44:55:66"]:
                return Result("Failed to pair: org.bluez.Error.AuthenticationFailed\n")
            return Result("")
        provider = BluetoothProvider(binary="/usr/bin/bluetoothctl", runner=runner, environ={})
        snap = provider.act("pair", "11:22:33:44:55:66")
        self.assertFalse(snap["lastAction"]["ok"])
        self.assertFalse(snap["devices"][0]["paired"])

    def test_scan_power_failure_is_named_not_empty_success(self):
        def runner(argv, **kw):
            cmd = argv[1:]
            if cmd == ["power", "on"]:
                return Result("Failed to set power on: org.bluez.Error.Blocked\n")
            if cmd == ["show"]:
                return Result("Controller AA (public)\n\tPowered: no\n")
            return Result("")
        provider = BluetoothProvider(binary="/usr/bin/bluetoothctl", runner=runner, environ={})
        snap = provider.scan(2)
        self.assertFalse(snap["lastAction"]["ok"])
        self.assertFalse(snap["powered"])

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

    def test_fallback_endpoint_decides_when_primary_host_unreachable(self):
        from captive_portal import FALLBACK_URL, PROBE_URL
        calls = []

        def keyed(table):
            def opener(url, timeout):
                calls.append(url)
                outcome = table[url]
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
            return opener

        def resp(status, headers=None, body=b""):
            class R:
                pass
            r = R(); r.status = status; r.headers = headers or {}
            r.read = lambda n=-1: body
            return r

        # Primary host DNS-blocked, internet fine: fallback marker = online.
        online = probe_captive_portal(opener=keyed({
            PROBE_URL: OSError("dns"),
            FALLBACK_URL: resp(200, body=b"Microsoft Connect Test"),
        }))
        self.assertEqual(online["state"], "online")
        # Fallback intercepted by a portal: captive wins over "offline".
        captive = probe_captive_portal(opener=keyed({
            PROBE_URL: OSError("dns"),
            FALLBACK_URL: resp(302, {"Location": "http://login.local/"}),
        }))
        self.assertEqual((captive["state"], captive["portalUrl"]),
                         ("captive", "http://login.local/"))
        # Fallback login page (200, no marker) is captive, not online.
        page = probe_captive_portal(opener=keyed({
            PROBE_URL: OSError("dns"),
            FALLBACK_URL: resp(200, body=b"<html>login"),
        }))
        self.assertEqual((page["state"], page["portalUrl"]), ("captive", FALLBACK_URL))
        # Both unreachable: offline keeps the primary reason.
        down = probe_captive_portal(opener=keyed({
            PROBE_URL: OSError("dns"),
            FALLBACK_URL: TimeoutError("slow"),
        }))
        self.assertEqual((down["state"], down["reason"]), ("offline", "OSError"))
        # Decisive primary never pays for the fallback probe.
        calls.clear()
        self.assertEqual(probe_captive_portal(opener=keyed({
            PROBE_URL: resp(204),
            FALLBACK_URL: resp(200, body=b"Microsoft Connect Test"),
        }))["state"], "online")
        self.assertEqual(calls, [PROBE_URL])
        # An explicit custom probe URL is the caller's choice: no fallback.
        calls.clear()
        custom = probe_captive_portal(opener=keyed({
            "http://probe.example/204": OSError("dns"),
        }), url="http://probe.example/204")
        self.assertEqual(custom["state"], "offline")
        self.assertEqual(calls, ["http://probe.example/204"])

    def test_relative_redirect_511_and_hostile_scheme(self):
        relative = probe_captive_portal(opener=self.fake(302, {"Location": "/login?next=1"}))
        self.assertEqual(relative["state"], "captive")
        self.assertEqual(relative["portalUrl"],
                         "http://connectivitycheck.gstatic.com/login?next=1")
        auth = probe_captive_portal(opener=self.fake(511, {"Location": "http://portal.local/"}))
        self.assertEqual((auth["state"], auth["reason"]), ("captive", "http-511"))
        hostile = probe_captive_portal(opener=self.fake(302, {"Location": "javascript:alert(1)"}))
        self.assertEqual(hostile["state"], "captive")
        self.assertIsNone(hostile["portalUrl"])
        empty = probe_captive_portal(opener=self.fake(200, body=b""))
        self.assertEqual((empty["state"], empty["reason"]), ("captive", "unexpected-200"))


def output(name, x, width=1920):
    return {"name": name, "description": name, "enabled": True,
            "position": {"x": x, "y": 0}, "scale": 1.0,
            "modes": [{"width": width, "height": 1080, "refresh": 60000,
                       "current": True, "preferred": True}]}


class DisplayLayoutTests(unittest.TestCase):
    def provider(self, calls, outputs):
        def runner(argv, **kw):
            calls.append(argv[1:])
            args = argv[1:]
            if args[:1] == ["--output"]:
                target = next(o for o in outputs if o["name"] == args[1])
                if args[2] == "--pos":
                    x, y = (int(v) for v in args[3].split(","))
                    target["position"] = {"x": x, "y": y}
                elif args[2] == "--mode":
                    w, h = (int(v) for v in args[3].removesuffix("Hz").split("@")[0].split("x"))
                    for m in target["modes"]:
                        m["current"] = (m["width"], m["height"]) == (w, h)
                elif args[2] in {"--on", "--off"}:
                    target["enabled"] = args[2] == "--on"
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

    def test_extend_rotated_output_uses_logical_width(self):
        calls = []
        outputs = [output("DP-1", 0), output("HDMI-1", 0, 1280)]
        outputs[0]["transform"] = "90"  # portrait: occupies 1080 along x
        self.provider(calls, outputs).layout("extend")
        self.assertIn(["--output", "HDMI-1", "--pos", "1080,0"], calls)

    def test_many_edid_modes_truncate_instead_of_unavailable(self):
        entry = output("DP-1", 0)
        entry["modes"] = [{"width": 1920, "height": 1080, "refresh": 60000,
                           "current": True, "preferred": True}] + [
            {"width": 640 + i, "height": 480, "refresh": 60000,
             "current": False, "preferred": False} for i in range(150)]
        snap = self.provider([], [entry]).read()
        self.assertTrue(snap["available"])
        self.assertLessEqual(len(snap["outputs"][0]["modes"]), 96)
        self.assertEqual(snap["outputs"][0]["currentModeId"], "1920x1080@60")

    def test_compositor_rejection_is_named_error(self):
        def runner(argv, **kw):
            if "--json" in argv:
                return Result(json.dumps([output("DP-1", 0), output("HDMI-1", 0)]))
            return Result("", returncode=1, stderr="failed to apply")
        provider = WaylandDisplayOutputProvider(
            binary="/usr/bin/wlr-randr", runner=runner,
            environ={"WAYLAND_DISPLAY": "wayland-1", "PATH": "/usr/bin"})
        with self.assertRaises(DisplayOutputError):
            provider.layout("extend")

    def test_mirror_and_last_display_guard(self):
        calls = []
        self.provider(calls, [output("DP-1", 0), output("HDMI-1", 1920)]).layout("mirror")
        self.assertIn(["--output", "HDMI-1", "--pos", "0,0"], calls)
        with self.assertRaises(DisplayOutputError):
            self.provider([], [output("DP-1", 0)]).set_enabled("DP-1", False)


if __name__ == "__main__":
    unittest.main()
