#!/usr/bin/env python3
"""Owner-direct disk: usage by state area + bounded cache cleanup.

The owner can see where the state disk went and reclaim cache space
without barriers -- and without any risk to owner data:

- ``disk_usage`` reports the filesystem totals plus bytes/files per area
  of the state root (top-level entries, with ``ordax/*`` broken out),
  each classified ``cache`` / ``owner-data`` / ``system`` / ``other``.
  The scan is bounded (``max_entries``) and never follows symlinks;
  a truncated scan says so instead of presenting partial numbers as
  complete.  Hardlinked files count once toward totals (attributed to
  a non-cache area first), and ``cleanableBytes`` only promises bytes
  cleanup can actually free: an inode also linked from outside the
  caches frees nothing when its cache link is removed.
- ``clean_caches`` deletes *only* inside known cache directories: a
  fixed allowlist of relative paths under the state root, plus
  ``__pycache__`` / ``.pytest_cache`` nested under ``ordax/`` (system
  area, regenerable bytecode).  It takes no arbitrary paths, so owner
  data (home, captures, backups, shared, downloads, a user folder that
  merely happens to be named ``cache``) is unreachable by construction.
  Symlinked cache dirs are skipped, symlink entries are unlinked
  without following them, and the cache directories themselves stay.
- Cleanup is bounded by ``max_bytes`` and ``max_files`` (oldest files
  first), but one file may cross the byte budget per run: a single cache
  file larger than ``max_bytes`` must still be deletable, otherwise it
  could never be cleaned no matter how often the owner clicks.  Every
  run therefore makes progress, overshooting by at most one file.
  Area lists are capped for payload size by aggregating the smallest
  areas into one ``other-areas`` entry -- totals stay exact and the
  biggest area is never the one dropped.  Returns a receipt: bytes actually freed (hardlinked files
  count 0 -- unlinking one link frees nothing), files/dirs removed,
  per-cache breakdown, skips and errors.  ``dry_run=True`` reports what
  would be freed and deletes nothing.

Fail-soft like the other owner modules: operational problems return
``ok=False`` / named ``reason`` values, never raise.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import time
from pathlib import Path
from typing import Any

SCHEMA = "ordax.owner-disk/1"
DEFAULT_STATE_ROOT = "/state"
DEFAULT_MAX_ENTRIES = 200_000
DEFAULT_MAX_CLEAN_BYTES = 512 * 1024 * 1024
DEFAULT_MAX_CLEAN_FILES = 10_000
_MAX_ERRORS = 20
_MAX_AREAS = 256

#: The only directories cleanup may empty, relative to the state root.
#: Anything not listed here is owner/system data and is never touched.
KNOWN_CACHE_DIRS = (
    "cache", "caches", ".cache", "tmp", "temp", ".tmp", "browser-cache",
    "ordax/cache", "ordax/caches", "ordax/.cache", "ordax/tmp",
    "ordax/temp", "ordax/.tmp", "ordax/browser-cache",
)
#: Regenerable dirs discovered nested under the system area only.
_NESTED_CACHE_NAMES = frozenset({"__pycache__", ".pytest_cache"})
_NESTED_CACHE_PARENT = "ordax"
_NESTED_MAX_DEPTH = 6

_OWNER_DATA_NAMES = frozenset({
    "home", "documents", "downloads", "pictures", "music", "videos",
    "captures", "shared", "backups", "workspace",
})
_SYSTEM_NAMES = frozenset({
    "runtime", "releases", "mcp", "native-state", "ordax",
})
_FORBIDDEN_ROOTS = frozenset({"/", "/etc", "/usr", "/bin", "/sbin", "/boot", "/proc", "/sys", "/dev"})


def _root(state_root: Any) -> Path | None:
    if not isinstance(state_root, (str, os.PathLike)) or not str(state_root):
        return None
    root = Path(state_root)
    try:
        resolved = root.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not resolved.is_dir() or str(resolved) in _FORBIDDEN_ROOTS:
        return None
    return resolved


def _kind(rel: str) -> str:
    name = rel.rsplit("/", 1)[-1].lower()
    if rel in KNOWN_CACHE_DIRS or (
        name in _NESTED_CACHE_NAMES and rel.startswith(_NESTED_CACHE_PARENT + "/")
    ):
        return "cache"
    if name in _OWNER_DATA_NAMES:
        return "owner-data"
    if name in _SYSTEM_NAMES or rel.startswith("ordax/"):
        return "system"
    return "other"


def _scan(path: Path, budget: list[int],
          seen: set[tuple[int, int]] | None = None) -> dict[str, Any]:
    """Bounded, symlink-free size scan. ``budget`` is a shared countdown.

    ``seen`` deduplicates hardlinks (st_dev, st_ino) across scans that
    share it: the same inode occupies the disk once, however many
    names it has.  Duplicate names still count as files.
    """
    if seen is None:
        seen = set()
    total = {"bytes": 0, "files": 0, "dirs": 0, "symlinks": 0, "truncated": False}
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                entries = list(it)
        except OSError:
            continue
        for entry in entries:
            if budget[0] <= 0:
                total["truncated"] = True
                return total
            budget[0] -= 1
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode):
                total["symlinks"] += 1
            elif stat.S_ISDIR(st.st_mode):
                total["dirs"] += 1
                stack.append(Path(entry.path))
            elif stat.S_ISREG(st.st_mode):
                total["files"] += 1
                if st.st_nlink > 1:
                    key = (st.st_dev, st.st_ino)
                    if key in seen:
                        continue
                    seen.add(key)
                total["bytes"] += st.st_size
    return total


def _cache_dirs(root: Path) -> list[str]:
    """Existing known cache dirs (relative), allowlist + nested ordax ones."""
    found: list[str] = []
    for rel in KNOWN_CACHE_DIRS:
        candidate = root / rel
        try:
            st = candidate.lstat()
        except OSError:
            continue
        if stat.S_ISDIR(st.st_mode):  # a symlinked cache dir is not a dir here
            found.append(rel)
    parent = root / _NESTED_CACHE_PARENT
    if parent.is_dir() and not parent.is_symlink():
        stack: list[tuple[Path, int]] = [(parent, 0)]
        seen = 0
        while stack and seen < DEFAULT_MAX_ENTRIES:
            current, depth = stack.pop()
            if depth >= _NESTED_MAX_DEPTH:
                continue
            try:
                with os.scandir(current) as it:
                    entries = list(it)
            except OSError:
                continue
            for entry in entries:
                seen += 1
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if not stat.S_ISDIR(st.st_mode):
                    continue
                rel = Path(entry.path).relative_to(root).as_posix()
                if entry.name in _NESTED_CACHE_NAMES and rel not in found:
                    found.append(rel)  # do not descend: it is cleaned whole
                elif rel not in KNOWN_CACHE_DIRS:
                    stack.append((Path(entry.path), depth + 1))
    return sorted(found)


def _cache_accounting(root: Path, caches: list[str],
                      max_entries: int) -> tuple[int, int, bool]:
    """(unique cache bytes, bytes cleanup can free, truncated).

    An inode frees its bytes only when every link lives inside the
    caches being emptied; one link in owner data keeps it alive.
    """
    budget = [max_entries]
    inodes: dict[tuple[int, int], list[int]] = {}  # key -> [size, nlink, in-cache links]
    truncated = False
    for rel in caches:
        stack = [root / rel]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    entries = list(it)
            except OSError:
                continue
            for entry in entries:
                if budget[0] <= 0:
                    truncated = True
                    stack.clear()
                    break
                budget[0] -= 1
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    stack.append(Path(entry.path))
                elif stat.S_ISREG(st.st_mode):
                    key = (st.st_dev, st.st_ino)
                    record = inodes.setdefault(key, [st.st_size, st.st_nlink, 0])
                    record[2] += 1
    total = sum(size for size, _nlink, _links in inodes.values())
    cleanable = sum(size for size, nlink, links in inodes.values()
                    if links >= nlink)
    return total, cleanable, truncated


def disk_usage(state_root: Any = DEFAULT_STATE_ROOT,
               max_entries: int = DEFAULT_MAX_ENTRIES) -> dict[str, Any]:
    root = _root(state_root)
    if root is None:
        return {"schema": SCHEMA, "ok": False, "reason": "state-root-unavailable",
                "areas": [], "totalBytes": 0}
    if not isinstance(max_entries, int) or isinstance(max_entries, bool) or max_entries <= 0:
        return {"schema": SCHEMA, "ok": False, "reason": "max-entries-invalid",
                "areas": [], "totalBytes": 0}
    try:
        fs = shutil.disk_usage(root)
        filesystem: dict[str, Any] | None = {
            "totalBytes": fs.total, "usedBytes": fs.used, "freeBytes": fs.free,
            "percentUsed": round(fs.used * 100 / fs.total, 1) if fs.total else None,
        }
    except OSError:
        filesystem = None
    budget = [max_entries]
    top_areas: list[dict[str, Any]] = []
    child_areas: list[dict[str, Any]] = []
    total_bytes = 0
    truncated = False

    def add_area(rel: str, path: Path, counts_toward_total: bool,
                 bucket: list[dict[str, Any]],
                 seen: set[tuple[int, int]] | None = None) -> None:
        nonlocal total_bytes, truncated
        try:
            st = path.lstat()
        except OSError:
            return
        if stat.S_ISDIR(st.st_mode):
            size = _scan(path, budget, seen)
        elif stat.S_ISREG(st.st_mode):
            duplicate = False
            if seen is not None and st.st_nlink > 1:
                key = (st.st_dev, st.st_ino)
                duplicate = key in seen
                seen.add(key)
            size = {"bytes": 0 if duplicate else st.st_size, "files": 1, "dirs": 0,
                    "symlinks": 0, "truncated": False}
        else:  # symlink / special: listed, never followed, zero bytes
            size = {"bytes": 0, "files": 0, "dirs": 0,
                    "symlinks": 1 if stat.S_ISLNK(st.st_mode) else 0,
                    "truncated": False}
        truncated = truncated or size["truncated"]
        if counts_toward_total:
            total_bytes += size["bytes"]
        kind = _kind(rel)
        bucket.append({
            "name": rel, "path": rel, "kind": kind,
            "cleanable": kind == "cache",
            "bytes": size["bytes"], "files": size["files"],
            "dirs": size["dirs"], "symlinks": size["symlinks"],
            "truncated": size["truncated"],
        })

    try:
        with os.scandir(root) as it:
            top = sorted(it, key=lambda e: e.name)
    except OSError:
        return {"schema": SCHEMA, "ok": False, "reason": "state-root-unreadable",
                "areas": [], "totalBytes": 0}
    seen_inodes: set[tuple[int, int]] = set()
    # Non-cache areas first: a hardlink shared with a cache is
    # attributed to the data/system area that actually keeps it alive.
    for entry in sorted(top, key=lambda e: _kind(e.name) == "cache"):
        add_area(entry.name, Path(entry.path), counts_toward_total=True,
                 bucket=top_areas, seen=seen_inodes)
        if entry.name == "ordax" and entry.is_dir(follow_symlinks=False):
            try:
                with os.scandir(entry.path) as it:
                    children = sorted(it, key=lambda e: e.name)
            except OSError:
                children = []
            for child in children:
                add_area(f"ordax/{child.name}", Path(child.path),
                         counts_toward_total=False, bucket=child_areas)

    def cap_areas(bucket: list[dict[str, Any]], aggregate_name: str) -> list[dict[str, Any]]:
        bucket.sort(key=lambda a: a["bytes"], reverse=True)
        if len(bucket) <= _MAX_AREAS:
            return bucket
        kept, rest = bucket[:_MAX_AREAS - 1], bucket[_MAX_AREAS - 1:]
        kept.append({
            "name": aggregate_name, "path": aggregate_name, "kind": "other",
            "cleanable": False,
            "bytes": sum(a["bytes"] for a in rest),
            "files": sum(a["files"] for a in rest),
            "dirs": sum(a["dirs"] for a in rest),
            "symlinks": sum(a["symlinks"] for a in rest),
            "truncated": any(a["truncated"] for a in rest),
            "aggregatedAreas": len(rest),
        })
        return kept

    areas = cap_areas(top_areas, "other-areas") + cap_areas(child_areas, "ordax/other-areas")
    areas.sort(key=lambda a: a["bytes"], reverse=True)
    caches = _cache_dirs(root)
    cache_bytes, cleanable_bytes, cache_truncated = _cache_accounting(
        root, caches, max_entries)
    return {
        "schema": SCHEMA, "ok": True, "reason": None,
        "stateRoot": str(root), "filesystem": filesystem,
        "areas": areas, "totalBytes": total_bytes, "truncated": truncated,
        "cache": {"dirs": caches, "bytes": cache_bytes,
                  "cleanableBytes": cleanable_bytes,
                  "truncated": cache_truncated},
    }


def _cache_candidates(root: Path, rel: str, errors: list[dict[str, Any]],
                      budget: list[int]) -> list[tuple[float, Path, int, bool, tuple[int, int] | None, int]]:
    """(mtime, path, size, isSymlink, inodeKey, nlink) per cache entry."""
    base = root / rel
    candidates: list[tuple[float, Path, int, bool, tuple[int, int] | None, int]] = []
    stack = [base]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                entries = list(it)
        except OSError as exc:
            if len(errors) < _MAX_ERRORS:
                errors.append({"path": current.relative_to(root).as_posix(),
                               "reason": f"unreadable: {exc.strerror or exc}"})
            continue
        for entry in entries:
            if budget[0] <= 0:
                return candidates
            budget[0] -= 1
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISDIR(st.st_mode):
                stack.append(Path(entry.path))
            elif stat.S_ISREG(st.st_mode):
                candidates.append((st.st_mtime, Path(entry.path), st.st_size,
                                   False, (st.st_dev, st.st_ino), st.st_nlink))
            elif stat.S_ISLNK(st.st_mode):
                candidates.append((st.st_mtime, Path(entry.path), 0, True, None, 1))
            # sockets/fifos/devices inside a cache are left alone.
    return candidates


def clean_caches(state_root: Any = DEFAULT_STATE_ROOT, *,
                 dry_run: bool = False,
                 max_bytes: int = DEFAULT_MAX_CLEAN_BYTES,
                 max_files: int = DEFAULT_MAX_CLEAN_FILES,
                 min_age_seconds: float = 0,
                 only: Any = None,
                 now: float | None = None) -> dict[str, Any]:
    """Empty known cache dirs (bounded, oldest first); return a receipt.

    ``only`` optionally restricts to a subset of the known cache dirs by
    relative path; unknown names are refused, never interpreted as paths.
    """
    receipt: dict[str, Any] = {
        "schema": SCHEMA, "ok": False, "reason": None, "dryRun": bool(dry_run),
        "bytesFreed": 0, "bytesWouldFree": 0, "filesRemoved": 0,
        "dirsRemoved": 0, "skipped": 0, "bounded": False,
        "ownerDataTouched": False, "perCache": [], "errors": [],
    }
    root = _root(state_root)
    if root is None:
        receipt["reason"] = "state-root-unavailable"
        return receipt
    for value, name in ((max_bytes, "max-bytes"), (max_files, "max-files")):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            receipt["reason"] = f"{name}-invalid"
            return receipt
    if not isinstance(min_age_seconds, (int, float)) or min_age_seconds < 0:
        receipt["reason"] = "min-age-invalid"
        return receipt
    known = _cache_dirs(root)
    if only is not None:
        if not isinstance(only, (list, tuple)) or not all(
                isinstance(item, str) for item in only):
            receipt["reason"] = "only-invalid"
            return receipt
        unknown = [item for item in only if item not in known]
        if unknown:
            receipt["reason"] = "unknown-cache-dir"
            receipt["unknown"] = unknown[:_MAX_ERRORS]
            return receipt
        known = [rel for rel in known if rel in set(only)]
    # A symlinked allowlist entry is reported, never followed.
    for rel in KNOWN_CACHE_DIRS:
        if (root / rel).is_symlink() and (only is None or rel in only):
            receipt["skipped"] += 1
            if len(receipt["errors"]) < _MAX_ERRORS:
                receipt["errors"].append({"path": rel, "reason": "symlink-cache-dir-skipped"})

    cutoff = (time.time() if now is None else now) - float(min_age_seconds)
    scan_budget = [DEFAULT_MAX_ENTRIES]
    per_cache: dict[str, dict[str, Any]] = {
        rel: {"path": rel, "bytesFreed": 0, "bytesWouldFree": 0,
              "filesRemoved": 0, "dirsRemoved": 0, "skipped": 0}
        for rel in known
    }
    tagged: list[tuple[float, str, Path, int, bool, tuple[int, int] | None, int]] = []
    young_inodes: set[tuple[int, int]] = set()
    for rel in known:
        for mtime, path, size, is_link, key, nlink in _cache_candidates(
                root, rel, receipt["errors"], scan_budget):
            if mtime > cutoff:
                per_cache[rel]["skipped"] += 1
                receipt["skipped"] += 1
                if key is not None:
                    young_inodes.add(key)
                continue
            tagged.append((mtime, rel, path, size, is_link, key, nlink))
    if scan_budget[0] <= 0:
        receipt["bounded"] = True
    tagged.sort(key=lambda item: item[0])  # oldest first
    # Bytes are freed only when the last link goes: every link must be
    # an eligible cache candidate (none young, none outside the caches).
    links_in_run: dict[tuple[int, int], int] = {}
    for _m, _r, _p, _s, _l, key, _n in tagged:
        if key is not None:
            links_in_run[key] = links_in_run.get(key, 0) + 1
    blocked_inodes = set(young_inodes)
    links_total = dict(links_in_run)

    budget_crossed = False
    for _mtime, rel, path, size, _is_link, key, nlink in tagged:
        freed = size if key is None or (
            links_in_run.get(key, 0) == 1 and nlink == links_total.get(key, 0)
            and key not in blocked_inodes) else 0
        crosses = receipt["bytesWouldFree"] + freed > max_bytes
        # Only a file that alone exceeds the whole budget may cross it;
        # ordinary files keep the strict bound.
        may_cross = freed > max_bytes and not budget_crossed
        if receipt["filesRemoved"] >= max_files or (crosses and not may_cross):
            receipt["bounded"] = True
            receipt["skipped"] += 1
            per_cache[rel]["skipped"] += 1
            if key is not None:
                blocked_inodes.add(key)
                links_in_run[key] -= 1
            continue
        if crosses and may_cross:
            # One oversized file may cross the byte budget per run, so a cache file
            # larger than max_bytes is deletable instead of stuck forever;
            # everything after it is bounded as before.
            budget_crossed = True
            receipt["bounded"] = True
        if not dry_run:
            try:
                # Re-check at delete time: still inside its cache dir and
                # still not a directory (guards against swaps mid-clean).
                if not path.is_symlink():
                    path.resolve().relative_to((root / rel).resolve())
                if path.is_dir() and not path.is_symlink():
                    receipt["skipped"] += 1
                    if key is not None:
                        blocked_inodes.add(key)
                        links_in_run[key] -= 1
                    continue
                path.unlink()
            except (OSError, ValueError) as exc:
                receipt["skipped"] += 1
                per_cache[rel]["skipped"] += 1
                if len(receipt["errors"]) < _MAX_ERRORS:
                    receipt["errors"].append({
                        "path": path.relative_to(root).as_posix(),
                        "reason": f"unlink-failed: {getattr(exc, 'strerror', None) or exc}"})
                if key is not None:
                    blocked_inodes.add(key)
                    links_in_run[key] -= 1
                continue
        if key is not None:
            links_in_run[key] -= 1
        receipt["filesRemoved"] += 1
        receipt["bytesWouldFree"] += freed
        per_cache[rel]["filesRemoved"] += 1
        per_cache[rel]["bytesWouldFree"] += freed
    if not dry_run:
        receipt["bytesFreed"] = receipt["bytesWouldFree"]
        for rel in known:  # prune now-empty subdirs, keep the cache dir itself
            base = root / rel
            for dirpath, _dirnames, _filenames in os.walk(base, topdown=False):
                if Path(dirpath) == base or os.path.islink(dirpath):
                    continue
                try:
                    os.rmdir(dirpath)
                except OSError:
                    continue
                receipt["dirsRemoved"] += 1
                per_cache[rel]["dirsRemoved"] += 1
        for entry in per_cache.values():
            entry["bytesFreed"] = entry["bytesWouldFree"]
    receipt["perCache"] = [per_cache[rel] for rel in known]
    receipt["ok"] = True
    return receipt


def owner_disk(state_root: Any = DEFAULT_STATE_ROOT) -> dict[str, Any]:
    return disk_usage(state_root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Owner disk usage / cache cleanup")
    parser.add_argument("--state-root", default=DEFAULT_STATE_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("usage")
    clean = sub.add_parser("clean-caches")
    clean.add_argument("--dry-run", action="store_true")
    clean.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_CLEAN_BYTES)
    clean.add_argument("--max-files", type=int, default=DEFAULT_MAX_CLEAN_FILES)
    clean.add_argument("--min-age-seconds", type=float, default=0)
    args = parser.parse_args(argv)
    if args.command == "usage":
        result = disk_usage(args.state_root)
    else:
        result = clean_caches(args.state_root, dry_run=args.dry_run,
                              max_bytes=args.max_bytes, max_files=args.max_files,
                              min_age_seconds=args.min_age_seconds)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
