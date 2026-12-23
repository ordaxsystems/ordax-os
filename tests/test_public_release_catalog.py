import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE_SCRIPTS = ROOT / "site" / "scripts"
sys.path.insert(0, str(SITE_SCRIPTS))

import public_release_catalog as catalog  # noqa: E402


class PublicReleaseCatalogTests(unittest.TestCase):
    def render(self, value):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "publications.json"
            path.write_text(json.dumps(value), encoding="utf-8")
            return catalog.render_catalog(catalog.load_publications(path))

    def base_release(self):
        commit = "1" * 40
        return {
            "release_id": commit,
            "version": "v1",
            "channel": "stable",
            "published_at": "2026-09-18T15:00:00Z",
            "source_commit": commit,
            "public_authorized": True,
            "targets": [
                {
                    "id": "ordax-os-image",
                    "label": "Imagem OrdaX OS",
                    "href": "/releases/v1/ordax-os-image.img",
                    "sha256": "a" * 64,
                    "size": 1024,
                    "public_download_authorized": True,
                }
            ],
            "compliance": {
                "public_compliance_authorized": True,
                "sbom": {
                    "href": "/releases/v1/sbom.spdx.json",
                    "sha256": "b" * 64,
                    "size": 2048,
                },
                "third_party_notices": {
                    "href": "/releases/v1/THIRD-PARTY-NOTICES.txt",
                    "sha256": "c" * 64,
                    "size": 3072,
                },
                "source_bundle": {
                    "href": "/releases/v1/source-compliance.tar.xz",
                    "sha256": "d" * 64,
                    "size": 4096,
                },
            },
        }

    def test_empty_publications_render_empty_catalog(self):
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "no-public-releases",
            "releases": [],
        }
        result = self.render(value)
        self.assertEqual(result["$schema"], catalog.CATALOG_SCHEMA)
        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["releases"], [])

    def test_public_authorization_is_mandatory(self):
        release = self.base_release()
        release["public_authorized"] = False
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "candidate",
            "releases": [release],
        }
        with self.assertRaises(catalog.PublicReleaseCatalogError):
            self.render(value)

    def test_target_public_authorization_is_mandatory(self):
        release = self.base_release()
        release["targets"][0]["public_download_authorized"] = False
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "candidate",
            "releases": [release],
        }
        with self.assertRaises(catalog.PublicReleaseCatalogError):
            self.render(value)

    def test_release_compliance_authorization_is_mandatory(self):
        release = self.base_release()
        release["compliance"]["public_compliance_authorized"] = False
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "candidate",
            "releases": [release],
        }
        with self.assertRaises(catalog.PublicReleaseCatalogError):
            self.render(value)

    def test_release_compliance_artifacts_are_mandatory_and_integrity_bound(self):
        for name in ("sbom", "third_party_notices", "source_bundle"):
            release = self.base_release()
            release["compliance"][name] = {
                "href": "https://example.test/compliance",
                "sha256": "x" * 64,
                "size": 0,
            }
            value = {
                "$schema": catalog.PUBLICATIONS_SCHEMA,
                "status": "candidate",
                "releases": [release],
            }
            with self.subTest(name=name):
                with self.assertRaises(catalog.PublicReleaseCatalogError):
                    self.render(value)

    def test_download_path_must_be_clean_same_origin(self):
        for href in (
            "https://example.test/file",
            "//example.test/file",
            "relative/file",
            "/release/file?token=secret",
            "/release/file#fragment",
        ):
            release = self.base_release()
            release["targets"][0]["href"] = href
            value = {
                "$schema": catalog.PUBLICATIONS_SCHEMA,
                "status": "candidate",
                "releases": [release],
            }
            with self.subTest(href=href):
                with self.assertRaises(catalog.PublicReleaseCatalogError):
                    self.render(value)

    def test_encoded_or_traversal_download_path_rejected(self):
        # Runtime and release authorization must use the same strict path policy.
        for href in (
            "/releases/v1/%2fsecret",
            "/releases/../internal",
            "/releases/./file",
            "/releases/v1//file",
            "/releases/v1/file%2eexe",
        ):
            release = self.base_release()
            release["targets"][0]["href"] = href
            value = {
                "$schema": catalog.PUBLICATIONS_SCHEMA,
                "status": "candidate",
                "releases": [release],
            }
            with self.subTest(href=href):
                with self.assertRaises(catalog.PublicReleaseCatalogError):
                    self.render(value)

    def test_duplicate_release_ids_are_rejected(self):
        release = self.base_release()
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "candidate",
            "releases": [release, dict(release)],
        }
        with self.assertRaises(catalog.PublicReleaseCatalogError):
            self.render(value)

    def test_status_must_cohere_with_releases(self):
        for status, releases in (
            ("no-public-releases", [self.base_release()]),
            ("public", []),
            ("candidate", []),
            ("invented-status", []),
        ):
            value = {
                "$schema": catalog.PUBLICATIONS_SCHEMA,
                "status": status,
                "releases": releases,
            }
            with self.subTest(status=status, releases=len(releases)):
                with self.assertRaises(catalog.PublicReleaseCatalogError):
                    self.render(value)

    def test_non_string_status_raises_domain_error(self):
        # A list/dict status is non-hashable: it must surface as
        # PublicReleaseCatalogError, not TypeError.
        for status in (["public"], {"state": "public"}):
            value = {
                "$schema": catalog.PUBLICATIONS_SCHEMA,
                "status": status,
                "releases": [],
            }
            with self.subTest(status=status):
                with self.assertRaises(catalog.PublicReleaseCatalogError):
                    self.render(value)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            path.write_text(
                json.dumps(
                    {
                        "$schema": catalog.CATALOG_SCHEMA,
                        "status": ["empty"],
                        "releases": [],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(catalog.PublicReleaseCatalogError):
                catalog.validate_catalog(path)

    def test_published_at_surrounding_whitespace_is_rejected(self):
        release = self.base_release()
        release["published_at"] = " 2026-09-18T15:00:00Z "
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "candidate",
            "releases": [release],
        }
        with self.assertRaisesRegex(
            catalog.PublicReleaseCatalogError, "surrounding whitespace"
        ):
            self.render(value)

    def test_duplicate_json_keys_are_rejected(self):
        # The second public_authorized must not silently win over the first.
        text = (
            '{"$schema": "%s", "status": "no-public-releases",'
            ' "releases": [], "status": "public"}' % catalog.PUBLICATIONS_SCHEMA
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "publications.json"
            path.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(
                catalog.PublicReleaseCatalogError, "duplicate JSON key"
            ):
                catalog.load_publications(path)

    def test_duplicate_href_across_target_and_compliance_is_rejected(self):
        release = self.base_release()
        release["compliance"]["sbom"]["href"] = release["targets"][0]["href"]
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "candidate",
            "releases": [release],
        }
        with self.assertRaisesRegex(
            catalog.PublicReleaseCatalogError, "duplicate href"
        ):
            self.render(value)

    def test_release_metadata_must_be_well_formed(self):
        for field, bad in (
            ("version", "v 1"),
            ("channel", "sta ble"),
            ("published_at", "amanha"),
            ("published_at", "2026-13-40"),
        ):
            release = self.base_release()
            release[field] = bad
            value = {
                "$schema": catalog.PUBLICATIONS_SCHEMA,
                "status": "candidate",
                "releases": [release],
            }
            with self.subTest(field=field, bad=bad):
                with self.assertRaises(catalog.PublicReleaseCatalogError):
                    self.render(value)

    def test_duplicate_version_in_same_channel_is_rejected(self):
        first = self.base_release()
        second = self.base_release()
        second["release_id"] = "2" * 40
        second["source_commit"] = "2" * 40
        second["targets"][0]["href"] = "/releases/v1/other.img"
        for name in ("sbom", "third_party_notices", "source_bundle"):
            filename = second["compliance"][name]["href"].rsplit("/", 1)[-1]
            second["compliance"][name]["href"] = "/releases/v1/other-" + filename
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "candidate",
            "releases": [first, second],
        }
        with self.assertRaisesRegex(
            catalog.PublicReleaseCatalogError, "duplicate version"
        ):
            self.render(value)

    def test_valid_release_catalog_omits_internal_authorization_flags(self):
        release = self.base_release()
        value = {
            "$schema": catalog.PUBLICATIONS_SCHEMA,
            "status": "public",
            "releases": [release],
        }
        result = self.render(value)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(len(result["releases"]), 1)
        rendered = result["releases"][0]
        self.assertNotIn("public_authorized", rendered)
        self.assertNotIn("public_download_authorized", rendered["targets"][0])
        self.assertNotIn("public_compliance_authorized", rendered["compliance"])
        self.assertEqual(rendered["release_id"], release["release_id"])
        self.assertEqual(rendered["targets"][0]["sha256"], "a" * 64)
        self.assertEqual(rendered["compliance"]["sbom"]["sha256"], "b" * 64)
        self.assertEqual(
            rendered["compliance"]["third_party_notices"]["href"],
            "/releases/v1/THIRD-PARTY-NOTICES.txt",
        )
        self.assertEqual(
            rendered["compliance"]["source_bundle"]["size"],
            4096,
        )


if __name__ == "__main__":
    unittest.main()
