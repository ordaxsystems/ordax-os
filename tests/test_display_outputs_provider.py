from __future__ import annotations

import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from system.surface.runtime import display_outputs


def output_snapshot(current: str, scale: float = 1.0) -> list[dict]:
    width, height = (1920, 1080) if current.startswith("1920x") else (1280, 720)
    return [{
        "name": "DP-1",
        "description": "Primary display",
        "enabled": True,
        "scale": scale,
        "current_mode": {"width": width, "height": height, "refresh": 60000},
        "modes": [
            {
                "width": 1920,
                "height": 1080,
                "refresh": 60000,
                "preferred": True,
                "current": current == "1920x1080@60",
            },
            {
                "width": 1280,
                "height": 720,
                "refresh": 60000,
                "preferred": False,
                "current": current == "1280x720@60",
            },
        ],
    }]


class FakeRunner:
    def __init__(self) -> None:
        self.current = "1920x1080@60"
        self.scale = 1.0
        self.ignore_scale = False
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str], **_kwargs):
        args = command[1:]
        self.calls.append(args)
        if args == ["--json"]:
            return SimpleNamespace(stdout=json.dumps(output_snapshot(self.current, self.scale)), returncode=0)
        if len(args) == 4 and args[0] == "--output" and args[1] == "DP-1" and args[2] == "--mode":
            self.current = args[3].removesuffix("Hz")
            return SimpleNamespace(stdout="", returncode=0)
        if len(args) == 4 and args[0] == "--output" and args[1] == "DP-1" and args[2] == "--scale":
            if not self.ignore_scale:
                self.scale = float(args[3])
            return SimpleNamespace(stdout="", returncode=0)
        raise AssertionError(f"unexpected provider command: {args}")


class DisplayOutputsProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = FakeRunner()
        self.preview_timeout = patch.object(display_outputs, "PREVIEW_SECONDS", 3600)
        self.preview_timeout.start()
        self.addCleanup(self.preview_timeout.stop)
        self.provider = display_outputs.WaylandDisplayOutputProvider(
            binary="wlr-randr",
            runner=self.runner,
            environ={"PATH": "/usr/bin", "WAYLAND_DISPLAY": "wayland-0"},
        )

    def tearDown(self) -> None:
        if self.provider._timer:
            self.provider._timer.cancel()

    def test_reads_only_modes_reported_by_the_host(self) -> None:
        snapshot = self.provider.read()
        self.assertTrue(snapshot["available"])
        self.assertEqual(snapshot["outputs"][0]["currentModeId"], "1920x1080@60")
        self.assertEqual(
            [mode["id"] for mode in snapshot["outputs"][0]["modes"]],
            ["1920x1080@60", "1280x720@60"],
        )

    def test_provider_missing_or_wayland_missing_fails_closed(self) -> None:
        missing = display_outputs.WaylandDisplayOutputProvider(
            environ={"PATH": "", "WAYLAND_DISPLAY": "wayland-0"}, runner=self.runner,
        )
        self.assertEqual(missing.read()["reason"], "provider-missing")
        no_wayland = display_outputs.WaylandDisplayOutputProvider(
            binary="wlr-randr", environ={"PATH": "/usr/bin"}, runner=self.runner,
        )
        self.assertEqual(no_wayland.read()["reason"], "host-unavailable")

    def test_unsupported_modes_are_rejected_without_applying(self) -> None:
        with self.assertRaises(display_outputs.DisplayOutputError):
            self.provider.preview("DP-1", "3840x2160@60")
        self.assertEqual(self.runner.current, "1920x1080@60")

    def test_preview_is_kept_only_for_the_session_after_confirmation(self) -> None:
        preview = self.provider.preview("DP-1", "1280x720@60")
        self.assertEqual(preview["preview"]["modeId"], "1280x720@60")
        kept = self.provider.confirm(preview["preview"]["id"])
        self.assertIsNone(kept["preview"])
        self.assertEqual(self.runner.current, "1280x720@60")

    def test_preview_reverts_to_the_previous_mode(self) -> None:
        preview = self.provider.preview("DP-1", "1280x720@60")
        reverted = self.provider.revert(preview["preview"]["id"])
        self.assertIsNone(reverted["preview"])
        self.assertEqual(self.runner.current, "1920x1080@60")

    def test_expired_preview_rolls_back_before_confirmation(self) -> None:
        preview = self.provider.preview("DP-1", "1280x720@60")
        assert self.provider._pending is not None
        self.provider._pending["expiresAt"] = 0
        with self.assertRaisesRegex(display_outputs.DisplayOutputError, "expired"):
            self.provider.confirm(preview["preview"]["id"])
        self.assertEqual(self.runner.current, "1920x1080@60")

    def test_scale_preview_confirms_and_reverts(self) -> None:
        preview = self.provider.preview_scale("DP-1", 1.5)
        self.assertEqual(preview["preview"]["scale"], 1.5)
        self.assertEqual(preview["preview"]["previousScale"], 1.0)
        self.assertEqual(preview["outputs"][0]["scale"], 1.5)
        reverted = self.provider.revert(preview["preview"]["id"])
        self.assertIsNone(reverted["preview"])
        self.assertEqual(self.runner.scale, 1.0)
        preview = self.provider.preview_scale("DP-1", 1.25)
        kept = self.provider.confirm(preview["preview"]["id"])
        self.assertIsNone(kept["preview"])
        self.assertEqual(self.runner.scale, 1.25)

    def test_unsupported_scale_is_rejected_without_applying(self) -> None:
        for bad in (1.33, 0, 3, True, "1.5"):
            with self.assertRaises(display_outputs.DisplayOutputError):
                self.provider.preview_scale("DP-1", bad)
        self.assertEqual(self.runner.scale, 1.0)
        self.assertFalse(any("--scale" in call for call in self.runner.calls))

    def test_unconfirmed_scale_rolls_back(self) -> None:
        self.runner.ignore_scale = True
        with self.assertRaisesRegex(display_outputs.DisplayOutputError, "did not confirm"):
            self.provider.preview_scale("DP-1", 2.0)
        self.assertEqual(self.runner.scale, 1.0)
        self.assertIsNone(self.provider._pending)

    def test_host_shutdown_rolls_back_an_unconfirmed_preview(self) -> None:
        self.provider.preview("DP-1", "1280x720@60")
        self.provider.close()
        self.assertEqual(self.runner.current, "1920x1080@60")
        self.assertIsNone(self.provider._pending)



class FakeMultiRunner:
    """Two outputs; reset() simulates a reboot to compositor defaults."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.out = {
            "eDP-1": {"name": "Laptop Panel", "enabled": True, "mode": "1920x1080@60",
                      "modes": [(1920, 1080), (1280, 720)], "pos": (0, 0), "scale": 1.0},
            "HDMI-A-1": {"name": "External TV", "enabled": True, "mode": "2560x1440@60",
                         "modes": [(2560, 1440), (1920, 1080)], "pos": (1920, 0), "scale": 1.0},
        }

    def __call__(self, command, **_kwargs):
        args = command[1:]
        if args == ["--json"]:
            raw = []
            for output_id, st in self.out.items():
                width, height = (int(v) for v in st["mode"].split("@")[0].split("x"))
                raw.append({
                    "name": output_id, "description": st["name"], "enabled": st["enabled"],
                    "current_mode": {"width": width, "height": height, "refresh": 60000}
                    if st["enabled"] else None,
                    "position": {"x": st["pos"][0], "y": st["pos"][1]}, "scale": st["scale"],
                    "modes": [{"width": mw, "height": mh, "refresh": 60000, "preferred": False,
                               "current": f"{mw}x{mh}@60" == st["mode"]}
                              for mw, mh in st["modes"]],
                })
            return SimpleNamespace(stdout=json.dumps(raw), returncode=0)
        st = self.out[args[1]]
        if args[2] == "--mode":
            st["mode"] = args[3].removesuffix("Hz")
        elif args[2] == "--pos":
            st["pos"] = tuple(int(v) for v in args[3].split(","))
        elif args[2] == "--scale":
            st["scale"] = float(args[3])
        elif args[2] == "--on":
            st["enabled"] = True
        elif args[2] == "--off":
            st["enabled"] = False
        else:
            raise AssertionError(args)
        return SimpleNamespace(stdout="", returncode=0)


class DisplayPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        import os
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "ordax", "display-outputs.json")
        self.runner = FakeMultiRunner()
        self.preview_timeout = patch.object(display_outputs, "PREVIEW_SECONDS", 3600)
        self.preview_timeout.start()
        self.addCleanup(self.preview_timeout.stop)

    def provider(self):
        return display_outputs.WaylandDisplayOutputProvider(
            binary="wlr-randr", runner=self.runner,
            environ={"PATH": "/usr/bin", "WAYLAND_DISPLAY": "wayland-0"},
            state_path=self.state,
        )

    def test_confirmed_mode_layout_and_power_survive_reboot(self) -> None:
        provider = self.provider()
        preview = provider.preview("eDP-1", "1280x720@60")
        provider.confirm(preview["preview"]["id"])
        provider.layout("mirror")
        provider.set_enabled("HDMI-A-1", False)
        self.runner.reset()  # reboot: compositor defaults return
        self.provider().read()
        self.assertEqual(self.runner.out["eDP-1"]["mode"], "1280x720@60")
        self.assertFalse(self.runner.out["HDMI-A-1"]["enabled"])

    def test_unconfirmed_preview_is_never_persisted_or_fought(self) -> None:
        provider = self.provider()
        preview = provider.preview("eDP-1", "1280x720@60")
        provider.confirm(preview["preview"]["id"])
        preview = provider.preview("eDP-1", "1920x1080@60")
        provider.read()
        self.assertEqual(self.runner.out["eDP-1"]["mode"], "1920x1080@60")
        with open(self.state, encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertEqual(saved["outputs"]["eDP-1"]["modeId"], "1280x720@60")
        provider.revert(preview["preview"]["id"])
        self.assertEqual(self.runner.out["eDP-1"]["mode"], "1280x720@60")

    def test_absent_monitor_entry_is_retained(self) -> None:
        provider = self.provider()
        provider.set_enabled("HDMI-A-1", False)
        del self.runner.out["HDMI-A-1"]
        preview = provider.preview("eDP-1", "1280x720@60")
        provider.confirm(preview["preview"]["id"])
        with open(self.state, encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertFalse(saved["outputs"]["HDMI-A-1"]["enabled"])

    def test_different_monitor_and_last_screen_are_never_forced(self) -> None:
        provider = self.provider()
        provider.set_enabled("HDMI-A-1", False)
        self.runner.reset()
        self.runner.out["HDMI-A-1"]["name"] = "Other Monitor"
        self.provider().read()
        self.assertTrue(self.runner.out["HDMI-A-1"]["enabled"])

    def test_corrupt_state_is_ignored_and_rewritten(self) -> None:
        import os
        os.makedirs(os.path.dirname(self.state), exist_ok=True)
        with open(self.state, "w", encoding="utf-8") as handle:
            handle.write("{broken")
        provider = self.provider()
        self.assertTrue(provider.read()["available"])
        preview = provider.preview("eDP-1", "1280x720@60")
        provider.confirm(preview["preview"]["id"])
        with open(self.state, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["schema"],
                             "ordax.display-outputs-state/1")

    def test_persist_failure_keeps_preview_revertible(self) -> None:
        import os
        blocker = os.path.join(self.tmp.name, "blocker")
        with open(blocker, "w", encoding="utf-8") as handle:
            handle.write("x")
        self.state = os.path.join(blocker, "display-outputs.json")
        provider = self.provider()
        preview = provider.preview("eDP-1", "1280x720@60")
        with self.assertRaisesRegex(display_outputs.DisplayOutputError, "persisted"):
            provider.confirm(preview["preview"]["id"])
        self.assertIsNotNone(provider._pending)
        provider.revert(preview["preview"]["id"])
        self.assertEqual(self.runner.out["eDP-1"]["mode"], "1920x1080@60")


class MultiRunner:
    """Two enabled outputs with different current resolutions."""

    def __init__(self, *, confirm=True):
        self.confirm = confirm
        self.state = {
            "eDP-1": {"mode": "1920x1080@60", "pos": (0, 0), "enabled": True,
                      "modes": [(1920, 1080), (1280, 720)]},
            "HDMI-A-1": {"mode": "2560x1440@60", "pos": (1920, 0), "enabled": True,
                         "modes": [(2560, 1440), (1920, 1080), (1280, 720)]},
        }
        self.calls = []

    def __call__(self, command, **_kwargs):
        args = command[1:]
        self.calls.append(args)
        if args == ["--json"]:
            raw = []
            for name, st in self.state.items():
                w, h = (int(v) for v in st["mode"].split("@")[0].split("x"))
                raw.append({
                    "name": name, "description": name, "enabled": st["enabled"],
                    "current_mode": {"width": w, "height": h, "refresh": 60000},
                    "position": {"x": st["pos"][0], "y": st["pos"][1]}, "scale": 1.0,
                    "modes": [{"width": mw, "height": mh, "refresh": 60000,
                               "preferred": False, "current": f"{mw}x{mh}@60" == st["mode"]}
                              for mw, mh in st["modes"]],
                })
            return SimpleNamespace(stdout=json.dumps(raw), returncode=0)
        if args[0] == "--output" and self.confirm:
            st = self.state[args[1]]
            if args[2] == "--mode":
                st["mode"] = args[3].removesuffix("Hz")
            elif args[2] == "--pos":
                st["pos"] = tuple(int(v) for v in args[3].split(","))
            elif args[2] in {"--on", "--off"}:
                st["enabled"] = args[2] == "--on"
        return SimpleNamespace(stdout="", returncode=0)


class DisplayLayoutMirrorTests(unittest.TestCase):
    def make(self, runner):
        return display_outputs.WaylandDisplayOutputProvider(
            binary="wlr-randr", runner=runner,
            environ={"PATH": "/usr/bin", "WAYLAND_DISPLAY": "wayland-0"},
        )

    def test_mirror_applies_highest_common_mode_and_origin(self) -> None:
        runner = MultiRunner()
        snapshot = self.make(runner).layout("mirror")
        self.assertEqual(
            [o["currentModeId"] for o in snapshot["outputs"]],
            ["1920x1080@60", "1920x1080@60"],
        )
        self.assertEqual([o["position"] for o in snapshot["outputs"]],
                         [{"x": 0, "y": 0}, {"x": 0, "y": 0}])

    def test_mirror_unconfirmed_rolls_back_modes_and_positions(self) -> None:
        runner = MultiRunner(confirm=False)
        with self.assertRaisesRegex(display_outputs.DisplayOutputError, "did not confirm"):
            self.make(runner).layout("mirror")

    def test_set_enabled_unconfirmed_is_named_error_not_success(self) -> None:
        runner = MultiRunner(confirm=False)
        with self.assertRaisesRegex(display_outputs.DisplayOutputError, "did not confirm"):
            self.make(runner).set_enabled("HDMI-A-1", False)

    def test_set_enabled_confirmed(self) -> None:
        runner = MultiRunner()
        snapshot = self.make(runner).set_enabled("HDMI-A-1", False)
        target = next(o for o in snapshot["outputs"] if o["id"] == "HDMI-A-1")
        self.assertFalse(target["enabled"])


if __name__ == "__main__":
    unittest.main()
