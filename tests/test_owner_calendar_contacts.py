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
