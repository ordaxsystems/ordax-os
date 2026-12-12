import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "system" / "surface" / "runtime" / "native_host_server.py"
CONTRACT = ROOT / "system" / "contracts" / "power-status.mjs"
ADAPTER = ROOT / "system" / "adapters" / "native" / "power-status.mjs"
TRAY = ROOT / "system" / "surface" / "ui" / "battery-tray-controls.mjs"
QUICK = ROOT / "system" / "surface" / "ui" / "battery-quick-panel.mjs"
SHELL = ROOT / "system" / "surface" / "ui" / "desktop-shell.mjs"
COMPOSITION = ROOT / "system" / "composition" / "native" / "main.mjs"
RUNTIME = ROOT / "system" / "adapters" / "native" / "runtime.mjs"
CAPABILITIES = ROOT / "docs" / "contracts" / "product-capabilities.json"
POWER_I18N = ROOT / "system" / "services" / "i18n" / "catalog" / "power.mjs"

spec = importlib.util.spec_from_file_location("ordax_native_power_status_test", SERVER)
native_host = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(native_host)


class NativePowerStatusTests(unittest.TestCase):
    def _supply(self, root: Path, name: str, supply_type: str, **fields: str) -> None:
        path = root / name
        path.mkdir()
        (path / "type").write_text(supply_type + "\n", encoding="utf-8")
        for field, value in fields.items():
            (path / field).write_text(str(value) + "\n", encoding="utf-8")

    def test_reader_aggregates_batteries_without_exposing_identifiers(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._supply(root, "BAT0", "Battery", capacity="80", status="Charging", serial_number="secret")
            self._supply(root, "BAT1", "Battery", capacity="60", status="Discharging", model_name="private")
            self._supply(root, "AC0", "Mains", online="1")
            snapshot = native_host.read_power_status(str(root), str(root / "no-thermal"))
            self.assertEqual(
                snapshot,
                {
                    "battery": {
                        "percent": 70,
                        "state": "charging",
                        "minutesRemaining": None,
                    },
                    "externalPower": True,
                    "thermal": None,
                },
            )
            flattened = json.dumps(snapshot).lower()
            for forbidden in ("bat0", "bat1", "serial", "model", "secret", "private"):
                self.assertNotIn(forbidden, flattened)

    def test_reader_derives_capacity_from_energy_or_charge_counters(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._supply(
                root,
                "BAT0",
                "Battery",
                energy_now="30000000",
                energy_full="40000000",
                status="Discharging",
            )
            self.assertEqual(
                native_host.read_power_status(str(root), str(root / "no-thermal")),
                {
                    "battery": {
                        "percent": 75,
                        "state": "discharging",
                        "minutesRemaining": None,
                    },
                    "externalPower": None,
                    "thermal": None,
                },
            )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._supply(
                root,
                "BAT0",
                "battery",
                charge_now="2500",
                charge_full_design="5000",
                status="Not charging",
            )
            self.assertEqual(
                native_host.read_power_status(str(root), str(root / "no-thermal")),
                {
                    "battery": {
                        "percent": 50,
                        "state": "not-charging",
                        "minutesRemaining": None,
                    },
                    "externalPower": None,
                    "thermal": None,
                },
            )

    def test_reader_handles_absent_or_invalid_battery_fail_soft(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._supply(root, "BAT0", "Battery", capacity="999", status="Charging")
            self._supply(root, "BAT1", "Battery", present="0", capacity="0", status="Unknown")
            self._supply(root, "AC0", "Mains", online="0")
            self.assertEqual(
                native_host.read_power_status(str(root), str(root / "no-thermal")),
                {"battery": None, "externalPower": False, "thermal": None},
            )
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(
                native_host.read_power_status(temporary, temporary + "/no-thermal"),
                {"battery": None, "externalPower": None, "thermal": None},
            )

    def test_reader_weights_percent_and_estimates_minutes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            # Big battery 90% + small battery 10%: plain average would
            # report 50%; stored energy is 37/50 = 74%.
            self._supply(
                root, "BAT0", "Battery", status="Discharging",
                energy_now="36000000", energy_full="40000000",
                power_now="10000000",
            )
            self._supply(
                root, "BAT1", "Battery", status="Discharging",
                energy_now="1000000", energy_full="10000000",
                power_now="2000000",
            )
            snapshot = native_host.read_power_status(
                str(root), str(root / "no-thermal")
            )
            self.assertEqual(snapshot["battery"]["percent"], 74)
            # 37 Wh at 12 W = 185 minutes.
            self.assertEqual(snapshot["battery"]["minutesRemaining"], 185)

    def test_reader_thermal_hottest_zone_and_battery_temp(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._supply(
                root, "BAT0", "Battery", capacity="80",
                status="Discharging", temp="315",
            )
            thermal = root / "thermal"
            for zone, zone_type, temp in (
                ("thermal_zone0", "acpitz", "45000"),
                ("thermal_zone1", "x86_pkg_temp", "72500"),
                ("thermal_zone2", "broken", "999000"),
                ("cooling_device0", "Fan", "90000"),
            ):
                path = thermal / zone
                path.mkdir(parents=True)
                (path / "type").write_text(zone_type + "\n", encoding="utf-8")
                (path / "temp").write_text(temp + "\n", encoding="utf-8")
            snapshot = native_host.read_power_status(str(root), str(thermal))
            self.assertEqual(
                snapshot["thermal"],
                {"celsius": 72.5, "source": "x86_pkg_temp"},
            )
            # Battery sensor alone (tenths of a degree) still reports.
            snapshot = native_host.read_power_status(
                str(root), str(root / "no-thermal")
            )
            self.assertEqual(
                snapshot["thermal"], {"celsius": 31.5, "source": "battery"}
            )


    def test_battery_tray_stays_visible_when_detection_is_unavailable(self):
        tray = TRAY.read_text(encoding="utf-8")
        self.assertIn('item.dataset.batteryState = "not-detected"', tray)
        self.assertIn('item.dataset.batteryState = "unavailable"', tray)
        self.assertIn('lastObservation = "unavailable"', tray)
        self.assertIn('lastObservation = stale ? "stale" : "current"', tray)
        self.assertIn("item.dataset.batteryObservation = lastObservation", tray)
        self.assertIn('icon.dataset.batteryLevel = "unknown"', tray)
        self.assertIn('label.textContent = "--"', tray)
        self.assertIn('"power.tray.notDetected.title"', tray)
        self.assertIn("item.hidden = false", tray)
        self.assertIn("lastSnapshot", tray)
        self.assertIn("lastSuccessAt", tray)
        self.assertIn('"power.tray.stale.title"', tray)
        power_i18n = POWER_I18N.read_text(encoding="utf-8")
        self.assertIn('"power.tray.notDetected.title": "Bateria não detectada"', power_i18n)
        self.assertIn('"power.tray.notDetected.title": "Battery not detected"', power_i18n)
        null_block = tray.split("if (value.battery === null)", 1)[1].split("return;", 1)[0]
        self.assertNotIn("item.hidden = true", null_block)
        self.assertNotIn("item.hidden = true", tray)

    def test_contract_adapter_tray_and_native_composition_are_separated(self):
        contract = CONTRACT.read_text(encoding="utf-8")
        adapter = ADAPTER.read_text(encoding="utf-8")
        tray = TRAY.read_text(encoding="utf-8")
        quick = QUICK.read_text(encoding="utf-8")
        shell = SHELL.read_text(encoding="utf-8")
        composition = COMPOSITION.read_text(encoding="utf-8")
        runtime = RUNTIME.read_text(encoding="utf-8")

        self.assertIn('ordax.power-status/1', contract)
        self.assertIn('/__ordax/native/power-status', adapter)
        self.assertIn("assertPowerStatusPort", tray)
        self.assertNotIn("data-quick-battery-percent", tray)
        self.assertNotIn("quickPercent", tray)
        self.assertNotIn('panel.addEventListener("ordax:quick-panel-open"', tray)
        self.assertIn("assertPowerStatusPort", quick)
        self.assertIn('panel.addEventListener("ordax:quick-panel-open"', quick)
        self.assertIn("lastSnapshot", quick)
        self.assertIn("lastSuccessAt", quick)
        self.assertIn('lastObservation = stale ? "stale" : "current"', quick)
        self.assertIn("panel.dataset.powerObservation = lastObservation", quick)
        self.assertIn('"unavailable"', quick)
        self.assertIn('"power.quick.stateStale"', quick)
        self.assertIn("assertSurfaceRenderLifecycle", tray)
        self.assertIn("assertSurfaceRenderLifecycle", quick)
        self.assertIn("data-battery-tray", shell)
        self.assertIn('data-quick-panel-toggle="battery"', shell)
        self.assertIn('data-quick-panel="battery"', shell)
        self.assertIn("data-quick-battery-percent", shell)
        self.assertIn("data-quick-battery-state", shell)
        self.assertIn("data-quick-battery-power", shell)
        self.assertIn(" hidden", shell)
        self.assertIn("createNativePowerStatus", composition)
        self.assertIn("mountBatteryTrayControls(root, powerStatus, surface)", composition)
        self.assertIn("mountBatteryQuickPanel(root, powerStatus, surface)", composition)
        self.assertIn('reportClientDiagnostic("battery-tray-status", error)', composition)
        self.assertIn('reportClientDiagnostic("battery-quick-panel", error)', composition)
        self.assertIn("batteryTrayControls?.destroy()", composition)
        self.assertIn("batteryQuickPanel?.destroy()", composition)
        self.assertIn('"power.status"', runtime)
        self.assertNotIn("/__ordax/native/", tray)
        self.assertNotIn("serial", tray.lower())
        self.assertNotIn("model", tray.lower())

    def test_capability_is_native_only_and_read_only(self):
        contract = json.loads(CAPABILITIES.read_text(encoding="utf-8"))
        capabilities = {entry["id"]: entry for entry in contract["capabilities"]}
        self.assertEqual(
            capabilities["power.status"]["security_boundary"],
            "read-only-power-supply-observability",
        )
        modes = {mode["id"]: mode for mode in contract["modes"]}
        self.assertIn("power.status", modes["usb"]["baseline_capabilities"])
        self.assertIn("power.status", modes["native-disk"]["baseline_capabilities"])
        for mode in ("web", "mobile", "desktop"):
            self.assertNotIn("power.status", modes[mode]["baseline_capabilities"])

    def test_host_power_status_endpoint_is_loopback_get_only(self):
        server = SERVER.read_text(encoding="utf-8")
        get_section = server.split("def do_GET", 1)[1].split("def do_POST", 1)[0]
        post_section = server.split("def do_POST", 1)[1]
        self.assertIn('POWER_STATUS_PATH = "/__ordax/native/power-status"', server)
        self.assertIn("read_power_status()", get_section)
        self.assertIn("POWER_STATUS_PATH", get_section)
        self.assertNotIn("if self.path == POWER_STATUS_PATH", post_section)


if __name__ == "__main__":
    unittest.main()
