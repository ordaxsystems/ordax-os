#!/usr/bin/env python3
"""Regressions for the minimal ESP/recovery contract."""

import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
ESP = ROOT / "boot" / "esp"
SOURCE = json.loads((ESP / "source.json").read_text(encoding="utf-8"))
INIT = (ROOT / "bootstrap" / "initramfs" / "root" / "init").read_text(encoding="utf-8")
RECOVERY = (ROOT / "bootstrap" / "recovery" / "entrypoint").read_text(encoding="utf-8")


class ESPContractTest(unittest.TestCase):
    def test_bootloader_source_is_pinned_to_verified_upstream_tag(self):
        boot = SOURCE["bootloader"]
        self.assertEqual(boot["project"], "systemd-boot")
        self.assertEqual(boot["version"], "261.2")
        self.assertEqual(boot["tag"], "v261.2")
        self.assertEqual(boot["tag_object_sha"], "d5e8f63a205ef22cb7e43a5ff2cc79556340ead0")
        self.assertEqual(boot["source_commit"], "4925d9f07fc697efccd98a93046ff535b8832445")
        self.assertTrue(boot["upstream_tag_signature_verified"])
        self.assertFalse(SOURCE["build"]["physical_artifact_authorized"])

    def test_esp_layout_is_minimal(self):
        self.assertEqual(
            SOURCE["target_layout"],
            [
                "EFI/BOOT/BOOTX64.EFI",
                "loader/loader.conf",
                "loader/entries/ordax.conf",
                "loader/entries/ordax-recovery.conf",
                "ordax/vmlinuz",
                "ordax/initrd.gz",
            ],
        )
        joined = "\n".join(SOURCE["target_layout"]).lower()
        for forbidden in ("developer", "maintenance", "installer"):
            self.assertNotIn(forbidden, joined)

    def test_loader_files_match_pinned_hashes(self):
        cfg = SOURCE["configuration"]
        pairs = (
            ("loader_conf", "loader_conf_sha256"),
            ("normal_entry", "normal_entry_sha256"),
            ("recovery_entry", "recovery_entry_sha256"),
        )
        for path_key, hash_key in pairs:
            path = ROOT / cfg[path_key]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), cfg[hash_key])

    def test_recovery_is_explicit_and_read_only(self):
        self.assertIn("ordax.mode=recovery", INIT)
        self.assertIn('mount -t ext4 -o ro,noload "$ORDAX_DEVICE" /ordax', INIT)
        self.assertIn("/ordax/bootstrap/recovery/entrypoint", INIT)
        # The recovery shell announces the read-only mount in pt-BR, the
        # same language as the rest of the recovery entrypoint.
        self.assertIn(
            "A particao ORDAX esta montada somente leitura em /ordax.", RECOVERY
        )
        # Recovery is always verbose, never the quiet splash.
        self.assertIn("ORDAX_BOOT_VERBOSE=1", RECOVERY)
        self.assertIn("abrindo recuperacao somente leitura", INIT)
        self.assertIn("recuperacao local (sem reparo automatico", INIT)
        self.assertIn(
            "Sem rede, acesso remoto ou alteracao automatica neste modo.",
            RECOVERY,
        )
        # Automatic recovery (network hardware, pull, run) exists only for
        # the explicit Owner/Development USB profile with the manual tools
        # actually installed; Stable/MVP recovery never starts networking,
        # updates or disk mutation automatically.
        self.assertIn(
            '[ "${ORDAX_DISTRIBUTION_PROFILE:-}" = "owner-development" ]', RECOVERY
        )
        self.assertIn('[ "${ORDAX_PRODUCT_MODE:-}" = "usb" ]', RECOVERY)
        self.assertIn("[ -x /usr/local/bin/ordax-pull ]", RECOVERY)
        self.assertIn("[ -x /usr/local/bin/ordax-run ]", RECOVERY)
        gate = 'if [ "$OWNER_DEV_MANUAL_TOOLS" -eq 1 ]; then'
        self.assertIn(gate, RECOVERY)
        before_gate, gated = RECOVERY.split(gate, 1)
        gated_block, after_gate = gated.split("\nfi\n", 1)
        # Inside the gate each automatic step is fail-soft: a failure is
        # announced and recovery falls through to the maintenance shell.
        for step in (
            "ordax-network --init-hardware",
            "ordax-pull ||",
            "ordax-run ||",
        ):
            self.assertIn(step, gated_block)
        self.assertIn("|| \\\n", gated_block)
        # Outside the gate, recovery must never execute acquisition,
        # networking or write operations.
        outside_gate = "\n".join(
            line.strip()
            for line in (before_gate + after_gate).splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "echo "))
        )
        for forbidden in (
            "ordax-network", "ordax-pull", "ordax-run", "curl", "wget",
            "udhcpc", "git", "mount", "umount", "dd", "mkfs", "wipefs",
        ):
            self.assertNotRegex(
                outside_gate,
                r"(?m)^(?:exec\s+)?(?:/usr/local/bin/)?"+forbidden+r"(?:\s|$)",
            )
        # PID 1 respawns the maintenance shell forever instead of exiting
        # into a kernel panic.
        self.assertIn("while true; do", after_gate)
        self.assertIn("setsid -c sh </dev/console", after_gate)

    def test_recovery_loader_titles_are_pt_br(self):
        titles = {
            "boot/esp/loader/entries/ordax-recovery.conf":
                "title OrdaX - Recuperacao",
            "boot/native/loader/ordax-native-recovery.conf.in":
                "title OrdaX Native - Recuperacao",
            "boot/portable-v2/loader/entries/ordax-portable-recovery.conf":
                "title OrdaX Portable v2 - Recuperacao",
        }
        for relative, title in titles.items():
            text = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn(title, text)
            self.assertIn("ordax.mode=recovery", text)
        for relative in (
            "tools/owner-usb-dev-image/build.py",
            "bootstrap/base-update/promote.py",
        ):
            self.assertIn("Recuperacao", (ROOT / relative).read_text(encoding="utf-8"))

    def test_only_normal_and_recovery_loader_entries_exist(self):
        entries = ESP / "loader" / "entries"
        names = sorted(path.name for path in entries.glob("*.conf"))
        self.assertEqual(names, ["ordax-recovery.conf", "ordax.conf"])
        self.assertIn("ordax.mode=normal", (entries / "ordax.conf").read_text(encoding="utf-8"))
        self.assertIn("ordax.mode=recovery", (entries / "ordax-recovery.conf").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
