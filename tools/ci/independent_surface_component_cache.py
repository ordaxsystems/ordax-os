#!/usr/bin/env python3
"""Fail-closed reuse of the verified Independent Surface Buildroot artifact."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ".ordax-independent-surface-cache.json"
SCHEMA = "prototype-ordax.independent-surface-component-cache/1"
REUSE_SCHEMA = "prototype-ordax.independent-surface-component-reuse/1"
# Optional host-side symbol sidecar (see bootstrap/surface-runtime/
# build.py --symbol-sidecar). It is evidence for crash symbolication,
# never part of the strict artifact set: a component recorded before
# the sidecar existed verifies exactly as before, and a consumer is
# never required to fetch it.
SIDECAR_SCHEMA = "prototype-ordax.surface-symbol-sidecar/1"
SIDECAR_MANIFEST = "surface-symbol-sidecar.json"
SIDECAR_ARCHIVE = "surface-symbol-sidecar.tar"
FINGERPRINT_VERSION = "independent-surface-inputs-v3"
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
CONFIG_RELATIVE = "bootstrap/surface-runtime/configs/ordax_surface_defconfig"
INPUTS = (
    "bootstrap/surface-runtime/build.py",
    "bootstrap/surface-runtime/prepare_config.py",
    "bootstrap/surface-runtime/source.json",
    CONFIG_RELATIVE,
)
# Byte-affecting values in these SSOT documents are hashed semantically.
# Unrelated Base profiles, network and kernel-signature metadata are not
# reasons to recompile the independent Surface graphical runtime.
BUILDROOT_CONTRACT = "bootstrap/independent-base/source.json"
KERNEL_CONTRACT = "bootstrap/kernel/source.json"


class CacheError(RuntimeError):
    pass


class IncompatibleManifestError(CacheError):
    """A well-formed candidate from another cache identity generation.

    Candidate selection skips it (exit 3) so the caller can try the next
    producer or build fresh; byte verification still fails closed on it.
    Run 48984195946 died here: an older producer artifact whose manifest
    predates the current fingerprint version aborted the whole image
    instead of being skipped like any other incompatible identity.
    """


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def exact_commit(value: str, label: str) -> str:
    value = value.strip().lower()
    if SHA40.fullmatch(value) is None:
        raise CacheError(f"{label} must be exact lowercase 40-hex")
    return value


def validated_environment(value: str, label: str = "cache environment") -> str:
    value = value.strip()
    if not value or "\n" in value or "\r" in value or len(value) > 256:
        raise CacheError(f"invalid {label}")
    # Runner OS/arch alone are insufficient: the GitHub-hosted image OS is
    # part of the exact cache identity. A workflow-level env.ImageOS lookup
    # used to interpolate to empty strings, silently minting Linux/X64//.
    # Reject that identity on both build and restore instead of trusting a
    # cached EROFS whose effective build environment was not recorded.
    # ImageVersion is deliberately not part of the fingerprint (it changes
    # without any build input changing), so the workflow mints the 3-part
    # OS/arch/ImageOS identity; a pinned 4-part producer identity with a
    # version suffix stays valid. Run 48979489717 failed here because the
    # validator still required 4 parts after the workflow dropped it.
    parts = value.split("/")
    runner_os = {"Linux", "Windows", "macOS"}
    is_ci = os.environ.get("GITHUB_ACTIONS", "").lower() == "true"
    if (is_ci or parts[0] in runner_os) and (
        len(parts) not in (3, 4)
        or not all(parts)
        or parts[0] not in runner_os
    ):
        raise CacheError(f"incomplete runner image identity in {label}")
    return value


def canonical_runner_environment(value: str) -> str:
    """Canonical Surface identity for a GitHub-hosted runner mint.

    ImageVersion is deliberately excluded (see validated_environment), so a
    consumer that mints the 4-part OS/arch/ImageOS/ImageVersion identity for
    its own component caches (Portable QEMU does, for kernel/base reuse)
    must still resolve the producer's 3-part Surface fingerprint. Without
    this normalization the Portable consumer looked up a fingerprint no
    producer ever publishes and failed with "Verified canonical Surface
    EROFS unavailable" on every run. Only the runner-derived identity is
    normalized: an explicitly pinned producer identity keeps its exact
    suffix, which distinguishes real producers (ordax-builder/v1 vs /v2).
    """
    value = validated_environment(value)
    parts = value.split("/")
    if len(parts) == 4:
        return "/".join(parts[:3])
    return value


def environment() -> str:
    # EROFS provenance describes the *producer* environment. The OS release pipeline
    # and QEMU consumers may run on independent hosted runner images, but
    # must resolve the same exact producer fingerprint and verify its bytes.
    producer = os.environ.get("ORDAX_SURFACE_PRODUCER_ENVIRONMENT", "").strip()
    if producer:
        producer = validated_environment(producer, "Surface producer environment")
        runner_os = os.environ.get("RUNNER_OS", "")
        runner_arch = os.environ.get("RUNNER_ARCH", "")
        if runner_os and runner_arch and not producer.startswith(f"{runner_os}/{runner_arch}/"):
            raise CacheError("Surface producer OS/architecture differs from consumer")
        return producer
    value = os.environ.get("ORDAX_COMPONENT_CACHE_ENVIRONMENT", "").strip()
    if not value:
        if os.environ.get("GITHUB_ACTIONS", "").lower() == "true":
            raise CacheError("CI cache environment is required")
        return "local-unpinned"
    return canonical_runner_environment(value)


def input_files(root: Path = ROOT) -> list[Path]:
    root = root.resolve()
    files: list[Path] = []
    for relative in INPUTS:
        path = root / relative
        if path.is_symlink() or not path.is_file():
            raise CacheError(f"build input is missing or unsafe: {relative}")
        resolved = path.resolve()
        if root not in resolved.parents:
            raise CacheError(f"build input escapes repository: {relative}")
        files.append(resolved)
    # Vendored Buildroot external packages (grim/wtype/wlrctl) are build
    # inputs: any byte change there must mint a new artifact fingerprint.
    external = root / "bootstrap/surface-runtime/external"
    if external.is_symlink() or not external.is_dir():
        raise CacheError("vendored Surface external tree missing or unsafe")
    for path in sorted(external.rglob("*")):
        if path.is_dir() and not path.is_symlink():
            continue
        if path.is_symlink() or not path.is_file():
            raise CacheError(f"vendored Surface input unsafe: {path}")
        resolved = path.resolve()
        if root not in resolved.parents:
            raise CacheError("vendored Surface input escapes repository")
        files.append(resolved)
    return files


def semantic_build_sources(root: Path) -> dict:
    """Resolve only Base/kernel fields that affect the compiled Surface ABI."""
    root = root.resolve()

    def read(relative: str, schema: str) -> dict:
        path = root / relative
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)() or not path.is_file():
            raise CacheError(f"build source contract missing or unsafe: {relative}")
        resolved = path.resolve()
        if root not in resolved.parents or resolved.stat().st_size > 1 << 20:
            raise CacheError(f"build source contract outside canonical bounds: {relative}")
        try:
            data = json.loads(resolved.read_text(encoding="utf-8"))
        except (ValueError, OSError, UnicodeError) as exc:
            raise CacheError(f"invalid build source contract: {relative}") from exc
        if not isinstance(data, dict) or data.get("$schema") != schema:
            raise CacheError(f"build source contract schema differs: {relative}")
        return data

    base = read(BUILDROOT_CONTRACT, "prototype-ordax.independent-base-experiment/1")
    kernel = read(KERNEL_CONTRACT, "prototype-ordax.kernel-source/1")
    buildroot = base.get("buildroot")
    if not isinstance(buildroot, dict):
        raise CacheError("canonical Buildroot source is absent")
    version = buildroot.get("version")
    digest = buildroot.get("sha256")
    if not isinstance(version, str) or re.fullmatch(r"\d{4}\.\d{2}", version) is None:
        raise CacheError("canonical Buildroot version is invalid")
    if buildroot.get("url") != f"https://buildroot.org/downloads/buildroot-{version}.tar.xz":
        raise CacheError("canonical Buildroot archive URL drift")
    if not isinstance(digest, str) or SHA256.fullmatch(digest) is None:
        raise CacheError("canonical Buildroot SHA-256 invalid")
    headers = kernel.get("version")
    if not isinstance(headers, str) or re.fullmatch(r"\d+\.\d+\.\d+", headers) is None:
        raise CacheError("canonical Linux headers version invalid")
    return {
        "buildroot": {"version": version, "url": buildroot["url"], "sha256": digest},
        "kernel_headers_version": headers,
    }


def fingerprint(
    root: Path = ROOT,
    *,
    build_environment: str | None = None,
) -> str:
    # The compiled EROFS depends on the graphical implementation, defconfig,
    # Buildroot archive identity, and kernel header version. A changed Wi-Fi
    # profile or detached upstream kernel signature cannot change these bytes.
    root = root.resolve()
    build_environment = validated_environment(build_environment, "build environment") if build_environment is not None else environment()
    digest = hashlib.sha256()
    digest.update((FINGERPRINT_VERSION + "\0" + build_environment + "\0").encode())
    for path in input_files(root):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode())
        digest.update(b"\0")
        digest.update(str(path.stat().st_size).encode("ascii"))
        digest.update(b"\0")
        digest.update(sha256_file(path).encode("ascii"))
        digest.update(b"\0")
    semantic = json.dumps(semantic_build_sources(root), sort_keys=True, separators=(",", ":"))
    digest.update(b"semantic-build-contract\0")
    digest.update(semantic.encode("utf-8"))
    return digest.hexdigest()


def redirected_path(path: Path) -> bool:
    # A normal leaf inside a redirected parent is just as unsafe as a
    # redirected leaf. Inspect the original path before resolve(), including
    # junctions on Windows, rather than trusting the resolved destination.
    if ".." in path.parts:
        return True
    for candidate in (path, *path.parents):
        try:
            if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
                return True
        except OSError:
            # Windows can reject traversing an untrusted junction/mount.
            # An uninspectable path must never become a cache authority.
            return True
    return False


def verified_output_dir(path: Path) -> Path:
    if redirected_path(path) or not path.is_dir():
        raise CacheError("Surface output directory is missing or unsafe")
    return path.resolve()


def provenance(out_dir: Path) -> dict:
    path = out_dir / "provenance.json"
    if path.is_symlink() or not path.is_file():
        raise CacheError("Surface provenance is missing or unsafe")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CacheError(f"cannot read Surface provenance: {exc}") from exc
    if value.get("$schema") != "prototype-ordax.surface-runtime-provenance/1":
        raise CacheError("unexpected Surface provenance schema")
    return value


def artifact_entries(out_dir: Path) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for name in ("provenance.json", "native-surface-runtime.erofs"):
        path = out_dir / name
        if path.is_symlink() or not path.is_file():
            raise CacheError(f"Surface artifact is missing or unsafe: {name}")
        result[name] = {"sha256": sha256_file(path), "size": path.stat().st_size}
    return result


def symbol_sidecar_entry(out_dir: Path, prov: dict) -> dict | None:
    """Digest/binding record for the optional symbol sidecar.

    Returns None when the producer did not collect a sidecar (the
    historical component shape). A partial or redirected sidecar is
    corruption, not absence, and a sidecar keyed to another rootfs is
    another build's evidence: both fail closed here.
    """
    manifest_path = out_dir / SIDECAR_MANIFEST
    archive_path = out_dir / SIDECAR_ARCHIVE
    if (not manifest_path.exists() and not manifest_path.is_symlink()
            and not archive_path.exists() and not archive_path.is_symlink()):
        return None
    if (manifest_path.is_symlink() or not manifest_path.is_file()
            or archive_path.is_symlink() or not archive_path.is_file()):
        raise CacheError("Surface symbol sidecar is incomplete or unsafe")
    try:
        sidecar = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CacheError(f"cannot read Surface symbol sidecar: {exc}") from exc
    if not isinstance(sidecar, dict) or sidecar.get("$schema") != SIDECAR_SCHEMA:
        raise CacheError("unexpected Surface symbol sidecar schema")
    if sidecar.get("rootfs_tar_sha256") != prov.get("rootfs_tar_sha256"):
        raise CacheError("Surface symbol sidecar is keyed to another rootfs")
    archive_meta = sidecar.get("archive")
    if not isinstance(archive_meta, dict) or archive_meta.get("name") != SIDECAR_ARCHIVE:
        raise CacheError("Surface symbol sidecar archive record is invalid")
    if (archive_meta.get("sha256") != sha256_file(archive_path)
            or archive_meta.get("size") != archive_path.stat().st_size):
        raise CacheError("Surface symbol sidecar archive bytes changed")
    return {
        "manifest": {"sha256": sha256_file(manifest_path), "size": manifest_path.stat().st_size},
        "archive": {"sha256": archive_meta["sha256"], "size": archive_meta["size"]},
        "rootfs_tar_sha256": sidecar["rootfs_tar_sha256"],
    }


def record(out_dir: Path, source_commit: str, root: Path = ROOT) -> dict:
    source_commit = exact_commit(source_commit, "source commit")
    out_dir = verified_output_dir(out_dir)
    manifest_path = out_dir / MANIFEST
    if manifest_path.exists() or manifest_path.is_symlink():
        raise CacheError("Surface cache manifest already exists")
    prov = provenance(out_dir)
    prov_commit = exact_commit(str(prov.get("source_commit", "")), "provenance source commit")
    if prov_commit != source_commit:
        raise CacheError("fresh Surface provenance is not bound to exact source commit")
    value = {
        "$schema": SCHEMA,
        "fingerprint_version": FINGERPRINT_VERSION,
        "input_fingerprint": fingerprint(root),
        "execution_environment": environment(),
        "build_source_commit": source_commit,
        "artifacts": artifact_entries(out_dir),
    }
    sidecar = symbol_sidecar_entry(out_dir, prov)
    if sidecar is not None:
        # Bound into the cache manifest under the input fingerprint:
        # the sidecar is citable evidence for this exact component,
        # not a third member of the strict artifact set.
        value["symbol_sidecar"] = sidecar
    manifest_path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return value


def manifest_identity(out_dir: Path) -> tuple[dict, str, str]:
    out_dir = verified_output_dir(out_dir)
    manifest_path = out_dir / MANIFEST
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise CacheError("Surface cache manifest is missing or unsafe")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CacheError(f"cannot read Surface cache manifest: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("$schema") != SCHEMA or manifest.get("fingerprint_version") != FINGERPRINT_VERSION:
        raise IncompatibleManifestError("Surface cache manifest schema/version mismatch")
    try:
        build_environment = validated_environment(
            str(manifest.get("execution_environment", "")),
            "manifest build environment",
        )
    except CacheError as exc:
        # A producer recorded before the identity contract (e.g. the old
        # Linux/X64// mint) is another generation, not corruption of the
        # requested artifact: skip it during candidate selection.
        raise IncompatibleManifestError(str(exc)) from exc
    manifest_fingerprint = str(manifest.get("input_fingerprint", ""))
    if SHA256.fullmatch(manifest_fingerprint) is None:
        raise IncompatibleManifestError("invalid Surface input fingerprint")
    return manifest, build_environment, manifest_fingerprint


def compatible_input_identity(out_dir: Path, root: Path = ROOT) -> bool:
    """Cheap candidate selection only; does not authorize artifact bytes."""
    # An older producer manifest (previous schema/fingerprint version or
    # identity generation) is a well-formed but incompatible candidate,
    # not corruption: selection returns False (exit 3) so the caller tries
    # the next producer instead of failing the publish (run 48984195946).
    # Malformed manifests still raise through manifest_identity.
    try:
        _, build_environment, manifest_fingerprint = manifest_identity(out_dir)
    except IncompatibleManifestError:
        return False
    configured_producer = os.environ.get("ORDAX_SURFACE_PRODUCER_ENVIRONMENT", "").strip()
    if configured_producer and build_environment != environment():
        return False
    return manifest_fingerprint == fingerprint(root, build_environment=build_environment)


def verify(
    out_dir: Path,
    integration_commit: str,
    receipt: Path,
    *,
    cache_hit: bool,
    consumer: bool = False,
    root: Path = ROOT,
) -> dict:
    integration_commit = exact_commit(integration_commit, "integration commit")
    out_dir = verified_output_dir(out_dir)
    manifest, build_environment, manifest_fingerprint = manifest_identity(out_dir)
    verification_environment = environment()
    # A hosted consumer may differ from its producer, but an explicitly
    # pinned producer identity must never silently drift.
    producer_pinned = bool(os.environ.get("ORDAX_SURFACE_PRODUCER_ENVIRONMENT", "").strip())
    if (not consumer or producer_pinned) and build_environment != verification_environment:
        raise CacheError("cached Surface execution environment changed")
    fingerprint_environment = build_environment if consumer else None
    expected_fingerprint = fingerprint(root, build_environment=fingerprint_environment)
    if manifest_fingerprint != expected_fingerprint:
        raise CacheError("cached Surface build inputs changed")
    build_commit = exact_commit(str(manifest.get("build_source_commit", "")), "build source commit")
    prov_commit = exact_commit(str(provenance(out_dir).get("source_commit", "")), "provenance source commit")
    if prov_commit != build_commit:
        raise CacheError("cached Surface provenance disagrees with build commit")
    actual = artifact_entries(out_dir)
    expected = manifest.get("artifacts")
    if not isinstance(expected, dict) or set(expected) != set(actual):
        raise CacheError("cached Surface artifact set mismatch")
    for name, current in actual.items():
        saved = expected[name]
        if not isinstance(saved, dict):
            raise CacheError(f"invalid Surface cache entry: {name}")
        if saved.get("sha256") != current["sha256"] or saved.get("size") != current["size"]:
            raise CacheError(f"cached Surface bytes changed: {name}")
        if SHA256.fullmatch(str(saved.get("sha256", ""))) is None:
            raise CacheError(f"invalid Surface digest: {name}")
    if not cache_hit and build_commit != integration_commit:
        raise CacheError("fresh Surface build is not bound to integration commit")
    result = {
        "$schema": REUSE_SCHEMA,
        "status": "verified",
        "input_fingerprint": expected_fingerprint,
        "execution_environment": build_environment,
        "verification_environment": verification_environment,
        "consumer_verification": bool(consumer),
        "build_source_commit": build_commit,
        "integration_source_commit": integration_commit,
        "reused": bool(cache_hit),
        "provenance_rewritten": False,
        "artifacts": actual,
    }
    recorded_sidecar = manifest.get("symbol_sidecar")
    if recorded_sidecar is not None:
        # The producer bound a sidecar into this component's identity:
        # it must still be present, byte-identical and keyed to this
        # rootfs, or the cached component fails closed like any other
        # recorded byte. A manifest without the key verifies as before.
        if symbol_sidecar_entry(out_dir, provenance(out_dir)) != recorded_sidecar:
            raise CacheError("cached Surface symbol sidecar changed")
        result["symbol_sidecar"] = recorded_sidecar
    if redirected_path(receipt):
        raise CacheError("Surface receipt destination is unsafe")
    receipt = receipt.resolve()
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    fp = sub.add_parser("fingerprint")
    fp.add_argument("--github-output", type=Path)
    sub.add_parser("list-inputs")
    compatibility = sub.add_parser("compatible-inputs")
    compatibility.add_argument("--out", required=True, type=Path)
    rec = sub.add_parser("record")
    rec.add_argument("--out", required=True, type=Path)
    rec.add_argument("--source-commit", required=True)
    ver = sub.add_parser("verify")
    ver.add_argument("--out", required=True, type=Path)
    ver.add_argument("--integration-commit", required=True)
    ver.add_argument("--receipt", required=True, type=Path)
    ver.add_argument("--cache-hit", required=True, choices=("true", "false"))
    ver.add_argument("--consumer", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "fingerprint":
            value = fingerprint()
            print(value)
            if args.github_output:
                with args.github_output.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(f"fingerprint={value}\n")
        elif args.command == "list-inputs":
            print("\n".join(INPUTS))
        elif args.command == "compatible-inputs":
            # 3 is a well-formed, different identity. A malformed receipt
            # or unreadable source is still an error and must stop reuse.
            return 0 if compatible_input_identity(args.out) else 3
        elif args.command == "record":
            print(json.dumps(record(args.out, args.source_commit), sort_keys=True))
        else:
            print(json.dumps(verify(
                args.out,
                args.integration_commit,
                args.receipt,
                cache_hit=args.cache_hit == "true",
                consumer=args.consumer,
            ), sort_keys=True))
        return 0
    except (CacheError, OSError) as exc:
        print(f"independent-surface-component-cache: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
