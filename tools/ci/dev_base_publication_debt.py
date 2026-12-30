#!/usr/bin/env python3
"""Tell CI whether main still owes the devices a development Base.

The answer comes from the resolver the devices run (dev_channel.py), so CI
and devices cannot disagree about which published Base serves a commit. No
answer means publish: a spare Base costs minutes, a missing one is silent.
"""
from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESOLVER = ROOT / "system/services/base-update/dev_channel.py"
SERVED = ("exact", "compatible-ancestor")


def load_resolver():
    spec = importlib.util.spec_from_file_location("ordax_dev_channel", RESOLVER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def owed(head: str, *, resolver=None, worktree: Path = ROOT) -> tuple[bool, str]:
    try:
        resolver = resolver or load_resolver()
        found = resolver.resolve_published_source_detailed(head, worktree)
        relation, source = found["relation"], found["source_commit"]
    except Exception as exc:  # any missing evidence means publish
        return True, f"unverifiable:{type(exc).__name__}"
    return relation not in SERVED, f"{relation}:{source}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--head", required=True)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    publish, reason = owed(args.head)
    print(f"DEV_BASE_OWED={'YES' if publish else 'NO'} {reason}")
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(f"publish={'true' if publish else 'false'}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
