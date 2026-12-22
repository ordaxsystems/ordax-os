import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "tools" / "app-sdk" / "export.py"

spec = importlib.util.spec_from_file_location("app_sdk_export", EXPORT)
export = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(export)


def entry(name="a", schema="ordax.a/1", path="system/contracts/a.mjs", major=1,
          constant="A_SCHEMA"):
    return {"name": name, "schema": schema, "path": path, "major": major,
            "constant": constant}


class ExportTableTests(unittest.TestCase):
    def test_current_table_is_valid(self):
        export.validate_contract_table(export.CONTRACTS)

    def test_duplicate_name_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "duplicate contract name"):
            export.validate_contract_table([entry(), entry(schema="ordax.b/1",
                                                           path="system/contracts/b.mjs")])

    def test_duplicate_schema_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "duplicate contract schema"):
            export.validate_contract_table([entry(), entry(name="b",
                                                           path="system/contracts/b.mjs",
                                                           constant="B_SCHEMA")])

    def test_shared_path_with_distinct_constants_is_valid(self):
        # One source file legitimately hosts several contracts; only the
        # (path, constant) pair must be unique.
        export.validate_contract_table([entry(), entry(name="b", schema="ordax.b/1",
                                                       constant="B_SCHEMA")])

    def test_duplicate_path_constant_pair_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "duplicate contract path/constant"):
            export.validate_contract_table([entry(), entry(name="b", schema="ordax.b/1")])

    def test_major_drift_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "major drift"):
            export.validate_contract_table([entry(major=2)])


if __name__ == "__main__":
    unittest.main()
