#!/usr/bin/env python3
"""Inventory disposable integration clones on the owner's PC; dry-run first.

Root cause this guards: integration fronts created throwaway clones next to
the canonical checkout (``integ10-clone``, ``integ1214*``, ``ordax-*-clone*``,
``*.del-tmp`` renames) and, with the PC saturated, never removed them. The
owner's rule is one folder per repository under ``Documents/GitHub`` on
``main``; everything else disposable must go, but only with proof that no
unique work lives in it.

Safety contract:
- dry-run by default; removal needs an explicit ``--apply`` and re-inspects
  every candidate immediately before deleting it;
- a clone is only *removable* when ALL of these hold: its name matches a
  known disposable pattern, it is not the canonical
  ``<canonical-root>/<repo>`` folder, another copy of the same remote
  exists (canonical or non-disposable), the tree is clean, there is no
  stash, no local branch or HEAD commit outside the local
  ``origin/main`` ref, no linked worktrees, no ``index.lock``, no
  top-level secret-looking file (``.env*``, ``*.key``, ``*.pem``), it is
  older than ``--min-age-hours`` and no live process stands in it
  (checked via /proc where available);
- never fetches: ``origin/main`` is the local ref, so a stale ref only
  ever over-blocks (unique-commit false positives), never under-blocks;
- non-git ``*.del-tmp`` folders are reported blocked, never auto-removed:
  their contents are unknown;
- symlinks/junctions are never followed or removed;
- git runs with ``GIT_OPTIONAL_LOCKS=0`` so inventorying does not fight
  fronts that are using the PC.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time

DISPOSABLE_PATTERNS = [
    re.compile(r"^integ\d*.*-clone.*$", re.IGNORECASE),
    re.compile(r"^integ\d+.*$", re.IGNORECASE),
    re.compile(r"^ordax-.*-clone.*$", re.IGNORECASE),
    re.compile(r"^.*-clone(-\d+)?$", re.IGNORECASE),
    re.compile(r"^.*\.del-tmp$", re.IGNORECASE),
    re.compile(r"^.*-scratch.*$", re.IGNORECASE),
]
SECRET_TOP_LEVEL = re.compile(r"^(\.env(\..*)?|.*\.(key|pem))$", re.IGNORECASE)
GIT_TIMEOUT_SECONDS = 60


def is_disposable_name(name: str) -> bool:
    return any(pattern.match(name) for pattern in DISPOSABLE_PATTERNS)


def git(path: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS, env=env,
    )


def git_out(path: Path, *args: str) -> str | None:
    try:
        result = git(path, *args)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def repo_slug(remote_url: str | None) -> str | None:
    if not remote_url:
        return None
    url = remote_url.strip().removesuffix(".git").rstrip("/")
    match = re.search(r"[:/]([^/:]+/[^/]+)$", url)
    return match.group(1).lower() if match else None


def tree_bytes(path: Path) -> int:
    total = 0
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        dirnames[:] = [d for d in dirnames
                       if not os.path.islink(os.path.join(dirpath, d))]
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def process_cwds() -> list[Path] | None:
    proc = Path("/proc")
    if not proc.is_dir():
        return None  # e.g. Windows: caller reports the check as unavailable
    cwds = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cwds.append(Path(os.readlink(entry / "cwd")))
        except OSError:
            pass
    return cwds


def inspect_clone(path: Path, canonical_root: Path,
                  measure_bytes: bool = True) -> dict:
    info: dict = {
        "path": str(path),
        "name": path.name,
        "disposable_name": is_disposable_name(path.name),
        "is_git": (path / ".git").exists(),
        "bytes": None,
        "classification": "other-keep",
        "blocked_by": [],
    }
    if not info["is_git"]:
        if info["disposable_name"]:
            info["classification"] = "disposable-blocked"
            info["blocked_by"] = ["non-git-unknown-contents"]
            info["bytes"] = tree_bytes(path) if measure_bytes else None
        return info

    remote = git_out(path, "remote", "get-url", "origin")
    slug = repo_slug(remote)
    info.update({
        "remote": remote,
        "slug": slug,
        "branch": git_out(path, "branch", "--show-current") or None,
        "head": git_out(path, "rev-parse", "HEAD"),
        "canonical": bool(
            slug and path.parent.resolve() == canonical_root.resolve()
            and path.name.lower() == slug.split("/")[-1]),
    })
    if info["canonical"]:
        info["classification"] = "canonical-keep"
        return info
    if not info["disposable_name"]:
        info["classification"] = "duplicate-keep"
        return info

    info["bytes"] = tree_bytes(path) if measure_bytes else None
    blocked = info["blocked_by"]
    status = git_out(path, "status", "--porcelain")
    if status is None:
        blocked.append("git-status-failed")
    elif status:
        blocked.append("dirty")
        info["dirty_entries"] = len(status.splitlines())
    stash = git_out(path, "stash", "list")
    if stash:
        blocked.append("stash")
        info["stash_entries"] = len(stash.splitlines())
    if (path / ".git" / "index.lock").exists():
        blocked.append("index-lock")
    secrets = sorted(p.name for p in path.iterdir()
                     if p.is_file() and SECRET_TOP_LEVEL.match(p.name))
    if secrets:
        blocked.append("top-level-secret-file")
        info["secret_files"] = secrets
    worktrees = git_out(path, "worktree", "list", "--porcelain") or ""
    linked = [line for line in worktrees.splitlines()
              if line.startswith("worktree ")]
    if len(linked) > 1:
        blocked.append("linked-worktrees")
        info["linked_worktrees"] = len(linked) - 1

    origin_main = git_out(path, "rev-parse", "--verify", "-q",
                          "refs/remotes/origin/main")
    if not origin_main:
        blocked.append("no-origin-main-ref")
    else:
        unique = git_out(path, "rev-list", "--count",
                         "refs/remotes/origin/main..HEAD")
        if unique is None or int(unique) > 0:
            blocked.append("unique-commits")
            info["unique_commits"] = int(unique) if unique else None
        branches = git_out(path, "for-each-ref", "--format=%(refname:short) %(objectname)",
                           "refs/heads") or ""
        unmerged = []
        for line in branches.splitlines():
            name, _, sha = line.partition(" ")
            if not sha:
                continue
            ancestor = git(path, "merge-base", "--is-ancestor", sha,
                           "refs/remotes/origin/main")
            if ancestor.returncode != 0:
                unmerged.append(name)
        if unmerged:
            blocked.append("unmerged-local-branches")
            info["unmerged_branches"] = unmerged
    return info


def inspect(roots: list[Path], canonical_root: Path,
            min_age_hours: float, measure_bytes: bool = True) -> dict:
    clones = []
    seen = set()
    for root in roots:
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            resolved = child.resolve()
            if resolved in seen or not child.is_dir() or child.is_symlink():
                continue
            seen.add(resolved)
            if not (child / ".git").exists() and not is_disposable_name(child.name):
                continue
            clones.append(inspect_clone(child, canonical_root, measure_bytes))

    # A disposable clone is only removable when the same remote survives
    # elsewhere in a copy that is itself kept.
    kept_slugs = {c["slug"] for c in clones
                  if c.get("slug") and c["classification"] in
                  ("canonical-keep", "duplicate-keep")}
    cwds = process_cwds()
    now = time.time()
    for clone in clones:
        if clone["classification"] != "other-keep" or not clone["disposable_name"]:
            continue
        blocked = clone["blocked_by"]
        if clone.get("slug") not in kept_slugs:
            blocked.append("only-copy-of-remote")
        path = Path(clone["path"])
        age_hours = (now - path.stat().st_mtime) / 3600
        clone["age_hours"] = round(age_hours, 1)
        if age_hours < min_age_hours:
            blocked.append("too-young")
        if cwds is None:
            clone["process_check"] = "unavailable-on-this-os"
        elif any(cwd == path.resolve() or path.resolve() in cwd.parents
                 for cwd in cwds):
            blocked.append("process-cwd")
        clone["classification"] = ("disposable-removable" if not blocked
                                   else "disposable-blocked")
    return {
        "roots": [str(r) for r in roots],
        "canonical_root": str(canonical_root),
        "min_age_hours": min_age_hours,
        "clones": clones,
        "reclaimable_bytes": sum(c["bytes"] or 0 for c in clones
                                 if c["classification"] == "disposable-removable"),
        "removable": [c["path"] for c in clones
                      if c["classification"] == "disposable-removable"],
    }


def remove_tree(path: Path) -> None:
    def onexc(func, target, _exc):
        os.chmod(target, stat.S_IRWXU)
        func(target)
    shutil.rmtree(path, onexc=onexc)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, action="append", dest="roots",
                        help="folder whose immediate children are inventoried "
                             "(repeatable; default: ~/Documents/GitHub and ~)")
    parser.add_argument("--canonical-root", type=Path,
                        default=Path.home() / "Documents" / "GitHub")
    parser.add_argument("--min-age-hours", type=float, default=24.0)
    parser.add_argument("--apply", action="store_true",
                        help="remove clones still classified removable after "
                             "a fresh re-inspection (default: dry-run)")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--no-bytes", action="store_true",
                        help="skip folder-size walk (light inventory on a "
                             "busy PC; reclaimable_bytes then reads 0)")
    args = parser.parse_args()

    roots = args.roots or [Path.home() / "Documents" / "GitHub", Path.home()]
    for root in roots:
        if root.resolve() == Path(root.resolve().anchor):
            parser.error(f"refusing filesystem root as scan root: {root}")

    report = inspect(roots, args.canonical_root, args.min_age_hours,
                     measure_bytes=not args.no_bytes)
    report["apply"] = args.apply
    report["removed"] = []
    report["remove_failed"] = []
    if args.apply:
        fresh = inspect(roots, args.canonical_root, args.min_age_hours,
                        measure_bytes=False)
        for target in fresh["removable"]:
            path = Path(target)
            try:
                remove_tree(path)
                if path.exists():
                    raise OSError("still exists after rmtree")
                report["removed"].append(target)
            except OSError as exc:
                report["remove_failed"].append(
                    {"path": target, "error": str(exc)})

    if args.format == "text":
        for clone in report["clones"]:
            suffix = (f" blocked_by={','.join(clone['blocked_by'])}"
                      if clone["blocked_by"] else "")
            size = (f" {clone['bytes'] / 1e6:.0f}MB"
                    if clone["bytes"] is not None else "")
            print(f"{clone['classification']:24} {clone['path']}{size}{suffix}")
        print(f"reclaimable: {report['reclaimable_bytes'] / 1e6:.0f}MB "
              f"in {len(report['removable'])} clone(s); "
              f"apply={args.apply} removed={len(report['removed'])}")
    else:
        print(json.dumps(report, indent=2))
    return 1 if report["remove_failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
