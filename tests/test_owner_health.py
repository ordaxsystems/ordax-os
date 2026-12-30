import importlib.util
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "system/surface/runtime/owner_health.py"
_spec = importlib.util.spec_from_file_location("owner_health", SOURCE)
owner_health = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(owner_health)


class OwnerHealthTests(unittest.TestCase):
    def test_heat_limit_and_load(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            zone, policy = root / "class/thermal/thermal_zone0", root / "devices/system/cpu/cpu0/cpufreq"
            zone.mkdir(parents=True)
            policy.mkdir(parents=True)
            for path, value in ((zone / "trip_point_0_type", "critical"), (zone / "temp", "85600"),
                                (policy / "scaling_max_freq", "1600000"), (policy / "cpuinfo_max_freq", "2400000"),
                                (root / "loadavg", "99.0 1 1 1/2 3")):
                path.write_text(value + "\n")
            answer = owner_health.read(str(root), str(root / "loadavg"))
            self.assertEqual((answer["temperatureC"], answer["slowedForHeat"], answer["busy"]), (86, True, True))
            (policy / "scaling_max_freq").write_text("2400000\n")
            self.assertFalse(owner_health.read(str(root), str(root / "loadavg"))["slowedForHeat"])
            self.assertIsNone(answer["forge"])
            self.assertEqual(owner_health.read(forge="https://forge.test/app")["forge"], "https://forge.test/app")

    def test_a_machine_without_sensors_says_nothing(self):
        answer = owner_health.read("/nao/existe", "/nao/existe")
        self.assertEqual((answer["temperatureC"], answer["slowedForHeat"], answer["busy"]), (None, False, False))


if __name__ == "__main__":
    unittest.main()
