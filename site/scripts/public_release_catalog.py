"""Validate and render the public OrdaX release catalog."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

PUBLICATIONS_SCHEMA = "prototype-ordax.public-release-publications/1"
CATALOG_SCHEMA = "prototype-ordax.public-release-catalog/1"
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_PUBLICATION_KEYS = {"$schema", "status", "releases"}
ALLOWED_RELEASE_KEYS = {
    "release_id",
    "version",
    "channel",
    "published_at",
    "source_commit",
    "public_authorized",
    "targets",
    "compliance",
}
ALLOWED_TARGET_KEYS = {
    "id",
    "label",
    "href",
    "sha256",
    "size",
    "public_download_authorized",
}
ALLOWED_COMPLIANCE_KEYS = {
    "public_compliance_authorized",
    "sbom",
    "third_party_notices",
    "source_bundle",
}
ALLOWED_COMPLIANCE_ARTIFACT_KEYS = {"href", "sha256", "size"}
CATALOG_RELEASE_KEYS = {
    "release_id",
    "version",
    "channel",
    "published_at",
    "source_commit",
    "targets",
    "compliance",
}
CATALOG_TARGET_KEYS = {"id", "label", "href", "sha256", "size"}
# Status values already used by the source file and its tests. "candidate" and
# "public" describe a file that carries releases; the empty state has its own
# explicit status so the declared state cannot diverge from the contents.
ALLOWED_PUBLICATION_STATUSES = {"no-public-releases", "candidate", "public"}
# Version/channel are identifiers, not free text: no whitespace or punctuation
# beyond the separators already used by existing values (v1, offline-test).
RELEASE_METADATA_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class PublicReleaseCatalogError(ValueError):
    pass


def _same_origin_path(value: object) -> bool:
    """Exact literal root path only, never an alias or traversal into another route.

    Encoded separators/dots are excluded to avoid intermediary-specific URL
    normalization. The publisher owns naming; this validator does not rewrite it.
    """
    return (
        isinstance(value, str)
        and len(value) > 1
        and value.startswith("/")
        and "//" not in value
        and re.fullmatch(r"/[A-Za-z0-9._~/-]+", value) is not None
        and all(segment not in {".", ".."} for segment in value.split("/"))
    )


def _object_without_duplicate_keys(pairs: list) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            # A duplicated authorization key must never resolve silently to
            # whichever occurrence a parser happens to keep last.
            raise PublicReleaseCatalogError(f"duplicate JSON key: {key!r}")
        value[key] = item
    return value


def _load_json(path: Path, context: str) -> object:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise PublicReleaseCatalogError(
            f"{context} cannot be read: {error}"
        ) from error
    try:
        return json.loads(text, object_pairs_hook=_object_without_duplicate_keys)
    except json.JSONDecodeError as error:
        raise PublicReleaseCatalogError(
            f"{context} is not valid JSON: {error}"
        ) from error


def _validate_release_metadata(
    context: str, version: object, channel: object, published_at: object
) -> None:
    for name, value in (("version", version), ("channel", channel)):
        if not isinstance(value, str) or not RELEASE_METADATA_RE.fullmatch(value):
            raise PublicReleaseCatalogError(
                f"{context}.{name} must be a plain identifier"
            )
    if not isinstance(published_at, str) or not published_at.strip():
        raise PublicReleaseCatalogError(f"{context}.published_at is required")
    if published_at != published_at.strip():
        # Reject rather than emit verbatim: surrounding whitespace would
        # otherwise leak into the public catalog artifact.
        raise PublicReleaseCatalogError(
            f"{context}.published_at must not have surrounding whitespace"
        )
    # Existing data uses both an ISO date and an ISO datetime with Z.
    candidate = published_at
    try:
        if "T" in candidate:
            datetime.fromisoformat(candidate.replace("Z", "+00:00"))
        else:
            date.fromisoformat(candidate)
    except ValueError as error:
        raise PublicReleaseCatalogError(
            f"{context}.published_at must be an ISO date or datetime"
        ) from error


def _claim_href(seen_hrefs: set[str], href: str, context: str) -> None:
    if href in seen_hrefs:
        raise PublicReleaseCatalogError(
            f"duplicate href {href!r} at {context}"
        )
    seen_hrefs.add(href)


def _require_exact_keys(value: dict, allowed: set[str], context: str) -> None:
    unknown = set(value) - allowed
    if unknown:
        raise PublicReleaseCatalogError(
            f"{context} contains unknown fields: {sorted(unknown)}"
        )


def _render_integrity_artifact(value: object, context: str) -> dict:
    if not isinstance(value, dict):
        raise PublicReleaseCatalogError(f"{context} must be an object")
    _require_exact_keys(value, ALLOWED_COMPLIANCE_ARTIFACT_KEYS, context)

    href = value.get("href")
    sha256 = value.get("sha256")
    size = value.get("size")
    if not _same_origin_path(href):
        raise PublicReleaseCatalogError(
            f"{context}.href must be a clean same-origin path"
        )
    if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256):
        raise PublicReleaseCatalogError(
            f"{context}.sha256 must be lowercase 64-hex"
        )
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise PublicReleaseCatalogError(
            f"{context}.size must be a positive integer"
        )
    return {"href": href, "sha256": sha256, "size": size}


def _validate_publications_status(status: object, releases: list) -> None:
    # isinstance first: a non-hashable status (list/dict) must raise the
    # domain error, not TypeError from the set membership test.
    if not isinstance(status, str) or status not in ALLOWED_PUBLICATION_STATUSES:
        raise PublicReleaseCatalogError(
            f"publications status must be one of {sorted(ALLOWED_PUBLICATION_STATUSES)}"
        )
    if status == "no-public-releases" and releases:
        raise PublicReleaseCatalogError(
            "publications status no-public-releases cannot contain releases"
        )
    if status != "no-public-releases" and not releases:
        raise PublicReleaseCatalogError(
            f"publications status {status} requires at least one release"
        )


def load_publications(path: Path) -> dict:
    value = _load_json(path, "publications")
    if not isinstance(value, dict):
        raise PublicReleaseCatalogError("publications root must be an object")
    _require_exact_keys(value, ALLOWED_PUBLICATION_KEYS, "publications")
    if value.get("$schema") != PUBLICATIONS_SCHEMA:
        raise PublicReleaseCatalogError("unexpected publications schema")
    releases = value.get("releases")
    if not isinstance(releases, list):
        raise PublicReleaseCatalogError("publications releases must be an array")
    _validate_publications_status(value.get("status"), releases)
    return value


def render_catalog(publications: dict) -> dict:
    if not isinstance(publications, dict) or not isinstance(
        publications.get("releases"), list
    ):
        raise PublicReleaseCatalogError(
            "publications must be an object with a releases array"
        )
    # Direct callers may project an in-memory empty state without a status
    # (site/scripts/build.py); when a status is declared it must cohere.
    if "status" in publications:
        _validate_publications_status(
            publications.get("status"), publications["releases"]
        )
    releases_out = []
    release_ids: set[str] = set()
    version_channels: set[tuple[str, str]] = set()
    seen_hrefs: set[str] = set()

    for index, release in enumerate(publications["releases"]):
        context = f"release[{index}]"
        if not isinstance(release, dict):
            raise PublicReleaseCatalogError(f"{context} must be an object")
        _require_exact_keys(release, ALLOWED_RELEASE_KEYS, context)

        release_id = release.get("release_id")
        source_commit = release.get("source_commit")
        version = release.get("version")
        channel = release.get("channel")
        published_at = release.get("published_at")
        targets = release.get("targets")
        compliance = release.get("compliance")

        if release.get("public_authorized") is not True:
            raise PublicReleaseCatalogError(
                f"{context} is not explicitly authorized for public publication"
            )
        if not isinstance(release_id, str) or not SHA40_RE.fullmatch(release_id):
            raise PublicReleaseCatalogError(f"{context}.release_id must be a 40-hex commit")
        if release_id in release_ids:
            raise PublicReleaseCatalogError(f"duplicate release_id: {release_id}")
        release_ids.add(release_id)
        if source_commit != release_id or not SHA40_RE.fullmatch(str(source_commit)):
            raise PublicReleaseCatalogError(
                f"{context}.source_commit must equal release_id"
            )
        _validate_release_metadata(context, version, channel, published_at)
        if (version, channel) in version_channels:
            raise PublicReleaseCatalogError(
                f"duplicate version {version!r} in channel {channel!r}"
            )
        version_channels.add((version, channel))
        if not isinstance(targets, list) or not targets:
            raise PublicReleaseCatalogError(f"{context}.targets must be a non-empty array")

        if not isinstance(compliance, dict):
            raise PublicReleaseCatalogError(f"{context}.compliance must be an object")
        _require_exact_keys(compliance, ALLOWED_COMPLIANCE_KEYS, f"{context}.compliance")
        if compliance.get("public_compliance_authorized") is not True:
            raise PublicReleaseCatalogError(
                f"{context}.compliance is not explicitly authorized for public publication"
            )
        compliance_out = {
            name: _render_integrity_artifact(
                compliance.get(name),
                f"{context}.compliance.{name}",
            )
            for name in ("sbom", "third_party_notices", "source_bundle")
        }
        for name, artifact in compliance_out.items():
            _claim_href(
                seen_hrefs, artifact["href"], f"{context}.compliance.{name}"
            )

        target_ids: set[str] = set()
        targets_out = []
        for target_index, target in enumerate(targets):
            target_context = f"{context}.targets[{target_index}]"
            if not isinstance(target, dict):
                raise PublicReleaseCatalogError(f"{target_context} must be an object")
            _require_exact_keys(target, ALLOWED_TARGET_KEYS, target_context)
            if target.get("public_download_authorized") is not True:
                raise PublicReleaseCatalogError(
                    f"{target_context} is not explicitly authorized for public download"
                )

            target_id = target.get("id")
            label = target.get("label")
            href = target.get("href")
            sha256 = target.get("sha256")
            size = target.get("size")
            if not isinstance(target_id, str) or not target_id.strip():
                raise PublicReleaseCatalogError(f"{target_context}.id is required")
            if target_id in target_ids:
                raise PublicReleaseCatalogError(
                    f"duplicate target id {target_id!r} in {release_id}"
                )
            target_ids.add(target_id)
            if not isinstance(label, str) or not label.strip():
                raise PublicReleaseCatalogError(f"{target_context}.label is required")
            if not _same_origin_path(href):
                raise PublicReleaseCatalogError(
                    f"{target_context}.href must be a clean same-origin path"
                )
            if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256):
                raise PublicReleaseCatalogError(
                    f"{target_context}.sha256 must be lowercase 64-hex"
                )
            if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
                raise PublicReleaseCatalogError(
                    f"{target_context}.size must be a positive integer"
                )
            _claim_href(seen_hrefs, href, target_context)

            targets_out.append(
                {
                    "id": target_id,
                    "label": label,
                    "href": href,
                    "sha256": sha256,
                    "size": size,
                }
            )

        releases_out.append(
            {
                "release_id": release_id,
                "version": version,
                "channel": channel,
                "published_at": published_at,
                "source_commit": source_commit,
                "targets": targets_out,
                "compliance": compliance_out,
            }
        )

    return {
        "$schema": CATALOG_SCHEMA,
        "status": "ready" if releases_out else "empty",
        "releases": releases_out,
    }


def write_catalog(publications_path: Path, destination: Path) -> dict:
    publications = load_publications(publications_path)
    catalog = render_catalog(publications)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(catalog, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return catalog


def validate_catalog(path: Path) -> dict:
    value = _load_json(path, "public release catalog")
    if not isinstance(value, dict) or value.get("$schema") != CATALOG_SCHEMA:
        raise PublicReleaseCatalogError("unexpected public release catalog schema")
    if set(value) != {"$schema", "status", "releases"}:
        raise PublicReleaseCatalogError("public release catalog root fields are invalid")
    if not isinstance(value.get("status"), str) or value.get("status") not in {
        "empty",
        "ready",
    }:
        raise PublicReleaseCatalogError("invalid public release catalog status")
    releases = value.get("releases")
    if not isinstance(releases, list):
        raise PublicReleaseCatalogError("catalog releases must be an array")
    if value["status"] == "empty" and releases:
        raise PublicReleaseCatalogError("empty catalog cannot contain releases")
    if value["status"] == "ready" and not releases:
        raise PublicReleaseCatalogError("ready catalog must contain releases")

    release_ids: set[str] = set()
    version_channels: set[tuple[str, str]] = set()
    seen_hrefs: set[str] = set()
    for index, release in enumerate(releases):
        context = f"catalog.release[{index}]"
        if not isinstance(release, dict):
            raise PublicReleaseCatalogError(f"{context} must be an object")
        if set(release) != CATALOG_RELEASE_KEYS:
            raise PublicReleaseCatalogError(f"{context} fields are invalid")
        release_id = release.get("release_id")
        if not isinstance(release_id, str) or not SHA40_RE.fullmatch(release_id):
            raise PublicReleaseCatalogError(f"{context}.release_id is invalid")
        if release_id in release_ids:
            raise PublicReleaseCatalogError(f"duplicate catalog release_id: {release_id}")
        release_ids.add(release_id)
        if release.get("source_commit") != release_id:
            raise PublicReleaseCatalogError(f"{context}.source_commit mismatch")
        # A distributed catalog must meet the same metadata contract as the
        # publisher projection. Never render a partially valid release.
        _validate_release_metadata(
            context,
            release.get("version"),
            release.get("channel"),
            release.get("published_at"),
        )
        version_channel = (release["version"], release["channel"])
        if version_channel in version_channels:
            raise PublicReleaseCatalogError(
                f"duplicate version {release['version']!r} "
                f"in channel {release['channel']!r}"
            )
        version_channels.add(version_channel)

        targets = release.get("targets")
        if not isinstance(targets, list) or not targets:
            raise PublicReleaseCatalogError(f"{context}.targets must be non-empty")
        target_ids: set[str] = set()
        for target_index, target in enumerate(targets):
            target_context = f"{context}.targets[{target_index}]"
            if not isinstance(target, dict) or set(target) != CATALOG_TARGET_KEYS:
                raise PublicReleaseCatalogError(f"{target_context} fields are invalid")
            if not isinstance(target.get("id"), str) or not target["id"].strip():
                raise PublicReleaseCatalogError(f"{target_context}.id is invalid")
            if target["id"] in target_ids:
                raise PublicReleaseCatalogError(
                    f"duplicate target id {target['id']!r} in {release_id}"
                )
            target_ids.add(target["id"])
            if not isinstance(target.get("label"), str) or not target["label"].strip():
                raise PublicReleaseCatalogError(f"{target_context}.label is invalid")
            artifact = _render_integrity_artifact(
                {
                    "href": target.get("href"),
                    "sha256": target.get("sha256"),
                    "size": target.get("size"),
                },
                target_context,
            )
            _claim_href(seen_hrefs, artifact["href"], target_context)

        compliance = release.get("compliance")
        if not isinstance(compliance, dict) or set(compliance) != {
            "sbom",
            "third_party_notices",
            "source_bundle",
        }:
            raise PublicReleaseCatalogError(f"{context}.compliance fields are invalid")
        for name in ("sbom", "third_party_notices", "source_bundle"):
            artifact = _render_integrity_artifact(
                compliance.get(name), f"{context}.compliance.{name}"
            )
            _claim_href(
                seen_hrefs, artifact["href"], f"{context}.compliance.{name}"
            )

    return value
