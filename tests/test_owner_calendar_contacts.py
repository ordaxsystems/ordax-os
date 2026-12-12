#!/usr/bin/env python3
"""Owner calendar/contacts: local CRUD, ICS/vCard, fail-soft reminders."""

from __future__ import annotations

import importlib
import json
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
import stat
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

import owner_calendar_contacts as occ

ICS = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
    "UID:reuniao-1@example\r\nDTSTART:20300110T140000Z\r\n"
    "DTEND:20300110T150000Z\r\nSUMMARY:Reunião\\, pauta longa\r\n"
    "LOCATION:Sala 2\r\nRRULE:FREQ=WEEKLY;COUNT=3\r\n"
    "BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT30M\r\nEND:VALARM\r\n"
    "END:VEVENT\r\nBEGIN:VEVENT\r\nUID:feriado-1\r\n"
    "DTSTART;VALUE=DATE:20300101\r\nSUMMARY:Feriado\r\nEND:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)
VCARD = (
    "BEGIN:VCARD\r\nVERSION:3.0\r\nUID:contato-1\r\nFN:Ana Souza\r\n"
    "EMAIL:ana@example.com\r\nTEL:+55 71 99999-0000\r\nORG:Studio\r\n"
    "BDAY:19900520\r\nEND:VCARD\r\n"
)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "state"
        self.store = occ.OwnerCalendarContacts(self.state)

    def tearDown(self):
        self.temp.cleanup()

    def test_event_contact_crud_and_persistence(self):
        event = self.store.create_event({
            "title": "Dentista", "start": "2030-02-01T09:00:00-03:00",
            "reminderMinutes": 60})
        self.assertEqual(event["end"], "2030-02-01T10:00:00-03:00")
        contact = self.store.create_contact({
            "name": "Ana", "emails": "ana@example.com",
            "phones": ["+55 71 99999-0000"]})
        # Fresh instance reads the same state file; 0600, no account fields.
        again = occ.OwnerCalendarContacts(self.state)
        self.assertEqual([e["id"] for e in again.list_events(
            start="2030-01-01", end="2030-03-01")], [event["id"]])
        self.assertEqual(again.list_contacts(query="ana")[0]["id"], contact["id"])
        path = self.state / "ordax" / "calendar-contacts.json"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        status = again.status()
        self.assertFalse(status["accountRequired"])
        self.assertFalse(status["syncRequired"])
        updated = again.update_event(event["id"], {"title": "Dentista (remarcado)"})
        self.assertEqual(updated["start"], event["start"])  # merge, not replace
        again.delete_event(event["id"])
        again.delete_contact(contact["id"])
        self.assertEqual(again.status()["events"], 0)
        with self.assertRaises(occ.OwnerCalendarContactsError) as ctx:
            again.delete_event(event["id"])
        self.assertEqual(ctx.exception.status, 404)

    def test_validation_is_named(self):
        for payload, reason in [
            ({"start": "2030-01-01T10:00:00Z"}, "calendar-contacts-title-required"),
            ({"title": "x", "start": "não-é-data"}, "calendar-contacts-start-invalid"),
            ({"title": "x", "start": "2030-01-01T10:00:00Z",
              "end": "2030-01-01T09:00:00Z"}, "calendar-contacts-end-before-start"),
            ({"title": "x", "start": "2030-01-01T10:00:00Z",
              "recurrence": "FREQ=HOURLY"}, "calendar-contacts-recurrence-invalid"),
        ]:
            with self.assertRaises(occ.OwnerCalendarContactsError) as ctx:
                self.store.create_event(payload)
            self.assertEqual(ctx.exception.reason, reason)
        with self.assertRaises(occ.OwnerCalendarContactsError):
            self.store.create_contact({"emails": ["a@b.c"]})

    def test_recurrence_expands_in_window(self):
        self.store.create_event({
            "title": "Treino", "start": "2030-01-07T07:00:00Z",
            "recurrence": "FREQ=WEEKLY;COUNT=3"})
        listed = self.store.list_events(start="2030-01-01", end="2030-02-01")
        self.assertEqual([e["occurrenceStart"] for e in listed], [
            "2030-01-07T07:00:00+00:00", "2030-01-14T07:00:00+00:00",
            "2030-01-21T07:00:00+00:00"])

    def test_ics_import_dedupe_and_export_roundtrip(self):
        self.assertEqual(self.store.import_ics(ICS),
                         {"imported": 2, "updated": 0, "skipped": 0})
        self.assertEqual(self.store.import_ics(ICS),
                         {"imported": 0, "updated": 2, "skipped": 0})
        events = self.store.list_events(start="2030-01-01", end="2030-02-01")
        weekly = [e for e in events if e["id"] == "reuniao-1@example"]
        self.assertEqual(len(weekly), 3)
        self.assertEqual(weekly[0]["title"], "Reunião, pauta longa")
        self.assertEqual(weekly[0]["reminderMinutes"], 30)
        exported = self.store.export_ics()
        self.assertIn("UID:reuniao-1@example", exported)
        self.assertIn("TRIGGER:-PT30M", exported)
        self.assertIn("DTSTART;VALUE=DATE:20300101", exported)
        other = occ.OwnerCalendarContacts(Path(self.temp.name) / "other")
        self.assertEqual(other.import_ics(exported)["imported"], 2)

    def test_ics_duration_and_trigger_forms(self):
        ics = (
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\nUID:dur-1\r\nDTSTART:20300110T140000Z\r\n"
            "DURATION:P1DT2H30M\r\nSUMMARY:Longo\r\n"
            "BEGIN:VALARM\r\nTRIGGER;RELATED=END:-P2D\r\nEND:VALARM\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:dur-2\r\nDTSTART;VALUE=DATE:20300110\r\n"
            "DURATION:P3D\r\nSUMMARY:Viagem\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:dur-3\r\nDTSTART:20300110T140000Z\r\n"
            "DTEND:20300110T150000Z\r\nSUMMARY:Absoluto\r\n"
            "BEGIN:VALARM\r\nTRIGGER;VALUE=DATE-TIME:20300109T140000Z\r\n"
            "END:VALARM\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:dur-bad\r\nDTSTART:20300110T140000Z\r\n"
            "DURATION:lixo\r\nSUMMARY:Quebrado\r\nEND:VEVENT\r\n"
            "END:VCALENDAR\r\n")
        self.assertEqual(self.store.import_ics(ics),
                         {"imported": 3, "updated": 0, "skipped": 1})
        events = {e["id"]: e for e in self.store.list_events(
            start="2030-01-01", end="2030-02-01")}
        self.assertEqual(events["dur-1"]["end"], "2030-01-11T16:30:00+00:00")
        # 2 days before the end of a 26h30 event = 21h30 before its start.
        self.assertEqual(events["dur-1"]["reminderMinutes"], 21 * 60 + 30)
        self.assertEqual(events["dur-2"]["end"], "2030-01-13")
        self.assertEqual(events["dur-3"]["reminderMinutes"], 24 * 60)

    def test_vcard_import_dedupe_and_export_roundtrip(self):
        self.assertEqual(self.store.import_vcard(VCARD)["imported"], 1)
        self.assertEqual(self.store.import_vcard(VCARD)["updated"], 1)
        contact = self.store.list_contacts()[0]
        self.assertEqual(contact["birthday"], "1990-05-20")
        exported = self.store.export_vcard()
        self.assertIn("FN:Ana Souza", exported)
        other = occ.OwnerCalendarContacts(Path(self.temp.name) / "other2")
        self.assertEqual(other.import_vcard(exported)["imported"], 1)
        self.assertEqual(other.list_contacts()[0]["emails"], ["ana@example.com"])

    def test_corrupt_store_is_quarantined_not_dropped(self):
        path = self.state / "ordax" / "calendar-contacts.json"
        path.parent.mkdir(parents=True)
        path.write_text("{quebrado", encoding="utf-8")
        status = self.store.status()
        self.assertTrue(status["recoveredFromCorrupt"].startswith(
            "calendar-contacts.json.corrupt-"))
        quarantined = path.parent / status["recoveredFromCorrupt"]
        self.assertEqual(quarantined.read_text(encoding="utf-8"), "{quebrado")
        self.store.create_contact({"name": "Novo"})  # usable again

    def test_reminders_fail_soft_and_mark_only_on_delivery(self):
        start = datetime.now(timezone.utc) + timedelta(minutes=10)
        self.store.create_event({
            "title": "Ligar", "start": start.isoformat(),
            "reminderMinutes": 15})
        failed = self.store.dispatch_reminders(notify=lambda *_: False)
        self.assertFalse(failed["delivered"])
        self.assertEqual(failed["reason"], "reminder-notifier-unavailable")
        self.assertEqual(len(failed["pending"]), 1)
        # Not marked: a later attempt still sees it due.
        sent = []
        ok = self.store.dispatch_reminders(
            notify=lambda title, body: sent.append(title) or True)
        self.assertTrue(ok["delivered"])
        self.assertEqual(sent, ["Ligar"])
        self.assertEqual(self.store.dispatch_reminders(
            notify=lambda *_: True)["reminders"], [])
        # A raising notifier never propagates.
        self.store.create_event({
            "title": "Outro", "start": start.isoformat(), "reminderMinutes": 15})
        result = self.store.dispatch_reminders(
            notify=lambda *_: (_ for _ in ()).throw(RuntimeError("sem sessão")))
        self.assertFalse(result["delivered"])

    def test_apply_action_dispatch(self):
        result = occ.apply_action(self.state, {
            "action": "create-contact", "contact": {"name": "Beto"}})
        self.assertEqual(result["contact"]["name"], "Beto")
        with self.assertRaises(occ.OwnerCalendarContactsError) as ctx:
            occ.apply_action(self.state, {"action": "sync-now"})
        self.assertEqual(ctx.exception.reason, "calendar-contacts-action-invalid")


    def test_old_recurrence_reaches_current_window_and_anchor_holds(self):
        # Daily since 2020: the old produced-count cap stopped before
        # the 2026 window and the event silently disappeared.
        self.store.create_event({
            "title": "Diário", "start": "2020-01-01T09:00:00Z",
            "recurrence": "FREQ=DAILY"})
        listed = self.store.list_events(start="2026-01-01", end="2026-01-04")
        self.assertEqual(len(listed), 3)
        # Monthly anchored on the 31st: RFC 5545 skips months without
        # a 31st (never clamps to Feb 28), anchor day returns after.
        self.store.create_event({
            "title": "Mensal", "start": "2026-01-31T09:00:00Z",
            "recurrence": "FREQ=MONTHLY;COUNT=4"})
        monthly = [e["occurrenceStart"][:10] for e in self.store.list_events(
            start="2026-01-01", end="2026-08-01", query="mensal")]
        self.assertEqual(monthly, ["2026-01-31", "2026-03-31",
                                   "2026-05-31", "2026-07-31"])
        for recurrence in ("FREQ=DAILY;INTERVAL=abc", "FREQ=DAILY;COUNT=0",
                           "FREQ=DAILY;UNTIL=lixo", "FREQ=DAILY;INTERVAL=0"):
            with self.assertRaises(occ.OwnerCalendarContactsError):
                self.store.create_event({
                    "title": "x", "start": "2026-01-01T09:00:00Z",
                    "recurrence": recurrence})

    def test_search_accent_insensitive_and_interchange_edges(self):
        self.store.create_contact({"name": "Reunião Silva",
                                   "address": "Rua A; apto 2, Centro"})
        self.assertEqual(len(self.store.list_contacts(query="reuniao")), 1)
        self.assertEqual(len(self.store.list_contacts(query="apto")), 1)
        roundtrip = occ.parse_vcard(self.store.export_vcard())
        self.assertEqual(roundtrip[0]["address"], "Rua A; apto 2, Centro")
        # Positive TRIGGER fires after the start; not a reminder before.
        parsed = occ.parse_ics(
            "BEGIN:VEVENT\r\nUID:1\r\nDTSTART:20260101T120000Z\r\n"
            "SUMMARY:x\r\nBEGIN:VALARM\r\nTRIGGER:PT15M\r\n"
            "END:VALARM\r\nEND:VEVENT\r\n")
        self.assertNotIn("reminderMinutes", parsed[0])

    def test_concurrent_instances_do_not_lose_writes(self):
        errors = []
        def create(index):
            try:
                occ.OwnerCalendarContacts(self.state).create_contact(
                    {"name": f"Contato {index}"})
            except Exception as exc:  # noqa: BLE001 - collected below
                errors.append(exc)
        threads = [threading.Thread(target=create, args=(i,)) for i in range(20)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.store.status()["contacts"], 20)


class IcsTimezoneRecurrenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = occ.OwnerCalendarContacts(Path(self.temp.name) / "state")

    def tearDown(self):
        self.temp.cleanup()

    def occurrences(self, ics, start="2030-01-01", end="2031-01-01"):
        self.assertEqual(self.store.import_ics(ics)["skipped"], 0)
        return [(e.get("occurrenceStart") or e["start"], e["title"])
                for e in self.store.list_events(start=start, end=end)]

    def test_tzid_byday_and_exdate(self):
        # 2030-01-07 is a Monday; EXDATE removes Wednesday, COUNT still
        # counts it, and 09:00 is New York time, not floating local.
        listed = self.occurrences(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:a@x\r\n"
            "DTSTART;TZID=America/New_York:20300107T090000\r\n"
            "DTEND;TZID=America/New_York:20300107T100000\r\n"
            "SUMMARY:Standup\r\nRRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR;COUNT=6\r\n"
            "EXDATE;TZID=America/New_York:20300109T090000\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n", end="2030-02-01")
        self.assertEqual([when for when, _ in listed], [
            "2030-01-07T09:00:00-05:00", "2030-01-11T09:00:00-05:00",
            "2030-01-14T09:00:00-05:00", "2030-01-16T09:00:00-05:00",
            "2030-01-18T09:00:00-05:00"])
        event = self.store.list_events(start="2030-01-01", end="2030-02-01")[0]
        self.assertEqual(event["timeZone"], "America/New_York")
        self.assertEqual(event["exdates"], ["2030-01-09T09:00:00-05:00"])

    def test_wall_clock_recurrence_across_dst_and_until_utc(self):
        listed = self.occurrences(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:b@x\r\n"
            "DTSTART;TZID=America/New_York:20300304T090000\r\n"
            "DTEND;TZID=America/New_York:20300304T100000\r\n"
            "SUMMARY:Weekly\r\n"
            "RRULE:FREQ=WEEKLY;UNTIL=20300318T130000Z\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n",
            start="2030-03-01", end="2030-04-01")
        self.assertEqual([when for when, _ in listed], [
            "2030-03-04T09:00:00-05:00", "2030-03-11T09:00:00-04:00",
            "2030-03-18T09:00:00-04:00"])

    def test_byday_ordinal_bysetpos_daily_and_yearly(self):
        listed = self.occurrences(
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\nUID:c@x\r\nDTSTART:20300108T120000Z\r\n"
            "SUMMARY:2TU\r\nRRULE:FREQ=MONTHLY;BYDAY=2TU;COUNT=3\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:d@x\r\nDTSTART:20300125T120000Z\r\n"
            "SUMMARY:lastFR\r\nRRULE:FREQ=MONTHLY;BYDAY=-1FR;COUNT=2\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:e@x\r\nDTSTART:20300131T120000Z\r\n"
            "SUMMARY:lastWeekday\r\n"
            "RRULE:FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=3\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:f@x\r\nDTSTART:20300111T120000Z\r\n"
            "SUMMARY:weekdays\r\n"
            "RRULE:FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR;COUNT=4\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:g@x\r\nDTSTART:20301128T120000Z\r\n"
            "SUMMARY:thanks\r\n"
            "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=4TH;COUNT=2\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:h@x\r\nDTSTART:20300131T090000Z\r\n"
            "SUMMARY:jan31\r\nRRULE:FREQ=MONTHLY;COUNT=3\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n", end="2032-01-01")
        by_title = {}
        for when, title in listed:
            by_title.setdefault(title, []).append(when[:10])
        self.assertEqual(by_title["2TU"],
                         ["2030-01-08", "2030-02-12", "2030-03-12"])
        self.assertEqual(by_title["lastFR"], ["2030-01-25", "2030-02-22"])
        self.assertEqual(by_title["lastWeekday"],
                         ["2030-01-31", "2030-02-28", "2030-03-29"])
        self.assertEqual(by_title["weekdays"],
                         ["2030-01-11", "2030-01-14", "2030-01-15",
                          "2030-01-16"])
        self.assertEqual(by_title["thanks"], ["2030-11-28", "2031-11-27"])
        # RFC 5545: months without a 31st are skipped, never clamped.
        self.assertEqual(by_title["jan31"],
                         ["2030-01-31", "2030-03-31", "2030-05-31"])

    def test_windows_tzid_and_export_roundtrip_with_vtimezone(self):
        self.store.import_ics(
            'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:sp@x\r\n'
            'DTSTART;TZID="E. South America Standard Time":20300110T140000\r\n'
            'DTEND;TZID="E. South America Standard Time":20300110T150000\r\n'
            "SUMMARY:SP\r\nRRULE:FREQ=WEEKLY;COUNT=2\r\n"
            'EXDATE;TZID="E. South America Standard Time":20300117T140000\r\n'
            "END:VEVENT\r\nBEGIN:VEVENT\r\nUID:ny@x\r\n"
            "DTSTART;TZID=America/New_York:20300304T090000\r\n"
            "DTEND;TZID=America/New_York:20300304T100000\r\n"
            "SUMMARY:NY\r\nRRULE:FREQ=WEEKLY;COUNT=3\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n")
        exported = self.store.export_ics()
        self.assertIn("BEGIN:VTIMEZONE\r\nTZID:America/Sao_Paulo", exported)
        self.assertIn("BEGIN:VTIMEZONE\r\nTZID:America/New_York", exported)
        self.assertIn("RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU", exported)
        self.assertIn("DTSTART;TZID=America/Sao_Paulo:20300110T140000",
                      exported)
        self.assertIn("EXDATE;TZID=America/Sao_Paulo:20300117T140000",
                      exported)
        other = occ.OwnerCalendarContacts(Path(self.temp.name) / "other")
        self.assertEqual(other.import_ics(exported)["imported"], 2)
        listed = [(e.get("occurrenceStart"), e["title"])
                  for e in other.list_events(start="2030-01-01",
                                             end="2030-04-01")]
        self.assertEqual(listed, [
            ("2030-01-10T14:00:00-03:00", "SP"),
            ("2030-03-04T09:00:00-05:00", "NY"),
            ("2030-03-11T09:00:00-04:00", "NY"),
            ("2030-03-18T09:00:00-04:00", "NY")])

    def test_custom_vtimezone_and_unknown_tzid_named(self):
        parsed = occ.parse_ics(
            "BEGIN:VCALENDAR\r\nBEGIN:VTIMEZONE\r\n"
            "TZID:Customized Time Zone\r\n"
            "BEGIN:DAYLIGHT\r\nDTSTART:16011104T000000\r\n"
            "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=11\r\n"
            "TZOFFSETFROM:-0300\r\nTZOFFSETTO:-0200\r\nEND:DAYLIGHT\r\n"
            "BEGIN:STANDARD\r\nDTSTART:16010218T000000\r\n"
            "RRULE:FREQ=YEARLY;BYDAY=3SU;BYMONTH=2\r\n"
            "TZOFFSETFROM:-0200\r\nTZOFFSETTO:-0300\r\nEND:STANDARD\r\n"
            "END:VTIMEZONE\r\nBEGIN:VEVENT\r\nUID:custom@x\r\n"
            'DTSTART;TZID="Customized Time Zone":20300110T140000\r\n'
            "SUMMARY:Jan\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:custom2@x\r\n"
            'DTSTART;TZID="Customized Time Zone":20300610T140000\r\n'
            "SUMMARY:Jun\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        self.assertEqual([e["start"] for e in parsed], [
            "2030-01-10T14:00:00-02:00", "2030-06-10T14:00:00-03:00"])
        with self.assertRaises(occ.OwnerCalendarContactsError) as ctx:
            occ.parse_ics(
                "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:u@x\r\n"
                "DTSTART;TZID=Mars/Olympus:20300110T140000\r\n"
                "SUMMARY:X\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        self.assertEqual(ctx.exception.reason,
                         "calendar-contacts-import-timezone-unknown")

    def test_recurrence_id_override_and_cancelled(self):
        listed = self.occurrences(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:series@x\r\n"
            "DTSTART:20300107T090000Z\r\nDTEND:20300107T100000Z\r\n"
            "SUMMARY:Series\r\nRRULE:FREQ=WEEKLY;COUNT=3\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:series@x\r\n"
            "RECURRENCE-ID:20300114T090000Z\r\n"
            "DTSTART:20300114T110000Z\r\nDTEND:20300114T120000Z\r\n"
            "SUMMARY:Series moved\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:series@x\r\n"
            "RECURRENCE-ID:20300121T090000Z\r\n"
            "DTSTART:20300121T090000Z\r\nSUMMARY:Series\r\n"
            "STATUS:CANCELLED\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
            end="2030-02-01")
        self.assertEqual(listed, [
            ("2030-01-07T09:00:00+00:00", "Series"),
            ("2030-01-14T11:00:00+00:00", "Series moved")])

    def test_all_day_exdate_and_validation_named(self):
        listed = self.occurrences(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:allday@x\r\n"
            "DTSTART;VALUE=DATE:20300101\r\nSUMMARY:Feriado\r\n"
            "RRULE:FREQ=YEARLY;COUNT=3\r\n"
            "EXDATE;VALUE=DATE:20310101,20320101\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n", end="2033-01-01")
        self.assertEqual([when[:10] for when, _ in listed], ["2030-01-01"])
        for payload, reason in [
            ({"title": "x", "start": "2030-01-01T10:00:00Z",
              "recurrence": "FREQ=WEEKLY;BYDAY=2TU"},
             "calendar-contacts-recurrence-invalid"),
            ({"title": "x", "start": "2030-01-01T10:00:00Z",
              "recurrence": "FREQ=MONTHLY;BYDAY=XX"},
             "calendar-contacts-recurrence-invalid"),
            ({"title": "x", "start": "2030-01-01T10:00:00Z",
              "timeZone": "Mars/Olympus"},
             "calendar-contacts-timezone-invalid"),
        ]:
            with self.assertRaises(occ.OwnerCalendarContactsError) as ctx:
                self.store.create_event(payload)
            self.assertEqual(ctx.exception.reason, reason)

    def test_update_preserves_zone_and_exdates(self):
        self.store.import_ics(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:keep@x\r\n"
            "DTSTART;TZID=America/New_York:20300107T090000\r\n"
            "SUMMARY:Keep\r\nRRULE:FREQ=WEEKLY;COUNT=3\r\n"
            "EXDATE;TZID=America/New_York:20300114T090000\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n")
        updated = self.store.update_event("keep@x", {"title": "Keep (editado)"})
        self.assertEqual(updated["timeZone"], "America/New_York")
        self.assertEqual(updated["exdates"], ["2030-01-14T09:00:00-05:00"])


class HostEndpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("user", "run", "slots"):
            (self.root / name).mkdir()
        self.state = self.root / "state"
        (self.state / "ordax").mkdir(parents=True)
        host = importlib.import_module("native_host_server")
        handler = partial(host.NativeHostHandler, directory=str(self.root))
        self.server = host.NativeHostServer(
            ("127.0.0.1", 0), handler,
            user_root=str(self.root / "user"),
            power_request_path=str(self.root / "power"),
            network_session_dir=str(self.root / "run"),
            product_mode="usb", distribution_profile="owner-development",
            component_slot_root=str(self.root / "slots"),
            account_gateway_origin="",
        )
        self.server.owner_state_roots = (str(self.state),)
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()
        self.temp.cleanup()

    def request(self, method, payload=None):
        req = Request(
            f"{self.origin}/__ordax/native/calendar-contacts",
            data=json.dumps(payload).encode() if payload is not None else None,
            method=method, headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, json.loads(response.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_endpoint_crud_without_account(self):
        status, body = self.request("POST", {
            "action": "create-event",
            "event": {"title": "Consulta",
                      "start": "2030-03-01T10:00:00-03:00"}})
        self.assertEqual(status, 200)
        event_id = body["event"]["id"]
        status, body = self.request("GET")
        self.assertEqual(status, 200)
        self.assertFalse(body["accountRequired"])
        self.assertEqual([e["id"] for e in body["events"]], [event_id])
        status, body = self.request("POST", {"action": "import-vcard",
                                             "text": VCARD})
        self.assertEqual(body["imported"], 1)
        status, body = self.request("POST", {"action": "export-ics"})
        self.assertIn("SUMMARY:Consulta", body["text"])
        status, body = self.request("POST", {"action": "delete-event",
                                             "id": "evt-inexistente"})
        self.assertEqual(status, 404)
        self.assertEqual(body["reason"], "calendar-contacts-not-found")


if __name__ == "__main__":
    unittest.main()
