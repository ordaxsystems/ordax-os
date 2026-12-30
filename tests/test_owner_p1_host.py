#!/usr/bin/env python3
"""P1 owner-direct host endpoints: terminal, backup, clipboard, SB, apps."""

from __future__ import annotations

import importlib
import io
import json
from pathlib import Path
import sys
import tarfile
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


class FakeClipboard:
    def status(self):
        return {"available": True, "reason": None}

    def paste_text(self):
        return "copiado"

    def copy_text(self, text, **_kwargs):
        self.text = text
        return True

    def clear(self):
        return True


class OwnerP1HostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("user", "run", "slots"):
            (self.root / name).mkdir()
        self.state = self.root / "state"
        (self.state / "ordax").mkdir(parents=True)
        (self.state / "ordax" / "dados.txt").write_text("dono", encoding="utf-8")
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
        self.server.system_clipboard = FakeClipboard()
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown(); self.thread.join(timeout=2)
        self.server.server_close(); self.temp.cleanup()

    def get(self, path):
        with urlopen(f"{self.origin}{path}", timeout=5) as r:
            return r.status, json.loads(r.read())

    def post(self, path, value):
        req = Request(f"{self.origin}{path}", data=json.dumps(value).encode(),
                      method="POST", headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_terminal_runs_and_reports_exit(self):
        status, body = self.post("/__ordax/native/terminal", {"command": "echo ola; exit 3"})
        self.assertEqual(status, 200)
        self.assertIn("ola", body["stdout"]); self.assertEqual(body["exitCode"], 3)

    def test_terminal_cwd_persists_and_cancel(self):
        status, body = self.post(
            "/__ordax/native/terminal", {"command": "mkdir -p sub; cd sub; pwd"})
        self.assertEqual(status, 200)
        self.assertTrue(body["stdout"].strip().endswith("/sub"), body)
        status, body = self.post(
            "/__ordax/native/terminal", {"command": "pwd"})
        self.assertTrue(body["stdout"].strip().endswith("/sub"), body)
        # Cancelar comando rodando (outra thread, como a UI faz).
        result = {}
        runner = threading.Thread(target=lambda: result.update(
            self.post("/__ordax/native/terminal",
                      {"command": "sleep 10; echo nao", "commandId": "t-cancel"})[1]))
        runner.start()
        import time as _time
        _time.sleep(0.5)
        status, body = self.post(
            "/__ordax/native/terminal",
            {"action": "cancel", "commandId": "t-cancel"})
        self.assertTrue(body["interrupted"], body)
        runner.join(timeout=5)
        self.assertFalse(runner.is_alive())
        self.assertTrue(result["interrupted"], result)
        self.assertEqual(result["exitCode"], 130)

    def test_terminal_bounded_output_and_timeout_kills_children(self):
        result = host.run_owner_terminal(
            "yes abcdefghij | head -c 5000000")
        # Bounded at the cap, cut on a line boundary behind the
        # truncation marker (see test_owner_terminal_output_lines).
        self.assertLessEqual(len(result["stdout"]), 65536)
        self.assertTrue(result["stdout"].startswith(
            host.TERMINAL_OUTPUT_TRUNCATED_MARKER))
        self.assertTrue(result["truncated"])
        self.assertEqual(result["exitCode"], 0)
        # Background segurando o pipe não prende a requisição.
        import time as _time
        started = _time.monotonic()
        result = host.run_owner_terminal("sleep 5 & echo hi")
        self.assertLess(_time.monotonic() - started, 3)
        self.assertIn("hi", result["stdout"])
        result = host.run_owner_terminal("cat; echo fim")
        self.assertIn("fim", result["stdout"])

    def test_backup_export_inspect_restore(self):
        status, body = self.post("/__ordax/native/owner-backup", {"action": "export"})
        self.assertEqual(status, 200); self.assertTrue(body["ok"], body)
        archive = body["archive"]
        status, body = self.post("/__ordax/native/owner-backup", {"action": "list"})
        self.assertEqual([entry["archive"] for entry in body["backups"]], [archive])
        self.assertGreater(body["backups"][0]["bytes"], 0)
        status, body = self.post("/__ordax/native/owner-backup", {"action": "inspect", "archive": archive})
        self.assertTrue(body["ok"], body)
        (self.state / "ordax" / "dados.txt").write_text("mudou", encoding="utf-8")
        status, body = self.post("/__ordax/native/owner-backup", {"action": "restore", "archive": archive})
        self.assertTrue(body["ok"], body)
        self.assertEqual((self.state / "ordax" / "dados.txt").read_text(), "dono")

    def test_clipboard_and_secure_boot_and_local_apps(self):
        status, body = self.get("/__ordax/native/clipboard")
        self.assertEqual(body["text"], "copiado")
        status, body = self.post("/__ordax/native/clipboard", {"text": "novo"})
        self.assertTrue(body["available"])
        status, body = self.get("/__ordax/native/secure-boot")
        self.assertIn(body["status"], {"enabled", "disabled", "unknown"})
        self.assertFalse(body["blocksBoot"])
        status, body = self.get("/__ordax/native/store-local-apps")
        self.assertEqual(body["apps"], [])

    def test_install_from_url_archive_via_local_server(self):
        # Serve a .tar.gz app from this same host's static root.
        archive = self.root / "meuapp.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            data = b"<h1>app</h1>"
            info = tarfile.TarInfo("index.html"); info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        status, body = self.post("/__ordax/native/store-local-install", {
            "source": f"{self.origin}/meuapp.tar.gz", "appId": "meuapp",
            "warningAcknowledged": True, "verified": False,
        })
        self.assertEqual(status, 200, body)
        self.assertEqual(body["state"], "installed"); self.assertFalse(body["verified"])
        status, body = self.get("/__ordax/native/store-local-apps")
        self.assertEqual([a["appId"] for a in body["apps"]], ["meuapp"])
        status, body = self.post("/__ordax/native/store-local-uninstall", {"appId": "meuapp"})
        self.assertEqual(status, 200, body)
        status, body = self.get("/__ordax/native/store-local-apps")
        self.assertEqual(body["apps"], [])


if __name__ == "__main__":
    unittest.main()
