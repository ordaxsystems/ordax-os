"""Behavioral contract for the PCI GPU gate in the optional
hardware sweep (F2353/P3).

The audit (f2333 §2-P3) measured the optional module sweep at
+2.21s of the boot and named the three PCI GPU drivers in it --
amdgpu, radeon, nouveau, the hardware matrix's
amd-nvidia-gpu-basic family -- as the one gated exception to the
blind sweep: a PCI display adapter is soldered, present at birth
or never, so probing its drivers with none present is pure cost.
The rest of the list must stay blind: a USB/hotplug device plugged
in later only binds if its driver is already loaded (no udev
uevent helper exists), so btusb/uvcvideo/the HID family keep
today's unconditional load.

The gate has the network coldplug's shape (ordax-network): a PCI
display-class (0x03xxxx) device with no driver bound and a
modalias to match against opens it. These tests extract the REAL
functions from ordax-dev-init and run them under /bin/sh with a
fabricated sysfs and a logging modprobe stub. They pin: the sweep
never loads a display driver under the running Surface (only
ordax.nouveau=1 asks for one), the other fifteen entries load in
order, and the leg's form -- the literal list, its mirror with the
stable init, the trailing timing stamp -- is unchanged.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV_INIT = ROOT / "bootstrap/dev-base/ordax-dev-init"
STABLE_INIT = ROOT / "bootstrap/stable-base/ordax-stable-init"

EXTRACTED = (
    "pci_display_gpu_present",
    "load_optional_module",
    "nouveau_requested",
    "initialize_optional_hardware",
)

FULL_LIST = (
    "snd_hda_intel snd_usb_audio btusb uvcvideo amdgpu radeon "
    "nouveau joydev xpad hid_playstation hid_nintendo hid_steam "
    "hid_sony hid_microsoft hidp uinput uhid"
).split()
GPU_MODULES = ["amdgpu", "radeon", "nouveau"]
BLIND_LIST = [name for name in FULL_LIST if name not in GPU_MODULES]
# Too late to take the screen: the cards got their driver before the splash
# (tests/test_display_drivers.py, tests/test_nvidia_display.py). Only an
# explicit ordax.nouveau=1 still loads one here.
REQUESTED_LIST = [name for name in FULL_LIST if name not in ("amdgpu", "radeon")]


def shell_function(path: Path, name: str) -> str:
    text = path.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start)
    return text[start:end + 3]


class PciGpuGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.sys_root = base / "sys"
        self.devices = self.sys_root / "bus/pci/devices"
        self.devices.mkdir(parents=True)
        self.seq = base / "sequence.log"
        self.stamps = base / "stamps.log"
        self.modprobe_stub = base / "modprobe-stub"
        self.modprobe_stub.write_text(
            "#!/bin/sh\n"
            'printf \'modprobe:%s\\n\' "$1" >>"$SEQ"\n'
            'sleep "${MODPROBE_STUB_SLEEP:-0}"\n'
            "exit 0\n"
        )
        self.modprobe_stub.chmod(0o755)
        bodies = "\n".join(shell_function(DEV_INIT, name) for name in EXTRACTED)
        self.prelude = (
            f'PCI_SYS_ROOT="{self.sys_root}"\n'
            f'MODPROBE_BIN="{self.modprobe_stub}"\n'
            f'CMDLINE_FILE="{base / "cmdline"}"\n'
            "boot_timing_mark() {\n"
            '    printf \'%s\\n\' "$1" >>"$STAMPS"\n'
            "}\n"
            # In-process bb stand-in (same idiom as the deferred
            # hardware suite): drop the `timeout -k 1 3` prefix
            # load_optional_module asks for, run the rest.
            "bb() {\n"
            "    shift; shift; shift; shift\n"
            '    "$@"\n'
            "}\n"
            f"{bodies}\n"
        )

    def add_pci_device(self, name: str, device_class: str | None,
                       modalias: str | None, bound: bool = False) -> Path:
        device = self.devices / name
        device.mkdir()
        if device_class is not None:
            (device / "class").write_text(device_class + "\n")
        if modalias is not None:
            (device / "modalias").write_text(modalias + "\n")
        if bound:
            (device / "driver").mkdir()
        return device

    def run_sh(self, body: str, extra_env: dict | None = None,
               ) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env.update({"SEQ": str(self.seq), "STAMPS": str(self.stamps)})
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["/bin/sh", "-c", self.prelude + body],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=60,
        )

    def calls(self) -> list[str]:
        if not self.seq.exists():
            return []
        return [
            line.removeprefix("modprobe:")
            for line in self.seq.read_text().splitlines()
        ]

    def run_sweep(self, extra_env: dict | None = None) -> list[str]:
        result = self.run_sh("initialize_optional_hardware\n", extra_env)
        self.assertEqual(result.returncode, 0, result.stderr)
        # The leg's form is unchanged in both gate states: it
        # returns 0 and stamps exactly once, with the same name.
        self.assertEqual(
            self.stamps.read_text().splitlines(),
            ["optional_hardware_init"],
        )
        return self.calls()

    def test_amd_display_gpu_is_never_loaded_under_the_surface(self):
        self.add_pci_device(
            "0000:01:00.0", "0x030000",
            "pci:v00001002d000067DFsv00001043sd000005CDbc03sc00i00",
        )
        self.assertEqual(self.run_sweep(), BLIND_LIST)

    def test_nvidia_keeps_simpledrm_unless_nouveau_is_requested(self):
        self.add_pci_device(
            "0000:01:00.0", "0x030200",
            "pci:v000010DEd00001C82sv00001043sd000005CDbc03sc02i00",
        )
        # The 3D-controller subclass (0x0302xx) is display class
        # too: discrete NVIDIA parts report it, not VGA.
        self.assertEqual(self.run_sweep(), BLIND_LIST)
        self.seq.unlink()
        self.stamps.unlink()
        cmdline = Path(self._tmp.name) / "cmdline"
        cmdline.write_text("quiet ordax.nouveau=1\n", encoding="utf-8")
        self.assertEqual(self.run_sweep(), REQUESTED_LIST)

    def test_no_pci_devices_skips_gpus_keeps_blind_sweep(self):
        calls = self.run_sweep()
        # Exactly the three GPU modules are skipped; the other
        # fifteen entries -- the USB/hotplug families btusb,
        # uvcvideo, xpad and the HID set -- keep today's blind
        # load, in order: a device plugged in later still binds.
        self.assertEqual(calls, BLIND_LIST)
        for name in ("btusb", "uvcvideo", "xpad", "uhid"):
            self.assertIn(name, calls)

    def test_bound_display_driver_skips_gpus(self):
        self.add_pci_device(
            "0000:00:02.0", "0x030000",
            "pci:v00008086d00005916sv00001043sd000005CDbc03sc00i00",
            bound=True,
        )
        # A display adapter whose driver is already bound (the
        # target notebook's iGPU once KMS is up) asks for nothing:
        # the gate stays closed.
        self.assertEqual(self.run_sweep(), BLIND_LIST)

    def test_display_device_without_modalias_skips_gpus(self):
        self.add_pci_device("0000:01:00.0", "0x030000", None)
        # No modalias: nothing can be matched against the device,
        # the network coldplug's same requirement.
        self.assertEqual(self.run_sweep(), BLIND_LIST)

    def test_non_display_pci_device_does_not_open_gate(self):
        self.add_pci_device(
            "0000:03:00.0", "0x020000",
            "pci:v00008086d000015B8sv00001043sd000005CDbc02sc00i00",
        )
        self.assertEqual(self.run_sweep(), BLIND_LIST)

    def test_gate_probe_verdicts(self):
        result = self.run_sh(
            "pci_display_gpu_present\nprintf 'rc=%s\\n' \"$?\"\n")
        self.assertIn("rc=1", result.stdout)
        self.add_pci_device(
            "0000:01:00.0", "0x030000",
            "pci:v00001002d000067DFsv00001043sd000005CDbc03sc00i00",
        )
        result = self.run_sh(
            "pci_display_gpu_present\nprintf 'rc=%s\\n' \"$?\"\n")
        self.assertIn("rc=0", result.stdout)


class PciGpuGateSourceTest(unittest.TestCase):
    def test_gate_form_in_source(self):
        dev_init = DEV_INIT.read_text()
        self.assertIn("pci_display_gpu_present() {", dev_init)
        self.assertIn("PCI_SYS_ROOT=${ORDAX_PCI_SYS_ROOT:-/sys}", dev_init)
        body = shell_function(DEV_INIT, "initialize_optional_hardware")
        # The probe is consulted once, before the sweep.
        self.assertLess(
            body.index("if pci_display_gpu_present; then"),
            body.index("for module in"),
        )
        # The case branch names exactly the three GPU modules.
        self.assertIn("amdgpu|radeon|nouveau)", body)
        # The literal list is unchanged and still mirrors the
        # stable init's list (the games contract's pin, checked
        # from this side too): the gate changes the attempt
        # condition of three entries, never the list.
        def module_list(text: str) -> list[str]:
            for match in re.finditer(r"for module in ([a-z0-9_ ]+); do", text):
                mods = match.group(1).split()
                if "xpad" in mods:
                    return mods
            self.fail("optional hardware module list not found")
        self.assertEqual(module_list(dev_init), FULL_LIST)
        self.assertEqual(
            module_list(dev_init),
            module_list(STABLE_INIT.read_text()),
        )
        # The stamp still closes the leg, after the sweep.
        self.assertLess(
            body.index('load_optional_module "$module"'),
            body.index("boot_timing_mark optional_hardware_init"),
        )


if __name__ == "__main__":
    unittest.main()
