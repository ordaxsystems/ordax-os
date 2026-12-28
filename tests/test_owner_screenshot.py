import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_screenshot  # noqa: E402

PICTURE = b"\x89PNG\r\n\x1a\n..."


def grim(output):
    return lambda command, **_options: subprocess.CompletedProcess(command, 0, output)


class ScreenshotTests(unittest.TestCase):
    def test_pictures_are_numbered_and_never_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = os.path.join(directory, "Imagens")
            self.assertEqual(owner_screenshot.save(folder, grim(PICTURE)), "Captura 1.png")
            os.symlink("/etc/passwd", os.path.join(folder, "Captura 2.png"))
            self.assertEqual(owner_screenshot.save(folder, grim(PICTURE)), "Captura 3.png")
            self.assertEqual(Path(folder, "Captura 3.png").read_bytes(), PICTURE)
            with self.assertRaises(OSError):
                owner_screenshot.save(folder, grim(b""))
            self.assertEqual(len(os.listdir(folder)), 3)

    def test_a_held_key_takes_one_picture_and_a_failure_is_told(self):
        gate, told, taken = threading.Event(), [], []
        done = threading.Semaphore(0)

        def take(_folder):
            taken.append(1)
            gate.wait(5)
            raise OSError("no room")
        shot = owner_screenshot.OwnerScreenshot("/x", lambda name: (told.append(name), done.release()), take)
        for _ in range(5):
            shot.start()
        gate.set()
        self.assertTrue(done.acquire(timeout=5))
        self.assertEqual((len(taken), told), (1, [None]))


if __name__ == "__main__":
    unittest.main()
