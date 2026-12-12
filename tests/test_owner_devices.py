#!/usr/bin/env python3
"""Frente 2: battery detail, printers, disk inventory/installer plan."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from owner_devices import disk_inventory, installer_plan, power_detail, print_text, printer_status

def put(root, rel, value):
    p = root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(str(value))

class Battery(unittest.TestCase):
    def test_weighted_health_time_low(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t)
            for name, now, full, design in (("BAT0", 10, 100, 200), ("BAT1", 270, 300, 300)):
                put(r, f"{name}/type", "Battery"); put(r, f"{name}/present", 1)
                put(r, f"{name}/status", "Discharging")
                put(r, f"{name}/energy_now", now * 1000); put(r, f"{name}/energy_full", full * 1000)
                put(r, f"{name}/energy_full_design", design * 1000)
                put(r, f"{name}/power_now", 10000); put(r, f"{name}/cycle_count", 42)
                put(r, f"{name}/voltage_now", 11400000); put(r, f"{name}/temp", 315)
            put(r, "AC/type", "Mains"); put(r, "AC/online", 0)
            d = power_detail(r)
            self.assertEqual(d["battery"]["percent"], 70)  # weighted, not avg 50
            self.assertEqual(d["batteries"][0]["healthPercent"], 50)
            self.assertEqual(d["batteries"][0]["minutesRemaining"], 60)
            self.assertEqual(d["batteries"][0]["temperatureCelsius"], 31.5)
            self.assertFalse(d["externalPower"]); self.assertFalse(d["battery"]["low"])
    def test_missing_fail_soft(self):
        d = power_detail("/nonexistent-ordax")
        self.assertIsNone(d["battery"]); self.assertEqual(d["reason"], "power-supply-unavailable")

class Printer(unittest.TestCase):
    def test_cups_missing_honest(self):
        d = printer_status(which=lambda _: None)
        self.assertFalse(d["available"]); self.assertEqual(d["reason"], "cups-missing")
        self.assertEqual(print_text("oi", which=lambda _: None)["reason"], "cups-missing")
    def test_status_and_print(self):
        def runner(argv, **kw):
            if argv[0] == "lpstat":
                return subprocess.CompletedProcess(argv, 0,
                    "printer HP_Laser is idle. enabled\nsystem default destination: HP_Laser\n", "")
            self.assertEqual(kw["input"], "ola"); self.assertEqual(argv, ["lp", "-d", "HP_Laser"])
            return subprocess.CompletedProcess(argv, 0, "request id is HP_Laser-1\n", "")
        d = printer_status(runner=runner, which=lambda _: "/usr/bin/lpstat")
        self.assertTrue(d["available"]); self.assertEqual(d["defaultPrinter"], "HP_Laser")
        self.assertTrue(print_text("ola", "HP_Laser", runner=runner, which=lambda _: "/usr/bin/lp")["ok"])
        self.assertEqual(print_text("x", "bad;rm", which=lambda _: "/usr/bin/lp")["reason"],
                         "printer-name-invalid")

class Disk(unittest.TestCase):
    def fixture(self, t):
        r = Path(t) / "block"; mounts = Path(t) / "mounts"
        for name, sectors, removable in (("sda", 100_000_000, 0), ("sdb", 100_000_000, 1), ("nvme0n1", 200_000_000, 0)):
            put(r, f"{name}/size", sectors); put(r, f"{name}/removable", removable)
            put(r, f"{name}/queue/rotational", 0); put(r, f"{name}/device/model", "SSD X")
            put(r, f"{name}/{name}p1/partition", 1); put(r, f"{name}/{name}p1/size", sectors - 10)
        mounts.write_text("/dev/sdbp1 /state ext4 rw 0 0\n")
        return r, mounts
    def test_inventory_and_plan_guards(self):
        with tempfile.TemporaryDirectory() as t:
            r, m = self.fixture(t)
            disks = {d["name"]: d for d in disk_inventory(r, m)["disks"]}
            self.assertTrue(disks["sdb"]["isBootDisk"]); self.assertTrue(disks["sdb"]["removable"])
            self.assertEqual(installer_plan("/dev/sdb", r, m)["reason"], "device-is-boot-disk")
            plan = installer_plan("/dev/nvme0n1", r, m)
            self.assertTrue(plan["ok"]); self.assertFalse(plan["writes"])
            self.assertEqual(plan["confirmPhrase"], "INSTALAR /dev/nvme0n1")
            self.assertIn("apaga TODO", plan["warning"])
            self.assertEqual(installer_plan("../../etc", r, m)["reason"], "device-invalid")
            self.assertEqual(installer_plan("sdz", r, m)["reason"], "device-not-found")

class Wiring(unittest.TestCase):
    def test_kernel_runtime_host(self):
        self.assertIn("CONFIG_USB_PRINTER=m\n",
                      (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text())
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
        self.assertIn("BR2_PACKAGE_CUPS=y\n", defconfig)
        self.assertIn("BR2_PACKAGE_GUTENPRINT=y\n", defconfig)
        source = json.loads((ROOT / "bootstrap/surface-runtime/source.json").read_text())
        for p in ("usr/bin/lp", "usr/bin/lpstat", "usr/sbin/cupsd"):
            self.assertIn(p, source["required_runtime_paths"])
        host = (ROOT / "system/surface/runtime/native_host_server.py").read_text()
        for path in ("owner-devices", "owner-printer", "owner-installer-plan"):
            self.assertIn(path, host)

if __name__ == "__main__":
    unittest.main()
