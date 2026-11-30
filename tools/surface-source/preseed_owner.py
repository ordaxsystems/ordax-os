#!/usr/bin/env python3
"""Preseed exact pinned visual Surface in an OFFLINE Owner/Development USB image.

This runs in the OS-owned Owner/Development composition process against the disposable, file-backed
out/dev-base/rootfs, never on a physical device or at runtime. The result is
the same Supervisor-owned immutable release slot used after Git updates.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

SHA = re.compile(r"[0-9a-f]{40}\Z")
VISUALS = ("system/surface/ui", "system/surface/workspace")


class PreseedError(ValueError):
    pass


def git_head(path: Path) -> str:
    got = subprocess.run(
        ["git", "-c", f"safe.directory={path}", "-C", str(path), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=False,
    )
    if got.returncode or not SHA.fullmatch(got.stdout.strip()):
        raise PreseedError(f"not an exact Git checkout: {path}")
    return got.stdout.strip()


def regular_tree(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        raise PreseedError(f"missing real source directory: {path}")
    for directory, folders, files in os.walk(path, followlinks=False):
        for name in [*folders, *files]:
            item = Path(directory) / name
            mode = item.lstat().st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise PreseedError("linked/special file forbidden in Owner source: " + str(item))


def preseed(repo: Path, assembled: Path, rootfs: Path, sha: str) -> dict:
    repo = repo.absolute()
    assembled = assembled.absolute()
    rootfs = rootfs.absolute()
    if not SHA.fullmatch(sha):
        raise PreseedError("Owner OS SHA must be a lowercase 40-hex commit")
    if repo.is_symlink() or not repo.is_dir() or git_head(repo) != sha:
        raise PreseedError("Owner OS checkout not at exact candidate commit")
    expected_rootfs = repo / "out/dev-base/rootfs"
    if rootfs != expected_rootfs or rootfs.is_symlink() or not rootfs.is_dir():
        raise PreseedError("only the disposable Owner/Development out/dev-base/rootfs is writable")
    if assembled == rootfs or assembled == repo or assembled.is_symlink():
        raise PreseedError("assembled source and target must be separate regular trees")
    source = assembled / "system"
    regular_tree(source)
    lock = json.loads((repo / "docs/contracts/surface-source.json").read_text())
    receipt = json.loads((source / "surface/source-provenance.json").read_text())
    if lock.get("status") != "canonical":
        raise PreseedError("offline Owner preload is only valid after canonical visual cutover")
    if (receipt.get("os_commit") != sha
            or lock.get("$schema") != "prototype-ordax.surface-source/2"
            or lock.get("source_ref") != "same-commit"
            or receipt.get("$schema") != "prototype-ordax.surface-assembly/2"
            or receipt.get("surface_source_commit") != sha
            or receipt.get("surface_source_repository") != "ordaxsystems/ordax-os"
            or receipt.get("single_visual_source") is not True):
        raise PreseedError("assembled Surface source receipt does not match exact OS lock")
    checkout = rootfs / "workspace/ordax"
    if not checkout.is_dir() or git_head(checkout) != sha:
        raise PreseedError("preloaded Owner/Development Git checkout differs from the release owner")
    status = subprocess.run(
        ["git", "-c", f"safe.directory={checkout}", "-C", str(checkout), "status", "--porcelain"],
        capture_output=True, text=True, check=True,
    )
    if status.stdout.strip():
        raise PreseedError("Owner Git checkout is dirty")
    current = rootfs / "state/ordax/current-commit"
    if not current.is_file() or current.read_text().strip() != sha:
        raise PreseedError("Owner durable current-commit is missing/mismatched")
    for rel in VISUALS:
        visual = assembled / rel
        regular_tree(visual)
    # Verify against committed OS blobs, not only a self-declared assembly
    # fingerprint. This must finish before any disposable slot is written.
    module_path = Path(__file__).resolve().parent / "materialize.py"
    spec = importlib.util.spec_from_file_location("ordax_preseed_same_commit_visual", module_path)
    if spec is None or spec.loader is None:
        raise PreseedError("canonical visual Git verifier unavailable")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    try:
        verifier.verify_staged_visuals(repo, source, receipt)
    except (verifier.SurfaceSourceError, OSError, ValueError) as exc:
        raise PreseedError("Owner preseed visual differs from committed OS Git") from exc

    # Surface bytes come from this OS commit. Intelligence, when activated,
    # remains a separately verified non-activating source in the same slot.
    intelligence_lock_file = repo / "docs/contracts/intelligence-source.json"
    intelligence = None
    if intelligence_lock_file.is_file():
        pinned = json.loads(intelligence_lock_file.read_text(encoding="utf-8"))
        if pinned.get("status") not in ("integration-candidate", "canonical"):
            raise PreseedError("unrecognized Intelligence source status")
        receipt_path = source / "intelligence/source-provenance.json"
        if pinned["status"] != "canonical" and receipt_path.exists():
            raise PreseedError("unpromoted Intelligence candidate cannot replace Owner boot code")
        if pinned["status"] == "canonical":
            module_path = Path(__file__).resolve().parents[2] / "tools/native-release-assembly/build.py"
            spec = importlib.util.spec_from_file_location("ordax_preseed_intelligence_binding", module_path)
            if spec is None or spec.loader is None:
                raise PreseedError("canonical Intelligence source verifier unavailable")
            verifier = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(verifier)
            try:
                intelligence = verifier.verify_canonical_intelligence_system(source)
            except (ValueError, OSError) as exc:
                raise PreseedError("exact Intelligence source proof cannot be verified") from exc
            if intelligence["activation_authorized"] is not False:
                raise PreseedError("Intelligence source attempted activation")

    releases = rootfs / "state/ordax/releases"
    if releases.is_symlink() or not releases.parent.is_dir():
        raise PreseedError("Owner release destination is unsafe")
    releases.mkdir(mode=0o755, exist_ok=True)
    slot = releases / sha
    if slot.exists() or slot.is_symlink():
        raise PreseedError("a prepared Owner release cannot be overwritten")
    stage = Path(tempfile.mkdtemp(prefix=".owner-pinned-stage-", dir=releases))
    try:
        shutil.copytree(source, stage / "system", symlinks=False)
        lines = []
        fingerprint = hashlib.sha256()
        count = 0
        for visual in VISUALS:
            folder = stage / visual
            regular_tree(folder)
            for item in sorted(folder.rglob("*"), key=lambda x: os.fsencode(x.relative_to(stage).as_posix())):
                if not item.is_file():
                    continue
                if item.is_symlink():
                    raise PreseedError("unsafe visual symlink")
                name = item.relative_to(stage).as_posix()
                if "\n" in name or "\r" in name or "\\" in name:
                    raise PreseedError("unsupported visual filename")
                payload_digest = hashlib.sha256(item.read_bytes()).digest()
                fingerprint.update(name.encode("utf-8") + b"\0")
                fingerprint.update(payload_digest)
                lines.append(f"{payload_digest.hex()}  {name}\n")
                count += 1
        if count != receipt.get("visual_file_count"):
            raise PreseedError("visual file count differs from verified pinned source")
        if fingerprint.hexdigest() != receipt.get("visual_source_sha256"):
            raise PreseedError("visual bytes differ from the verified pinned source fingerprint")
        if intelligence is not None:
            # A Native CI receipt is never runtime authority. Owner slots
            # have one offline hash manifest and the exact OS/source identity.
            manifest = []
            source_paths = [
                item.relative_to(repo).as_posix()
                for item in (repo / "system/intelligence/src").rglob("*.mjs")
            ]
            source_paths.append("system/intelligence/tools/inference-builder/build.py")
            source_paths.extend([
                "system/services/intelligence/runtime.mjs",
                "system/services/intelligence/model-router.mjs",
                "system/services/local-ai/runtime.mjs",
                "system/services/local-ai/completion-stream.mjs",
                "system/services/local-ai/model-compatibility.mjs",
            ])
            for relative in source_paths:
                file = stage / relative
                if file.is_symlink() or not file.is_file():
                    raise PreseedError("missing real Owner Intelligence source or OS wrapper")
                manifest.append(f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.relative_to(stage).as_posix()}\n")
            (stage / ".intelligence-file-hashes").write_text("".join(manifest), encoding="utf-8")
            (stage / ".intelligence-source-sha").write_text(sha + "\n", encoding="ascii")
        (stage / ".surface-file-hashes").write_text("".join(lines), encoding="utf-8")
        (stage / ".sha").write_text(sha + "\n", encoding="ascii")
        (stage / ".surface-source-sha").write_text(sha + "\n", encoding="ascii")
        (stage / ".ready").write_text("ready\n", encoding="ascii")
        regular_tree(stage)
        os.rename(stage, slot)
        return {"os_commit": sha, "surface_commit": sha,
                "intelligence_commit": sha if intelligence is not None else None,
                "intelligence_files": len(source_paths) if intelligence is not None else 0,
                "visual_files": count, "target": str(slot), "physical_device_written": False}
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo-root", type=Path, required=True)
    ap.add_argument("--assembled-root", type=Path, required=True)
    ap.add_argument("--rootfs", type=Path, required=True)
    ap.add_argument("--os-commit", required=True)
    args = ap.parse_args()
    print(json.dumps(preseed(args.repo_root, args.assembled_root, args.rootfs, args.os_commit), sort_keys=True))


if __name__ == "__main__":
    main()
