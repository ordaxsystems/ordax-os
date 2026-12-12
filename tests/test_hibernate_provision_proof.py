#!/usr/bin/env python3
"""Behavioral proof of provision_swap_resume extracted from dev-init.

Runs the real shell function on the VM with stubbed block tools
(fallocate/mkswap/swapon/mount/blkid/df) and a fake /sys/power, so
sizing, ESP-sibling selection and resume arming are proven by
execution, not by source anchors. No PC, no root, no real swap.
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTUUID = "11111111-2222-3333-4444-555555555555"
GIB = 1024 ** 3


def provision_function() -> str:
    text = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text()
    match = re.search(r"^provision_swap_resume\(\) \{.*?^\}\n", text,
                      re.MULTILINE | re.DOTALL)
    assert match, "provision_swap_resume not found"
    return match.group(0)


class ProvisionProof(unittest.TestCase):
    def run_provision(self, *, mem_kib, existing_bytes, esp_label="ORDAX-ESP",
                      free_kib=64 * 1024 * 1024):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        state = root / "state"; state.mkdir()
        power = root / "power"; power.mkdir()
        (power / "state").write_text("freeze mem disk\n")
        (power / "resume").write_text("0:0\n")
        (power / "resume_offset").write_text("0\n")
        esp = root / "esp"; esp.mkdir()
        bindir = root / "bin"; bindir.mkdir()
        stubs = root / "stubs"; stubs.mkdir()
        log = root / "calls.log"; log.write_text("")
        swap = state / "swapfile"
        if existing_bytes:
            with swap.open("wb") as handle:
                handle.truncate(existing_bytes)
        (root / "swaps").write_text("Filename Type Size Used Priority\n")
        (root / "meminfo").write_text(f"MemTotal: {mem_kib} kB\n")

        def stub(name, body):
            path = stubs / name
            path.write_text("#!/bin/sh\n"
                            f"printf '%s\\n' \"{name} $*\" >>\"$CALL_LOG\"\n"
                            + body)
            path.chmod(0o755)

        stub("fallocate", 'truncate -s "$2" "$3"\n')
        stub("mkswap", "exit 0\n")
        stub("swapon", "exit 0\n")
        stub("mount", "exit 0\n")
        stub("umount", "exit 0\n")
        stub("sync", "exit 0\n")
        stub("findfs", "printf '/dev/sdz1\\n'\n")
        stub("df", f"printf 'Filesystem 1024-blocks Used Available Capacity Mounted\\n"
                   f"/dev/sdb2 999999999 1 {free_kib} 1%% /state\\n'\n")
        stub("blkid",
             'case "$1" in\n'
             f'  */sdb2) printf \'/dev/sdb2: LABEL="ORDAX" PARTUUID="{PARTUUID}"\\n\' ;;\n'
             f'  */sdb1) printf \'/dev/sdb1: LABEL="{esp_label}"\\n\' ;;\n'
             '  *) exit 1 ;;\n'
             'esac\n')
        devdir = root / "dev"; devdir.mkdir()
        (devdir / "sdb1").write_text("")
        (devdir / "sdb2").write_text("")
        offset = bindir / "ordax-swap-offset"
        offset.write_text("#!/bin/sh\nprintf '12345\\n'\n")
        offset.chmod(0o755)

        script = root / "run.sh"
        script.write_text(
            "say() { printf 'SAY %s\\n' \"$*\"; }\n"
            "say_err() { printf 'ERR %s\\n' \"$*\" >&2; }\n"
            "boot_timing_mark() { :; }\n"
            + provision_function()
            + "\nprovision_swap_resume\n")
        env = dict(
            os.environ,
            PATH=f"{stubs}:/usr/bin:/bin",
            CALL_LOG=str(log),
            STATE_DIR=str(state),
            BIN_DIR=str(bindir),
            ORDAX_POWER_DIR=str(power),
            ORDAX_SWAP_FILE=str(swap),
            ORDAX_PROC_SWAPS=str(root / "swaps"),
            ORDAX_MEMINFO=str(root / "meminfo"),
            ORDAX_SWAP_DEVICE_MAJMIN="8:18",
            ORDAX_SWAP_DEVICE_NAME="sdb2",
            ORDAX_SWAP_ESP_MOUNT=str(esp),
            ORDAX_SWAP_DEV_DIR=str(root / "dev"),
        )
        result = subprocess.run(["/bin/sh", str(script)], env=env,
                                capture_output=True, text=True, timeout=60)
        return root, swap, power, esp, log.read_text(), result

    def test_undersized_existing_swapfile_grows_to_half_ram(self):
        # 16 GiB RAM, 1 GiB existing: the old code reused it forever.
        root, swap, power, esp, calls, result = self.run_provision(
            mem_kib=16 * 1024 * 1024, existing_bytes=GIB)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"fallocate -l {8 * GIB}", calls)
        self.assertEqual(swap.stat().st_size, 8 * GIB)
        self.assertIn("swapon", calls)
        # ESP is the sibling /dev/sdb1; findfs (wrong stick) unused.
        self.assertIn("mount -t vfat", calls)
        self.assertIn("/dev/sdb1", calls.replace(str(root), ""))
        self.assertNotIn("findfs", calls)
        self.assertNotIn("sdz1", calls)
        record = (esp / "ordax-resume.tsv").read_text()
        self.assertIn(f"partuuid={PARTUUID}", record)
        self.assertIn("offset=12345", record)
        self.assertIn(f"size_bytes={8 * GIB}", record)
        self.assertEqual((power / "resume_offset").read_text(), "12345\n")
        self.assertEqual((power / "resume").read_text(), "8:18\n")

    def test_sized_existing_swapfile_is_reused_and_holes_filled(self):
        root, swap, power, esp, calls, result = self.run_provision(
            mem_kib=2 * 1024 * 1024, existing_bytes=GIB)
        self.assertEqual(result.returncode, 0, result.stderr)
        # fallocate at the existing size fills holes; no recreation.
        self.assertIn(f"fallocate -l {GIB} {swap}", calls)
        self.assertNotIn(".tmp.", calls)
        self.assertEqual((power / "resume").read_text(), "8:18\n")

    def test_wrong_sibling_label_never_arms_resume(self):
        root, swap, power, esp, calls, result = self.run_provision(
            mem_kib=2 * 1024 * 1024, existing_bytes=GIB,
            esp_label="SOMETHING-ELSE")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("swapon", calls)  # swap still usable for paging
        self.assertFalse((esp / "ordax-resume.tsv").exists())
        self.assertEqual((power / "resume").read_text(), "0:0\n")
        self.assertIn("metadados de resume nao gravados", result.stderr)


if __name__ == "__main__":
    unittest.main()
