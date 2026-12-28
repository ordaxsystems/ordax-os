#!/usr/bin/env python3
"""Frente 2: battery detail, printers, disk inventory/installer plan."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from owner_devices import (brightness_status, disk_inventory, installer_plan,
                           power_detail, print_file, print_text, printer_add, printer_cancel,
                           printer_discover, printer_job_hold, printer_jobs, printer_queue,
                           printer_status,
                           scan_document, scanner_status, set_brightness,
                           thermal_status)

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
    def test_signed_rate_units_scope_and_level(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t)
            # Charge-only battery, negative discharge current, level Low:
            # minutes must be positive, health from charge design only.
            put(r, "BAT0/type", "Battery"); put(r, "BAT0/present", 1)
            put(r, "BAT0/status", "Discharging"); put(r, "BAT0/scope", "System")
            put(r, "BAT0/capacity_level", "Low")
            put(r, "BAT0/charge_now", 2000000); put(r, "BAT0/charge_full", 4000000)
            put(r, "BAT0/charge_full_design", 5000000)
            put(r, "BAT0/energy_full_design", 999999999)  # wrong family: ignored
            put(r, "BAT0/current_now", -1000000); put(r, "BAT0/temp", 9999)
            # Peripheral battery at 5% must not drag the system aggregate.
            put(r, "hid-1/type", "Battery"); put(r, "hid-1/present", 1)
            put(r, "hid-1/status", "Discharging"); put(r, "hid-1/scope", "Device")
            put(r, "hid-1/capacity", 5)
            d = power_detail(r)
            self.assertEqual(d["battery"]["percent"], 50)
            self.assertEqual(d["battery"]["minutesRemaining"], 120)
            self.assertTrue(d["battery"]["low"])       # capacity_level Low
            self.assertFalse(d["battery"]["critical"])  # peripheral ignored
            bat = d["batteries"][0]
            self.assertEqual(bat["healthPercent"], 80)
            self.assertIsNone(bat["temperatureCelsius"])  # 999.9C sentinel

    def test_missing_fail_soft(self):
        d = power_detail("/nonexistent-ordax")
        self.assertIsNone(d["battery"]); self.assertEqual(d["reason"], "power-supply-unavailable")

class Thermal(unittest.TestCase):
    def test_zones_trips_cooling_level(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t)
            put(r, "thermal_zone0/type", "x86_pkg_temp")
            put(r, "thermal_zone0/temp", 92000)
            put(r, "thermal_zone0/trip_point_0_type", "passive")
            put(r, "thermal_zone0/trip_point_0_temp", 85000)
            put(r, "thermal_zone0/trip_point_1_type", "critical")
            put(r, "thermal_zone0/trip_point_1_temp", 100000)
            put(r, "cooling_device0/type", "Processor")
            put(r, "cooling_device0/cur_state", 2)
            put(r, "cooling_device0/max_state", 10)
            d = thermal_status(r)
            self.assertEqual(d["hottestCelsius"], 92.0)
            self.assertEqual(d["level"], "hot")
            self.assertTrue(d["coolingDevices"][0]["active"])
            self.assertEqual(d["zones"][0]["trips"][1]["type"], "critical")

    def test_missing_fail_soft(self):
        d = thermal_status("/nonexistent-ordax")
        self.assertEqual(d["level"], "unknown")
        self.assertEqual(d["reason"], "thermal-unavailable")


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
    def test_cupsd_down_is_not_no_printers_and_locale_pinned(self):
        seen = {}
        def down(argv, **kw):
            seen.update(kw)
            return subprocess.CompletedProcess(argv, 1, "", "lpstat: Unable to connect to server")
        d = printer_status(runner=down, which=lambda _: "/usr/bin/lpstat")
        self.assertFalse(d["available"]); self.assertEqual(d["reason"], "cups-unreachable")
        self.assertEqual(seen["env"]["LC_ALL"], "C")
    def test_print_file_confined_copies_and_type(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); doc = root / "boleto.pdf"; doc.write_bytes(b"%PDF-1.4")
            calls = []
            def runner(argv, **kw):
                calls.append(argv)
                return subprocess.CompletedProcess(argv, 0, "request id is HP-2\n", "")
            ok = print_file(str(doc), "HP", 2, roots=(root,), runner=runner, which=lambda _: "/usr/bin/lp")
            self.assertTrue(ok["ok"])
            self.assertEqual(calls[0][:5], ["lp", "-d", "HP", "-n", "2"])
            self.assertEqual(print_file("/etc/passwd", roots=(root,), which=lambda _: "/usr/bin/lp")["reason"],
                             "print-file-outside-owner-roots")
            exe = root / "x.exe"; exe.write_bytes(b"MZ")
            self.assertEqual(print_file(str(exe), roots=(root,), which=lambda _: "/usr/bin/lp")["reason"],
                             "print-file-type-unsupported")
            self.assertEqual(print_file(str(doc), copies=0, roots=(root,), which=lambda _: "/usr/bin/lp")["reason"],
                             "print-copies-invalid")
            link = root / "link.pdf"; link.symlink_to("/etc/passwd")
            self.assertEqual(print_file(str(link), roots=(root,), which=lambda _: "/usr/bin/lp")["reason"],
                             "print-file-outside-owner-roots")

class PrinterDaemonAndQueue(unittest.TestCase):
    def test_a_running_cupsd_without_queues_is_available(self):
        # lpstat exits 1 for an empty cupsd (measured with CUPS 2.4.19).
        def runner(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, "", "lpstat: No destinations added.\n")
        d = printer_status(runner=runner, which=lambda _: "/usr/bin/lpstat")
        self.assertTrue(d["available"]); self.assertEqual(d["reason"], "no-printers")

    def test_cupsd_down_is_not_available(self):
        # Regression: lpstat nonzero + stderr was reported available/no-printers.
        def runner(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, "", "lpstat: Scheduler is not running.")
        d = printer_status(runner=runner, which=lambda _: "/usr/bin/lpstat")
        self.assertFalse(d["available"]); self.assertEqual(d["reason"], "cups-unreachable")
    def test_discover_add_jobs_cancel(self):
        calls = []
        def runner(argv, **kw):
            calls.append(argv)
            if argv[0] == "lpinfo":
                return subprocess.CompletedProcess(argv, 0,
                    "direct usb://HP/Laser?serial=1\nnetwork ipp://192.168.1.9/ipp/print\n"
                    "network dnssd://HP._ipp._tcp.local/\nfile cups-brf:/\n", "")
            if argv[0] == "lpstat":
                return subprocess.CompletedProcess(argv, 0, "HP_Laser-7 dono 1024 hoje\n", "")
            return subprocess.CompletedProcess(argv, 0, "", "")
        which = lambda _: "/usr/bin/x"
        devs = printer_discover(runner=runner, which=which)["devices"]
        self.assertEqual([d["kind"] for d in devs], ["direct", "network", "network"])
        r = printer_add("HP_Laser", "ipp://192.168.1.9/ipp/print", True, runner=runner, which=which)
        self.assertTrue(r["ok"]); self.assertEqual(r["model"], "everywhere")
        self.assertIn(["lpadmin", "-d", "HP_Laser"], calls)
        self.assertEqual(printer_add("X", "pipe:///bin/sh", runner=runner, which=which)["reason"],
                         "printer-uri-invalid")
        self.assertEqual(printer_jobs(runner=runner, which=which)["jobs"][0]["id"], "HP_Laser-7")
        self.assertTrue(printer_cancel("HP_Laser-7", runner=runner, which=which)["ok"])
        self.assertEqual(printer_cancel("HP_Laser;rm", runner=runner, which=which)["reason"],
                         "print-job-invalid")
    def test_queue_control_and_structured_status(self):
        calls = []
        def runner(argv, **kw):
            calls.append(argv)
            if argv[0] == "lpstat":
                return subprocess.CompletedProcess(argv, 0,
                    "printer HP_Laser disabled since Mon - Paused\n"
                    "printer Canon is idle. enabled since Mon\n"
                    "HP_Laser not accepting requests since Mon - Paused\n"
                    "Canon accepting requests since Mon\n"
                    "system default destination: HP_Laser\n", "")
            return subprocess.CompletedProcess(argv, 0, "", "")
        which = lambda _: "/usr/bin/x"
        st = printer_status(runner=runner, which=which)
        self.assertEqual(calls[0], ["lpstat", "-p", "-d", "-a"])
        hp, canon = st["printers"]
        self.assertFalse(hp["enabled"]); self.assertFalse(hp["accepting"])
        self.assertTrue(canon["enabled"]); self.assertTrue(canon["accepting"])
        # Resume re-enables AND accepts again: enable alone stays dead.
        self.assertTrue(printer_queue("HP_Laser", "resume", runner=runner, which=which)["ok"])
        self.assertEqual(calls[-2:], [["cupsenable", "HP_Laser"], ["cupsaccept", "HP_Laser"]])
        self.assertTrue(printer_queue("Canon", "pause", runner=runner, which=which)["ok"])
        self.assertEqual(calls[-1], ["cupsdisable", "Canon"])
        self.assertTrue(printer_queue("Canon", "set-default", runner=runner, which=which)["ok"])
        self.assertEqual(calls[-1], ["lpadmin", "-d", "Canon"])
        self.assertTrue(printer_queue("Canon", "remove", runner=runner, which=which)["ok"])
        self.assertEqual(calls[-1], ["lpadmin", "-x", "Canon"])
        self.assertTrue(printer_queue("Canon", "purge", runner=runner, which=which)["ok"])
        self.assertEqual(calls[-1], ["cancel", "-a", "Canon"])
        self.assertEqual(printer_queue("Canon;rm", "pause", runner=runner, which=which)["reason"],
                         "printer-name-invalid")
        self.assertEqual(printer_queue("Canon", "explode", runner=runner, which=which)["reason"],
                         "printer-queue-action-invalid")
        self.assertEqual(printer_queue("Canon", "pause", runner=runner,
                                       which=lambda _: None)["reason"], "cups-missing")
        self.assertTrue(printer_job_hold("HP_Laser-7", True, runner=runner, which=which)["ok"])
        self.assertEqual(calls[-1], ["lp", "-i", "HP_Laser-7", "-H", "hold"])
        self.assertTrue(printer_job_hold("HP_Laser-7", False, runner=runner, which=which)["ok"])
        self.assertEqual(calls[-1], ["lp", "-i", "HP_Laser-7", "-H", "immediate"])
        self.assertEqual(printer_job_hold("HP_Laser-7", "yes", runner=runner, which=which)["reason"],
                         "print-job-hold-invalid")
    def test_usb_everywhere_falls_back_raw_named(self):
        attempts = []
        def runner(argv, **kw):
            attempts.append(argv[-1])
            return subprocess.CompletedProcess(argv, 0 if argv[-1] == "raw" else 1, "", "no ipp")
        r = printer_add("Velha", "usb://Epson/Stylus", runner=runner, which=lambda _: "/usr/bin/x")
        self.assertTrue(r["ok"]); self.assertEqual(r["model"], "raw")
        self.assertEqual(attempts, ["everywhere", "raw"])

class Scanner(unittest.TestCase):
    def test_missing_and_status(self):
        self.assertEqual(scanner_status(which=lambda _: None)["reason"], "sane-missing")
        def runner(argv, **kw):
            return subprocess.CompletedProcess(argv, 0,
                "device `escl:https://192.168.1.9:443' is a HP LaserJet MFP\n", "")
        d = scanner_status(runner=runner, which=lambda _: "/usr/bin/scanimage")
        self.assertTrue(d["available"]); self.assertEqual(d["scanners"][0]["model"], "HP LaserJet MFP")
    def test_scan_saves_png_and_rejects_bad_id(self):
        with tempfile.TemporaryDirectory() as t:
            def runner(argv, **kw):
                self.assertIn("--format=png", argv)
                return subprocess.CompletedProcess(argv, 0, b"\x89PNG\r\n\x1a\nrest", b"")
            r = scan_document("escl:https://192.168.1.9:443", t, runner=runner,
                              which=lambda _: "/usr/bin/scanimage")
            self.assertTrue(r["ok"]); self.assertTrue(Path(r["path"]).exists())
            self.assertEqual(scan_document("x;rm -rf", t, which=lambda _: "/usr/bin/scanimage")["reason"],
                             "scanner-id-invalid")
            bad = scan_document(None, t, runner=lambda a, **k: subprocess.CompletedProcess(a, 1, b"", b"no device"),
                                which=lambda _: "/usr/bin/scanimage")
            self.assertEqual(bad["reason"], "scan-failed")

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

    def test_bind_mount_does_not_hide_boot_disk_and_serial_shown(self):
        with tempfile.TemporaryDirectory() as t:
            r, m = self.fixture(t)
            put(r, "sda/device/serial", "SER-BOOT-1")
            # Mesma partição montada em / e num bind depois: o último
            # mount não pode esconder que é o disco de boot.
            m.write_text("/dev/sdap1 / ext4 rw 0 0\n"
                         "/dev/sdap1 /mnt/bind ext4 rw 0 0\n")
            disks = {d["name"]: d for d in disk_inventory(r, m)["disks"]}
            self.assertTrue(disks["sda"]["isBootDisk"])
            self.assertEqual(disks["sda"]["serial"], "SER-BOOT-1")
            self.assertEqual(disks["sda"]["partitions"][0]["mountPoints"],
                             ["/", "/mnt/bind"])
            self.assertEqual(installer_plan("/dev/sda", r, m)["reason"],
                             "device-is-boot-disk")

class Brightness(unittest.TestCase):
    def fixture(self, t):
        bl, leds = Path(t) / "backlight", Path(t) / "leds"
        for name, typ, cur, mx in (("acpi_video0", "firmware", 5, 10),
                                   ("intel_backlight", "raw", 500, 1000)):
            put(bl, f"{name}/type", typ); put(bl, f"{name}/brightness", cur)
            put(bl, f"{name}/max_brightness", mx)
        put(leds, "asus::kbd_backlight/brightness", 1)
        put(leds, "asus::kbd_backlight/max_brightness", 3)
        put(leds, "input3::capslock/brightness", 1)
        put(leds, "input3::capslock/max_brightness", 1)
        return bl, leds
    def test_status_prefers_raw_and_finds_keyboard(self):
        with tempfile.TemporaryDirectory() as t:
            bl, leds = self.fixture(t)
            d = brightness_status(bl, leds)
            self.assertEqual(d["displays"][0]["name"], "intel_backlight")
            self.assertEqual(d["displays"][0]["percent"], 50)
            self.assertEqual([k["name"] for k in d["keyboards"]], ["asus::kbd_backlight"])
            self.assertEqual(d["keyboards"][0]["percent"], 33)
    def test_set_display_floor_and_keyboard_off(self):
        with tempfile.TemporaryDirectory() as t:
            bl, leds = self.fixture(t)
            r = set_brightness("display", 0, backlight_root=bl, leds_root=leds)
            self.assertTrue(r["ok"]); self.assertEqual(r["percent"], 5)  # never black
            self.assertEqual((bl / "intel_backlight/brightness").read_text(), "50")
            r = set_brightness("keyboard", 0, backlight_root=bl, leds_root=leds)
            self.assertTrue(r["ok"]); self.assertEqual(r["percent"], 0)
            r = set_brightness("keyboard", 100, backlight_root=bl, leds_root=leds)
            self.assertEqual((leds / "asus::kbd_backlight/brightness").read_text(), "3")
    def test_invalid_and_missing_named(self):
        with tempfile.TemporaryDirectory() as t:
            bl, leds = self.fixture(t)
            self.assertEqual(set_brightness("display", 101, backlight_root=bl, leds_root=leds)["reason"],
                             "brightness-percent-invalid")
            self.assertEqual(set_brightness("display", True, backlight_root=bl, leds_root=leds)["reason"],
                             "brightness-percent-invalid")
            self.assertEqual(set_brightness("display", 50, "../etc", bl, leds)["reason"],
                             "brightness-name-invalid")
            self.assertEqual(set_brightness("keyboard", 50, "nope::kbd_backlight", bl, leds)["reason"],
                             "brightness-device-not-found")
            empty = brightness_status(Path(t) / "none", Path(t) / "none2")
            self.assertEqual(empty["reason"], "brightness-unavailable")

class Wiring(unittest.TestCase):
    def test_kernel_runtime_host(self):
        fragment = (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text()
        self.assertIn("CONFIG_USB_PRINTER=m\n", fragment)
        for symbol in ("CONFIG_THERMAL=y", "CONFIG_ACPI_THERMAL=y",
                       "CONFIG_CPU_FREQ=y", "CONFIG_CPU_IDLE=y",
                       "CONFIG_SENSORS_CORETEMP=m",
                       "CONFIG_BACKLIGHT_CLASS_DEVICE=y", "CONFIG_ACPI_VIDEO=y",
                       "CONFIG_THINKPAD_ACPI=y", "CONFIG_ASUS_NB_WMI=y"):
            self.assertIn(symbol + "\n", fragment)
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
        # Lean profile (2026-12-14): printing/scanning userspace is in
        # the full profile layer, not the boot-critical runtime; the
        # kernel support (USB_PRINTER above) and the launcher state
        # below stay. cupsd is a forbidden path in the lean contract.
        full = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_full_defconfig.txt").read_text()
        for symbol in ("BR2_PACKAGE_CUPS=y\n", "BR2_PACKAGE_GUTENPRINT=y\n",
                       "BR2_PACKAGE_SANE_BACKENDS=y\n"):
            self.assertNotIn(symbol, defconfig)
            self.assertIn(symbol, full)
        source = json.loads((ROOT / "bootstrap/surface-runtime/source.json").read_text())
        for p in ("usr/bin/lp", "usr/bin/lpstat", "usr/sbin/cupsd", "usr/sbin/lpadmin",
                  "usr/sbin/lpinfo", "usr/bin/cancel", "usr/sbin/cupsenable",
                  "usr/sbin/cupsdisable", "usr/sbin/cupsaccept", "usr/bin/scanimage"):
            self.assertNotIn(p, source["required_runtime_paths"])
        self.assertIn("usr/sbin/cupsd", source["forbidden_runtime_paths"])
        surface = (ROOT / "system/surface/bin/ordax-surface").read_text()
        self.assertIn("prepare_printing_state", surface)
        self.assertIn("ServerRoot /var/lib/cups/etc", surface)
        host = (ROOT / "system/surface/runtime/native_host_server.py").read_text()
        for path in ("owner-devices", "owner-printer", "owner-scanner",
                     "owner-installer-plan", "owner-brightness"):
            self.assertIn(path, host)

if __name__ == "__main__":
    unittest.main()
