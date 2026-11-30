"""Read-only proof that published policy hashes bind the actual served HTML."""

import hashlib
import io
import sys
from pathlib import Path
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_public_site_network_proof import Response, network
from public_legal_integrity import PublicLegalIntegrityError, verify_public_legal_integrity


class PublicLegalHashProofTests(unittest.TestCase):
    def setUp(self):
        self.documents = {
            "/privacidade/": b"<html>Privacy final</html>\n",
            "/termos/": b"<html>Terms final</html>\n",
        }
        self.policy = {
            "$schema": "prototype-ordax.registration-legal-policy/1",
            "active": True,
            "registrationEnabled": True,
            "privacy": {
                "version": "2026.10.09",
                "effectiveDate": "2026-10-09",
                "url": "https://ordax.com.br/privacidade/",
                "sha256": hashlib.sha256(self.documents["/privacidade/"]).hexdigest(),
            },
            "terms": {
                "version": "2026.10.09",
                "effectiveDate": "2026-10-09",
                "url": "https://ordax.com.br/termos/",
                "sha256": hashlib.sha256(self.documents["/termos/"]).hexdigest(),
            },
        }
        self.requested_paths = []

    def respond(self, host, path, *, accept="text/html"):
        self.assertEqual(host, network.CANONICAL_HOST)
        self.requested_paths.append(path)
        if path == "/auth/registration-policy":
            self.assertEqual(accept, "application/json")
            return Response(payload=self.policy)
        self.assertIn(path, self.documents)
        response = Response()
        response.data = self.documents[path]
        return response

    def run_proof(self):
        with patch.object(network, "fetch", side_effect=self.respond):
            output = io.StringIO()
            with redirect_stdout(output):
                result = network.check_public_legal_consistency()
            return result, output.getvalue()

    def test_source_ci_and_live_legal_release_proof_are_independent(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/public-legal-integrity.yml").read_text(encoding="utf-8")
        for watched in (
            "docs/contracts/public-site-source.json",
            "docs/contracts/public-legal-readiness.json",
            "tools/public-site/public_legal_integrity.py",
        ):
            self.assertEqual(workflow.count("'" + watched + "'"), 2, watched)
        # Changes to legal sources always run deterministic tests, but remote
        # legal policy drift must never veto unrelated OS/app development.
        self.assertIn("python -m unittest discover -s tests -p 'test_public_legal_hash_consistency.py'", workflow)
        self.assertIn(
            "if: github.event_name == 'workflow_dispatch' || github.event_name == 'schedule'",
            workflow,
        )
        self.assertNotIn("github.event_name == 'push'", workflow)
        self.assertIn("python tools/public-site/probe_public_network.py --legal-consistency", workflow)

    def test_valid_server_owned_hashes_match_both_public_documents(self):
        result, output = self.run_proof()
        self.assertEqual(result, 0)
        self.assertIn("ORDAX_PUBLIC_LEGAL_INTEGRITY=PASS", output)
        self.assertIn("ORDAX_PUBLIC_LEGAL_DOCUMENT=privacy SHA256_MATCH", output)
        self.assertIn("ORDAX_PUBLIC_LEGAL_DOCUMENT=terms SHA256_MATCH", output)
        self.assertEqual(self.requested_paths, [
            "/auth/registration-policy", "/privacidade/", "/termos/",
        ])

    def test_auth_only_requires_active_legal_documents_not_open_registration(self):
        self.policy["registrationEnabled"] = False

        def retrieve(path, *, accept):
            return self.respond(network.CANONICAL_HOST, path, accept=accept)

        result = verify_public_legal_integrity(
            "https://ordax.com.br",
            retrieve,
            require_active=True,
            registration_enabled_expected=False,
        )

        self.assertEqual(result, "ACTIVE")
        self.assertEqual(self.requested_paths, [
            "/auth/registration-policy", "/privacidade/", "/termos/",
        ])

    def test_full_account_activation_requires_registration_enabled(self):
        self.policy["registrationEnabled"] = False

        def retrieve(path, *, accept):
            return self.respond(network.CANONICAL_HOST, path, accept=accept)

        with self.assertRaisesRegex(
            PublicLegalIntegrityError,
            "registration-disabled-despite-live-auth",
        ):
            verify_public_legal_integrity(
                "https://ordax.com.br",
                retrieve,
                require_active=True,
                registration_enabled_expected=True,
            )

        self.assertEqual(self.requested_paths, ["/auth/registration-policy"])

    def test_auth_only_rejects_registration_enabled_before_full_activation(self):
        self.policy["registrationEnabled"] = True

        def retrieve(path, *, accept):
            return self.respond(network.CANONICAL_HOST, path, accept=accept)

        with self.assertRaisesRegex(
            PublicLegalIntegrityError,
            "registration-enabled-before-full-activation",
        ):
            verify_public_legal_integrity(
                "https://ordax.com.br",
                retrieve,
                require_active=True,
                registration_enabled_expected=False,
            )

        self.assertEqual(self.requested_paths, ["/auth/registration-policy"])

    def test_changed_published_html_fails_without_activating_anything(self):
        self.documents["/privacidade/"] += b"<!-- style injection -->"
        with self.assertRaisesRegex(SystemExit, "hash-mismatch:privacy"):
            self.run_proof()
        self.assertEqual(self.requested_paths, [
            "/auth/registration-policy", "/privacidade/",
        ])

    def test_new_version_uses_only_its_immutable_same_origin_snapshot(self):
        privacy = self.documents.pop("/privacidade/")
        terms = self.documents.pop("/termos/")
        self.documents["/legal/2026.10.12/privacidade/"] = privacy
        self.documents["/legal/2026.10.12/termos/"] = terms
        self.policy["privacy"]["version"] = "2026.10.12"
        self.policy["terms"]["version"] = "2026.10.12"
        self.policy["privacy"]["url"] = "https://ordax.com.br/legal/2026.10.12/privacidade/"
        self.policy["terms"]["url"] = "https://ordax.com.br/legal/2026.10.12/termos/"
        result, output = self.run_proof()
        self.assertEqual(result, 0)
        self.assertIn("ORDAX_PUBLIC_LEGAL_INTEGRITY=PASS", output)
        self.assertEqual(self.requested_paths, [
            "/auth/registration-policy", "/legal/2026.10.12/privacidade/",
            "/legal/2026.10.12/termos/",
        ])
        self.requested_paths.clear()
        self.policy["privacy"]["url"] = "https://ordax.com.br/privacidade/"
        with self.assertRaisesRegex(SystemExit, "document-fields:privacy"):
            self.run_proof()
        self.assertEqual(self.requested_paths, ["/auth/registration-policy"])

    def test_second_document_drift_is_detected(self):
        self.documents["/termos/"] += b" altered"
        with self.assertRaisesRegex(SystemExit, "hash-mismatch:terms"):
            self.run_proof()

    def test_cross_origin_policy_urls_fail_before_document_fetch(self):
        self.policy["privacy"]["url"] = "https://untrusted.invalid/legal"
        with self.assertRaisesRegex(SystemExit, "document-fields:privacy"):
            self.run_proof()
        self.assertEqual(self.requested_paths, ["/auth/registration-policy"])

    def test_inactive_policy_cannot_claim_registration_enabled(self):
        self.policy["active"] = False
        with self.assertRaisesRegex(SystemExit, "registration-enabled-without-active-policy"):
            self.run_proof()
        self.policy["registrationEnabled"] = False
        result, output = self.run_proof()
        self.assertEqual(result, 0)
        self.assertIn("ORDAX_PUBLIC_LEGAL_INTEGRITY=INACTIVE", output)

    def test_non_boolean_policy_state_is_rejected(self):
        self.policy["active"] = "true"
        with self.assertRaisesRegex(SystemExit, "registration-policy-state-invalid"):
            self.run_proof()

    def test_compressed_or_invalid_html_fails_closed(self):
        original = self.respond
        def compressed(host, path, *, accept="text/html"):
            result = original(host, path, accept=accept)
            if path == "/privacidade/":
                result.headers["Content-Encoding"] = "br"
            return result
        with patch.object(network, "fetch", side_effect=compressed):
            with self.assertRaisesRegex(SystemExit, "published-legal-document-encoding:privacy"):
                network.check_public_legal_consistency()


if __name__ == "__main__":
    unittest.main()
