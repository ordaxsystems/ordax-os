#!/usr/bin/env python3
"""Owner media host endpoints: inventory, capture honesty, share, updates."""
from __future__ import annotations

import importlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from functools import partial
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))
host = importlib.import_module("native_host_server")


class OwnerMediaHostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("user", "run", "slots"):
            (self.root / name).mkdir()
        self.state = self.root / "state"
        (self.state / "ordax").mkdir(parents=True)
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
        share = getattr(self.server, "owner_lan_share", None)
        if share is not None and share.thread is not None:
            share.stop()
        self.server.shutdown(); self.thread.join(timeout=2)
        self.server.server_close(); self.temp.cleanup()

    def get(self, path):
        with urlopen(f"{self.origin}{path}", timeout=5) as r:
            return r.status, json.loads(r.read())

    def post(self, value):
        req = Request(f"{self.origin}/__ordax/native/owner-media",
                      data=json.dumps(value).encode(), method="POST",
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_inventory_and_honest_errors(self):
        status, body = self.get("/__ordax/native/owner-media")
        self.assertEqual(status, 200)
        self.assertEqual(body["schema"], "ordax.owner-media/1")
        # Stop without start and unknown action are named, never fake.
        status, body = self.post({"action": "record-stop"})
        self.assertEqual((status, body["reason"]),
                         (409, "screen-recording-not-running"))
        status, body = self.post({"action": "share-stop"})
        self.assertEqual((status, body["reason"]),
                         (409, "lan-share-not-running"))
        status, body = self.post({"action": "nada"})
        self.assertEqual((status, body["reason"]),
                         (400, "owner-media-action-invalid"))
        # Share outside the state roots is refused by name.
        status, body = self.post(
            {"action": "share-start", "directory": "/etc"})
        self.assertEqual((status, body["reason"]),
                         (403, "lan-share-directory-outside-state"))

    def test_share_round_trip_and_app_updates(self):
        shared = self.state / "ordax" / "shared"
        shared.mkdir(parents=True)
        (shared / "ola.txt").write_text("oi", encoding="utf-8")
        status, body = self.post({"action": "share-start"})
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "sharing")
        self.assertTrue(body["readOnly"])
        # Second start returns the same running share, no duplicate.
        status, again = self.post({"action": "share-start"})
        self.assertEqual(again["port"], body["port"])
        status, body = self.post({"action": "share-stop"})
        self.assertEqual((status, body["state"]), (200, "stopped"))
        status, body = self.post({"action": "app-updates"})
        self.assertEqual(status, 200)
        self.assertEqual(body["schema"], "ordax.owner-app-updates/1")
        self.assertEqual(body["apps"], [])


if __name__ == "__main__":
    unittest.main()
