#!/usr/bin/env python3
"""Report/remove disposable OrdaX worktrees left under a small tmpfs.

Root cause this guards: parallel fronts created full worktrees under /tmp
(a 512 MiB tmpfs on the dev VM) and never removed them, so /tmp filled and
unrelated work started failing. Worktrees belong in the workspace; this
tool only cleans the ones already stranded in tmp.

Safety contract:
- dry-run by default; removal needs --apply;
- only registered worktrees of this repository, under --tmp-root;
- never the main worktree, never a dirty worktree (unintegrated work),
  never one younger than --min-age-minutes, never one a live process
  is standing in;
- removal is plain `git worktree remove` (no --force), so git itself
  refuses anything this tool misjudged.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True, capture_output=True, text=True,
    ).stdout


def worktrees(repo: Path) -> list[Path]:
    paths = []
    for line in git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            paths.append(Path(line[len("worktree "):]))
    return paths


def tree_bytes(path: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path, followlinks=False):
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def process_cwds() -> list[Path]:
    cwds = []
    proc = Path("/proc")
    if not proc.is_dir():
        return cwds
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cwds.append(Path(os.readlink(entry / "cwd")))
        except OSError:
            pass
    return cwds


def inspect(repo: Path, tmp_root: Path, min_age_minutes: float) -> list[dict]:
    registered = worktrees(repo)
    main = registered[0].resolve() if registered else None
    tmp_root = tmp_root.resolve()
    cwds = process_cwds()
    now = time.time()
    report = []
    for path in registered:
        resolved = path.resolve()
        if resolved == main or tmp_root not in resolved.parents:
            continue
        dirty = bool(git(path, "status", "--porcelain").strip()) if path.is_dir() else True
        age_minutes = (now - path.stat().st_mtime) / 60 if path.exists() else 0.0
        in_use = any(cwd == resolved or resolved in cwd.parents for cwd in cwds)
        reasons = []
        if dirty:
            reasons.append("dirty")
        if age_minutes < min_age_minutes:
            reasons.append("too-young")
        if in_use:
            reasons.append("process-cwd")
        report.append({
            "path": str(path),
            "bytes": tree_bytes(path) if path.is_dir() else 0,
            "dirty": dirty,
            "age_minutes": round(age_minutes, 1),
            "in_use": in_use,
            "removable": not reasons,
            "blocked_by": reasons,
        })
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--tmp-root", type=Path, default=Path("/tmp"))
    parser.add_argument("--min-age-minutes", type=float, default=60.0)
    parser.add_argument("--apply", action="store_true",
                        help="actually remove removable worktrees (default: dry-run)")
    args = parser.parse_args()

    report = inspect(args.repo, args.tmp_root, args.min_age_minutes)
    removed = []
    if args.apply:
        for item in report:
            if item["removable"]:
                git(args.repo, "worktree", "remove", item["path"])
                removed.append(item["path"])
        if removed:
            git(args.repo, "worktree", "prune")
    print(json.dumps({
        "tmp_root": str(args.tmp_root),
        "apply": args.apply,
        "worktrees": report,
        "removed": removed,
        "reclaimable_bytes": sum(i["bytes"] for i in report if i["removable"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
