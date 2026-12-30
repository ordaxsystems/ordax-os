from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "system/services/power/thermal-guard.sh"
ENTRYPOINT = ROOT / "system/entrypoint"


def shell_function(name):
    text = ENTRYPOINT.read_text(encoding="utf-8")
    return f"{name}() {{" + text.split(f"\n{name}() {{", 1)[1].split("\n}\n", 1)[0] + "\n}\n"


@unittest.skipUnless(Path("/bin/busybox").exists(), "needs /bin/busybox")
class ThermalGuardTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory)
        zone = self.directory / "thermal/thermal_zone0"
        zone.mkdir(parents=True)
        for name, value in {"trip_point_0_type": "critical", "trip_point_0_temp": "100000",
                            "trip_point_1_type": "passive", "trip_point_1_temp": "95000",
                            "temp": "70000"}.items():
            (zone / name).write_text(value + "\n")
        self.temperature = zone / "temp"
        self.speeds = []
        for cpu in ("cpu0", "cpu1"):
            policy = self.directory / "cpu" / cpu / "cpufreq"
            policy.mkdir(parents=True)
            (policy / "cpuinfo_max_freq").write_text("2400000\n")
            (policy / "scaling_max_freq").write_text("1600000\n")
            self.speeds.append(policy / "scaling_max_freq")
        mains = self.directory / "supply/ADP1"
        mains.mkdir(parents=True)
        (mains / "type").write_text("Mains\n")
        (mains / "online").write_text("1\n")
        lid = self.directory / "lid/LID0"
        lid.mkdir(parents=True)
        (lid / "state").write_text("state:      open\n")
        self.power = self.directory / "state/power"
        self.power.mkdir(parents=True)
        self.script = self.directory / "thermal-guard.sh"
        shutil.copy(GUARD, self.script)

    def start(self, ticks="0"):
        process = subprocess.Popen(
            ["/bin/busybox", "sh", str(self.script)],
            env={"PATH": "/usr/bin:/bin", "ORDAX_THERMAL_ROOT": str(self.directory / "thermal"),
                 "ORDAX_CPU_ROOT": str(self.directory / "cpu"),
                 "ORDAX_POWER_SUPPLY_DIR": str(self.directory / "supply"),
                 "ORDAX_LID_ROOT": str(self.directory / "lid"),
                 "ORDAX_STATE_DIR": str(self.directory / "state"),
                 "ORDAX_THERMAL_GUARD_TICKS": ticks, "ORDAX_THERMAL_GUARD_SECONDS": "0.02"})
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def expect(self, degrees, speed):
        self.temperature.write_text(f"{degrees * 1000}\n")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if [item.read_text().strip() for item in self.speeds] == [str(speed)] * 2:
                return
            time.sleep(0.02)
        self.fail(f"{degrees}C: {[item.read_text() for item in self.speeds]}, wanted {speed}")

    def hold(self, degrees, speed):
        self.temperature.write_text(f"{degrees * 1000}\n")
        time.sleep(0.3)
        self.expect(degrees, speed)

    def test_speed_follows_the_distance_to_the_critical_trip(self):
        self.start()
        self.expect(70, 2400000)
        self.hold(80, 2400000)
        self.expect(85, 1600000)
        self.hold(77, 1600000)
        self.expect(92, 800000)
        self.hold(90, 800000)
        self.expect(83, 1600000)
        self.expect(75, 2400000)
        self.expect(97, 800000)

    def test_the_last_state_survives_for_the_next_boot(self):
        (self.power / "last-alive").write_text("boot anterior\n")
        self.assertEqual(self.start("2").wait(10), 0)
        self.assertEqual((self.power / "previous-alive").read_text(), "boot anterior\n")
        self.assertIn("temp=70000 margin=30000 speed=3/3 mains=1 battery=none lid=open",
                      (self.power / "last-alive").read_text())
        self.assertEqual(self.start("2").wait(10), 0)
        self.assertEqual((self.power / "previous-alive").read_text(), "boot anterior\n")

    def test_without_a_critical_trip_the_speed_is_left_at_full(self):
        shutil.rmtree(self.directory / "thermal")
        self.assertEqual(self.start("3").wait(10), 0)
        self.assertEqual(self.speeds[0].read_text(), "2400000\n")

    def lid_keeps_running(self):
        return subprocess.run(
            ["sh", "-c", f'POWER_SUPPLY_DIR="{self.directory / "supply"}"\n'
             + shell_function("lid_close_keeps_running") + "lid_close_keeps_running"]).returncode == 0

    def test_lid_close_suspends_only_without_mains(self):
        self.assertTrue(self.lid_keeps_running())
        (self.directory / "supply/ADP1/online").write_text("0\n")
        self.assertFalse(self.lid_keeps_running())
        shutil.rmtree(self.directory / "supply/ADP1")
        self.assertFalse(self.lid_keeps_running())

    def test_the_guardian_owns_one_guard_and_stops_it(self):
        guardian = ENTRYPOINT.read_text(encoding="utf-8")
        self.assertIn('if lid_close_keeps_running; then', guardian)
        transition = guardian.split("perform_host_power_transition() {", 1)[1]
        self.assertLess(transition.index("stop_thermal_guard"),
                        transition.index("terminate_persistent_host_agents"))
        refresh = guardian.split("supervisor requested guardian refresh", 1)[1]
        self.assertLess(refresh.index("stop_thermal_guard"), refresh.index('exec "$SYSTEM_ENTRYPOINT"'))


if __name__ == "__main__":
    unittest.main()
