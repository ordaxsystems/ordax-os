from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

from system.surface.runtime import secure_boot_status as sb

ROOT = Path(__file__).resolve().parents[1]


def efivar_bytes(payload: bytes, attributes: int = 0x06) -> bytes:
    """efivarfs layout: 4-byte little-endian attributes + payload."""
    return struct.pack("<I", attributes) + payload


class SecureBootStatusTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.efivars = Path(self._tmp.name)

    def write_var(self, name: str, payload: bytes) -> Path:
        path = self.efivars / name
        path.write_bytes(efivar_bytes(payload))
        return path

    def write_both(self, secure_boot: int, setup_mode: int) -> None:
        self.write_var(sb.SECURE_BOOT_VARIABLE, bytes([secure_boot]))
        self.write_var(sb.SETUP_MODE_VARIABLE, bytes([setup_mode]))

    def assert_fail_soft(self, result):
        self.assertEqual(result["schema"], "ordax.secure-boot-status/1")
        self.assertIn(result["status"], {"enabled", "disabled", "unknown"})
        self.assertIs(result["blocksBoot"], False)
        self.assertIs(result["failSoft"], True)
        self.assertIn("nunca bloqueia", result["guidancePtBr"])
        self.assertIn("não é assinada", result["guidancePtBr"])

    def test_shim_and_mok_presence_reported_read_only(self):
        self.write_both(1, 0)
        result = sb.secure_boot_status(self.efivars)
        self.assertIs(result["shimPresent"], False)
        self.assertIs(result["mokListPresent"], False)
        self.write_var(sb.SHIM_VERSION_VARIABLE, b"16.1\x00")
        self.write_var(sb.MOK_LIST_RT_VARIABLE, b"\x00" * 32)
        result = sb.secure_boot_status(self.efivars)
        self.assertIs(result["shimPresent"], True)
        self.assertIs(result["mokListPresent"], True)
        self.assert_fail_soft(result)

    def test_enabled_when_secure_boot_on_and_not_setup_mode(self):
        self.write_both(1, 0)
        result = sb.secure_boot_status(self.efivars)
        self.assertEqual(result["status"], "enabled")
        self.assertIs(result["secureBoot"], True)
        self.assertIs(result["setupMode"], False)
        self.assertEqual(result["reason"], "secure-boot-enforcing")
        self.assertIn("desative o Secure Boot", result["guidancePtBr"])
        self.assertIn("MOK", result["guidancePtBr"])
        self.assert_fail_soft(result)

    def test_enabled_even_when_setup_mode_variable_is_missing(self):
        self.write_var(sb.SECURE_BOOT_VARIABLE, b"\x01")
        result = sb.secure_boot_status(self.efivars)
        self.assertEqual(result["status"], "enabled")
        self.assertIsNone(result["setupMode"])
        self.assert_fail_soft(result)

    def test_disabled_when_secure_boot_off(self):
        self.write_both(0, 0)
        result = sb.secure_boot_status(self.efivars)
        self.assertEqual(result["status"], "disabled")
        self.assertIs(result["secureBoot"], False)
        self.assertEqual(result["reason"], "secure-boot-off")
        self.assertIn("Nenhuma ação é necessária", result["guidancePtBr"])
        self.assert_fail_soft(result)

    def test_setup_mode_is_not_enforcing_even_with_secure_boot_on(self):
        self.write_both(1, 1)
        result = sb.secure_boot_status(self.efivars)
        self.assertEqual(result["status"], "disabled")
        self.assertIs(result["secureBoot"], True)
        self.assertIs(result["setupMode"], True)
        self.assertEqual(result["reason"], "setup-mode")
        self.assertIn("Setup Mode", result["guidancePtBr"])
        self.assertIn("não enrole chaves de terceiros", result["guidancePtBr"])
        self.assert_fail_soft(result)

    def test_unknown_when_efivars_root_does_not_exist(self):
        result = sb.secure_boot_status(self.efivars / "no-such-dir")
        self.assertEqual(result["status"], "unknown")
        self.assertIsNone(result["secureBoot"])
        self.assertIsNone(result["setupMode"])
        self.assertEqual(result["reason"], "variable-missing")
        self.assertIn("Não foi possível confirmar", result["guidancePtBr"])
        self.assertIn("desative o Secure Boot", result["guidancePtBr"])
        self.assert_fail_soft(result)

    def test_unknown_on_malformed_variables(self):
        cases = {
            "empty": b"",
            "header-only": efivar_bytes(b""),
            "oversized-payload": efivar_bytes(b"\x01\x00"),
            "invalid-value": efivar_bytes(b"\x02"),
        }
        for label, raw in cases.items():
            with self.subTest(label=label):
                (self.efivars / sb.SECURE_BOOT_VARIABLE).write_bytes(raw)
                result = sb.secure_boot_status(self.efivars)
                self.assertEqual(result["status"], "unknown")
                self.assertIsNone(result["secureBoot"])
                self.assertEqual(result["reason"], "variable-malformed")
                self.assert_fail_soft(result)

    def test_unknown_when_variable_path_is_a_directory(self):
        (self.efivars / sb.SECURE_BOOT_VARIABLE).mkdir()
        result = sb.secure_boot_status(self.efivars)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["reason"], "variable-unreadable")
        self.assert_fail_soft(result)

    def test_explicit_paths_override_root(self):
        self.write_both(0, 0)
        elsewhere = self.write_var("custom-secure-boot", b"\x01")
        result = sb.secure_boot_status(
            self.efivars, secure_boot_path=elsewhere,
        )
        self.assertEqual(result["status"], "enabled")
        # String paths are accepted too.
        result = sb.secure_boot_status(str(self.efivars))
        self.assertEqual(result["status"], "disabled")

    def test_variable_names_use_efi_global_variable_guid(self):
        guid = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
        self.assertEqual(sb.SECURE_BOOT_VARIABLE, f"SecureBoot-{guid}")
        self.assertEqual(sb.SETUP_MODE_VARIABLE, f"SetupMode-{guid}")
        self.assertEqual(
            sb.DEFAULT_EFIVARS_ROOT, Path("/sys/firmware/efi/efivars"),
        )

    def test_cli_reports_unknown_and_still_exits_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sb.main(["--efivars-root", str(self.efivars / "absent")])
        self.assertEqual(code, 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report["status"], "unknown")
        self.assertIs(report["blocksBoot"], False)

    def test_docs_and_matrix_do_not_claim_secure_boot(self):
        doc = (ROOT / "docs/USB-DEV-IMAGE.md").read_text(encoding="utf-8")
        self.assertIn("## Secure Boot", doc)
        self.assertIn("not signed for Secure Boot", doc)
        self.assertIn("shim", doc)
        self.assertIn("MOK", doc)
        self.assertIn("never blocks boot", doc)
        self.assertIn("secure_boot_status.py", doc)

        matrix = json.loads(
            (ROOT / "docs/contracts/hardware-support-matrix.json")
            .read_text(encoding="utf-8")
        )
        self.assertIn(
            "secure-boot",
            matrix["target_notebook_evidence"]["does_not_prove"],
        )
        entry = next(
            item for item in matrix["not_claimed_for_mvp"]
            if item["id"] == "secure-boot"
        )
        self.assertIn("not Secure Boot signed", entry["reason"])
        self.assertEqual(entry["physical_status"], "pending")


if __name__ == "__main__":
    unittest.main()
