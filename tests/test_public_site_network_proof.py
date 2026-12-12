from __future__ import annotations

import importlib.util
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
try:
    from area_workflow import workflow_text
except ImportError:  # run as tests.<module>
    from tests.area_workflow import workflow_text


SOURCE = Path(__file__).resolve().parents[1] / "tools/public-site/probe_public_network.py"
sys.path.insert(0, str(SOURCE.parent))
SPEC = importlib.util.spec_from_file_location("ordax_public_network_proof", SOURCE)
assert SPEC is not None and SPEC.loader is not None
network = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(network)


class Response:
    def __init__(self, status=200, *, payload=None, content_type="text/html; charset=utf-8"):
        self.status = status
        self.data = json.dumps(payload).encode("utf-8") if payload is not None else b"OK"
        self.headers = {
            "Content-Type": "application/json; charset=utf-8" if payload is not None else content_type,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store, max-age=0",
            "Location": "https://ordax.com.br/",
        }

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size):
        return self.data[:size]


def fake_fetch(host, path, *, accept="text/html", ready=False, provider=None, auth_only=True):
    if host == network.WWW_HOST:
        return Response(308)
    if path == "/config/public-site.json":
        assert accept == "application/json"
        return Response(payload={
            "$schema": "prototype-ordax.public-site-runtime/1",
            "legal": {"account_activation_ready": ready, "auth_only_source_enabled": auth_only},
        })
    if path == "/auth/session":
        assert accept == "application/json"
        return Response(payload={
            "$schema": "prototype-ordax.public-identity-session/1",
            "authenticated": False,
            "status": "anonymous",
            "provider": provider if provider is not None else "supabase",
        })
    return Response()


class PublicNetworkProofTests(unittest.TestCase):
    def test_probe_accepts_only_canonical_vetted_hosts(self):
        self.assertEqual(network.CANONICAL_HOST, "ordax.com.br")
        self.assertEqual(network.WWW_HOST, "www.ordax.com.br")
        self.assertEqual(network.CANONICAL_VERCEL_IPV4, {"216.198.79.1", "64.29.17.1"})
        self.assertEqual(network.PATHS, ("/", "/login/", "/cadastro/", "/privacidade/", "/termos/"))
        self.assertIsNone(
            network.NoRedirect().redirect_request(None, None, 302, "redirect", {}, "https://other.invalid")
        )

    def test_ci_paths_follow_canonical_identity_state_owner(self):
        root = SOURCE.parents[2]
        for workflow in ("public-network-proof.yml", "public-legal-integrity.yml"):
            content = (root / ".github/workflows" / workflow).read_text(encoding="utf-8")
            self.assertEqual(content.count("'site/scripts/public_identity_state.py'"), 2, workflow)
            self.assertIn("test_public_site_network_proof.py", content)
        site = workflow_text("public-site-candidate")
        self.assertIn("tests.test_public_site_network_proof", site)
        self.assertIn("python3 -m unittest discover -s site/tests -q", site)
        self.assertIn("npm ci --workspace=site", site)
        self.assertIn("node --test site/tests/*.mjs", site)
        self.assertIn("python3 site/scripts/smoke_static.py --out out/vercel", site)
        self.assertNotIn("tests.test_external_site_source", site)
        self.assertNotIn("test_public_site_deployment_proof.py", site)

    def test_success_proves_pages_anonymous_session_and_www_redirect(self):
        with (
            patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
            patch.object(network, "fetch", side_effect=fake_fetch),
        ):
            stream = io.StringIO()
            with redirect_stdout(stream):
                self.assertEqual(network.main(), 0)
            self.assertIn("ORDAX_PUBLIC_ACCOUNT_GATE=supabase", stream.getvalue())
            self.assertIn("ORDAX_PUBLIC_LEGAL_ACTIVATION=not-ready", stream.getvalue())
            self.assertIn("ORDAX_PUBLIC_SESSION_STATUS=200", stream.getvalue())
            self.assertIn("ORDAX_PUBLIC_NETWORK_PROOF=PASS", stream.getvalue())

    def test_future_active_identity_must_report_supabase_anonymous(self):
        with (
            patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
            patch.object(network, "fetch", side_effect=lambda h, p, *, accept="text/html":
                         fake_fetch(h, p, accept=accept, ready=True)),
        ):
            stream = io.StringIO()
            with redirect_stdout(stream):
                self.assertEqual(network.main(), 0)
            self.assertIn("ORDAX_PUBLIC_ACCOUNT_GATE=supabase", stream.getvalue())
            self.assertIn("ORDAX_PUBLIC_LEGAL_ACTIVATION=ready", stream.getvalue())

    def test_cloudflare_proxy_address_cannot_count_as_direct_vercel(self):
        with patch.object(network, "resolve_v4", return_value={"104.21.40.1"}):
            with self.assertRaisesRegex(SystemExit, "dns-apex-not-vercel-preferred-ipv4-pair"):
                network.main()

    def test_failed_static_page_does_not_count_as_uptime(self):
        def failing(host, path, *, accept="text/html"):
            return Response(503) if path == "/login/" else fake_fetch(host, path, accept=accept)

        with (
            patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
            patch.object(network, "fetch", side_effect=failing),
        ):
            with self.assertRaisesRegex(SystemExit, "unexpected-page-status:/login/"):
                network.main()

    def test_public_session_rejects_non_supabase_for_both_legal_states(self):
        for ready in (False, True):
            for wrong_provider in ("gated", "mock", ""):
                with self.subTest(ready=ready, provider=wrong_provider):
                    with (
                        patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
                        patch.object(network, "fetch", side_effect=lambda h, p, *, accept="text/html":
                                     fake_fetch(h, p, accept=accept, ready=ready, provider=wrong_provider)),
                    ):
                        with self.assertRaisesRegex(SystemExit, "public-session-provider-invalid"):
                            network.main()

    def test_json_endpoint_must_not_serve_html_or_cache_session(self):
        for header, value, expected in (
            ("Content-Type", "text/html", "json-content-type:/auth/session"),
            ("Cache-Control", "public, max-age=3600", "json-no-store:/auth/session"),
        ):
            with self.subTest(header=header):
                def fake_bad(host, path, *, accept="text/html"):
                    result = fake_fetch(host, path, accept=accept)
                    if path == "/auth/session":
                        result.headers[header] = value
                    return result

                with (
                    patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
                    patch.object(network, "fetch", side_effect=fake_bad),
                ):
                    with self.assertRaisesRegex(SystemExit, expected):
                        network.main()

    def test_current_unconfigured_account_gateway_is_reported_as_disabled(self):
        def disabled(host, path, *, accept="text/html"):
            if path == "/auth/session":
                return Response(503, payload={
                    "$schema": "prototype-ordax.public-site-proxy-error/1",
                    "error": "account-gateway-unconfigured",
                })
            return fake_fetch(host, path, accept=accept, auth_only=False)

        with (
            patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
            patch.object(network, "fetch", side_effect=disabled),
        ):
            stream = io.StringIO()
            with redirect_stdout(stream):
                self.assertEqual(network.main(), 0)
            self.assertIn("ORDAX_PUBLIC_SESSION_STATUS=503", stream.getvalue())
            self.assertIn("ORDAX_PUBLIC_ACCOUNT_GATE=disabled-unconfigured", stream.getvalue())
            self.assertIn("ORDAX_PUBLIC_NETWORK_PROOF=PASS", stream.getvalue())

    def test_auth_only_site_rejects_unconfigured_gateway(self):
        # Once login/signup is advertised, a missing provider is an outage.
        def missing(host, path, *, accept="text/html"):
            if path == "/auth/session":
                return Response(503, payload={
                    "$schema": "prototype-ordax.public-site-proxy-error/1",
                    "error": "account-gateway-unconfigured",
                })
            return fake_fetch(host, path, accept=accept, auth_only=True)

        with (
            patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
            patch.object(network, "fetch", side_effect=missing),
        ):
            with self.assertRaisesRegex(SystemExit, "active-account-session-unavailable"):
                network.main()

    def test_activated_accounts_never_accept_unconfigured_gateway_as_healthy(self):
        def disabled(host, path, *, accept="text/html"):
            if path == "/auth/session":
                return Response(503, payload={
                    "$schema": "prototype-ordax.public-site-proxy-error/1",
                    "error": "account-gateway-unconfigured",
                })
            return fake_fetch(host, path, accept=accept, ready=True)

        with (
            patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
            patch.object(network, "fetch", side_effect=disabled),
        ):
            with self.assertRaisesRegex(SystemExit, "active-account-session-unavailable"):
                network.main()

    def test_backend_session_outage_is_not_reported_as_static_site_success(self):
        def failing(host, path, *, accept="text/html"):
            return (
                Response(503, payload={
                    "$schema": "prototype-ordax.public-site-proxy-error/1",
                    "error": "account-gateway-unavailable",
                })
                if path == "/auth/session"
                else fake_fetch(host, path, accept=accept, auth_only=False)
            )

        with (
            patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
            patch.object(network, "fetch", side_effect=failing),
        ):
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaisesRegex(
                SystemExit, "unexpected-account-gateway-failure"
            ):
                network.main()
            self.assertIn("ORDAX_PUBLIC_ACCOUNT_ERROR_CODE=account-gateway-unavailable", output.getvalue())

    def test_untrusted_error_text_never_enters_public_network_diagnostic(self):
        def failing(host, path, *, accept="text/html"):
            if path == "/auth/session":
                return Response(503, payload={
                    "$schema": "prototype-ordax.public-site-proxy-error/1",
                    "error": "token=" + "sensitive_" * 8,
                })
            return fake_fetch(host, path, accept=accept, auth_only=False)

        with (
            patch.object(network, "resolve_v4", return_value={"216.198.79.1", "64.29.17.1"}),
            patch.object(network, "fetch", side_effect=failing),
        ):
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaisesRegex(
                SystemExit, "unexpected-account-gateway-failure"
            ):
                network.main()
            self.assertIn("ORDAX_PUBLIC_ACCOUNT_ERROR_CODE=unclassified", output.getvalue())
            self.assertNotIn("sensitive_", output.getvalue())


if __name__ == "__main__":
    unittest.main()
