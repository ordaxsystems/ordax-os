from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/initramfs/root/init").read_text(encoding="utf-8")


class InitramfsRecoveryContractTests(unittest.TestCase):
    def test_ext4_recovery_mount_is_read_only_without_journal_replay(self):
        start = INIT.index("enter_recovery() {")
        end = INIT.index("\n}\n", start)
        recovery = INIT[start:end]

        self.assertIn(
            'mount -t ext4 -o ro,noload "$ORDAX_DEVICE" /ordax',
            recovery,
        )
        self.assertNotIn("-o rw", recovery)

    def test_recovery_paths_never_repair(self):
        for name in ("rescue() {", "enter_recovery() {"):
            start = INIT.index(name)
            self.assertNotIn("/sbin/e2fsck", INIT[start:INIT.index("\n}\n", start)])
        self.assertIn('case "$ORDAX_ROOT_PROBE_FAILED:$RECOVERY_MODE$GUIDED_RECOVERY_MODE" in', INIT)
        self.assertLess(INIT.index('enter_recovery "modo de recuperacao solicitado"'),
                        INIT.index("1) repair_owner_filesystem ;;"))
        self.assertLess(INIT.index("1) repair_owner_filesystem ;;"),
                        INIT.index('mount -t ext4 -o rw,errors=remount-ro "$ORDAX_DEVICE"'))

    def repair(self, preen, full, probe_failed=0):
        start = INIT.index("repair_owner_filesystem() {")
        function = INIT[start:INIT.index("\n}\n", start) + 3]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tool = root / "e2fsck"
            tool.write_text(f'#!/bin/sh\necho "$1 $2" >>{root}/calls\n'
                            f'[ "$1" = -p ] && exit {preen}\nexit {full}\n')
            tool.chmod(0o755)
            script = (
                "set -eu\nsay() { echo \"$*\"; }\nsplash_stage() { echo \"stage $1\"; }\n"
                "rescue() { echo RESCUE; exit 9; }\nenter_recovery() { echo RECOVERY; exit 8; }\n"
                f"ORDAX_DEVICE=/dev/x ORDAX_ROOT_PROBE_FAILED={probe_failed} E2FSCK_LOG={root}/log\n"
                + function.replace("/sbin/e2fsck", str(tool))
                + "repair_owner_filesystem\necho CONTINUE\n")
            result = subprocess.run(["sh", "-c", script], text=True, capture_output=True)
            return result.stdout, (root / "calls").read_text().splitlines()

    def test_owner_boot_repairs_and_continues(self):
        output, calls = self.repair(0, 9)
        self.assertEqual(output, "CONTINUE\n")
        self.assertEqual(len(calls), 1)
        self.assertIn("CONTINUE", self.repair(1, 9)[0])
        output, calls = self.repair(4, 1)
        self.assertIn("stage repairing", output)
        self.assertIn("CONTINUE", output)
        self.assertEqual(calls[1], "-f -y")

    def test_failed_repair_stays_read_only(self):
        self.assertIn("RECOVERY", self.repair(4, 4)[0])
        output = self.repair(4, 8, probe_failed=1)[0]
        self.assertIn("RESCUE", output)
        self.assertNotIn("CONTINUE", output)


if __name__ == "__main__":
    unittest.main()
