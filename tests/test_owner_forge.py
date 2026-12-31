"""Forge as the Owner Development browser: its parts, its place and its messages."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error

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


def package(files: dict) -> tuple[bytes, str]:
    data = json.dumps(files).encode()
    return gzip.compress(data), hashlib.sha256(data).hexdigest()


class AppTests(unittest.TestCase):
    PROGRAM = {"apps/desktop/package.json": {"texto": "{}"}, "apps/desktop/assets/icon.png": {"base64": "AAE="}}

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name) / "forge-app"
        self.device = Path(folder.name) / "device.json"
        self.device.write_text(json.dumps({"relayUrl": "https://relay.test/", "key": "k", "name": "n"}))
        self.asked: list = []

    def parts(self, *answers) -> owner_forge.Parts:
        queue = list(answers)

        def fetch(request, timeout):
            self.asked.append((request.full_url, request.get_header("Authorization"), request.get_header("If-none-match")))
            data, version = queue.pop(0)
            if data is None:
                raise urllib.error.HTTPError(request.full_url, 304, "same", {}, None)
            answer = Answer(data, 200)
            answer.headers = {"ETag": f'"{version}"'}
            return answer
        return owner_forge.Parts(pin(), self.state, device_file=self.device, fetch_private=fetch)

    def test_the_program_comes_with_this_computers_key_and_once_per_version(self):
        data, version = package(self.PROGRAM)
        newer, second = package({**self.PROGRAM, "apps/desktop/src/x.js": {"texto": "1"}})
        parts = self.parts((data, version), (None, ""), (newer, second))
        self.assertTrue(parts.fetch_app())
        self.assertTrue(parts.has_app())
        self.assertEqual((parts.app / "apps/desktop/assets/icon.png").read_bytes(), b"\0\1")
        self.assertEqual((parts.app / "apps").stat().st_mode & 0o777, 0o755)
        self.assertFalse(parts.fetch_app())
        self.assertTrue(parts.fetch_app())
        self.assertEqual(self.asked[0], ("https://relay.test/v1/navegador", "Bearer k", None))
        self.assertEqual(self.asked[1][2], f'"{version}"')
        self.assertEqual(len(list(self.state.glob("app-*"))), 2)
        parts.drop_old_apps()
        self.assertEqual([item.name for item in self.state.glob("app-*")], [f"app-{second}"])

    def test_a_damaged_or_strange_package_changes_nothing(self):
        data, version = package(self.PROGRAM)
        for answer in ((data[:-9], version), (data, "0" * 64), (data, "x"), package({"a": {"texto": ""}}),
                       *(package({**self.PROGRAM, name: {"texto": ""}}) for name in ("../x", "/etc/x", "a//b", "a/./b", "a\\b"))):
            with self.assertRaises((ValueError, owner_forge.zlib.error)):
                self.parts(answer).fetch_app()
        self.assertFalse(self.state.exists())

    def test_the_key_never_follows_a_redirect_or_leaves_https(self):
        self.assertIsNone(owner_forge._NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.test/"))
        self.device.write_text(json.dumps({"relayUrl": "http://relay.test", "key": "k", "name": "n"}))
        with self.assertRaises(ValueError):
            self.parts().fetch_app()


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
        parts = owner_forge.Parts(pin(), self.state, device_file=self.state / "device.json")
        (self.state / "app/apps/desktop").mkdir(parents=True)
        (self.state / "app/apps/desktop/package.json").write_text("{}")
        parts.engine.write_bytes(DATA)
        self.command = None
        self.forge = owner_forge.OwnerForge(
            self.panels, tell=lambda ready: self.facts.append(("ready", ready)),
            on_key=lambda key: self.facts.append(("key", key)), on_use=lambda: self.facts.append(("use",)),
            on_call=lambda call: self.facts.append(("call", call)),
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

    def test_a_computer_already_linked_hands_its_account_over_the_pipe_only(self):
        device = {"relayUrl": "https://relay.test", "key": "chave", "name": "OrdaX PC", "id": "d"}
        (self.state / "device.json").write_text(json.dumps(device))
        self.forge.open("https://ordax.com.br/")
        self.assertEqual(self.process.sent, [{"conta": {"endereco": "https://relay.test", "chave": "chave", "nome": "OrdaX PC"}},
                                             {"abrir": "https://ordax.com.br/"}])
        self.assertNotIn("chave", " ".join(map(str, self.command)))
        (self.state / "device.json").write_text(json.dumps({**device, "relayUrl": "http://relay.test"}))
        self.assertIsNone(self.forge.parts.account())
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

    def test_a_waiting_ai_calls_the_owner_in_a_bounded_line(self):
        self.forge.open()
        call = {"chama": {"titulo": "Muse está\nesperando você", "texto": "x" * 500, "abrir": "https://a/"}}
        for line in (json.dumps(call), '{"chama":false}'):
            self.process.say(line.encode() + b"\n")
            self.turn()
        self.assertEqual(self.facts[1:], [("call", {"title": "Muse está esperando você", "message": "x" * 360}), ("call", None)])
        for line in ('{"chama":true}', '{"chama":{"titulo":"a"}}', '{"chama":{"titulo":1,"texto":"b"}}', '{"chama":{"titulo":"\\n","texto":"b"}}'):
            self.assertEqual(owner_forge.read_message(line), {}, line)
        self.process.say(b"")

    def test_it_starts_with_the_desktop_behind_it_unless_the_owner_said_no(self):
        self.assertTrue(self.forge.start_with_desktop())
        self.assertFalse(self.area.exists())
        self.assertNotIn(("front", "forge"), self.facts)
        self.assertFalse(self.forge.start_with_desktop())
        self.forge.open()
        self.assertTrue(self.area.exists())
        self.process.say(b'{"iniciar":false}\n')
        self.turn()
        self.process.say(b"")
        self.turn()
        self.process = Pipe()
        self.assertFalse(self.forge.start_with_desktop())
        self.forge.handle({"iniciar": True})
        self.assertTrue(self.forge.start_with_desktop())
        self.process.say(b"")

    def test_a_new_version_enters_by_itself_only_while_nobody_uses_the_computer(self):
        parts, idle = self.forge.parts, [0.0]
        self.forge.idle = lambda: idle[0]
        version = ["app-old"]
        parts.version = lambda: version[0]
        self.forge.start_with_desktop()
        first = self.process
        idle[0] = 9999
        self.assertTrue(self.forge.renew())
        self.assertEqual(first.sent, [], "the same version stays")
        version[0] = "app-new"
        idle[0] = 100
        self.forge.renew()
        self.forge.playing, idle[0] = True, 400
        self.forge.renew()
        self.assertEqual(first.sent, [], "in use")
        self.forge.playing = False
        self.forge.renew()
        self.assertEqual(first.sent, [{"renovar": True}])
        self.forge.panels.show("forge")
        self.forge.renew()
        self.assertEqual(len(first.sent), 1, "in front it waits longer")
        first.say(b'{"renovou":true}\n')
        self.turn()
        self.process = Pipe()
        first.say(b"")
        self.turn()
        self.assertIs(self.forge.process, self.process)
        self.assertEqual(self.forge.running_version, "app-new")
        self.assertTrue(self.area.exists(), "it comes back where it was")
        second = self.process
        second.say(b"")
        self.turn()
        self.assertIsNone(self.forge.process, "closed by the owner stays closed")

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

    def test_it_brings_what_is_missing_and_waits_longer_after_each_failure(self):
        parts = self.forge.parts
        parts.is_paired = lambda: True
        parts.fetch_app = lambda: (_ for _ in ()).throw(OSError("offline"))
        self.assertEqual([self.forge.keep_once(count) for count in range(4)], [60, 300, 1800, 1800])
        parts.fetch_app = lambda: False
        parts.engine.unlink()
        parts.fetch_engine = lambda: parts.engine.write_bytes(DATA)
        self.assertEqual(self.forge.keep_once(), owner_forge.CHECK_SECONDS)
        self.queue.pop()()
        self.assertEqual(self.facts[-1], ("ready", True))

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

    def test_only_what_pages_fetch_again_leaves_the_stick(self):
        with tempfile.TemporaryDirectory() as folder:
            partition = Path(folder, "home/.config/Forge/Partitions/ai-x")
            for name in ("Cache/data", "Code Cache/js", "IndexedDB/db", "Cookies"):
                path = partition / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x")
            bound = []
            with mock.patch.multiple(forge_launch, CACHE=f"{folder}/run", USER_ID=os.getuid(),
                                     bind_onto=lambda _source, target: bound.append(os.readlink(f"/proc/self/fd/{target}"))), \
                    mock.patch.object(forge_launch.os, "chown"), \
                    mock.patch.object(forge_launch, "memory_available", side_effect=[4 << 30, 9 << 30]):
                forge_launch.caches_in_memory(f"{folder}/home")
                self.assertTrue((partition / "Cache/data").exists(), "a small computer keeps them")
                forge_launch.caches_in_memory(f"{folder}/home")
            self.assertEqual(sorted(Path(p).name for p in bound), ["Cache", "Code Cache"])
            self.assertFalse((partition / "Cache/data").exists())
            self.assertTrue((partition / "IndexedDB/db").exists() and (partition / "Cookies").exists())

    def test_a_cache_that_leads_elsewhere_is_left_alone(self):
        for link in (".config", ".config/Forge", ".config/Forge/Partitions", ".config/Forge/Partitions/ai-x",
                     ".config/Forge/Partitions/ai-x/Cache"):
            with self.subTest(link), tempfile.TemporaryDirectory() as folder:
                kept, outside = Path(folder, "home/.config/Forge/Partitions/ai-x/Cache"), Path(folder, "outside")
                kept.mkdir(parents=True)
                (kept / "data").write_text("x")
                planted = Path(folder, "home", link)
                planted.rename(outside)
                planted.symlink_to(outside)
                with mock.patch.multiple(forge_launch, CACHE=f"{folder}/run", bind_onto=mock.DEFAULT,
                                         memory_available=lambda: 9 << 30) as calls:
                    forge_launch.caches_in_memory(f"{folder}/home")
                calls["bind_onto"].assert_not_called()
                self.assertEqual([path.read_text() for path in outside.rglob("data")], ["x"])

    def test_what_is_opened_keeps_its_place_when_the_name_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "a/b").mkdir(parents=True)
            (root / "outside").mkdir()
            with forge_launch.reach(str(root), "a", "b") as place:
                (root / "a/b").rename(root / "a/c")
                (root / "a/b").symlink_to(root / "outside")
                self.assertEqual(os.readlink(forge_launch.opened(place)), str(root / "a/c"))
                self.assertFalse(os.get_inheritable(place))
            with self.assertRaises(OSError), forge_launch.reach(str(root), "a", "b"):
                pass

    def test_a_planted_name_gives_way_to_the_folder_and_a_folder_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "outside").write_text("x")
            (root / "link").symlink_to(root / "outside")
            (root / "file").write_text("x")
            (root / "kept").mkdir()
            (root / "kept/own").write_text("x")
            with forge_launch.reach(folder) as place:
                for name in ("link", "file", "kept", "new"):
                    forge_launch.make_folder(place, name)
                    self.assertTrue((root / name).is_dir() and not (root / name).is_symlink(), name)
            self.assertEqual(((root / "outside").read_text(), (root / "kept/own").read_text()), ("x", "x"))

    def test_the_launcher_starts_the_patched_compositor_only_with_its_checksum(self):
        script = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")
        body = script[script.index("prove_compositor() {"):script.index("\nselect_area_compositor\n")]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "state").mkdir()
            (root / "system/surface/runtime").mkdir(parents=True)
            cage = root / "state/cage"
            cage.write_bytes(CAGE)
            pinned = hashlib.sha256(CAGE).hexdigest()
            (root / "system/surface/runtime/forge-engine.json").write_text(json.dumps({"cageSha256": pinned}))

            def choose(profile: str = "owner-development", broken: str = "") -> str:
                run = re.sub(r"prove_compositor\(\) \{.*?\n\}", 'prove_compositor() { [ "${1##*/}" != "$BROKEN" ]; }', body, flags=re.S)
                run = run.replace("/bin/busybox ", "") + "\nselect_area_compositor\necho $CAGE"
                return subprocess.run(["sh", "-c", run], capture_output=True, text=True, check=True, env={
                    "PATH": "/usr/bin:/bin", "CAGE": "usual", "DISTRIBUTION_PROFILE": profile, "HOST_LOG": f"{folder}/log",
                    "AREA_CAGE_STATE": f"{folder}/state", "SYSTEM_ROOT": f"{folder}/system", "RUNTIME_ROOT": "/", "BROKEN": broken}).stdout.strip()
            patched = "/ordax/state/ordax/forge-app/cage"
            self.assertEqual(choose("stable-mvp"), "usual")
            self.assertEqual([choose(), choose(), choose()], [patched, patched, "usual"])
            (root / "state/cage.trying").unlink()
            self.assertEqual(choose(), patched)
            cage.write_bytes(b"other")
            self.assertEqual(choose(), "usual")
            # The one that takes turns comes first and falls back to the engine's own.
            cage.write_bytes(CAGE)
            (root / "state/cage.trying").unlink()
            (root / "state/compositor").write_bytes(b"turns")
            (root / "system/surface/runtime/compositor.json").write_text(json.dumps({"sha256": hashlib.sha256(b"turns").hexdigest()}))
            turns = "/ordax/state/ordax/forge-app/compositor"
            self.assertEqual([choose() for _ in range(5)], [turns, turns, patched, patched, "usual"])
            # The one before serves until the desktop fetched the new one; no other does.
            (root / "state/cage.trying").unlink()
            waiting = {"sha256": "0" * 64, "older": ["1" * 64, hashlib.sha256(b"turns").hexdigest()]}
            pin = root / "system/surface/runtime/compositor.json"
            pin.write_text(json.dumps(waiting, indent=2).replace("[\n    ", "[").replace(",\n    ", ", ").replace("\n  ]", "]"))
            self.assertEqual(choose(), turns)
            waiting["older"].pop()
            pin.write_text(json.dumps(waiting))
            self.assertEqual(choose(), patched)
            pin.write_text(json.dumps({"sha256": hashlib.sha256(b"turns").hexdigest()}))
            # One that cannot run is never given the screen, and nothing is counted against it.
            (root / "state/cage.trying").unlink()
            self.assertEqual(choose(broken="compositor"), patched)
            self.assertNotIn(hashlib.sha256(b"turns").hexdigest(), (root / "state/cage.trying").read_text())


if __name__ == "__main__":
    unittest.main()
