#!/usr/bin/env python3
"""What "Peça ao OrdaX" did, newest first, in one small private file on the stick.

It holds names and places so a step can be shown and undone. Never what is
inside a file or a note, what the owner asked, nor any key.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from pathlib import Path

import owner_brain

FILE = "ordax/ask-log.json"
MAX_ENTRIES = 60
MAX_BYTES = 200_000
_LOCK = threading.Lock()


def load(state_root) -> list[dict]:
    try:
        entries = json.loads((Path(state_root) / FILE).read_text(encoding="utf-8"))["entries"]
        return entries if isinstance(entries, list) else []
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _save(state_root, entries: list[dict]) -> bool:
    """False when the stick would not keep it: what was done stays done."""
    entries = entries[:MAX_ENTRIES]
    while len(entries) > 1 and len(json.dumps(entries)) > MAX_BYTES:
        entries.pop()
    try:
        owner_brain.write_private(Path(state_root) / FILE, {"entries": entries})
    except OSError:
        return False
    return True


def add(state_root, steps: list[dict]) -> str | None:
    """The entry's id, or None when it could not be kept."""
    entry = {"id": secrets.token_hex(8), "at": int(time.time() * 1000), "steps": steps}
    with _LOCK:
        entries = load(state_root)
        if entries and entries[0]["steps"] == steps:
            entries.pop(0)  # the volume again: one line, not twenty
        return entry["id"] if _save(state_root, [entry, *entries]) else None


def mark_undone(state_root, entry_id: str, numbers: list[int]) -> None:
    with _LOCK:
        entries = load(state_root)
        for entry in entries:
            if entry["id"] == entry_id:
                for number in numbers:
                    entry["steps"][number]["undone"] = True
        _save(state_root, entries)
