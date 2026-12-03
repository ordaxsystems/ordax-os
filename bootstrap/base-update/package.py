#!/usr/bin/env python3
"""Assemble an unsigned, candidate-only Base Update v2 archive from verified build outputs."""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat, sys, tarfile, tempfile, io
from pathlib import Path

SCHEMA = "prototype-ordax.base-update-candidate/2"
COMMIT = re.compile(r"^[0-9a-f]{40}$")
CHUNK = 1024 * 1024

class PackageError(RuntimeError):
    pass

def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()

def regular(path: Path, label: str) -> Path:
    try:
        info = path.lstat()
    except OSError as exc:
        raise PackageError(f"{label} is unavailable") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
        raise PackageError(f"{label} must be a non-empty regular non-symlink file")
    return path

def read_provenance(path: Path, schema: str, commit: str, label: str,
                    reuse_receipt: Path | None = None,
                    component: str | None = None) -> dict:
    regular(path, f"{label} provenance")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PackageError(f"{label} provenance is invalid JSON") from exc
    if not isinstance(value, dict) or value.get("$schema") != schema:
        raise PackageError(f"{label} provenance schema mismatch")
    artifacts = value.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        raise PackageError(f"{label} provenance artifact map is missing")
    if value.get("source_commit") != commit and (reuse_receipt is None or component is None):
        raise PackageError(f"{label} provenance source commit mismatch")
    if reuse_receipt is not None:
        if component is None:
            raise PackageError(f"{label} component identity is required for reuse receipt validation")
        regular(reuse_receipt, f"{label} component reuse receipt")
        try:
            receipt = json.loads(reuse_receipt.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise PackageError(f"{label} component reuse receipt is invalid JSON") from exc
        declared = receipt.get("artifacts")
        if (receipt.get("$schema") != "prototype-ordax.portable-component-reuse/1"
                or receipt.get("status") != "verified"
                or receipt.get("component") != component
                or receipt.get("integration_source_commit") != commit
                or receipt.get("build_source_commit") != value.get("source_commit")
                or receipt.get("provenance_rewritten") is not False
                or receipt.get("reused") is not True
                or not isinstance(receipt.get("input_fingerprint"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", receipt["input_fingerprint"])
                or not isinstance(receipt.get("execution_environment"), str)
                or not receipt["execution_environment"]
                or not isinstance(declared, dict) or not declared):
            raise PackageError(f"{label} component reuse receipt does not bind verified bytes to integration commit")
        for name, record in declared.items():
            if (not isinstance(name, str) or not isinstance(record, dict)
                    or not isinstance(record.get("sha256"), str)
                    or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
                    or not isinstance(record.get("size"), int) or record["size"] < 0):
                raise PackageError(f"{label} component reuse receipt artifact record is invalid")
    return value

def require_artifact_digest(provenance: dict, path: Path, label: str,
                            expected_name: str | None = None,
                            reuse_receipt: Path | None = None) -> str:
    actual = digest(path)
    if reuse_receipt is not None:
        receipt = json.loads(reuse_receipt.read_text(encoding="utf-8"))
        records = receipt.get("artifacts", {})
        matches = [record for record in records.values()
                   if isinstance(record, dict) and record.get("sha256") == actual
                   and record.get("size") == path.stat().st_size]
        if len(matches) != 1:
            raise PackageError(f"{label} bytes are not uniquely bound by the component reuse receipt")
    artifacts = provenance["artifacts"]
    matches = [name for name, value in artifacts.items() if value == actual]
    if expected_name is not None:
        if artifacts.get(expected_name) != actual:
            raise PackageError(f"{label} bytes differ from {expected_name} provenance")
    elif len(matches) != 1:
        raise PackageError(f"{label} must match exactly one provenance artifact")
    return actual

def build_package(stable_base: Path, kernel: Path, initramfs: Path,
                  stable_provenance: Path, kernel_provenance: Path,
                  initramfs_provenance: Path, out: Path, source_commit: str,
                  stable_reuse_receipt: Path | None = None,
                  kernel_reuse_receipt: Path | None = None) -> dict:
    if not COMMIT.fullmatch(source_commit):
        raise PackageError("source commit must be lowercase 40-hex")
    stable_base, kernel, initramfs = (
        regular(stable_base, "Stable Base EROFS"),
        regular(kernel, "kernel image"),
        regular(initramfs, "initramfs image"),
    )
    stable = read_provenance(stable_provenance,
        "prototype-ordax.independent-base-provenance/1", source_commit, "Stable Base",
        stable_reuse_receipt, "independent-base-stable")
    if stable.get("status") != "candidate-build-only" or stable.get("profile") != "stable-mvp":
        raise PackageError("Stable Base must be the exact stable-mvp candidate")
    stable_sha = require_artifact_digest(stable, stable_base, "Stable Base", "independent-base.erofs", stable_reuse_receipt)
    with stable_base.open("rb") as stream:
        stream.seek(1024)
        if stream.read(4) != bytes((0xe2, 0xe1, 0xf5, 0xe0)):
            raise PackageError("Stable Base candidate is not EROFS")
    kernel_info = read_provenance(kernel_provenance,
        "prototype-ordax.kernel-provenance/1", source_commit, "kernel",
        kernel_reuse_receipt, "kernel")
    kernel_sha = require_artifact_digest(kernel_info, kernel, "kernel", reuse_receipt=kernel_reuse_receipt)
    initramfs_info = read_provenance(initramfs_provenance,
        "prototype-ordax.initramfs-provenance/1", source_commit, "initramfs")
    initramfs_sha = require_artifact_digest(initramfs_info, initramfs, "initramfs", "initramfs.cpio.gz")
    descriptor = {
        "$schema": SCHEMA,
        "kernel_sha256": kernel_sha,
        "initramfs_sha256": initramfs_sha,
        "stable_base_sha256": stable_sha,
    }
    descriptor_bytes = (json.dumps(descriptor, sort_keys=True, separators=(",", ":")) + "\n").encode()
    out = out.absolute()
    parent = out.parent
    if parent.is_symlink() or not parent.is_dir():
        raise PackageError("output parent must be an existing real directory")
    if out.exists() or out.is_symlink():
        raise PackageError("refusing to overwrite an existing system.tar")
    fd, temp_name = tempfile.mkstemp(prefix=".ordax-base-update-", suffix=".tar", dir=parent)
    os.close(fd)
    temporary = Path(temp_name)
    try:
        with temporary.open("wb") as raw:
            with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as archive:
                for name, source, payload in (
                    ("system/base-update/candidate.json", None, descriptor_bytes),
                    ("system/base-update/stable-base.erofs", stable_base, None),
                ):
                    info = tarfile.TarInfo(name)
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mtime = 0
                    info.mode = 0o644
                    info.type = tarfile.REGTYPE
                    if payload is not None:
                        info.size = len(payload)
                        archive.addfile(info, io.BytesIO(payload))
                    else:
                        info.size = source.stat().st_size
                        with source.open("rb") as stream:
                            archive.addfile(info, stream)
            raw.flush()
            os.fsync(raw.fileno())
        with tarfile.open(temporary, "r:") as archive:
            members = archive.getmembers()
            if [m.name for m in members] != [
                "system/base-update/candidate.json",
                "system/base-update/stable-base.erofs",
            ] or any(not m.isfile() for m in members):
                raise PackageError("assembled system.tar has an unexpected member set")
            descriptor_stream = archive.extractfile(members[0])
            if descriptor_stream is None or descriptor_stream.read() != descriptor_bytes:
                raise PackageError("assembled candidate descriptor failed read-back")
            image_stream = archive.extractfile(members[1])
            if image_stream is None:
                raise PackageError("assembled Stable Base image failed read-back")
            image_hash = hashlib.sha256()
            for chunk in iter(lambda: image_stream.read(CHUNK), b""):
                image_hash.update(chunk)
            if image_hash.hexdigest() != stable_sha:
                raise PackageError("Stable Base bytes changed while assembling system.tar")
        os.link(temporary, out)
        temporary.unlink()
    except Exception:
        try: temporary.unlink()
        except FileNotFoundError: pass
        raise
    return {
        "status": "candidate-package-built-only",
        "source_commit": source_commit,
        "manifest_schema": "prototype-ordax.release-manifest/1",
        "artifact": "system.tar",
        "system_tar_sha256": digest(out),
        "system_tar_size": out.stat().st_size,
        "candidate_schema": SCHEMA,
        "stable_base_sha256": stable_sha,
        "kernel_sha256": kernel_sha,
        "initramfs_sha256": initramfs_sha,
        "signed": False, "published": False,
        "activation_authorized": False, "physical_write_authorized": False,
    }

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("build",))
    for name in ("stable-base", "kernel", "initramfs", "stable-provenance",
                 "kernel-provenance", "initramfs-provenance", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--stable-reuse-receipt", type=Path)
    parser.add_argument("--kernel-reuse-receipt", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build_package(args.stable_base, args.kernel, args.initramfs,
            args.stable_provenance, args.kernel_provenance, args.initramfs_provenance,
            args.out, args.source_commit, args.stable_reuse_receipt,
            args.kernel_reuse_receipt), sort_keys=True, indent=2))
        return 0
    except (PackageError, OSError, tarfile.TarError) as exc:
        print(f"base-update-package: ERROR: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
