#!/usr/bin/env python3
"""Fetch the pinned inputs of the runtime delta: fetch.py CACHE_DIR"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

LOCK = json.loads((Path(__file__).parent / "sources.json").read_text())


def check(path: Path, expected: str) -> bool:
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected


def need(path: Path, expected: str) -> None:
    if not check(path, expected):
        raise SystemExit(f"checksum mismatch: {path}")


cache = Path(sys.argv[1]).resolve()
for name in ("git", "files", "debs"):
    (cache / name).mkdir(parents=True, exist_ok=True)
for item in LOCK["sources"]:
    if "git" in item:
        repo = cache / "git" / item["name"]
        if not repo.is_dir():
            subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
        # A commit id is its own checksum.
        have = subprocess.run(["git", "-C", repo, "cat-file", "-e", item["commit"] + "^{tree}"],
                              capture_output=True).returncode == 0
        if not have:
            subprocess.run(["git", "-C", repo, "fetch", "-q", "--depth", "1", item["git"], item["commit"]], check=True)
    else:
        target = cache / "files" / item["url"].rsplit("/", 1)[1]
        if not check(target, item["sha256"]):
            subprocess.run(["curl", "-fsSL", "-o", target, item["url"]], check=True)
        need(target, item["sha256"])
for deb in LOCK["ubuntu_noble_headers"]:
    def found():
        return [p for p in (cache / "debs").glob(deb["package"] + "_*.deb") if check(p, deb["sha256"])]
    if not found():
        subprocess.run(["apt-get", "download", f"{deb['package']}={deb['version']}"], cwd=cache / "debs", check=True)
    if not found():
        raise SystemExit(f"checksum mismatch: {deb['package']}")
