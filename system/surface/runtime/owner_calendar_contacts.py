#!/usr/bin/env python3
"""Owner-direct local calendar + contacts (sem barreiras).

No account, no sync, no entitlement: events and contacts live in one JSON
file under the owner state root (``<state>/ordax/calendar-contacts.json``,
0600, atomic replace) so the existing state backup covers them. The
loopback host exposes :func:`apply_action`; this module is the authority
and fails with named, HTTP-mappable reasons instead of faking success.

Interchange is deliberately basic but real: iCalendar (.ics) VEVENT
import/export and vCard (.vcf) import/export, deduplicated by UID.
Recurrence supports ``FREQ=DAILY|WEEKLY|MONTHLY|YEARLY`` with
``INTERVAL``/``COUNT``/``UNTIL`` for listing and reminders; unknown RRULE
parts are preserved verbatim on export but not expanded.

Reminders are fail-soft: :func:`OwnerCalendarContacts.dispatch_reminders`
never raises. Without a notifier (``notify-send`` missing, no session) it
reports ``delivered: False`` with a named reason and leaves the reminder
pending for the next attempt instead of pretending it fired.
"""

from __future__ import annotations

import calendar as _calendar
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

__all__ = [
    "MAX_CONTACTS",
    "MAX_EVENTS",
    "MAX_IMPORT_CHARS",
    "OwnerCalendarContacts",
    "OwnerCalendarContactsError",
    "apply_action",
    "export_ics",
    "export_vcard",
    "parse_ics",
    "parse_vcard",
]

SCHEMA = "ordax.owner-calendar-contacts/1"
STORE_FILENAME = "calendar-contacts.json"
MAX_EVENTS = 10_000
MAX_CONTACTS = 10_000
MAX_IMPORT_CHARS = 2 * 1024 * 1024
MAX_TITLE_CHARS = 512
MAX_TEXT_CHARS = 8_192
MAX_LIST_CHARS = 320
MAX_ITEMS_PER_FIELD = 16
MAX_OCCURRENCES = 512
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,191}$")
_RRULE_FREQ = {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}


class OwnerCalendarContactsError(ValueError):
    """Named, HTTP-mappable failure (same shape as the other owner_*)."""

    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


# --------------------------------------------------------------------------
# Field validation / normalization
# --------------------------------------------------------------------------

def _text(value, *, field, required=False, limit=MAX_TEXT_CHARS):
    if value is None:
        if required:
            raise OwnerCalendarContactsError(f"calendar-contacts-{field}-required")
        return ""
    if not isinstance(value, str):
        raise OwnerCalendarContactsError(f"calendar-contacts-{field}-invalid")
    value = value.strip()
    if required and not value:
        raise OwnerCalendarContactsError(f"calendar-contacts-{field}-required")
    if len(value) > limit:
        raise OwnerCalendarContactsError(f"calendar-contacts-{field}-too-long", 413)
    return value


def _string_list(value, *, field):
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or len(value) > MAX_ITEMS_PER_FIELD:
        raise OwnerCalendarContactsError(f"calendar-contacts-{field}-invalid")
    out = []
    for item in value:
        item = _text(item, field=field, limit=MAX_LIST_CHARS)
        if item and item not in out:
            out.append(item)
    return out


def _parse_moment(value, *, field):
    """Return (normalized_iso, all_day, aware_datetime_or_date)."""
    if not isinstance(value, str) or not value.strip():
        raise OwnerCalendarContactsError(f"calendar-contacts-{field}-required")
    raw = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            day = date.fromisoformat(raw)
            return raw, True, day
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise OwnerCalendarContactsError(f"calendar-contacts-{field}-invalid") from None
    if parsed.tzinfo is None:
        # Floating local time: keep as-is; comparisons treat it as local.
        parsed = parsed.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return parsed.isoformat(timespec="seconds"), False, parsed
    return parsed.isoformat(timespec="seconds"), False, parsed


def _moment_of(event, key):
    raw = event[key]
    if event.get("allDay"):
        return datetime.combine(date.fromisoformat(raw), datetime.min.time(),
                                tzinfo=timezone.utc)
    return datetime.fromisoformat(raw)


def _validate_event(payload, *, existing=None):
    if not isinstance(payload, dict):
        raise OwnerCalendarContactsError("calendar-contacts-event-invalid")
    merged = dict(existing or {})
    merged.update({k: v for k, v in payload.items() if k != "id"})
    title = _text(merged.get("title"), field="title", required=True,
                  limit=MAX_TITLE_CHARS)
    start_iso, all_day, start = _parse_moment(merged.get("start"), field="start")
    if merged.get("end"):
        end_iso, end_all_day, end = _parse_moment(merged.get("end"), field="end")
        if end_all_day != all_day:
            raise OwnerCalendarContactsError("calendar-contacts-end-invalid")
    elif all_day:
        end = start + timedelta(days=1)
        end_iso = end.isoformat()
    else:
        end = start + timedelta(hours=1)
        end_iso = end.isoformat(timespec="seconds")
    start_cmp = (datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
                 if all_day else start)
    end_cmp = (datetime.combine(end, datetime.min.time(), tzinfo=timezone.utc)
               if all_day else end)
    if end_cmp <= start_cmp:
        raise OwnerCalendarContactsError("calendar-contacts-end-before-start")
    reminder = merged.get("reminderMinutes")
    if reminder is not None:
        if isinstance(reminder, bool) or not isinstance(reminder, int) \
                or not 0 <= reminder <= 60 * 24 * 366:
            raise OwnerCalendarContactsError("calendar-contacts-reminder-invalid")
    recurrence = _text(merged.get("recurrence"), field="recurrence", limit=512)
    if recurrence:
        recurrence = recurrence.upper().removeprefix("RRULE:")
        parts = dict(p.split("=", 1) for p in recurrence.split(";") if "=" in p)
        if parts.get("FREQ") not in _RRULE_FREQ:
            raise OwnerCalendarContactsError("calendar-contacts-recurrence-invalid")
    return {
        "title": title,
        "start": start_iso,
        "end": end_iso,
        "allDay": all_day,
        "location": _text(merged.get("location"), field="location", limit=MAX_LIST_CHARS),
        "description": _text(merged.get("description"), field="description"),
        "reminderMinutes": reminder,
        "recurrence": recurrence,
    }


def _validate_contact(payload, *, existing=None):
    if not isinstance(payload, dict):
        raise OwnerCalendarContactsError("calendar-contacts-contact-invalid")
    merged = dict(existing or {})
    merged.update({k: v for k, v in payload.items() if k != "id"})
    birthday = _text(merged.get("birthday"), field="birthday", limit=32)
    if birthday:
        try:
            date.fromisoformat(birthday)
        except ValueError:
            raise OwnerCalendarContactsError(
                "calendar-contacts-birthday-invalid") from None
    return {
        "name": _text(merged.get("name"), field="name", required=True,
                      limit=MAX_TITLE_CHARS),
        "emails": _string_list(merged.get("emails"), field="emails"),
        "phones": _string_list(merged.get("phones"), field="phones"),
        "org": _text(merged.get("org"), field="org", limit=MAX_LIST_CHARS),
        "address": _text(merged.get("address"), field="address"),
        "birthday": birthday,
        "note": _text(merged.get("note"), field="note"),
    }


def _new_id(prefix):
    return f"{prefix}-{secrets.token_hex(8)}"


def _check_id(value):
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise OwnerCalendarContactsError("calendar-contacts-id-invalid")
    return value


# --------------------------------------------------------------------------
# Recurrence expansion (basic RRULE subset)
# --------------------------------------------------------------------------

def _occurrences(event, window_start, window_end):
    """Yield occurrence start datetimes overlapping [window_start, window_end)."""
    start = _moment_of(event, "start")
    duration = _moment_of(event, "end") - start
    rule = event.get("recurrence") or ""
    if not rule:
        if start < window_end and start + duration > window_start:
            yield start
        return
    parts = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    freq = parts.get("FREQ")
    try:
        interval = max(1, int(parts.get("INTERVAL", "1")))
        count = int(parts["COUNT"]) if "COUNT" in parts else None
    except ValueError:
        return
    until = None
    if "UNTIL" in parts:
        try:
            until = _ics_moment(parts["UNTIL"])[1]
            if isinstance(until, date) and not isinstance(until, datetime):
                until = datetime.combine(until, datetime.max.time(),
                                         tzinfo=timezone.utc)
        except OwnerCalendarContactsError:
            return
    current, produced = start, 0
    while produced < MAX_OCCURRENCES:
        if count is not None and produced >= count:
            return
        if until is not None and current > until:
            return
        if current >= window_end:
            return
        if current + duration > window_start:
            yield current
        produced += 1
        if freq == "DAILY":
            current += timedelta(days=interval)
        elif freq == "WEEKLY":
            current += timedelta(weeks=interval)
        elif freq == "MONTHLY":
            month = current.month - 1 + interval
            year, month = current.year + month // 12, month % 12 + 1
            day = min(current.day, _calendar.monthrange(year, month)[1])
            current = current.replace(year=year, month=month, day=day)
        elif freq == "YEARLY":
            try:
                current = current.replace(year=current.year + interval)
            except ValueError:  # Feb 29 -> Feb 28
                current = current.replace(year=current.year + interval, day=28)
        else:
            return


# --------------------------------------------------------------------------
# ICS / vCard interchange
# --------------------------------------------------------------------------

def _escape(value):
    return (value.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n"))


def _unescape(value):
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1),
                  value)


def _fold(line):
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    chunks, first = [], True
    while raw:
        limit = 75 if first else 74
        cut = min(limit, len(raw))
        while cut > 0 and (raw[cut:cut + 1] and raw[cut] & 0xC0 == 0x80):
            cut -= 1
        chunks.append(raw[:cut].decode("utf-8"))
        raw, first = raw[cut:], False
    return "\r\n ".join(chunks)


def _unfold(text):
    lines = []
    for line in re.split(r"\r\n|\r|\n", text):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        elif line.strip():
            lines.append(line)
    return lines


def _ics_moment(value):
    """ICS DATE / DATE-TIME -> (iso, date|datetime)."""
    value = value.strip()
    try:
        if re.fullmatch(r"\d{8}", value):
            day = datetime.strptime(value, "%Y%m%d").date()
            return day.isoformat(), day
        parsed = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(
            tzinfo=timezone.utc) if value.endswith("Z") else \
            datetime.strptime(value, "%Y%m%dT%H%M%S")
    except ValueError:
        raise OwnerCalendarContactsError(
            "calendar-contacts-import-datetime-invalid") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return parsed.isoformat(timespec="seconds"), parsed


def _to_ics_moment(event, key):
    if event.get("allDay"):
        return ";VALUE=DATE", event[key].replace("-", "")
    parsed = datetime.fromisoformat(event[key]).astimezone(timezone.utc)
    return "", parsed.strftime("%Y%m%dT%H%M%SZ")


def export_ics(events):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0",
             "PRODID:-//OrdaX//Owner Calendar//PT"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for event in events:
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{event['id']}")
        lines.append(f"DTSTAMP:{stamp}")
        for key, name in (("start", "DTSTART"), ("end", "DTEND")):
            params, value = _to_ics_moment(event, key)
            lines.append(f"{name}{params}:{value}")
        lines.append(f"SUMMARY:{_escape(event['title'])}")
        if event.get("location"):
            lines.append(f"LOCATION:{_escape(event['location'])}")
        if event.get("description"):
            lines.append(f"DESCRIPTION:{_escape(event['description'])}")
        if event.get("recurrence"):
            lines.append(f"RRULE:{event['recurrence']}")
        if event.get("reminderMinutes") is not None:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY",
                      f"TRIGGER:-PT{event['reminderMinutes']}M",
                      f"DESCRIPTION:{_escape(event['title'])}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def parse_ics(text):
    """Return list of event payloads (with id from UID when present)."""
    if not isinstance(text, str) or len(text) > MAX_IMPORT_CHARS:
        raise OwnerCalendarContactsError("calendar-contacts-import-invalid", 413)
    events, current, in_alarm = [], None, False
    for line in _unfold(text):
        name, _, value = line.partition(":")
        name, _, params = name.partition(";")
        name = name.strip().upper()
        if name == "BEGIN" and value.strip().upper() == "VEVENT":
            current = {}
        elif name == "BEGIN" and value.strip().upper() == "VALARM":
            in_alarm = True
        elif name == "END" and value.strip().upper() == "VALARM":
            in_alarm = False
        elif name == "END" and value.strip().upper() == "VEVENT" and current is not None:
            events.append(current)
            current = None
        elif current is None:
            continue
        elif in_alarm:
            if name == "TRIGGER":
                match = re.fullmatch(r"-?P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?",
                                     value.strip())
                if match:
                    days, hours, minutes = (int(g or 0) for g in match.groups())
                    current["reminderMinutes"] = days * 1440 + hours * 60 + minutes
        elif name == "UID":
            current["id"] = value.strip()
        elif name == "SUMMARY":
            current["title"] = _unescape(value)
        elif name == "LOCATION":
            current["location"] = _unescape(value)
        elif name == "DESCRIPTION":
            current["description"] = _unescape(value)
        elif name in ("DTSTART", "DTEND"):
            current["start" if name == "DTSTART" else "end"] = _ics_moment(value)[0]
        elif name == "RRULE":
            current["recurrence"] = value.strip()
    return events


def export_vcard(contacts):
    cards = []
    for contact in contacts:
        lines = ["BEGIN:VCARD", "VERSION:3.0", f"UID:{contact['id']}",
                 f"FN:{_escape(contact['name'])}"]
        lines += [f"EMAIL:{_escape(e)}" for e in contact.get("emails", [])]
        lines += [f"TEL:{_escape(p)}" for p in contact.get("phones", [])]
        if contact.get("org"):
            lines.append(f"ORG:{_escape(contact['org'])}")
        if contact.get("address"):
            lines.append(f"ADR:;;{_escape(contact['address'])};;;;")
        if contact.get("birthday"):
            lines.append(f"BDAY:{contact['birthday'].replace('-', '')}")
        if contact.get("note"):
            lines.append(f"NOTE:{_escape(contact['note'])}")
        lines.append("END:VCARD")
        cards.append("\r\n".join(_fold(line) for line in lines))
    return ("\r\n".join(cards) + "\r\n") if cards else ""


def parse_vcard(text):
    if not isinstance(text, str) or len(text) > MAX_IMPORT_CHARS:
        raise OwnerCalendarContactsError("calendar-contacts-import-invalid", 413)
    contacts, current = [], None
    for line in _unfold(text):
        name, _, value = line.partition(":")
        name = name.partition(";")[0].strip().upper()
        if name == "BEGIN" and value.strip().upper() == "VCARD":
            current = {"emails": [], "phones": []}
        elif name == "END" and value.strip().upper() == "VCARD" and current is not None:
            if not current.get("name"):
                current["name"] = " ".join(
                    reversed([p for p in current.pop("_n", "").split(";") if p]))
            current.pop("_n", None)
            contacts.append(current)
            current = None
        elif current is None:
            continue
        elif name == "UID":
            current["id"] = value.strip()
        elif name == "FN":
            current["name"] = _unescape(value)
        elif name == "N":
            current["_n"] = _unescape(value)
        elif name == "EMAIL":
            current["emails"].append(_unescape(value))
        elif name == "TEL":
            current["phones"].append(_unescape(value))
        elif name == "ORG":
            current["org"] = _unescape(value).replace(";", " ")
        elif name == "ADR":
            current["address"] = " ".join(
                p for p in (_unescape(p) for p in value.split(";")) if p)
        elif name == "BDAY":
            raw = value.strip().replace("-", "")
            if re.fullmatch(r"\d{8}", raw):
                current["birthday"] = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        elif name == "NOTE":
            current["note"] = _unescape(value)
    return contacts


# --------------------------------------------------------------------------
# Store
# --------------------------------------------------------------------------

class OwnerCalendarContacts:
    """JSON store at ``<state_root>/ordax/calendar-contacts.json``."""

    def __init__(self, state_root):
        if not isinstance(state_root, (str, os.PathLike)) or not str(state_root):
            raise OwnerCalendarContactsError(
                "calendar-contacts-state-root-invalid", 503)
        self._dir = Path(state_root) / "ordax"
        self._path = self._dir / STORE_FILENAME
        self._lock = threading.Lock()
        self._recovered = None

    # -- persistence -------------------------------------------------------
    def _load(self):
        if not self._path.is_file() or self._path.is_symlink():
            return {"events": [], "contacts": []}
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            if payload.get("schema") != SCHEMA \
                    or not isinstance(payload.get("events"), list) \
                    or not isinstance(payload.get("contacts"), list):
                raise ValueError("schema")
            return payload
        except (OSError, ValueError, AttributeError):
            # Preserve the bytes for manual recovery; never silently drop.
            quarantine = self._path.with_name(
                f"{STORE_FILENAME}.corrupt-{int(time.time())}")
            try:
                os.replace(self._path, quarantine)
                self._recovered = quarantine.name
            except OSError:
                raise OwnerCalendarContactsError(
                    "calendar-contacts-store-corrupt", 503) from None
            return {"events": [], "contacts": []}

    def _save(self, data):
        self._dir.mkdir(parents=True, exist_ok=True)
        tmp = self._dir / f".{STORE_FILENAME}.tmp.{os.getpid()}"
        body = json.dumps({"schema": SCHEMA, **data},
                          ensure_ascii=False, indent=1)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, body.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, self._path)
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass

    def status(self):
        with self._lock:
            data = self._load()
        return {
            "schema": SCHEMA,
            "available": True,
            "accountRequired": False,
            "syncRequired": False,
            "events": len(data["events"]),
            "contacts": len(data["contacts"]),
            "recoveredFromCorrupt": self._recovered,
        }

    # -- generic CRUD --------------------------------------------------------
    def _create(self, kind, payload, validate, prefix, limit):
        fields = validate(payload)
        with self._lock:
            data = self._load()
            if len(data[kind]) >= limit:
                raise OwnerCalendarContactsError(
                    f"calendar-contacts-{kind}-full", 413)
            record = {"id": _new_id(prefix), **fields}
            data[kind].append(record)
            self._save(data)
            return dict(record)

    def _update(self, kind, record_id, payload, validate):
        record_id = _check_id(record_id)
        with self._lock:
            data = self._load()
            for index, record in enumerate(data[kind]):
                if record.get("id") == record_id:
                    updated = {"id": record_id,
                               **validate(payload, existing=record)}
                    if kind == "events" and record.get("lastRemindedFor"):
                        updated["lastRemindedFor"] = record["lastRemindedFor"]
                    data[kind][index] = updated
                    self._save(data)
                    return dict(updated)
        raise OwnerCalendarContactsError("calendar-contacts-not-found", 404)

    def _delete(self, kind, record_id):
        record_id = _check_id(record_id)
        with self._lock:
            data = self._load()
            kept = [r for r in data[kind] if r.get("id") != record_id]
            if len(kept) == len(data[kind]):
                raise OwnerCalendarContactsError(
                    "calendar-contacts-not-found", 404)
            data[kind] = kept
            self._save(data)
        return {"deleted": record_id}

    def create_event(self, payload):
        return self._create("events", payload, _validate_event, "evt", MAX_EVENTS)

    def update_event(self, event_id, payload):
        return self._update("events", event_id, payload, _validate_event)

    def delete_event(self, event_id):
        return self._delete("events", event_id)

    def create_contact(self, payload):
        return self._create("contacts", payload, _validate_contact, "ct", MAX_CONTACTS)

    def update_contact(self, contact_id, payload):
        return self._update("contacts", contact_id, payload, _validate_contact)

    def delete_contact(self, contact_id):
        return self._delete("contacts", contact_id)

    # -- listing -------------------------------------------------------------
    def list_events(self, *, start=None, end=None, query=None):
        now = datetime.now().astimezone()
        window_start = _parse_moment(start, field="start")[2] if start else now
        if isinstance(window_start, date) and not isinstance(window_start, datetime):
            window_start = datetime.combine(window_start, datetime.min.time(),
                                            tzinfo=timezone.utc)
        window_end = _parse_moment(end, field="end")[2] if end \
            else window_start + timedelta(days=1826)
        if isinstance(window_end, date) and not isinstance(window_end, datetime):
            window_end = datetime.combine(window_end, datetime.min.time(),
                                          tzinfo=timezone.utc)
        needle = (query or "").strip().lower()
        with self._lock:
            events = self._load()["events"]
        out = []
        for event in events:
            if needle and needle not in " ".join(
                    str(event.get(k, "")) for k in
                    ("title", "location", "description")).lower():
                continue
            duration = _moment_of(event, "end") - _moment_of(event, "start")
            for occurrence in _occurrences(event, window_start, window_end):
                item = {k: v for k, v in event.items() if k != "lastRemindedFor"}
                if event.get("recurrence"):
                    item["occurrenceStart"] = occurrence.isoformat(timespec="seconds")
                    item["occurrenceEnd"] = (
                        occurrence + duration).isoformat(timespec="seconds")
                out.append((occurrence, item))
        out.sort(key=lambda pair: pair[0])
        return [item for _, item in out]

    def list_contacts(self, *, query=None):
        needle = (query or "").strip().lower()
        with self._lock:
            contacts = self._load()["contacts"]
        if needle:
            contacts = [c for c in contacts if needle in " ".join(
                [c.get("name", ""), c.get("org", "")]
                + c.get("emails", []) + c.get("phones", [])).lower()]
        return sorted((dict(c) for c in contacts),
                      key=lambda c: c.get("name", "").lower())

    # -- import / export -------------------------------------------------------
    def _import(self, kind, records, validate, prefix, limit):
        imported = updated = skipped = 0
        with self._lock:
            data = self._load()
            by_id = {r.get("id"): i for i, r in enumerate(data[kind])}
            for record in records:
                try:
                    fields = validate(record)
                    record_id = record.get("id")
                    if record_id is not None:
                        _check_id(record_id)
                except OwnerCalendarContactsError:
                    skipped += 1
                    continue
                if record_id and record_id in by_id:
                    data[kind][by_id[record_id]] = {"id": record_id, **fields}
                    updated += 1
                elif len(data[kind]) >= limit:
                    skipped += 1
                else:
                    record_id = record_id or _new_id(prefix)
                    by_id[record_id] = len(data[kind])
                    data[kind].append({"id": record_id, **fields})
                    imported += 1
            self._save(data)
        return {"imported": imported, "updated": updated, "skipped": skipped}

    def import_ics(self, text):
        return self._import("events", parse_ics(text), _validate_event,
                            "evt", MAX_EVENTS)

    def import_vcard(self, text):
        return self._import("contacts", parse_vcard(text), _validate_contact,
                            "ct", MAX_CONTACTS)

    def export_ics(self):
        with self._lock:
            return export_ics(self._load()["events"])

    def export_vcard(self):
        with self._lock:
            return export_vcard(self._load()["contacts"])

    # -- reminders (fail-soft) -------------------------------------------------
    def due_reminders(self, *, now=None):
        now = now or datetime.now().astimezone()
        due = []
        with self._lock:
            events = self._load()["events"]
        for event in events:
            minutes = event.get("reminderMinutes")
            if minutes is None:
                continue
            # Occurrences whose reminder instant passed but event not over.
            for occurrence in _occurrences(
                    event, now - timedelta(days=1), now + timedelta(minutes=minutes + 1)):
                remind_at = occurrence - timedelta(minutes=minutes)
                key = occurrence.isoformat(timespec="seconds")
                if remind_at <= now < occurrence + timedelta(days=1) \
                        and event.get("lastRemindedFor") != key:
                    due.append({"eventId": event["id"], "title": event["title"],
                                "occurrenceStart": key,
                                "remindAt": remind_at.isoformat(timespec="seconds")})
        return due

    def dispatch_reminders(self, *, now=None, notify=None):
        """Fire due reminders; never raises, never fakes delivery."""
        try:
            due = self.due_reminders(now=now)
        except Exception as exc:  # fail-soft by contract
            return {"delivered": False, "reason": f"reminders-unavailable: {exc}",
                    "reminders": []}
        if not due:
            return {"delivered": True, "reason": None, "reminders": []}
        sender = notify or _notify_send
        sent, failed = [], []
        for reminder in due:
            try:
                ok = bool(sender(reminder["title"],
                                 f"{reminder['occurrenceStart']}"))
            except Exception:
                ok = False
            (sent if ok else failed).append(reminder)
        if sent:
            with self._lock:
                data = self._load()
                marks = {r["eventId"]: r["occurrenceStart"] for r in sent}
                for event in data["events"]:
                    if event.get("id") in marks:
                        event["lastRemindedFor"] = marks[event["id"]]
                self._save(data)
        return {
            "delivered": not failed,
            "reason": None if not failed else "reminder-notifier-unavailable",
            "reminders": sent,
            "pending": failed,
        }


def _notify_send(title, body):
    binary = shutil.which("notify-send")
    if not binary:
        return False
    try:
        proc = subprocess.run([binary, "--app-name=OrdaX", title, body],
                              timeout=5, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


# --------------------------------------------------------------------------
# Endpoint action dispatch
# --------------------------------------------------------------------------

def apply_action(state_root, payload):
    """Single entry point for POST /__ordax/native/calendar-contacts."""
    if not isinstance(payload, dict):
        raise OwnerCalendarContactsError("calendar-contacts-request-invalid")
    store = OwnerCalendarContacts(state_root)
    action = payload.get("action")
    if action == "status":
        return store.status()
    if action == "list-events":
        return {"schema": SCHEMA, "events": store.list_events(
            start=payload.get("from"), end=payload.get("to"),
            query=payload.get("query"))}
    if action == "create-event":
        return {"schema": SCHEMA, "event": store.create_event(payload.get("event"))}
    if action == "update-event":
        return {"schema": SCHEMA, "event": store.update_event(
            payload.get("id"), payload.get("event"))}
    if action == "delete-event":
        return {"schema": SCHEMA, **store.delete_event(payload.get("id"))}
    if action == "list-contacts":
        return {"schema": SCHEMA,
                "contacts": store.list_contacts(query=payload.get("query"))}
    if action == "create-contact":
        return {"schema": SCHEMA,
                "contact": store.create_contact(payload.get("contact"))}
    if action == "update-contact":
        return {"schema": SCHEMA, "contact": store.update_contact(
            payload.get("id"), payload.get("contact"))}
    if action == "delete-contact":
        return {"schema": SCHEMA, **store.delete_contact(payload.get("id"))}
    if action == "import-ics":
        return {"schema": SCHEMA, **store.import_ics(payload.get("text"))}
    if action == "export-ics":
        return {"schema": SCHEMA, "text": store.export_ics()}
    if action == "import-vcard":
        return {"schema": SCHEMA, **store.import_vcard(payload.get("text"))}
    if action == "export-vcard":
        return {"schema": SCHEMA, "text": store.export_vcard()}
    if action == "reminders":
        return {"schema": SCHEMA, **store.dispatch_reminders()}
    raise OwnerCalendarContactsError("calendar-contacts-action-invalid")
