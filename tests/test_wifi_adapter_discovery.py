"""A plugged USB Wi-Fi adapter must show networks on every boot.

Owner report (26/12): the same drivers listed networks on one boot and none
on the next one.
"""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "native_network_management_harness",
    ROOT / "tests" / "test_native_network_management.py",
)
harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harness)


def tool(path, body):
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o700)
    return str(path)


@unittest.skipUnless(harness.NATIVE_HOST_AVAILABLE, "requires POSIX fcntl")
class WifiAdapterDiscoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.net = self.root / "net"
        self.usb = self.root / "usb"
        self.net.mkdir()
        self.usb.mkdir()
        self.log = self.root / "calls"
        self.log.write_text("")

    def radio(self, name, bus):
        device = self.root / "devices" / bus / name
        device.mkdir(parents=True)
        (self.net / name / "wireless").mkdir(parents=True)
        (self.net / name / "device").symlink_to(device)

    def port(self, root_port, connect_type):
        port = self.usb / root_port / "port"
        port.mkdir(parents=True)
        (port / "connect_type").write_text(connect_type + "\n")

    def run_broker(self, body, **variables):
        script = harness._broker_script(
            self.root, body, SYSFS_NET=str(self.net), SYSFS_USB=str(self.usb),
            **variables)
        result = subprocess.run(["/bin/sh", "-euc", script], text=True,
                                capture_output=True, timeout=30, env={**os.environ})
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def scanner(self, hearing):
        return tool(self.root / "iw", f'echo "$*" >>{self.log}\n'
                    f'[ "$*" = "dev {hearing} scan" ] && '
                    'printf "BSS aa:aa:aa:aa:aa:01(on x)\\n\\tSSID: Casa\\n"\nexit 0\n')

    def test_plugged_adapter_wins_whatever_name_it_got(self):
        self.radio("wlan0", "pci0000:00")
        self.radio("wlan1", "pci0000:00/usb1")
        self.assertEqual(self.run_broker("find_wifi_interface\n").stdout.strip(), "wlan1")

    def two_usb_radios(self):
        # The owner's notebook: soldered RTL8723BU, dongle behind a hub.
        self.radio("wlan0", "pci0000:00/usb1/1-7")
        self.radio("wlan1", "pci0000:00/usb1/1-2/1-2.1")
        self.port("1-7", "hardwired")
        self.port("1-2", "hotplug")

    def test_soldered_usb_radio_loses_to_the_plugged_one(self):
        self.two_usb_radios()
        self.assertEqual(self.run_broker("find_wifi_interface\n").stdout.strip(), "wlan1")

    def test_radio_that_cannot_join_gives_way(self):
        self.two_usb_radios()
        self.assertEqual(self.run_broker(
            "HEARING_WIFI=wlan1\nREFUSED_WIFI=wlan1\nfind_wifi_interface\n").stdout.strip(), "wlan0")

    def test_supplicant_stuck_for_a_minute_moves_to_the_other_radio(self):
        self.two_usb_radios()
        (self.root / "wpa.conf").write_text("network={\n}\n")
        result = self.run_broker(
            "ensure_radio_ready() { :; }\nwpa_ping() { [ \"$1\" = wlan1 ]; }\n"
            "wpa_status() { echo wpa_state=SCANNING; }\nnudge_wpa() { :; }\n"
            "stop_wifi() { echo \"stop $1\"; }\nrestore_saved_network() { echo \"join $1\"; }\n"
            "for n in 1 2 3 4 5; do restore_saved_network_if_needed || true; done\n")
        self.assertEqual(result.stdout.split("\n")[:2], ["stop wlan1", "join wlan0"])

    def test_scan_moves_to_the_radio_that_hears_networks_and_stays(self):
        self.radio("wlan0", "pci0000:00")
        self.radio("wlan1", "pci0000:00/usb1")
        result = self.run_broker(
            'scan_radios wlan1; echo "$SCAN_WIFI"; find_wifi_interface; cat "$SCAN_RAW"\n',
            IW_BIN=self.scanner("wlan0"))
        self.assertEqual(result.stdout.splitlines()[:2], ["wlan0", "wlan0"])
        self.assertIn("SSID: Casa", result.stdout)

    def test_scan_with_a_single_silent_radio_still_succeeds_empty(self):
        self.radio("wlan0", "pci0000:00")
        result = self.run_broker('scan_radios wlan0; echo "ok $SCAN_WIFI"\n',
                                 IW_BIN=self.scanner("none"))
        self.assertIn("ok wlan0", result.stdout)

    def test_adapter_present_before_its_driver_is_loaded_on_demand(self):
        interface = self.usb / "1-2:1.0"
        interface.mkdir()
        (interface / "modalias").write_text("usb:v0BDApC811d0200dc00dsc00dp00icFFiscFFipFFin00\n")
        modprobe = tool(self.root / "modprobe", f'echo "$1" >>{self.log}\n'
                        f'mkdir -p {self.net}/wlan0/wireless\n')
        result = self.run_broker("ensure_wifi_adapter 0 && echo radio\n", MODPROBE_BIN=modprobe)
        self.assertIn("radio", result.stdout)
        self.assertIn("usb:v0BDApC811", self.log.read_text())

    def test_adapter_posing_as_a_driver_cdrom_is_switched(self):
        device = self.usb / "1-2"
        (device / "1-2:1.0/host6/target6:0:0/6:0:0:0/block/sr0").mkdir(parents=True)
        (device / "idVendor").write_text("0bda\n")
        (device / "idProduct").write_text("1a2b\n")
        eject = tool(self.root / "eject", f'echo "eject $*" >>{self.log}\n')
        self.run_broker("ensure_wifi_adapter 0 || true\n", EJECT_BIN=eject)
        self.assertIn("eject /dev/sr0", self.log.read_text())

    def test_a_real_optical_drive_is_never_ejected(self):
        device = self.usb / "1-2"
        (device / "1-2:1.0/host6/target6:0:0/6:0:0:0/block/sr0").mkdir(parents=True)
        (device / "idVendor").write_text("0e8d\n")
        (device / "idProduct").write_text("1887\n")
        eject = tool(self.root / "eject", f'echo "eject $*" >>{self.log}\n')
        self.run_broker("ensure_wifi_adapter 0 || true\n", EJECT_BIN=eject)
        self.assertEqual(self.log.read_text(), "")

    def test_adapter_without_driver_is_named_once(self):
        interface = self.usb / "1-2:1.0"
        interface.mkdir()
        (interface / "modalias").write_text("usb:v148Fp7601d0000dc00dsc00dp00icFFiscFFipFFin00\n")
        result = self.run_broker("wake_wifi_adapters; wake_wifi_adapters\n", MODPROBE_BIN="/bin/false")
        self.assertEqual(result.stderr.count("usb-without-driver"), 1)


if __name__ == "__main__":
    unittest.main()
