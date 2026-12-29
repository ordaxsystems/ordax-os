import importlib.util
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "system/surface/runtime/native_resources.py"
_spec = importlib.util.spec_from_file_location("native_resources", SOURCE)
resources = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(resources)

MB = 1024


def machine(root: Path, processes: list[tuple]) -> None:
    (root / "stat").write_text("cpu 100 0 0 900 0 0 0 0 0 0\n")
    (root / "meminfo").write_text("MemTotal: 4000000 kB\nMemFree: 1 kB\nMemAvailable: 1000000 kB\n")
    for pid, parent, start, name, anon in processes:
        place = root / str(pid)
        place.mkdir(exist_ok=True)
        (place / "stat").write_text(f"{pid} ({name}) S {parent} " + "0 " * 9 + "5 5 " + "0 " * 5 + f"0 {start} 0 0\n")
        (place / "status").write_text(f"Name: {name}\nVmRSS: 999999 kB\nRssAnon: {anon} kB\nRssShmem: 0 kB\n")


SCREEN = [(1, 0, 1, "init", 100), (50, 1, 10, "cage", 9 * MB), (60, 50, 20, "python3", 60 * MB),
          (70, 60, 30, "WebKitWebProces", 120 * MB), (80, 60, 40, "WebKitWebProces", 1200 * MB),
          (85, 60, 41, "WebKitNetworkPr", 30 * MB), (90, 60, 50, "forge (app)", 200 * MB), (91, 90, 51, "forge (app)", 100 * MB)]


class NativeResourcesTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        machine(self.root, SCREEN)
        self.tool = resources.NativeResources(str(self.root), str(self.root), "/nao/existe")

    def test_pages_and_programs_are_told_apart_from_the_desktop(self):
        answer = self.tool.read()
        self.assertEqual([(item["kind"], item["name"], item["id"]) for item in answer["consumers"]],
                         [("page", None, "80:40"), ("program", "forge (app)", "90:50"), ("system", None, None)])
        self.assertEqual(answer["consumers"][1]["bytes"], 300 * MB * 1024, "its own processes count together")
        self.assertEqual(answer["memoryAvailableBytes"], 1000000 * 1024)
        self.assertIsNone(answer["temperatureCelsius"])

    def test_only_what_the_person_picked_is_closed(self):
        with mock.patch.object(resources.os, "kill") as kill, mock.patch.object(resources, "CLOSE_SECONDS", 0):
            self.tool.close("80:40")
            self.assertEqual(kill.call_args_list[0].args, (80, signal.SIGTERM))
            kill.reset_mock()
            for identity, reason in (("70:30", "system"), ("60:20", "system"), ("1:1", "system"), ("80:41", "gone"), ("999:1", "gone")):
                with self.assertRaises(resources.ResourceError) as caught:
                    self.tool.close(identity)
                self.assertEqual(str(caught.exception), reason)
            for identity in ("", "80", "-1:3", "80:40;1", "a:b"):
                with self.assertRaises(ValueError):
                    self.tool.close(identity)
            kill.assert_not_called()

    def test_a_real_process_ends(self):
        with subprocess.Popen(["sleep", "60"]) as child:
            start = resources._processes(Path("/proc"))[child.pid]["start"]
            with mock.patch.object(resources, "_classify", return_value={child.pid: "program"}):
                resources.NativeResources("/").close(f"{child.pid}:{start}")
            self.assertIsNotNone(child.wait(5))


if __name__ == "__main__":
    unittest.main()
