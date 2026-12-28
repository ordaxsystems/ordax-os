#!/usr/bin/env python3
"""Notes and reminders for "Peça ao OrdaX", kept where the owner already sees them.

Notes go into the data of the Notes app, in its own layout (ordax-apps,
apps/notes/src/services/app-data-layout.mjs): one "head" that names which copy
of each note counts, so a new copy is written first and only then becomes the
note. Reminders are events of the local calendar.
"""
from __future__ import annotations

import json
import secrets
import time
from datetime import datetime, timedelta, timezone

import owner_dev_apps
from native_app_data import delete_app_data, put_app_data, read_app_data
from owner_calendar_contacts import OwnerCalendarContacts, _tz_for

IDENTITY = {"publisherId": "ordax-official", "appId": "notes", "ownerScope": "device"}
HEAD = {"$schema": "ordax.notes-app-data-head/1", "layoutSchema": "ordax.notes-app-data-layout/1",
        "snapshotSchema": "ordax.notes-snapshot/2"}
NOTE = "ordax.notes-app-data-note/1"
PROJECT = "ordax.notes-app-data-project/1"
JOURNAL = "transition-journal"
HOME = "meu-espaco"
MAX_NOTES, MAX_BLOCKS, MAX_CHARS = 512, 256, 60_000
SHOWN_LATE = timedelta(days=7)  # a reminder missed while the computer was off still appears


class NotesError(Exception):
    """str(error) is one word for the page to explain."""


def key_of(kind: str, entry: dict) -> str:
    return f"{kind}.{entry['id'].replace(':', 'Z')}.{entry['slot']}"


class Notes:
    """The app's notes at one moment; every write moves that moment forward."""

    def __init__(self, root: str) -> None:
        self.root = root
        if read_app_data(IDENTITY, JOURNAL, root)["found"]:
            raise NotesError("notes-busy")  # the app finishes its own interrupted save
        self.revision, self.head = self._read("head")
        if self.head is not None and {name: self.head.get(name) for name in HEAD} != HEAD:
            raise NotesError("notes-busy")

    def _read(self, key: str) -> tuple[int, dict | None]:
        found = read_app_data(IDENTITY, key, self.root, app_access=True)
        return found["revision"], json.loads(found["value"]) if found["found"] else None

    def _put(self, key: str, value: dict) -> None:
        payload = (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        quota, keys = owner_dev_apps.DATA_QUOTA
        self.revision = put_app_data(IDENTITY, key, payload, self.revision, self.root, quota_bytes=quota, max_keys=keys,
                                     app_access=True)["revision"]

    def _note(self, entry: dict) -> dict:
        return self._read(key_of("n", entry))[1]["note"]

    def named(self, same) -> list[dict]:
        """Notes in use whose title passes same(title)."""
        notes = [self._note(entry) for entry in (self.head or {"notes": []})["notes"]]
        return [note for note in notes if note["deletedAt"] is None and same(note["title"])]

    def create(self, title: str, text: str) -> tuple[str, int]:
        now = int(time.time() * 1000)
        head = self.head
        if head is None:
            home = {"id": HOME, "slot": 0}
            self._put(key_of("p", home), {"$schema": PROJECT, "project": {"id": HOME, "name": "Meu espaço", "createdAt": now, "updatedAt": now}})
            head = {**HEAD, "selectedProjectId": HOME, "selectedNoteId": None, "projects": [home], "notes": []}
        if len(head["notes"]) >= MAX_NOTES:
            raise NotesError("note-full")
        project = HOME if any(entry["id"] == HOME for entry in head["projects"]) else head["selectedProjectId"]
        entry = {"id": f"note-{secrets.token_hex(12)}", "slot": 0}
        self._put(key_of("n", entry), {"$schema": NOTE, "note": {
            "id": entry["id"], "projectId": project, "title": title, "body": text,
            "richBody": {"blocks": [{"type": "paragraph", "text": text, "marks": []}]}, "favorite": False, "deletedAt": None,
            "createdAt": now, "updatedAt": now, "tasks": [], "references": []}})
        self._put("head", {**head, "selectedProjectId": project, "selectedNoteId": entry["id"], "notes": [entry, *head["notes"]]})
        return entry["id"], now

    def unchanged(self, note_id: str, updated_at: int) -> tuple[dict, dict]:
        """Where the note is and what it holds, if nobody touched it since updated_at."""
        for entry in (self.head or {"notes": []})["notes"]:
            if entry["id"] == note_id:
                note = self._note(entry)
                if note["deletedAt"] is None and note["updatedAt"] == updated_at:
                    return entry, note
        raise NotesError("changed")

    def _replace(self, old: dict, note: dict, **changes) -> tuple[str, int]:
        new = {"id": old["id"], "slot": 1 - old["slot"]}
        note = {**note, "updatedAt": max(int(time.time() * 1000), note["updatedAt"] + 1), **changes}
        if "richBody" in changes:
            note["body"] = "\n".join(block["text"] for block in note["richBody"]["blocks"])
            if len(note["richBody"]["blocks"]) > MAX_BLOCKS or len(note["body"]) > MAX_CHARS:
                raise NotesError("note-full")
        selected = self.head["selectedNoteId"]
        self._put(key_of("n", new), {"$schema": NOTE, "note": note})
        self._put("head", {**self.head, "notes": [new if entry is old else entry for entry in self.head["notes"]],
                           "selectedNoteId": None if note["deletedAt"] is not None and selected == old["id"] else selected})
        delete_app_data(IDENTITY, key_of("n", old), self.revision, self.root, app_access=True)
        return old["id"], note["updatedAt"]

    def append(self, note_id: str, updated_at: int, text: str) -> tuple[str, int]:
        entry, note = self.unchanged(note_id, updated_at)
        return self._replace(entry, note, richBody={"blocks": [*note["richBody"]["blocks"], {"type": "paragraph", "text": text, "marks": []}]})

    def take_back(self, note_id: str, updated_at: int) -> None:
        """Undoes append: the last paragraph goes."""
        entry, note = self.unchanged(note_id, updated_at)
        self._replace(entry, note, richBody={"blocks": note["richBody"]["blocks"][:-1]})

    def trash(self, note_id: str, updated_at: int) -> None:
        entry, note = self.unchanged(note_id, updated_at)
        self._replace(entry, note, deletedAt=int(time.time() * 1000))


def moment(when: object, zone_name: object) -> datetime:
    """The owner's own clock time, still ahead and within a year."""
    zone = _tz_for(zone_name)[1]
    try:
        at = datetime.strptime(when, "%Y-%m-%dT%H:%M").replace(tzinfo=zone)
    except (TypeError, ValueError):
        raise NotesError("when") from None
    if zone is None or not timedelta(0) < at - datetime.now(timezone.utc) < timedelta(days=366):
        raise NotesError("when")
    return at


def remind(state_root, text: str, at: datetime, zone_name: str) -> str:
    return OwnerCalendarContacts(state_root).create_event({
        "title": text, "start": at.isoformat(), "end": (at + SHOWN_LATE).isoformat(), "timeZone": zone_name, "reminderMinutes": 0})["id"]


def silence(state_root, event_id: str) -> None:
    """The event stays in the calendar and no longer warns."""
    OwnerCalendarContacts(state_root).update_event(event_id, {"reminderMinutes": None})


def due(state_root) -> dict:
    """What the screen must show now; each one is handed over once."""
    given = OwnerCalendarContacts(state_root).dispatch_reminders(notify=lambda _title, _start: True)
    return {"reminders": [reminder["title"] for reminder in given["reminders"]]}
