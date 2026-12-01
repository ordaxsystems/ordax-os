#!/usr/bin/env python3
"""Validate the current canonical public release-trust and bootstrap binding.

This verifier checks the repository as it exists now. It deliberately does not
replay the historical trust-bootstrap ceremony or mutate contracts backwards to
an earlier lifecycle state. Historical Stable/MVP proof remains evidence only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


class ContractError(RuntimeError):
    pass


def _json(root: Path, relative: str) -> dict[str, Any]:
    path = root / relative
    if not path.is_file():
        raise ContractError(f"required contract/evidence is missing: {relative}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ContractError(f"invalid JSON in {relative}: {error}") from error
    if not isinstance(value, dict):
        raise ContractError(f"expected JSON object in {relative}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def validate(root: Path) -> dict[str, Any]:
    root = root.resolve()
    policy = _json(root, "docs/contracts/release-trust-policy.json")
    minimal = _json(root, "docs/contracts/minimal-bootstrap.json")

    _require(policy.get("$schema") == "prototype-ordax.release-trust-policy/1",
             "release trust policy schema is not canonical")
    _require(policy.get("status") == "canonical-public-trust-pinned",
             "canonical public trust is not pinned")
    gates = policy.get("gates") or {}
    _require(gates.get("key_material_generated") is True, "release key material is not recorded")
    _require(gates.get("public_anchor_pinned") is True, "public trust anchor gate is not pinned")
    _require(gates.get("minimal_bootstrap_resolved") is True, "minimal bootstrap trust gate is unresolved")

    public_anchor = policy.get("public_anchor") or {}
    trust_relative = public_anchor.get("repository_path")
    _require(isinstance(trust_relative, str) and trust_relative, "public trust path is missing")
    trust_path = root / trust_relative
    _require(trust_path.is_file(), f"canonical public trust is missing: {trust_relative}")
    trust_sha = _sha256(trust_path)
    _require(trust_sha == public_anchor.get("sha256"),
             "canonical public trust bytes do not match release trust policy")

    _require(minimal.get("all_artifacts_resolved") is True,
             "minimal bootstrap artifacts are unresolved")
    _require(minimal.get("physical_write_allowed") is False,
             "minimal bootstrap must remain non-destructive")
    groups = minimal.get("artifact_groups")
    _require(isinstance(groups, list), "minimal bootstrap artifact groups are invalid")
    trust_groups = [
        item for item in groups
        if isinstance(item, dict) and item.get("id") == "bootstrap-release-trust"
    ]
    _require(len(trust_groups) == 1,
             "minimal bootstrap release-trust group is missing or duplicated")
    group = trust_groups[0]
    artifacts = group.get("artifacts")
    _require(group.get("resolved") is True and isinstance(artifacts, list) and len(artifacts) == 1,
             "minimal bootstrap release-trust group is not resolved")
    artifact = artifacts[0]
    _require(
        artifact.get("source_path") == trust_relative
        and artifact.get("sha256") == trust_sha,
        "minimal bootstrap trust artifact does not match canonical anchor",
    )
    return {
        "schema": "ordax.current-release-trust-verification/2",
        "status": "pass",
        "canonicalTrustSha256": trust_sha,
        "minimalBootstrapResolved": True,
        "physicalWriteAllowed": False,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = validate(args.repo_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
