"""Orders of the owner's other devices, between the Forge link and the desktop."""
import importlib.util
from pathlib import Path
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ordax_owner_ask_remote", ROOT / "system/surface/runtime/owner_ask_remote.py")
remote = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(remote)

ORDER = {"id": "pap_1", "texto": "abre o youtube", "de": "Celular", "aqui": "no Notebook"}


class RemoteOrderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.room = Path(temporary.name) / "room"

    def deliver(self, take=0.5, total=1.5, **changes):
        found = []

        def work():
            found.append(remote.deliver({**ORDER, **changes}, room=self.room, take_seconds=take, total_seconds=total))
        thread = threading.Thread(target=work)
        thread.start()
        self.addCleanup(thread.join)
        return lambda: (thread.join(), found[0])[1]

    def left(self):
        return sorted(path.name for path in self.room.iterdir())

    def test_nobody_at_the_screen_means_nothing_runs_now_or_later(self):
        answer = self.deliver()()
        self.assertEqual((answer["entendeu"], answer["feito"]), (True, False))
        self.assertIn("Nada foi feito", answer["texto"])
        self.assertIsNone(remote.take(room=self.room, wait_seconds=0))
        self.assertEqual(self.left(), ["pap_1.seen"])

    def test_a_locked_screen_takes_nothing(self):
        end = self.deliver()
        self.assertIsNone(remote.take(room=self.room, wait_seconds=0.3, stop=lambda: True))
        self.assertIn("bloqueada", end()["texto"])

    def test_two_windows_never_run_the_same_order(self):
        got = []
        end = self.deliver()
        windows = [threading.Thread(target=lambda: got.append(remote.take(room=self.room, wait_seconds=0.4))) for _ in range(4)]
        for window in windows:
            window.start()
        for window in windows:
            window.join()
        self.assertEqual(sum(item is not None for item in got), 1)
        self.assertIn("não sei se terminou", end()["texto"])  # it was taken and nobody said how it went
        self.assertFalse(remote.answer("pap_1", True, True, "tarde", room=self.room))
        with self.assertRaises(remote.RemoteRefused):
            remote.deliver(ORDER, room=self.room)

    def test_an_order_left_by_a_link_that_died_does_not_run(self):
        self.room.mkdir()
        remote._write(self.room / "old.ask", {"id": "old", "text": "x", "from": "", "at": "", "until": remote.time.monotonic() - 1})
        self.assertIsNone(remote.take(room=self.room, wait_seconds=0))
        self.assertFalse((self.room / "old.ask").exists())

    def test_only_a_plain_order_enters(self):
        for changes in ({"id": "../x"}, {"id": 3}, {"texto": " "}, {"texto": None}):
            with self.assertRaises(remote.RemoteRefused):
                remote.deliver({**ORDER, **changes}, room=self.room)
        self.assertFalse(remote.answer("../x", True, True, "", room=self.room))


if __name__ == "__main__":
    unittest.main()
