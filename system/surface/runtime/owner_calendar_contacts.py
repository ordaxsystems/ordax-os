#!/usr/bin/env python3
"""Owner-direct local calendar + contacts (sem barreiras).

No account, no sync, no entitlement: events and contacts live in one JSON
file under the owner state root (``<state>/ordax/calendar-contacts.json``,
0600, atomic replace) so the existing state backup covers them. The
loopback host exposes :func:`apply_action`; this module is the authority
and fails with named, HTTP-mappable reasons instead of faking success.

Interchange is deliberately basic but real: iCalendar (.ics) VEVENT
import/export and vCard (.vcf) import/export, deduplicated by UID.
``DTSTART;TZID=...`` keeps its IANA zone (Windows zone names are mapped,
custom zones resolve through their ``VTIMEZONE``), so a 09:00
America/New_York standup stays 09:00 local across DST instead of being
read as floating local time. Recurrence supports
``FREQ=DAILY|WEEKLY|MONTHLY|YEARLY`` with ``INTERVAL``/``COUNT``/``UNTIL``,
``BYDAY`` (plain and ordinal, e.g. ``MO,WE,FR`` / ``2TU`` / ``-1FR``),
``BYMONTHDAY``, ``BYMONTH``, ``BYSETPOS``, ``WKST`` and ``EXDATE``
exceptions for listing and reminders; unknown RRULE parts are preserved
verbatim on export but not expanded. ``RECURRENCE-ID`` overrides import
as their own event plus an ``EXDATE`` on the master in the same file, so
they never overwrite it by UID.

Reminders are fail-soft: :func:`OwnerCalendarContacts.dispatch_reminders`
never raises. Without a notifier (``notify-send`` missing, no session) it
reports ``delivered: False`` with a named reason and leaves the reminder
pending for the next attempt instead of pretending it fired. A delivered
reminder can be snoozed (:func:`OwnerCalendarContacts.snooze_reminder`):
the occurrence is deferred until the snooze deadline and then becomes due
again instead of being suppressed forever by ``lastRemindedFor``.

Identity fields (event ``title``, contact ``name``) need visible
content: a value with no visible character at all (only combining
marks or format characters) is the field's ``-required`` reason — in
practice it is an empty title — and a bidirectional control inside
one is the field's ``-invalid`` reason.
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
import unicodedata
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover - zoneinfo is stdlib since 3.9
    ZoneInfo = None

    class ZoneInfoNotFoundError(Exception):
        pass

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
MAX_EXDATES = 512
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,191}$")
# Per-event reminder bookkeeping kept outside the validated event fields:
# ``lastRemindedFor`` (occurrence already delivered) and the snooze pair
# (``reminderSnoozedFor`` occurrence key + ``reminderSnoozedUntil`` instant).
_REMINDER_STATE_KEYS = ("lastRemindedFor", "reminderSnoozedFor",
                        "reminderSnoozedUntil")
MAX_SNOOZE_MINUTES = 60 * 24
_RRULE_FREQ = {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}
# apply_action builds a fresh store per request, so the lock must be
# shared per store path or concurrent requests lose each other's writes.
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(path: Path) -> threading.RLock:
    key = str(path)
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _fold_text(text: str) -> str:
    """Case/accent-insensitive, like notes and file search."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _local_tz():
    return datetime.now().astimezone().tzinfo


_WEEKDAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
_BYDAY_RE = re.compile(r"^([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)$")
# Outlook/Exchange exports Windows zone names in TZID; map the common ones
# to IANA so the instant (and the wall-clock recurrence) survives import.
_WINDOWS_TZ = {
    "UTC": "UTC",
    "GMT Standard Time": "Europe/London",
    "W. Europe Standard Time": "Europe/Berlin",
    "Central Europe Standard Time": "Europe/Budapest",
    "Romance Standard Time": "Europe/Paris",
    "E. Europe Standard Time": "Europe/Bucharest",
    "FLE Standard Time": "Europe/Kyiv",
    "GTB Standard Time": "Europe/Bucharest",
    "Russian Standard Time": "Europe/Moscow",
    "Turkey Standard Time": "Europe/Istanbul",
    "Israel Standard Time": "Asia/Jerusalem",
    "Arab Standard Time": "Asia/Riyadh",
    "Arabic Standard Time": "Asia/Baghdad",
    "Iran Standard Time": "Asia/Tehran",
    "India Standard Time": "Asia/Kolkata",
    "China Standard Time": "Asia/Shanghai",
    "Singapore Standard Time": "Asia/Singapore",
    "Tokyo Standard Time": "Asia/Tokyo",
    "Korea Standard Time": "Asia/Seoul",
    "AUS Eastern Standard Time": "Australia/Sydney",
    "New Zealand Standard Time": "Pacific/Auckland",
    "South Africa Standard Time": "Africa/Johannesburg",
    "E. South America Standard Time": "America/Sao_Paulo",
    "SA Eastern Standard Time": "America/Cayenne",
    "SA Western Standard Time": "America/La_Paz",
    "SA Pacific Standard Time": "America/Bogota",
    "Argentina Standard Time": "America/Argentina/Buenos_Aires",
    "Chile Standard Time": "America/Santiago",
    "Central Brazilian Standard Time": "America/Cuiaba",
    "Montevideo Standard Time": "America/Montevideo",
    "Eastern Standard Time": "America/New_York",
    "US Eastern Standard Time": "America/Indiana/Indianapolis",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "US Mountain Standard Time": "America/Phoenix",
    "Pacific Standard Time": "America/Los_Angeles",
    "Alaskan Standard Time": "America/Anchorage",
    "Hawaiian Standard Time": "Pacific/Honolulu",
    "Atlantic Standard Time": "America/Halifax",
    "Newfoundland Standard Time": "America/St_Johns",
    "Greenwich Standard Time": "Atlantic/Reykjavik",
}


class OwnerCalendarContactsError(ValueError):
    """Named, HTTP-mappable failure (same shape as the other owner_*)."""

    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


# --------------------------------------------------------------------------
# Field validation / normalization
# --------------------------------------------------------------------------

# Controles bidirecionais (embedding/override/isolate): invertem ou
# escondem a exibição do restante do valor — spoofing num campo que a
# UI mostra como identidade do registro (lista, busca, export).
_BIDI_CONTROLS = frozenset(
    chr(code) for code in (*range(0x202A, 0x202F), *range(0x2066, 0x206A))
)


def _has_visible_char(text: str) -> bool:
    """Visível = letra, número, pontuação ou símbolo.

    Marca combinante, caractere de formato (ZWSP, BOM, hífen suave) e
    separador não aparecem sozinhos na tela: um título/nome feito só
    deles renderiza em branco — registro indistinguível na lista e
    inalcançável na busca (a busca casa texto visível).
    """
    return any(unicodedata.category(ch)[0] in "LNPS" for ch in text)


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
    if required:
        if any(ch in _BIDI_CONTROLS for ch in value):
            raise OwnerCalendarContactsError(f"calendar-contacts-{field}-invalid")
        if not _has_visible_char(value):
            raise OwnerCalendarContactsError(f"calendar-contacts-{field}-required")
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
        parsed = parsed.replace(tzinfo=_local_tz())
        return parsed.isoformat(timespec="seconds"), False, parsed
    return parsed.isoformat(timespec="seconds"), False, parsed


def _moment_of(event, key):
    raw = event[key]
    if event.get("allDay"):
        # All-day means local midnight, not UTC midnight (which is the
        # previous evening in Brazil and fired reminders a day early).
        return datetime.combine(date.fromisoformat(raw), datetime.min.time(),
                                tzinfo=_local_tz())
    return datetime.fromisoformat(raw)


def _rrule_parts(rule):
    return dict(p.split("=", 1) for p in rule.split(";") if "=" in p)


def _validate_rrule(rule):
    """Reject RRULEs the expander would silently misread.

    Unknown parts (BYHOUR, BYWEEKNO, ...) stay preserved verbatim for
    export; the parts expansion consumes must be well-formed, otherwise
    the event would list at wrong instants with no signal.
    """
    def invalid():
        raise OwnerCalendarContactsError("calendar-contacts-recurrence-invalid")

    parts = _rrule_parts(rule)
    if parts.get("FREQ") not in _RRULE_FREQ:
        invalid()
    for key in ("INTERVAL", "COUNT"):
        if key in parts and not (parts[key].isdigit() and int(parts[key]) >= 1):
            invalid()
    if "WKST" in parts and parts["WKST"] not in _WEEKDAYS:
        invalid()
    if "BYDAY" in parts:
        for token in parts["BYDAY"].split(","):
            match = _BYDAY_RE.match(token)
            if not match:
                invalid()
            if match.group(1) and not 1 <= abs(int(match.group(1))) <= 53:
                invalid()
            if match.group(1) and parts["FREQ"] in ("DAILY", "WEEKLY"):
                invalid()  # ordinal BYDAY needs MONTHLY/YEARLY (RFC 5545)
    for key, low, high in (("BYMONTH", 1, 12), ("BYMONTHDAY", -31, 31),
                           ("BYSETPOS", -366, 366)):
        if key in parts:
            for token in parts[key].split(","):
                if not re.fullmatch(r"[+-]?\d+", token) \
                        or not low <= int(token) <= high or int(token) == 0:
                    invalid()


def _reminder_schedule(record):
    """Identidade do lembrete: instante inicial + recorrência + antecedência.

    A dedupe (``lastRemindedFor``) pertence a esta identidade, não ao
    evento em si: preservar a marca quando a agenda do lembrete não
    mudou (reimportação idêntica, edição de título) e descartá-la
    quando mudou (nova antecedência = novo instante de lembrete, que
    precisa disparar). Comparar pelo instante, não pela string: o
    round-trip de exportação grava UTC e a reimportação do mesmo
    evento produz outra string para o mesmo instante.
    """
    try:
        start = _moment_of(record, "start")
    except Exception:
        start = record.get("start")
    return (start, record.get("recurrence") or "",
            record.get("reminderMinutes"))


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
    start_cmp = (datetime.combine(start, datetime.min.time(), tzinfo=_local_tz())
                 if all_day else start)
    end_cmp = (datetime.combine(end, datetime.min.time(), tzinfo=_local_tz())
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
        parts = {}
        for part in recurrence.split(";"):
            if not part:
                continue
            key, sep, value = part.partition("=")
            if not sep or not key or not value or key in parts:
                raise OwnerCalendarContactsError(
                    "calendar-contacts-recurrence-invalid")
            parts[key] = value
        if parts.get("FREQ") not in _RRULE_FREQ:
            raise OwnerCalendarContactsError("calendar-contacts-recurrence-invalid")
        # An unparseable INTERVAL/COUNT/UNTIL used to be stored verbatim
        # and then expanded to zero occurrences: the event silently
        # vanished. Reject it at the door with a named reason instead.
        for key, maximum in (("INTERVAL", 10_000), ("COUNT", 100_000)):
            if key in parts and (not parts[key].isdigit()
                                 or not 1 <= int(parts[key]) <= maximum):
                raise OwnerCalendarContactsError(
                    "calendar-contacts-recurrence-invalid")
        if "UNTIL" in parts:
            try:
                _ics_moment(parts["UNTIL"])
            except OwnerCalendarContactsError:
                raise OwnerCalendarContactsError(
                    "calendar-contacts-recurrence-invalid") from None
        _validate_rrule(recurrence)
    time_zone = ""
    if not all_day:
        raw_zone = _text(merged.get("timeZone"), field="timeZone", limit=128)
        if raw_zone:
            canonical, zone = _tz_for(raw_zone)
            if zone is None:
                raise OwnerCalendarContactsError(
                    "calendar-contacts-timezone-invalid")
            time_zone = canonical
    exdates = merged.get("exdates") or []
    if isinstance(exdates, str):
        exdates = [exdates]
    if not isinstance(exdates, list) or len(exdates) > MAX_EXDATES:
        raise OwnerCalendarContactsError("calendar-contacts-exdates-invalid")
    normalized_exdates = []
    for value in exdates:
        iso, exdate_all_day, _moment = _parse_moment(value, field="exdates")
        if exdate_all_day != all_day:
            raise OwnerCalendarContactsError("calendar-contacts-exdates-invalid")
        if iso not in normalized_exdates:
            normalized_exdates.append(iso)
    return {
        "title": title,
        "start": start_iso,
        "end": end_iso,
        "allDay": all_day,
        "timeZone": time_zone,
        "location": _text(merged.get("location"), field="location", limit=MAX_LIST_CHARS),
        "description": _text(merged.get("description"), field="description"),
        "reminderMinutes": reminder,
        "recurrence": recurrence,
        "exdates": sorted(normalized_exdates),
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


def _contact_identity(fields):
    """Content identity of a contact, for import dedupe beyond the UID.

    Real-world vCard exports (Google/Apple) routinely omit the UID, and the
    same person arrives under a different UID from each source; the UID
    alone therefore cannot keep the address book duplicate-free. Identity
    here is the normalized name plus the contact channels: two records are
    the same contact when the name matches and they share an email or a
    phone (digits only, so formatting differences do not split a person).
    When neither side carries any channel, the name is all either record
    has, so a second card is indistinguishable from a re-import.
    """
    name = " ".join(str(fields.get("name") or "").split()).casefold()
    emails = {e.strip().casefold()
              for e in fields.get("emails", []) if e.strip()}
    phones = {"".join(ch for ch in p if ch.isdigit())
              for p in fields.get("phones", [])}
    phones.discard("")
    return name, emails, phones


def _same_contact(identity_a, identity_b):
    name_a, emails_a, phones_a = identity_a
    name_b, emails_b, phones_b = identity_b
    if not name_a or name_a != name_b:
        return False
    if emails_a & emails_b or phones_a & phones_b:
        return True
    return not (emails_a or phones_a or emails_b or phones_b)


def _new_id(prefix):
    return f"{prefix}-{secrets.token_hex(8)}"


def _check_id(value):
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise OwnerCalendarContactsError("calendar-contacts-id-invalid")
    return value


# --------------------------------------------------------------------------
# Time zones (TZID)
# --------------------------------------------------------------------------

def _tz_for(name):
    """TZID -> (canonical IANA name or "", tzinfo) or (None, None).

    ``""`` means a fixed offset (``UTC-03:00``): the offset already lives
    in the stored instant, so there is no zone to keep for recurrence.
    """
    if not isinstance(name, str):
        return None, None
    name = name.strip().strip('"').lstrip("/")
    if not name:
        return None, None
    if name in ("UTC", "GMT", "Z", "Etc/UTC", "Etc/GMT", "Universal"):
        return "UTC", timezone.utc
    fixed = re.fullmatch(r"(?:UTC|GMT)([+-])(\d{1,2})(?::?(\d{2}))?", name)
    if fixed:
        sign = 1 if fixed.group(1) == "+" else -1
        offset = sign * timedelta(hours=int(fixed.group(2)),
                                   minutes=int(fixed.group(3) or 0))
        if abs(offset) >= timedelta(hours=24):
            return None, None
        return "", timezone(offset)
    canonical = _WINDOWS_TZ.get(name, name)
    if ZoneInfo is None:
        return None, None
    try:
        return canonical, ZoneInfo(canonical)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return None, None


def _parse_utc_offset(value):
    match = re.fullmatch(r"([+-])(\d{2})(\d{2})(\d{2})?", (value or "").strip())
    if not match:
        return None
    sign = 1 if match.group(1) == "+" else -1
    return sign * timedelta(hours=int(match.group(2)),
                             minutes=int(match.group(3)),
                             seconds=int(match.group(4) or 0))


def _ordinal_weekday(year, month, weekday, ordinal):
    """Date of the ordinal-th weekday of a month (negative from the end)."""
    days = _calendar.monthrange(year, month)[1]
    if ordinal > 0:
        first = date(year, month, 1)
        day = 1 + (weekday - first.weekday()) % 7 + (ordinal - 1) * 7
        return date(year, month, day) if day <= days else None
    last = date(year, month, days)
    day = days - (last.weekday() - weekday) % 7 + (ordinal + 1) * 7
    return date(year, month, day) if day >= 1 else None


class _VTimezone(tzinfo):
    """tzinfo built from a VTIMEZONE component (custom TZID fallback).

    Only used to resolve imported instants when the TZID is not a known
    IANA/Windows zone; the event then stores plain instants, so custom
    DST rules do not drive later recurrence expansion.
    """

    def __init__(self, name, observances):
        self._name = name
        # (onset wall naive, offset_from, offset_to, rrule parts)
        self._observances = observances
        self._cache = {}

    def _transitions(self, year):
        if year in self._cache:
            return self._cache[year]
        out = []
        for onset, offset_from, offset_to, parts in self._observances:
            years = range(year - 2, year + 2) if parts else [onset.year]
            for candidate_year in years:
                wall = onset
                if parts:
                    months = [int(m) for m in parts.get("BYMONTH", "").split(",")
                              if m.isdigit()] or [onset.month]
                    for month in months:
                        day = None
                        for token in parts.get("BYDAY", "").split(","):
                            match = _BYDAY_RE.match(token.strip())
                            if match and match.group(1):
                                day = _ordinal_weekday(
                                    candidate_year, month,
                                    _WEEKDAYS[match.group(2)],
                                    int(match.group(1)))
                        if day is None and parts.get("BYMONTHDAY", "").lstrip("-").isdigit():
                            monthday = int(parts["BYMONTHDAY"])
                            last = _calendar.monthrange(candidate_year, month)[1]
                            resolved = monthday if monthday > 0 else last + monthday + 1
                            if 1 <= resolved <= last:
                                day = date(candidate_year, month, resolved)
                        if day is None:
                            try:
                                day = date(candidate_year, month, onset.day)
                            except ValueError:
                                continue
                        wall = datetime.combine(day, onset.time())
                        out.append((wall - offset_from, offset_from, offset_to))
                    continue
                out.append((wall - offset_from, offset_from, offset_to))
        out.sort()
        self._cache[year] = out
        return out

    def _offset_at_utc(self, instant):
        transitions = self._transitions(instant.year)
        offset = transitions[0][1] if transitions else timedelta(0)
        for onset_utc, _from, offset_to in transitions:
            if onset_utc <= instant:
                offset = offset_to
            else:
                break
        return offset

    def utcoffset(self, dt):
        if dt is None:
            return timedelta(0)
        wall = dt.replace(tzinfo=None)
        offsets = {to for _o, _f, to in self._transitions(wall.year)}
        matches = [o for o in offsets if self._offset_at_utc(wall - o) == o]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:  # ambiguous (fall back): fold picks the later
            return sorted(matches, reverse=True)[0] if not dt.fold \
                else sorted(matches)[0]
        # Gap (spring forward): pre-transition offset, like zoneinfo fold=0.
        for onset_utc, offset_from, offset_to in self._transitions(wall.year):
            if onset_utc + offset_from <= wall < onset_utc + offset_to:
                return offset_from
        return self._offset_at_utc(wall)

    def dst(self, dt):
        if dt is None:
            return timedelta(0)
        standard = min((to for _o, _f, to in self._transitions(dt.year)),
                       default=timedelta(0))
        return max(timedelta(0), self.utcoffset(dt) - standard)

    def tzname(self, dt):
        return self._name


# --------------------------------------------------------------------------
# Recurrence expansion (RRULE subset: BYDAY/BYMONTHDAY/BYMONTH/BYSETPOS)
# --------------------------------------------------------------------------

def _month_candidates(year, month, parts, start_day):
    """Candidate dates inside one month from BYDAY/BYMONTHDAY/default day."""
    days_in_month = _calendar.monthrange(year, month)[1]
    dates = set()
    if "BYDAY" in parts:
        for token in parts["BYDAY"].split(","):
            match = _BYDAY_RE.match(token)
            if not match:
                continue
            weekday = _WEEKDAYS[match.group(2)]
            if match.group(1):
                resolved = _ordinal_weekday(year, month, weekday,
                                             int(match.group(1)))
                if resolved:
                    dates.add(resolved)
            else:
                day = 1 + (weekday - date(year, month, 1).weekday()) % 7
                while day <= days_in_month:
                    dates.add(date(year, month, day))
                    day += 7
    if "BYMONTHDAY" in parts:
        for token in parts["BYMONTHDAY"].split(","):
            monthday = int(token)
            resolved = monthday if monthday > 0 else days_in_month + monthday + 1
            if 1 <= resolved <= days_in_month:
                dates.add(date(year, month, resolved))
    if "BYDAY" not in parts and "BYMONTHDAY" not in parts:
        # RFC 5545: a missing day (Jan 31 -> Feb) is skipped, not clamped.
        if start_day <= days_in_month:
            dates.add(date(year, month, start_day))
    return sorted(dates)


def _apply_bysetpos(candidates, parts):
    if "BYSETPOS" not in parts:
        return candidates
    picked = []
    for token in parts["BYSETPOS"].split(","):
        position = int(token)
        index = position - 1 if position > 0 else len(candidates) + position
        if 0 <= index < len(candidates) and candidates[index] not in picked:
            picked.append(candidates[index])
    return sorted(picked)


def _period_candidates(freq, parts, start_date, index, interval):
    """Sorted candidate dates for period ``index`` (0 = DTSTART's period)."""
    bymonth = None
    if "BYMONTH" in parts:
        bymonth = {int(m) for m in parts["BYMONTH"].split(",")}
    if freq == "DAILY":
        day = start_date + timedelta(days=index * interval)
        candidates = [day]
        if "BYDAY" in parts and day.weekday() not in {
                _WEEKDAYS[t[-2:]] for t in parts["BYDAY"].split(",")}:
            candidates = []
        if "BYMONTHDAY" in parts and day.day not in {
                int(t) if int(t) > 0 else
                _calendar.monthrange(day.year, day.month)[1] + int(t) + 1
                for t in parts["BYMONTHDAY"].split(",")}:
            candidates = []
    elif freq == "WEEKLY":
        wkst = _WEEKDAYS.get(parts.get("WKST", "MO"), 0)
        week_start = start_date - timedelta(
            days=(start_date.weekday() - wkst) % 7)
        week_start += timedelta(weeks=index * interval)
        weekdays = ({_WEEKDAYS[t[-2:]] for t in parts["BYDAY"].split(",")}
                    if "BYDAY" in parts else {start_date.weekday()})
        candidates = [week_start + timedelta(days=(wd - wkst) % 7)
                      for wd in weekdays]
        if "BYMONTHDAY" in parts:
            wanted = {int(t) for t in parts["BYMONTHDAY"].split(",")}
            candidates = [d for d in candidates if d.day in wanted or
                          d.day - _calendar.monthrange(d.year, d.month)[1] - 1
                          in wanted]
        candidates.sort()
    elif freq == "MONTHLY":
        month_index = (start_date.year * 12 + start_date.month - 1
                       + index * interval)
        year, month = month_index // 12, month_index % 12 + 1
        candidates = _month_candidates(year, month, parts, start_date.day)
    else:  # YEARLY
        year = start_date.year + index * interval
        if bymonth is not None:
            months = sorted(bymonth)
        elif "BYDAY" in parts or "BYMONTHDAY" in parts:
            months = list(range(1, 13))
        else:
            months = [start_date.month]
        candidates = []
        ordinal_tokens = [t for t in parts.get("BYDAY", "").split(",")
                          if _BYDAY_RE.match(t) and _BYDAY_RE.match(t).group(1)]
        if ordinal_tokens and bymonth is None:
            # Ordinal BYDAY without BYMONTH counts within the year.
            for token in parts["BYDAY"].split(","):
                match = _BYDAY_RE.match(token)
                weekday = _WEEKDAYS[match.group(2)]
                year_days = [d for d in
                             (date(year, 1, 1) + timedelta(days=n)
                              for n in range(366))
                             if d.year == year and d.weekday() == weekday]
                if match.group(1):
                    ordinal = int(match.group(1))
                    if -len(year_days) <= ordinal <= len(year_days) and ordinal:
                        candidates.append(year_days[ordinal - 1] if ordinal > 0
                                          else year_days[ordinal])
                else:
                    candidates += year_days
            if "BYMONTHDAY" in parts:
                for month in months:
                    candidates += _month_candidates(
                        year, month, {"BYMONTHDAY": parts["BYMONTHDAY"]},
                        start_date.day)
        else:
            for month in months:
                candidates += _month_candidates(year, month, parts,
                                                start_date.day)
        candidates = sorted(set(candidates))
    if bymonth is not None and freq != "YEARLY":
        candidates = [d for d in candidates if d.month in bymonth]
    return _apply_bysetpos(candidates, parts)


def _period_anchor(freq, parts, start_date, index, interval):
    if freq == "DAILY":
        return start_date + timedelta(days=index * interval)
    if freq == "WEEKLY":
        wkst = _WEEKDAYS.get(parts.get("WKST", "MO"), 0)
        return (start_date - timedelta(days=(start_date.weekday() - wkst) % 7)
                + timedelta(weeks=index * interval))
    if freq == "MONTHLY":
        month_index = start_date.year * 12 + start_date.month - 1 + index * interval
        return date(month_index // 12, month_index % 12 + 1, 1)
    return date(start_date.year + index * interval, 1, 1)


def _occurrences(event, window_start, window_end):
    """Yield occurrence start datetimes overlapping [window_start, window_end).

    Expansion happens in wall-clock time of the event zone, so a weekly
    09:00 America/New_York event stays 09:00 local across DST; EXDATE
    instants are removed after COUNT/UNTIL accounting (RFC 5545).
    MAX_OCCURRENCES bounds only what one window yields (not total
    produced), so a daily event older than MAX_OCCURRENCES days still
    reaches the current window instead of silently disappearing.
    """
    start = _moment_of(event, "start")
    duration = _moment_of(event, "end") - start
    all_day = bool(event.get("allDay"))
    _canonical, zone = _tz_for(event.get("timeZone") or "")
    if zone is None:
        zone = start.tzinfo or timezone.utc
    exdates = set()
    for value in event.get("exdates") or []:
        try:
            moment = _moment_of({"start": value, "allDay": all_day}, "start")
        except (ValueError, KeyError):
            continue
        exdates.add(moment.date() if all_day else moment.astimezone(timezone.utc))
    rule = event.get("recurrence") or ""
    if not rule:
        if start < window_end and start + duration > window_start \
                and (start.date() if all_day else start.astimezone(timezone.utc)) \
                not in exdates:
            yield start
        return
    parts = _rrule_parts(rule)
    freq = parts.get("FREQ")
    if freq not in _RRULE_FREQ:
        return
    try:
        _validate_rrule(rule)
        interval = max(1, int(parts.get("INTERVAL", "1")))
        count = int(parts["COUNT"]) if "COUNT" in parts else None
    except (ValueError, OwnerCalendarContactsError):
        return
    until = None
    if "UNTIL" in parts:
        try:
            until = _ics_moment(parts["UNTIL"], default_tz=zone)[1]
            if isinstance(until, date) and not isinstance(until, datetime):
                # A DATE UNTIL names a calendar day in the event's own
                # zone, not in UTC or the host's zone: end-of-day in UTC
                # dropped the last day for zones behind UTC and invented
                # an extra occurrence for zones ahead of UTC. All-day
                # events anchor at UTC midnight, so their behaviour is
                # unchanged (their zone resolves to the start's tz).
                until = datetime.combine(until, datetime.max.time(),
                                         tzinfo=zone)
        except OwnerCalendarContactsError:
            return
    wall_start = start.astimezone(zone).replace(tzinfo=None)
    produced = yielded = scanned = 0
    pending_start = True  # DTSTART is always the first instance
    index = 0
    while yielded < MAX_OCCURRENCES and scanned < 200_000:
        candidates = _period_candidates(freq, parts, wall_start.date(),
                                        index, interval)
        index += 1
        if not candidates:
            # A period with no candidate (e.g. Feb for Jan 31) still
            # advances; stop once the period itself is past the window.
            anchor = _period_anchor(freq, parts, wall_start.date(),
                                    index - 1, interval)
            if anchor > window_end.date() + timedelta(days=1):
                return
            if until is not None and anchor > until.date() + timedelta(days=1):
                return
            continue
        for candidate_date in candidates:
            wall = datetime.combine(candidate_date, wall_start.time())
            if wall < wall_start:
                continue
            occurrence = wall.replace(tzinfo=zone)
            if pending_start:
                pending_start = False
                if occurrence != start:
                    # Rule does not generate DTSTART: it still counts first.
                    if count is not None and produced >= count:
                        return
                    if until is not None and start > until:
                        return
                    produced += 1
                    if start >= window_end:
                        return
                    if start + duration > window_start and (
                            start.date() if all_day
                            else start.astimezone(timezone.utc)) not in exdates:
                        yielded += 1
                        yield start
            scanned += 1
            if count is not None and produced >= count:
                return
            if until is not None and occurrence > until:
                return
            if occurrence >= window_end:
                return
            produced += 1
            if occurrence + duration > window_start and (
                    occurrence.date() if all_day
                    else occurrence.astimezone(timezone.utc)) not in exdates:
                yielded += 1
                yield occurrence
                if yielded >= MAX_OCCURRENCES:
                    return
        # Periods are chronological; once a period starts past the
        # window (or UNTIL) no later period can contribute.
        first_wall = datetime.combine(candidates[0], wall_start.time())
        if first_wall.replace(tzinfo=zone) >= window_end:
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


def _split_unescaped(value, separator=";"):
    """Split on unescaped separators only (ADR/ORG/N components)."""
    parts, current, escaped = [], [], False
    for char in value:
        if escaped:
            current.append("\\" + char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == separator:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    if escaped:
        current.append("\\")
    parts.append("".join(current))
    return parts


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


def _split_ics_line(line):
    """'DTSTART;TZID=America/New_York:2030...' -> (name, params, value)."""
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ":" and not quoted:
            head, value = line[:index], line[index + 1:]
            break
    else:
        return line.strip().upper(), {}, ""
    segments = []
    current, quoted = "", False
    for char in head:
        if char == '"':
            quoted = not quoted
            current += char
        elif char == ";" and not quoted:
            segments.append(current)
            current = ""
        else:
            current += char
    segments.append(current)
    params = {}
    for segment in segments[1:]:
        key, _, raw = segment.partition("=")
        params[key.strip().upper()] = raw.strip().strip('"')
    return segments[0].strip().upper(), params, value


def _ics_moment(value, params=None, vtimezones=None, default_tz=None):
    """ICS DATE / DATE-TIME -> (iso, date|datetime, canonical zone or "").

    ``TZID`` is honored (IANA, Windows names, fixed offsets, and custom
    zones defined by a ``VTIMEZONE`` in the same file); an unknown TZID
    with no definition fails named instead of silently shifting the
    event by hours as floating local time.
    """
    params = params or {}
    value = value.strip()
    try:
        if re.fullmatch(r"\d{8}", value):
            day = datetime.strptime(value, "%Y%m%d").date()
            return day.isoformat(), day, ""
        naive = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    except ValueError:
        raise OwnerCalendarContactsError(
            "calendar-contacts-import-datetime-invalid") from None
    if value.endswith("Z"):
        parsed = naive.replace(tzinfo=timezone.utc)
        return parsed.isoformat(timespec="seconds"), parsed, "UTC"
    tzid = params.get("TZID")
    if tzid:
        canonical, zone = _tz_for(tzid)
        if zone is None and vtimezones and tzid.strip().strip('"') in vtimezones:
            zone = vtimezones[tzid.strip().strip('"')]
            canonical = ""
        if zone is None:
            raise OwnerCalendarContactsError(
                "calendar-contacts-import-timezone-unknown")
        parsed = naive.replace(tzinfo=zone)
        return parsed.isoformat(timespec="seconds"), parsed, canonical
    zone = default_tz or datetime.now().astimezone().tzinfo
    parsed = naive.replace(tzinfo=zone)
    return parsed.isoformat(timespec="seconds"), parsed, ""


def _format_utc_offset(offset):
    total = int(offset.total_seconds())
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    return f"{sign}{total // 3600:02d}{(total % 3600) // 60:02d}"


def _vtimezone_lines(zone_name, zone, around_year):
    """VTIMEZONE for an IANA zone, derived from its real transitions.

    Recurring DST patterns become YEARLY observances (BYMONTH/BYDAY);
    irregular transitions are emitted as single observances. Without
    this component a TZID export is undefined for strict consumers.
    """
    lines = ["BEGIN:VTIMEZONE", f"TZID:{zone_name}"]
    # Sample transitions by day, then refine each change to the minute.
    transitions = []
    cursor = datetime(around_year - 1, 1, 1, tzinfo=timezone.utc)
    end = datetime(around_year + 11, 1, 1, tzinfo=timezone.utc)
    previous_offset = cursor.astimezone(zone).utcoffset()
    previous_dst = cursor.astimezone(zone).dst()
    initial = (previous_offset, previous_dst,
               cursor.astimezone(zone).tzname())
    while cursor < end:
        nxt = cursor + timedelta(days=1)
        local = nxt.astimezone(zone)
        if local.utcoffset() != previous_offset:
            low, high = cursor, nxt
            while high - low > timedelta(minutes=1):
                mid = low + (high - low) / 2
                if mid.astimezone(zone).utcoffset() == previous_offset:
                    low = mid
                else:
                    high = mid
            high = (high + timedelta(seconds=30)).replace(
                second=0, microsecond=0)
            transitions.append((high, previous_offset, local.utcoffset(),
                                local.dst(), local.tzname()))
            previous_offset, previous_dst = local.utcoffset(), local.dst()
        cursor = nxt
    if not transitions:
        offset, _dst, tzname = initial
        lines += ["BEGIN:STANDARD", "DTSTART:19700101T000000",
                  f"TZOFFSETFROM:{_format_utc_offset(offset)}",
                  f"TZOFFSETTO:{_format_utc_offset(offset)}",
                  f"TZNAME:{tzname or zone_name}", "END:STANDARD",
                  "END:VTIMEZONE"]
        return lines
    # Group transitions by resulting observance; a group whose onsets
    # share month + ordinal weekday + wall time becomes one RRULE.
    groups = {}
    for instant, offset_from, offset_to, dst, tzname in transitions:
        groups.setdefault((offset_to, bool(dst)), []).append(
            (instant, offset_from, tzname))
    # The observance in effect before the first sampled transition.
    observances = [(initial[0], bool(initial[1]),
                    [(datetime(1970, 1, 1), initial[0], initial[2])], True)]
    for (offset_to, is_dst), onsets in groups.items():
        walls = [(instant + offset_from).replace(tzinfo=None)
                 for instant, offset_from, _n in onsets]
        patterns = {(w.month, (w.day - 1) // 7 + 1, w.weekday(), w.time())
                    for w in walls}
        observances.append((offset_to, is_dst,
                            [(w, onsets[i][1], onsets[i][2])
                             for i, w in enumerate(walls)],
                            len(patterns) == 1 and len(walls) >= 3))
    for offset_to, is_dst, onsets, recurring in observances:
        kind = "DAYLIGHT" if is_dst else "STANDARD"
        entries = onsets[:1] if recurring else onsets
        for wall, offset_from, tzname in entries:
            lines.append(f"BEGIN:{kind}")
            lines.append(f"DTSTART:{wall.strftime('%Y%m%dT%H%M%S')}")
            if recurring and len(onsets) >= 3:
                ordinal = (wall.day - 1) // 7 + 1
                weekday = [k for k, v in _WEEKDAYS.items()
                           if v == wall.weekday()][0]
                if wall.day + 7 > _calendar.monthrange(wall.year, wall.month)[1] \
                        and all((w.day + 7 > _calendar.monthrange(w.year, w.month)[1])
                                for w, _f, _n in onsets):
                    ordinal = -1
                lines.append(
                    f"RRULE:FREQ=YEARLY;BYMONTH={wall.month};"
                    f"BYDAY={ordinal}{weekday}")
            lines.append(f"TZOFFSETFROM:{_format_utc_offset(offset_from)}")
            lines.append(f"TZOFFSETTO:{_format_utc_offset(offset_to)}")
            lines.append(f"TZNAME:{tzname or zone_name}")
            lines.append(f"END:{kind}")
    lines.append("END:VTIMEZONE")
    return lines


def _to_ics_moment(event, key):
    if event.get("allDay"):
        return ";VALUE=DATE", event[key].replace("-", "")
    parsed = datetime.fromisoformat(event[key])
    canonical, zone = _tz_for(event.get("timeZone") or "")
    if zone is not None and canonical:
        wall = parsed.astimezone(zone).replace(tzinfo=None)
        return f";TZID={canonical}", wall.strftime("%Y%m%dT%H%M%S")
    return "", parsed.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def export_ics(events):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0",
             "PRODID:-//OrdaX//Owner Calendar//PT"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    emitted_zones = set()
    for event in events:
        canonical, zone = _tz_for(event.get("timeZone") or "")
        if zone is not None and canonical and canonical not in emitted_zones \
                and not event.get("allDay"):
            emitted_zones.add(canonical)
            year = datetime.fromisoformat(event["start"]).year
            lines += _vtimezone_lines(canonical, zone, year)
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
        for value in event.get("exdates") or []:
            params, rendered = _to_ics_moment(
                {**event, "start": value}, "start")
            lines.append(f"EXDATE{params}:{rendered}")
        if event.get("reminderMinutes") is not None:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY",
                      f"TRIGGER:-PT{event['reminderMinutes']}M",
                      f"DESCRIPTION:{_escape(event['title'])}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


_DURATION_RE = re.compile(
    r"([+-])?P(?:(\d+)W|(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?)")


def _ics_duration(value):
    """RFC 5545 dur-value -> timedelta, or None when malformed/empty."""
    match = _DURATION_RE.fullmatch(value.strip())
    if not match or not any(match.groups()[1:]):
        return None
    sign, weeks, days, hours, minutes, seconds = match.groups()
    delta = timedelta(weeks=int(weeks or 0), days=int(days or 0),
                      hours=int(hours or 0), minutes=int(minutes or 0),
                      seconds=int(seconds or 0))
    return -delta if sign == "-" else delta


def _resolve_ics_event(current):
    """Materialize DURATION/TRIGGER forms parse_ics captured raw.

    Exporters may send DURATION instead of DTEND, and VALARM triggers
    relative to the event end or as an absolute DATE-TIME. Ignoring
    those silently shrank events to the 1h default and mis-timed or
    dropped reminders; resolve them against the real start/end here.
    """
    duration = current.pop("_duration", None)
    triggers = current.pop("_triggers", [])
    start_raw = current.get("start")
    if duration is not None and "end" not in current and start_raw:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", start_raw):
            start_day = date.fromisoformat(start_raw)
            if duration > timedelta(0) and duration % timedelta(days=1) == timedelta(0):
                current["end"] = (start_day + duration).isoformat()
            else:  # invalid for a DATE start: validation skips the record
                current["end"] = start_raw
        else:
            start = datetime.fromisoformat(start_raw)
            current["end"] = (start + duration).isoformat(timespec="seconds")
    if not triggers or not start_raw:
        return current
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", start_raw):
        start = datetime.combine(date.fromisoformat(start_raw),
                                 datetime.min.time(), tzinfo=timezone.utc)
    else:
        start = datetime.fromisoformat(start_raw)
    end_raw = current.get("end")
    if end_raw and re.fullmatch(r"\d{4}-\d{2}-\d{2}", end_raw):
        end = datetime.combine(date.fromisoformat(end_raw),
                               datetime.min.time(), tzinfo=timezone.utc)
    elif end_raw:
        end = datetime.fromisoformat(end_raw)
    else:
        end = start + timedelta(days=1) if "T" not in start_raw \
            else start + timedelta(hours=1)
    best = None
    for params, value in triggers:
        if params.get("VALUE", "").upper() == "DATE-TIME":
            try:
                remind_at = _ics_moment(value)[1]
            except OwnerCalendarContactsError:
                continue
            if isinstance(remind_at, date) and not isinstance(remind_at, datetime):
                continue
        else:
            offset = _ics_duration(value)
            if offset is None:
                continue
            anchor = end if params.get("RELATED", "").upper() == "END" else start
            remind_at = anchor + offset
        minutes = int((start - remind_at).total_seconds() // 60)
        if 0 <= minutes <= 60 * 24 * 366 and (best is None or minutes > best):
            best = minutes
    if best is not None:
        current["reminderMinutes"] = best
    return current


def parse_ics(text):
    """Return list of event payloads (with id from UID when present)."""
    if not isinstance(text, str) or len(text) > MAX_IMPORT_CHARS:
        raise OwnerCalendarContactsError("calendar-contacts-import-invalid", 413)
    # First pass: VTIMEZONE definitions, so custom TZIDs resolve no
    # matter where the component sits in the file.
    vtimezones = {}
    zone_id, observances, observance = None, None, None
    for line in _unfold(text):
        name, _params, value = _split_ics_line(line)
        upper = value.strip().upper()
        if name == "BEGIN" and upper == "VTIMEZONE":
            zone_id, observances = None, []
        elif name == "BEGIN" and upper in ("STANDARD", "DAYLIGHT") \
                and observances is not None:
            observance = {}
        elif name == "END" and upper in ("STANDARD", "DAYLIGHT") \
                and observance is not None:
            onset = observance.get("DTSTART")
            offset_to = _parse_utc_offset(observance.get("TZOFFSETTO", ""))
            offset_from = _parse_utc_offset(observance.get("TZOFFSETFROM", ""))
            if onset and offset_to is not None:
                try:
                    wall = datetime.strptime(onset.strip(), "%Y%m%dT%H%M%S")
                except ValueError:
                    wall = None
                if wall is not None:
                    observances.append((
                        wall, offset_from if offset_from is not None else offset_to,
                        offset_to,
                        _rrule_parts(observance["RRULE"].upper())
                        if observance.get("RRULE") else None))
            observance = None
        elif name == "END" and upper == "VTIMEZONE" and observances is not None:
            if zone_id and observances:
                vtimezones[zone_id] = _VTimezone(zone_id, observances)
            zone_id, observances = None, None
        elif observance is not None and name in (
                "DTSTART", "TZOFFSETFROM", "TZOFFSETTO", "RRULE"):
            observance[name] = value.strip()
        elif observances is not None and observance is None and name == "TZID":
            zone_id = value.strip().strip('"')
    events, current, in_alarm = [], None, False
    for line in _unfold(text):
        name, params, value = _split_ics_line(line)
        upper = value.strip().upper()
        if name == "BEGIN" and upper == "VEVENT":
            current = {}
        elif name == "BEGIN" and upper == "VALARM":
            in_alarm = True
        elif name == "END" and upper == "VALARM":
            in_alarm = False
        elif name == "END" and upper == "VEVENT" and current is not None:
            events.append(_resolve_ics_event(current))
            current = None
        elif current is None:
            continue
        elif in_alarm:
            if name == "TRIGGER":
                current.setdefault("_triggers", []).append((params, value.strip()))
        elif name == "DURATION":
            # Malformed/zero duration resolves to end == start, so
            # validation skips this record instead of inventing 1h.
            current["_duration"] = _ics_duration(value) or timedelta(0)
        elif name == "UID":
            current["id"] = value.strip()
        elif name == "SUMMARY":
            current["title"] = _unescape(value)
        elif name == "LOCATION":
            current["location"] = _unescape(value)
        elif name == "DESCRIPTION":
            current["description"] = _unescape(value)
        elif name in ("DTSTART", "DTEND"):
            key = "start" if name == "DTSTART" else "end"
            try:
                iso, _moment, canonical = _ics_moment(value, params, vtimezones)
            except OwnerCalendarContactsError as exc:
                if exc.reason != "calendar-contacts-import-datetime-invalid":
                    raise
                # One malformed datetime must not abort the whole file:
                # keep the raw value so per-record validation rejects
                # (and counts) only this event, like any other bad field.
                current[key] = value.strip()
                continue
            current[key] = iso
            if name == "DTSTART" and canonical and canonical != "UTC":
                current["timeZone"] = canonical
        elif name == "EXDATE":
            for item in value.split(","):
                if item.strip():
                    iso, _moment, _canonical = _ics_moment(
                        item, params, vtimezones)
                    current.setdefault("exdates", []).append(iso)
        elif name == "RECURRENCE-ID":
            current["_recurrenceId"] = _ics_moment(
                value, params, vtimezones)[0]
        elif name == "STATUS":
            current["_status"] = upper
        elif name == "RRULE":
            current["recurrence"] = value.strip()
    # RECURRENCE-ID overrides share the master UID: keep them as their
    # own event and exclude the original instance on the master, instead
    # of letting UID dedupe overwrite the whole series. A cancelled
    # override is only an exclusion; a cancelled master imports nothing.
    masters = {e["id"]: e for e in events
               if e.get("id") and "_recurrenceId" not in e}
    out = []
    for event in events:
        cancelled = event.pop("_status", "") == "CANCELLED"
        recurrence_id = event.pop("_recurrenceId", None)
        if recurrence_id is None:
            if not cancelled:
                out.append(event)
            continue
        master = masters.get(event.get("id"))
        if master is not None:
            master.setdefault("exdates", [])
            if recurrence_id not in master["exdates"]:
                master["exdates"].append(recurrence_id)
        if cancelled:
            continue
        suffix = re.sub(r"[^A-Za-z0-9]", "", recurrence_id)
        if event.get("id"):
            event["id"] = f"{event['id']}--{suffix}"[:192]
        event.pop("recurrence", None)
        event.pop("exdates", None)
        out.append(event)
    return out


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
                # N is Family;Given;Additional;Prefix;Suffix.
                parts = [_unescape(p) for p in
                         _split_unescaped(current.pop("_n", ""))]
                parts += [""] * (5 - len(parts))
                current["name"] = " ".join(
                    p for p in (parts[3], parts[1], parts[2], parts[0], parts[4]) if p)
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
            current["_n"] = value
        elif name == "EMAIL":
            current["emails"].append(_unescape(value))
        elif name == "TEL":
            current["phones"].append(_unescape(value))
        elif name == "ORG":
            current["org"] = " ".join(p for p in (_unescape(p) for p in _split_unescaped(value)) if p)
        elif name == "ADR":
            current["address"] = " ".join(
                p for p in (_unescape(p) for p in _split_unescaped(value)) if p)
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
        self._lock = _lock_for(self._path)
        self._recovered = None

    # -- persistence -------------------------------------------------------
    def _load(self):
        if self._path.is_symlink():
            # Never treat a symlinked store as empty: the next save
            # would replace the link and the real data would vanish
            # from the owner's view. Fail named, bytes untouched.
            raise OwnerCalendarContactsError(
                "calendar-contacts-store-unsafe", 503)
        if not self._path.is_file():
            return {"events": [], "contacts": []}
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            if payload.get("schema") != SCHEMA \
                    or not isinstance(payload.get("events"), list) \
                    or not isinstance(payload.get("contacts"), list) \
                    or not all(isinstance(e, dict)
                               and isinstance(e.get("id"), str)
                               and isinstance(e.get("title"), str)
                               and isinstance(e.get("start"), str)
                               and isinstance(e.get("end"), str)
                               for e in payload["events"]) \
                    or not all(isinstance(c, dict)
                               and isinstance(c.get("id"), str)
                               and isinstance(c.get("name"), str)
                               and isinstance(c.get("emails", []), list)
                               and isinstance(c.get("phones", []), list)
                               for c in payload["contacts"]):
                raise ValueError("schema")
            return payload
        except (OSError, ValueError, AttributeError):
            # Preserve the bytes for manual recovery; never silently drop.
            quarantine = self._path.with_name(
                f"{STORE_FILENAME}.corrupt-{int(time.time())}-{secrets.token_hex(4)}")
            try:
                os.replace(self._path, quarantine)
                self._recovered = quarantine.name
            except OSError:
                raise OwnerCalendarContactsError(
                    "calendar-contacts-store-corrupt", 503) from None
            return {"events": [], "contacts": []}

    def _save(self, data):
        self._dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self._dir / (f".{STORE_FILENAME}.tmp.{os.getpid()}"
                           f".{threading.get_ident()}.{secrets.token_hex(4)}")
        body = json.dumps({"schema": SCHEMA, **data},
                          ensure_ascii=False, indent=1).encode("utf-8")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            view = memoryview(body)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        except BaseException:
            os.close(fd)
            tmp.unlink(missing_ok=True)
            raise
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
                    if kind == "events" and record.get("lastRemindedFor") \
                            and _reminder_schedule(updated) \
                            == _reminder_schedule(record):
                        updated["lastRemindedFor"] = record["lastRemindedFor"]
                    if kind == "events":
                        # The snooze pair survives edits too: it is keyed
                        # to its occurrence, so a schedule change makes it
                        # inert instead of leaking onto another occurrence.
                        for key in ("reminderSnoozedFor", "reminderSnoozedUntil"):
                            if record.get(key):
                                updated[key] = record[key]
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
                                            tzinfo=_local_tz())
        window_end = _parse_moment(end, field="end")[2] if end \
            else window_start + timedelta(days=1826)
        if isinstance(window_end, date) and not isinstance(window_end, datetime):
            window_end = datetime.combine(window_end, datetime.min.time(),
                                          tzinfo=_local_tz())
        needle = _fold_text((query or "").strip())
        with self._lock:
            events = self._load()["events"]
        out = []
        for event in events:
            if needle and needle not in _fold_text(" ".join(
                    str(event.get(k, "")) for k in
                    ("title", "location", "description"))):
                continue
            duration = _moment_of(event, "end") - _moment_of(event, "start")
            for occurrence in _occurrences(event, window_start, window_end):
                item = {k: v for k, v in event.items()
                        if k not in _REMINDER_STATE_KEYS}
                if event.get("recurrence"):
                    item["occurrenceStart"] = occurrence.isoformat(timespec="seconds")
                    item["occurrenceEnd"] = (
                        occurrence + duration).isoformat(timespec="seconds")
                out.append((occurrence, item))
        out.sort(key=lambda pair: pair[0])
        return [item for _, item in out]

    def list_contacts(self, *, query=None):
        needle = _fold_text((query or "").strip())
        with self._lock:
            contacts = self._load()["contacts"]
        if needle:
            contacts = [c for c in contacts if needle in _fold_text(" ".join(
                [c.get("name", ""), c.get("org", ""), c.get("address", ""),
                 c.get("note", "")]
                + c.get("emails", []) + c.get("phones", [])))]
        return sorted((dict(c) for c in contacts),
                      key=lambda c: c.get("name", "").lower())

    # -- import / export -------------------------------------------------------
    def _import(self, kind, records, validate, prefix, limit, identity=None):
        imported = updated = skipped = 0
        with self._lock:
            data = self._load()
            by_id = {r.get("id"): i for i, r in enumerate(data[kind])}
            identities = ([identity(r) for r in data[kind]]
                          if identity is not None else None)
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
                    previous = data[kind][by_id[record_id]]
                    existing = data[kind][by_id[record_id]]
                    if identities is not None:
                        identities[by_id[record_id]] = identity(fields)
                    replacement = {"id": record_id, **fields}
                    # Reimportar não pode apagar a dedupe: sem preservar a
                    # marca (como o _update já fazia), o mesmo lembrete
                    # disparava de novo a cada importação do mesmo arquivo.
                    if kind == "events" and existing.get("lastRemindedFor") \
                            and _reminder_schedule(replacement) \
                            == _reminder_schedule(existing):
                        replacement["lastRemindedFor"] = \
                            existing["lastRemindedFor"]
                    data[kind][by_id[record_id]] = replacement
                    if kind == "events" and previous.get("lastRemindedFor"):
                        data[kind][by_id[record_id]]["lastRemindedFor"] = \
                            previous["lastRemindedFor"]
                    updated += 1
                    continue
                if identity is not None:
                    # No UID match: fall back to content identity so a
                    # re-imported UID-less card (or the same person under
                    # another source's UID) updates the existing record —
                    # keeping its local id — instead of duplicating it.
                    # Records created earlier in this same batch are in
                    # the index too, so a repeated card inside one file
                    # also lands here.
                    key_identity = identity(fields)
                    match = next((i for i, other in enumerate(identities)
                                  if _same_contact(key_identity, other)), None)
                    if match is not None:
                        keep_id = data[kind][match]["id"]
                        data[kind][match] = {"id": keep_id, **fields}
                        identities[match] = key_identity
                        updated += 1
                        continue
                if len(data[kind]) >= limit:
                    skipped += 1
                else:
                    record_id = record_id or _new_id(prefix)
                    by_id[record_id] = len(data[kind])
                    data[kind].append({"id": record_id, **fields})
                    if identities is not None:
                        identities.append(identity(fields))
                    imported += 1
            self._save(data)
        return {"imported": imported, "updated": updated, "skipped": skipped}

    def import_ics(self, text):
        return self._import("events", parse_ics(text), _validate_event,
                            "evt", MAX_EVENTS)

    def import_vcard(self, text):
        return self._import("contacts", parse_vcard(text), _validate_contact,
                            "ct", MAX_CONTACTS, identity=_contact_identity)

    def export_ics(self):
        with self._lock:
            return export_ics(self._load()["events"])

    def export_vcard(self):
        with self._lock:
            return export_vcard(self._load()["contacts"])

    # -- reminders (fail-soft) -------------------------------------------------
    @staticmethod
    def _snoozed_until(event, key):
        """Snooze deadline for occurrence ``key`` of ``event``, or None.

        A snooze only ever applies to the one occurrence it was taken on;
        a malformed stored value is ignored (never blocks a reminder).
        """
        if event.get("reminderSnoozedFor") != key:
            return None
        try:
            until = datetime.fromisoformat(event.get("reminderSnoozedUntil"))
        except (TypeError, ValueError):
            return None
        return until if until.tzinfo is not None else None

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
            # The bound is the occurrence END (start + duration), not
            # start + 1 day: a multi-day event whose reminder instant
            # passed while the host was off must still fire while the
            # event is running, and a short event must stop retrying
            # once it has ended instead of a day later.
            try:
                duration = _moment_of(event, "end") - _moment_of(event, "start")
            except Exception:
                duration = timedelta(days=1)
            for occurrence in _occurrences(
                    event, now - timedelta(days=1), now + timedelta(minutes=minutes + 1)):
                remind_at = occurrence - timedelta(minutes=minutes)
                key = occurrence.isoformat(timespec="seconds")
                if not remind_at <= now < occurrence + duration:
                    continue
                snoozed_until = self._snoozed_until(event, key)
                if snoozed_until is not None and now < snoozed_until:
                    continue  # snoozed: fires again once the snooze expires
                # A marca é um instante, não uma string: a mesma
                # ocorrência reimportada em UTC ("+00:00") é o mesmo
                # instante da original ("-03:00") e não pode re-disparar.
                reminded = event.get("lastRemindedFor")
                reminded = reminded if isinstance(reminded, list) else [reminded]
                already = False
                for mark in reminded:
                    if mark == key:
                        already = True
                        break
                    if isinstance(mark, str):
                        try:
                            if datetime.fromisoformat(mark) == occurrence:
                                already = True
                                break
                        except ValueError:
                            continue
                if already and snoozed_until is None:
                    continue  # already delivered and never snoozed
                due.append({"eventId": event["id"], "title": event["title"],
                            "occurrenceStart": key,
                            "remindAt": remind_at.isoformat(timespec="seconds")})
        return due

    def snooze_reminder(self, event_id, minutes, *, now=None, occurrence=None):
        """Defer the currently-due reminder of one occurrence.

        Without this, a delivered reminder was final: ``lastRemindedFor``
        suppressed the occurrence forever, so an owner who saw the
        notification at a bad moment could never be reminded again.
        Snoozing records the deadline against the occurrence key; when it
        expires the occurrence becomes due again (see :meth:`due_reminders`)
        even though it was already delivered once.
        """
        event_id = _check_id(event_id)
        if isinstance(minutes, bool) or not isinstance(minutes, int) \
                or not 1 <= minutes <= MAX_SNOOZE_MINUTES:
            raise OwnerCalendarContactsError("calendar-contacts-snooze-invalid")
        now = now or datetime.now().astimezone()
        with self._lock:
            data = self._load()
            for event in data["events"]:
                if event.get("id") != event_id:
                    continue
                lead = event.get("reminderMinutes")
                if lead is None:
                    raise OwnerCalendarContactsError(
                        "calendar-contacts-snooze-invalid")
                try:
                    duration = _moment_of(event, "end") - _moment_of(event, "start")
                except Exception:
                    duration = timedelta(days=1)
                target = None
                for candidate in _occurrences(
                        event, now - timedelta(days=1),
                        now + timedelta(minutes=lead + 1)):
                    key = candidate.isoformat(timespec="seconds")
                    if candidate - timedelta(minutes=lead) <= now \
                            < candidate + duration \
                            and (occurrence is None or occurrence == key):
                        target = key
                        break
                if target is None:
                    raise OwnerCalendarContactsError(
                        "calendar-contacts-snooze-not-due", 409)
                until = (now + timedelta(minutes=minutes)).isoformat(
                    timespec="seconds")
                event["reminderSnoozedFor"] = target
                event["reminderSnoozedUntil"] = until
                self._save(data)
                return {"eventId": event_id, "occurrenceStart": target,
                        "snoozedUntil": until}
        raise OwnerCalendarContactsError("calendar-contacts-not-found", 404)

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
                # Several occurrences of one event can be due at once
                # (reminder longer than the recurrence step); keep every
                # mark, bounded, or all but one refire next dispatch.
                marks: dict[str, list[str]] = {}
                for reminder in sent:
                    marks.setdefault(reminder["eventId"], []).append(
                        reminder["occurrenceStart"])
                for event in data["events"]:
                    if event.get("id") in marks:
                        previous = event.get("lastRemindedFor")
                        previous = previous if isinstance(previous, list) \
                            else ([previous] if previous else [])
                        event["lastRemindedFor"] = (
                            previous + [k for k in marks[event["id"]]
                                        if k not in previous])[-64:]
                        if event.get("reminderSnoozedFor") in marks[event["id"]]:
                            # Delivered after its snooze: the snooze is spent.
                            event.pop("reminderSnoozedFor", None)
                            event.pop("reminderSnoozedUntil", None)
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
    if action == "snooze-reminder":
        return {"schema": SCHEMA, **store.snooze_reminder(
            payload.get("id"), payload.get("minutes"),
            occurrence=payload.get("occurrence"))}
    raise OwnerCalendarContactsError("calendar-contacts-action-invalid")
