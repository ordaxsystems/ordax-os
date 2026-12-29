"""Forge as the Owner Development browser: its parts, its place and its messages."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
import forge_launch  # noqa: E402
import owner_forge  # noqa: E402
from owner_panel import OwnerPanels  # noqa: E402

DATA = b"engine" * 1000
CAGE = b"compositor"


def pin(data: bytes = DATA) -> dict:
    return {"$schema": owner_forge.SCHEMA, "url": owner_forge.URL_START + "x/e.erofs", "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "cageSha256": hashlib.sha256(CAGE).hexdigest()}


class Answer(io.BytesIO):
    def __init__(self, data: bytes, status: int) -> None:
        super().__init__(data)
        self.status = status


class Window:
    def get_size(self):
        return (1366, 768)


class Pipe:
    """A Forge that says what the test tells it to."""

    def __init__(self) -> None:
        self.lines: list[bytes] = []
        self.more = threading.Condition()
        self.sent: list[dict] = []
        self.code = None
        self.stdin = self
        self.stdout = self

    def write(self, data: bytes) -> None:
        self.sent.append(json.loads(data))

    def flush(self) -> None: ...

    def say(self, line: bytes) -> None:
        with self.more:
            self.lines.append(line)
            self.more.notify()

    def readline(self, _limit: int) -> bytes:
        with self.more:
            self.more.wait_for(lambda: self.lines, 5)
            return self.lines.pop(0) if self.lines else b""

    def poll(self):
        return self.code

    def wait(self, _timeout=None):
        self.code = 0
        return 0


class PartsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)
        self.asked: list = []

    def parts(self, answers, data: bytes = DATA) -> owner_forge.Parts:
        def fetch(request, timeout):
            self.asked.append(request.get_header("Range"))
            return answers.pop(0)
        parts = owner_forge.Parts(pin(data), self.state, fetch)
        parts.take_cage = lambda image: (self.state / "cage").write_bytes(CAGE)
        return parts

    def test_the_pin_in_the_repository_is_exact(self):
        read = owner_forge.read_pin()
        self.assertRegex(owner_forge.engine_name(read), r"^engine-[0-9a-f]{16}\.erofs$")

    def test_a_cut_download_goes_on_and_only_the_exact_file_gets_the_name(self):
        parts = self.parts([Answer(DATA[:100], 200), Answer(DATA[100:], 206)])
        with self.assertRaises(ValueError):
            parts.fetch_engine()
        self.assertFalse(parts.has_engine())
        old = self.state / "engine-old.erofs"
        old.write_bytes(b"x")
        parts.fetch_engine()
        self.assertTrue(parts.has_engine())
        self.assertEqual(self.asked, [None, "bytes=100-"])
        self.assertFalse(old.exists())

    def test_a_server_that_ignores_the_range_starts_over(self):
        (self.state / "engine.part").write_bytes(DATA[:10])
        parts = self.parts([Answer(DATA, 200)])
        parts.fetch_engine()
        self.assertEqual(parts.engine.read_bytes(), DATA)

    def test_another_file_of_the_same_size_is_refused_and_removed(self):
        parts = self.parts([Answer(b"y" * len(DATA), 200)])
        with self.assertRaises(ValueError):
            parts.fetch_engine()
        self.assertEqual(list(self.state.iterdir()), [])


class ForgeTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)
        self.area = self.state / "area"
        self.facts: list = []
        self.queue: list = []
        self.came = threading.Condition()
        self.panels = OwnerPanels(None, Window(), lambda name: self.facts.append(("front", name)))
        self.panels.place({"x": 0, "y": 0, "width": 1366, "height": 726})
        self.process = Pipe()
        parts = owner_forge.Parts(pin(), self.state)
        (self.state / "app/apps/desktop").mkdir(parents=True)
        (self.state / "app/apps/desktop/package.json").write_text("{}")
        parts.engine.write_bytes(DATA)
        self.command = None
        self.forge = owner_forge.OwnerForge(
            self.panels, tell=lambda ready: self.facts.append(("ready", ready)),
            on_key=lambda key: self.facts.append(("key", key)), on_use=lambda: self.facts.append(("use",)),
            later=self.later, parts=parts, spawn=self.spawn, environ={"ORDAX_AREA_FILE": str(self.area)})

    def spawn(self, command, **_options):
        self.command = command
        return self.process

    def later(self, run) -> None:
        with self.came:
            self.queue.append(run)
            self.came.notify()

    def turn(self) -> None:
        with self.came:
            self.assertTrue(self.came.wait_for(lambda: self.queue, 5))
            run = self.queue.pop(0)
        run()

    def test_it_opens_in_the_free_area_and_steps_aside_for_a_popover(self):
        self.forge.open("https://ordax.com.br/")
        self.assertEqual(self.area.read_text(), "0 0 1366 726\n")
        self.assertEqual(self.process.sent, [{"abrir": "https://ordax.com.br/"}])
        self.assertIn(f"{owner_forge.HOST_STATE}/{owner_forge.engine_name(pin())}", self.command)
        self.panels.suspend(True)
        self.assertFalse(self.area.exists())
        self.panels.suspend(False)
        self.panels.place({"x": 0, "y": 0, "width": 1366, "height": 660})
        self.assertEqual(self.area.read_text(), "0 0 1366 660\n")
        self.panels.hide()
        self.assertFalse(self.area.exists())
        self.process.say(b"")

    def test_its_messages_are_few_and_the_rest_is_ignored(self):
        self.forge.open()
        for line in (b'{"tocando":true,"uso":true}\n', b'{"tecla":"AudioVolumeUp"}\n', b'{"esconder":true}\n'):
            self.process.say(line)
            self.turn()
        self.assertTrue(self.forge.playing)
        self.assertEqual(self.facts, [("front", "forge"), ("use",), ("key", "AudioVolumeUp"), ("front", None)])
        for line in ("[]", "x", '{"tecla":"Enter"}', '{"mostrar":1}', '{"abrir":"https://a/"}', '{"uso":true' + " " * 5000 + "}"):
            self.assertEqual(owner_forge.read_message(line), {}, line[:40])
        self.process.say(b"")
        self.turn()
        self.assertFalse(self.forge.playing)

    def test_when_it_ends_the_desktop_is_back_and_it_can_open_again(self):
        self.forge.open()
        self.process.say(b"")
        self.turn()
        self.assertFalse(self.area.exists())
        self.assertEqual(self.facts[-1], ("front", None))
        self.process = Pipe()
        self.forge.open()
        self.assertTrue(self.area.exists())
        self.process.say(b"")

    def test_without_the_compositor_area_or_the_program_it_is_not_offered(self):
        self.forge.area_file = ""
        self.assertFalse(self.forge.is_ready())
        with self.assertRaises(RuntimeError):
            self.forge.open()

    def test_a_working_desktop_clears_the_compositor_trial(self):
        trial = self.state / "cage.trying"
        trial.write_text("x\n")
        self.forge.desktop_works()
        self.assertFalse(trial.exists())


class LaunchTests(unittest.TestCase):
    def test_the_browser_gets_only_the_environment_it_needs(self):
        environment = forge_launch.environment()
        self.assertEqual(environment["ORDAX_FORGE"], "1")
        self.assertFalse([name for name in environment if name.startswith("ORDAX_") and name != "ORDAX_FORGE"])
        self.assertEqual(environment["HOME"], "/home/ordax")

    def test_the_launcher_starts_the_patched_compositor_only_with_its_checksum(self):
        script = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")
        body = script[script.index("select_area_compositor() {"):script.index("\nselect_area_compositor\n")]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "state").mkdir()
            (root / "system/surface/runtime").mkdir(parents=True)
            cage = root / "state/cage"
            cage.write_bytes(CAGE)
            pinned = hashlib.sha256(CAGE).hexdigest()
            (root / "system/surface/runtime/forge-engine.json").write_text(json.dumps({"cageSha256": pinned}))

            def choose(profile: str = "owner-development") -> str:
                run = body.replace("/bin/busybox chroot", "true").replace("/bin/busybox ", "") + "\nselect_area_compositor\necho $CAGE"
                return subprocess.run(["sh", "-c", run], capture_output=True, text=True, check=True, env={
                    "PATH": "/usr/bin:/bin", "CAGE": "usual", "DISTRIBUTION_PROFILE": profile, "HOST_LOG": f"{folder}/log",
                    "AREA_CAGE_STATE": f"{folder}/state", "SYSTEM_ROOT": f"{folder}/system", "RUNTIME_ROOT": "/"}).stdout.strip()
            patched = "/ordax/state/ordax/forge-app/cage"
            self.assertEqual(choose("stable-mvp"), "usual")
            self.assertEqual([choose(), choose(), choose()], [patched, patched, "usual"])
            (root / "state/cage.trying").unlink()
            self.assertEqual(choose(), patched)
            cage.write_bytes(b"other")
            self.assertEqual(choose(), "usual")


if __name__ == "__main__":
    unittest.main()
