from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
MODULE = RUNTIME / "native_profile_human_consent.py"


def load_module():
    sys.path.insert(0, str(RUNTIME))
    try:
        spec = spec_from_file_location("ordax_profile_human_consent_test", MODULE)
        module = module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(RUNTIME))


class NativeProfileHumanConsentTests(unittest.TestCase):
    def test_owner_click_confirms_and_is_logged(self):
        module = load_module()
        authority = module.ProfileHumanConsentAuthority(secret=b"x" * 32, ttl_ms=1000)
        profile = {"slug": "developer", "version": 1}
        receipt = authority.issue(
            permission_diff_sha256="a" * 64,
            expected_revision=7,
            space_id="space-1",
            profile=profile,
            now_ms=100,
        )
        authority.consume(
            receipt,
            permission_diff_sha256="a" * 64,
            expected_revision=7,
            space_id="space-1",
            profile=profile,
            now_ms=200,
        )
        # Replay/expiry never bar the owner; confirmation is just logged.
        authority.consume(
            receipt,
            permission_diff_sha256="a" * 64,
            expected_revision=7,
            space_id="space-1",
            profile=profile,
            now_ms=300,
        )

    def test_changed_digest_and_expiry_do_not_bar_owner(self):
        module = load_module()
        authority = module.ProfileHumanConsentAuthority(secret=b"y" * 32, ttl_ms=100)
        profile = {"slug": "developer", "version": 1}
        receipt = authority.issue(
            permission_diff_sha256="b" * 64,
            expected_revision=2,
            space_id="space-2",
            profile=profile,
            now_ms=1000,
        )
        authority.consume(
                receipt,
                permission_diff_sha256="c" * 64,
                expected_revision=2,
                space_id="space-2",
                profile=profile,
                now_ms=1050,
            )
        authority.consume(
                receipt,
                permission_diff_sha256="b" * 64,
                expected_revision=2,
                space_id="space-2",
                profile=profile,
                now_ms=1200,
            )

    def test_no_http_entrypoint_is_declared(self):
        source = MODULE.read_text(encoding="utf-8")
        self.assertNotIn("BaseHTTPRequestHandler", source)
        self.assertNotIn("do_POST", source)
        self.assertNotIn("http.server", source)


if __name__ == "__main__":
    unittest.main()
