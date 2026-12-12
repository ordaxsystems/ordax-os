#!/usr/bin/env python3
"""Terminal prompt cwd query: `{action: "cwd"}` reports the session
directory WITHOUT running a command, so a (re)opened terminal window
can show the real session directory in its prompt.

The session cwd lives on the server object (stored by the terminal
handler as commands run); a stored directory that vanished falls back
to the owner state root instead of reporting a dead path.
"""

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


class TerminalPromptCwdTests(unittest.TestCase):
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
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()
        self.temp.cleanup()

    def post(self, value):
        req = Request(
            f"{self.origin}/__ordax/native/terminal",
            data=json.dumps(value).encode(), method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_cwd_query_defaults_to_state_root_and_runs_nothing(self):
        marker = self.root / "nao-devia-existir"
        status, body = self.post(
            {"action": "cwd", "command": f"touch {marker}"})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["cwd"], str(self.state))
        self.assertFalse(marker.exists(), "a consulta não pode executar")

    def test_cwd_query_reports_stored_session_directory(self):
        deep = self.state / "ordax" / "projetos"
        deep.mkdir()
        self.server.owner_terminal_cwd = str(deep)
        status, body = self.post({"action": "cwd"})
        self.assertEqual(status, 200)
        self.assertEqual(body["cwd"], str(deep))

    def test_cwd_query_falls_back_when_stored_directory_vanished(self):
        self.server.owner_terminal_cwd = str(self.state / "ordax" / "sumiu")
        status, body = self.post({"action": "cwd"})
        self.assertEqual(status, 200)
        self.assertEqual(body["cwd"], str(self.state))


if __name__ == "__main__":
    unittest.main()
