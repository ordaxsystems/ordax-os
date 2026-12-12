#!/usr/bin/env python3
"""Owner-direct host endpoints: session subject hash + local app install."""

from __future__ import annotations

from functools import partial
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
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

host = importlib.import_module("native_host_server")


class OwnerDirectHostTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.user_root = self.root / "user"
        self.user_root.mkdir()
        self.session_dir = self.root / "run"
        self.session_dir.mkdir()
        self.slots = self.root / "slots"
        self.slots.mkdir()
        self.checkout = self.root / "checkout"
        app = self.checkout / "system" / "apps" / "notes"
        app.mkdir(parents=True)
        (app / "index.html").write_text("<h1>notes</h1>", encoding="utf-8")
        self.state = self.root / "state"
        (self.state / "ordax" / "mcp").mkdir(parents=True)
        self.key_file = self.state / "ordax" / "mcp" / "key"
        self.key_file.write_text("test-key-not-a-secret\n", encoding="utf-8")
        handler = partial(host.NativeHostHandler, directory=str(self.root))
        self.server = host.NativeHostServer(
            ("127.0.0.1", 0),
            handler,
            user_root=str(self.user_root),
            power_request_path=str(self.root / "power-request"),
            network_session_dir=str(self.session_dir),
            product_mode="usb",
            distribution_profile="owner-development",
            component_slot_root=str(self.slots),
            account_gateway_origin="",
        )
        self.server.owner_mcp_key_files = (str(self.key_file),)
        self.server.owner_checkout_roots = (str(self.checkout),)
        self.server.owner_state_roots = (str(self.state),)
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.01},
            daemon=True,
        )
        self.thread.start()
        host_name, port = self.server.server_address[:2]
        self.origin = f"http://{host_name}:{port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()
        self.temp.cleanup()

    def get(self, path: str):
        with urlopen(f"{self.origin}{path}", timeout=2) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def post(self, value: dict, path: str = "/__ordax/native/store-local-install"):
        body = json.dumps(value).encode("utf-8")
        request = Request(
            f"{self.origin}{path}",
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=2) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_session_publishes_key_hash_subject_never_raw_key(self) -> None:
        status, payload = self.get("/__ordax/native/session")
        self.assertEqual(status, 200)
        expected = "owner-" + hashlib.sha256(b"test-key-not-a-secret").hexdigest()[:32]
        self.assertEqual(payload["ownerSubjectId"], expected)
        self.assertNotIn("test-key-not-a-secret", json.dumps(payload))

    def test_session_subject_null_without_key(self) -> None:
        self.server.owner_mcp_key_files = (str(self.root / "missing-key"),)
        status, payload = self.get("/__ordax/native/session")
        self.assertEqual(status, 200)
        self.assertIsNone(payload["ownerSubjectId"])

    def test_checkout_app_installs_unverified_with_warning_receipt(self) -> None:
        status, payload = self.post({
            "appId": "notes",
            "source": "checkout:system/apps/notes",
            "kind": "local-path",
            "verified": False,
            "warningAcknowledged": True,
        })
        self.assertEqual(status, 200)
        self.assertEqual(payload["state"], "installed")
        self.assertIs(payload["verified"], False)
        self.assertTrue(payload["warning"])
        installed = self.slots / "local" / "notes"
        self.assertEqual(
            (installed / "index.html").read_text(encoding="utf-8"), "<h1>notes</h1>"
        )
        receipt = json.loads(
            (installed / ".ordax-local-install.json").read_text(encoding="utf-8")
        )
        self.assertIs(receipt["verified"], False)
        self.assertEqual(receipt["source"], "checkout:system/apps/notes")

    def test_install_tightens_preexisting_loose_local_root(self) -> None:
        import os
        import stat as stat_module

        local_root = self.slots / "local"
        local_root.mkdir(parents=True)
        os.chmod(local_root, 0o755)
        status, payload = self.post({
            "appId": "notes",
            "source": "checkout:system/apps/notes",
            "kind": "local-path",
            "verified": False,
            "warningAcknowledged": True,
        })
        self.assertEqual(status, 200)
        self.assertEqual(payload["state"], "installed")
        # mkdir's mode does not apply to an existing root: the install
        # must tighten it, because everything inside is owner-only.
        self.assertEqual(
            stat_module.S_IMODE(local_root.stat().st_mode), 0o700
        )

    def test_local_path_inside_state_installs(self) -> None:
        app = self.state / "my-app"
        app.mkdir()
        (app / "main.js").write_text("export {}", encoding="utf-8")
        status, payload = self.post({
            "source": str(app),
            "verified": False,
            "warningAcknowledged": True,
        })
        self.assertEqual(status, 200)
        self.assertEqual(payload["appId"], "my-app")
        self.assertTrue((self.slots / "local" / "my-app" / "main.js").is_file())

    def test_outside_roots_and_missing_source_fail_named(self) -> None:
        status, payload = self.post({
            "source": "/etc",
            "verified": False,
            "warningAcknowledged": True,
        })
        self.assertEqual(status, 403)
        self.assertEqual(payload["reason"], "local-install-source-outside-allowed-roots")
        self.assertIs(payload["verified"], False)

        status, payload = self.post({
            "source": "checkout:system/apps/ghost",
            "verified": False,
            "warningAcknowledged": True,
        })
        self.assertEqual(status, 404)
        self.assertEqual(payload["reason"], "local-install-source-not-found")

    def test_internal_symlink_installs_and_terminal_runs_it_by_name(self) -> None:
        app = self.state / "mytool"
        (app / "lib").mkdir(parents=True)
        (app / "bin").mkdir()
        tool = app / "lib" / "tool"
        tool.write_text("#!/bin/sh\necho from-mytool\n", encoding="utf-8")
        tool.chmod(0o755)
        (app / "bin" / "mytool").symlink_to("../lib/tool")
        status, payload = self.post({
            "source": str(app),
            "verified": False,
            "warningAcknowledged": True,
        })
        self.assertEqual(status, 200)
        installed = self.slots / "local" / "mytool"
        self.assertTrue((installed / "bin" / "mytool").is_symlink())
        self.assertEqual(payload["symlinkCount"], 1)
        self.assertEqual(payload["binDirs"], [str(installed / "bin")])
        result = host.run_owner_terminal(
            "mytool", install_root=str(self.slots))
        self.assertEqual(result["exitCode"], 0)
        self.assertIn("from-mytool", result["stdout"])

    def test_escaping_symlink_source_rejected(self) -> None:
        app = self.state / "escape-app"
        app.mkdir()
        (app / "index.html").write_text("x", encoding="utf-8")
        (app / "link").symlink_to("../../etc/passwd")
        status, payload = self.post({
            "source": str(app),
            "verified": False,
            "warningAcknowledged": True,
        })
        self.assertEqual(status, 400)
        self.assertEqual(
            payload["reason"], "local-install-source-contains-symlink")

    # -- interrupted checkout install recovery ------------------------------

    def dead_pid(self) -> int:
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        return child.pid

    def install_checkout_notes(self) -> dict:
        return host.install_local_app(
            {
                "appId": "notes",
                "source": "checkout:system/apps/notes",
                "warningAcknowledged": True,
            },
            install_root=str(self.slots),
            checkout_roots=(str(self.checkout),),
            state_roots=(str(self.state),),
        )

    def stranded(self, name: str, content: str = "<h1>notes v1</h1>") -> Path:
        local = self.slots / "local"
        local.mkdir(parents=True, exist_ok=True)
        entry = local / name
        entry.mkdir()
        (entry / "index.html").write_text(content, encoding="utf-8")
        return entry

    def test_checkout_install_restores_previous_stranded_by_dead_process(self):
        dead = self.dead_pid()
        previous = self.stranded(f".notes.previous.{dead}.aabbccdd")
        (previous / ".ordax-local-install.json").write_text(
            json.dumps({
                "schema": "ordax.store-local-install/1",
                "appId": "notes",
            }) + "\n",
            encoding="utf-8",
        )
        staging = self.stranded(f".notes.tmp.{dead}.ab12cd34", "partial")
        other = self.checkout / "system" / "apps" / "calc"
        other.mkdir(parents=True)
        (other / "index.html").write_text("<h1>calc</h1>", encoding="utf-8")

        result = host.install_local_app(
            {
                "appId": "calc",
                "source": "checkout:system/apps/calc",
                "warningAcknowledged": True,
            },
            install_root=str(self.slots),
            checkout_roots=(str(self.checkout),),
            state_roots=(str(self.state),),
        )

        self.assertEqual(result["state"], "installed")
        restored = self.slots / "local" / "notes"
        self.assertEqual(
            (restored / "index.html").read_text(encoding="utf-8"),
            "<h1>notes v1</h1>",
        )
        self.assertFalse(previous.exists())
        self.assertFalse(staging.exists())

    def test_checkout_install_reclaims_leftovers_when_swap_committed(self):
        self.install_checkout_notes()
        dead = self.dead_pid()
        previous = self.stranded(f".notes.previous.{dead}.aabbccdd")

        self.install_checkout_notes()

        self.assertFalse(previous.exists())
        self.assertEqual(
            (self.slots / "local" / "notes" / "index.html").read_text(
                encoding="utf-8"),
            "<h1>notes</h1>",
        )
        self.assertEqual(
            [entry.name for entry in (self.slots / "local").iterdir()],
            ["notes"],
        )

    def test_checkout_install_never_touches_live_process_leftovers(self):
        live = os.getpid()
        previous = self.stranded(f".notes.previous.{live}.aabbccdd")

        self.install_checkout_notes()

        self.assertTrue(previous.exists())
        self.assertEqual(
            (previous / "index.html").read_text(encoding="utf-8"),
            "<h1>notes v1</h1>",
        )

    def test_checkout_install_transient_names_carry_owning_pid(self):
        source = Path(host.__file__).read_text(encoding="utf-8")
        install_body = source[source.index("def install_local_app("):]
        install_body = install_body[:install_body.index("\ndef ", 1)]
        self.assertIn("reap_interrupted_installs(install_root)", install_body)
        self.assertIn('f"{os.getpid()}.{secrets.token_hex(4)}"', install_body)
        self.assertIn('f".{app_id}.tmp.{install_token}"', install_body)
        self.assertIn('f".{app_id}.previous.{install_token}"', install_body)

    def test_warning_acknowledgement_required(self) -> None:
        status, payload = self.post({
            "source": "checkout:system/apps/notes",
            "verified": False,
            "warningAcknowledged": False,
        })
        self.assertEqual(status, 400)
        self.assertEqual(payload["reason"], "local-install-warning-not-acknowledged")


if __name__ == "__main__":
    unittest.main()
