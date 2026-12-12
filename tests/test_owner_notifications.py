"""Owner system notifications store (post/list/dismiss/clear, 0600)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from system.surface.runtime import owner_notifications
from system.surface.runtime.owner_notifications import (
    MAX_NOTIFICATIONS,
    OwnerNotificationError,
    OwnerNotificationStore,
    default_notifications_path,
)

ROOT = Path(__file__).resolve().parents[1]


class OwnerNotificationStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state" / "notifications.json"
        self.now = 1_700_000_000_000
        self.store = OwnerNotificationStore(self.path, clock=lambda: self.now)

    def test_post_list_newest_first_and_persists_across_instances(self):
        first = self.store.post("Backup concluído", "Cópia salva.", level="success")
        second = self.store.post(
            "Atualização disponível",
            "Entrega nova pronta.",
            source_id="updates",
            level="warning",
            destination={"appId": "settings", "target": "updates"},
        )
        self.assertNotEqual(first["id"], second["id"])
        self.assertFalse(second["read"])
        self.assertEqual(second["destination"], {"appId": "settings", "target": "updates"})
        # Same millisecond: createdAt still strictly increases.
        self.assertGreater(second["createdAt"], first["createdAt"])

        reopened = OwnerNotificationStore(self.path)
        entries = reopened.list()
        self.assertEqual([entry["id"] for entry in entries], [second["id"], first["id"]])
        self.assertEqual(reopened.list(limit=1)[0]["id"], second["id"])
        self.assertEqual(len(reopened.list(unread_only=True)), 2)
        snapshot = reopened.snapshot()
        self.assertEqual(snapshot["persistence"], "device")
        self.assertEqual(snapshot["unreadCount"], 2)
        self.assertEqual(snapshot["entries"], entries)

    def test_store_file_is_0600_and_loose_file_is_tightened_on_post(self):
        self.store.post("Oi", "Mensagem.")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        lock = self.path.parent / f".{self.path.name}.lock"
        self.assertEqual(stat.S_IMODE(lock.stat().st_mode), 0o600)

        os.chmod(self.path, 0o644)
        self.store.post("De novo", "Mensagem.")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(len(self.store.list()), 2)

    def test_repeat_of_unread_post_coalesces_instead_of_duplicating(self):
        first = self.store.post("Erro de rede", "Origem indisponível.", level="warning")
        self.store.post("Outra", "Mensagem.")
        refreshed = self.store.post(
            "Erro de rede", "Origem indisponível.", level="warning"
        )
        self.assertEqual(refreshed["id"], first["id"])
        self.assertGreater(refreshed["createdAt"], first["createdAt"])
        entries = self.store.list()
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["id"], first["id"])

        # A retry loop cannot flood the bounded store or evict others.
        self.store.post("Backup falhou", "Disco cheio.", level="error")
        for _ in range(MAX_NOTIFICATIONS * 2):
            self.store.post("Erro de rede", "Origem indisponível.", level="warning")
        entries = self.store.list()
        self.assertEqual(
            len([entry for entry in entries if entry["id"] == first["id"]]), 1
        )
        self.assertTrue(
            any(entry["title"] == "Backup falhou" for entry in entries)
        )

        # Once read, a repeat is a new occurrence with a fresh id.
        self.store.mark_read(first["id"])
        republished = self.store.post(
            "Erro de rede", "Origem indisponível.", level="warning"
        )
        self.assertNotEqual(republished["id"], first["id"])

    def test_bound_evicts_oldest_past_max_notifications(self):
        for index in range(MAX_NOTIFICATIONS + 5):
            self.store.post(f"Título {index}", "Mensagem.")
        entries = self.store.list()
        self.assertEqual(len(entries), MAX_NOTIFICATIONS)
        self.assertEqual(entries[0]["title"], f"Título {MAX_NOTIFICATIONS + 4}")
        self.assertEqual(entries[-1]["title"], "Título 5")

    def test_validation_mirrors_the_notifications_contract(self):
        cases = [
            (("", "Mensagem."), {}, "notification-title-invalid"),
            (("x" * 97, "Mensagem."), {}, "notification-title-invalid"),
            (("Título\nquebrado", "Mensagem."), {}, "notification-title-invalid"),
            (("Título", ""), {}, "notification-message-invalid"),
            (("Título", "x" * 361), {}, "notification-message-invalid"),
            (("Título", "Mensagem."), {"level": "urgent"}, "notification-level-invalid"),
            (("Título", "Mensagem."), {"source_id": "Sistema!"}, "notification-source-invalid"),
            (
                ("Título", "Mensagem."),
                {"destination": {"appId": "Bad App"}},
                "notification-destination-invalid",
            ),
            (
                ("Título", "Mensagem."),
                {"destination": {"appId": "settings", "target": ""}},
                "notification-destination-invalid",
            ),
        ]
        for args, kwargs, reason in cases:
            with self.subTest(reason=reason, kwargs=kwargs):
                with self.assertRaises(OwnerNotificationError) as caught:
                    self.store.post(*args, **kwargs)
                self.assertEqual(caught.exception.reason, reason)
        self.assertEqual(self.store.list(), [])
        self.assertFalse(self.path.exists())

    def test_dismiss_clear_and_read_operations_are_honest(self):
        one = self.store.post("Um", "Primeira.")
        two = self.store.post("Dois", "Segunda.")
        three = self.store.post("Três", "Terceira.")

        self.assertTrue(self.store.mark_read(one["id"]))
        self.assertFalse(self.store.mark_read(one["id"]))
        self.assertFalse(self.store.mark_read("notification-inexistente"))
        self.assertEqual(self.store.clear_read(), 1)
        self.assertEqual(
            [entry["id"] for entry in self.store.list()], [three["id"], two["id"]]
        )

        self.assertTrue(self.store.dismiss(two["id"]))
        self.assertFalse(self.store.dismiss(two["id"]))
        self.assertEqual(self.store.mark_all_read(), 1)
        self.assertEqual(self.store.snapshot()["unreadCount"], 0)

        self.assertEqual(self.store.clear(), 1)
        self.assertEqual(self.store.clear(), 0)
        self.assertEqual(self.store.list(), [])
        # Cleared store stays a valid empty record, still 0600.
        record = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(record["entries"], [])
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_corrupt_store_fails_honestly_and_is_never_overwritten(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{não é json", encoding="utf-8")
        before = self.path.read_bytes()
        for operation in (
            self.store.list,
            lambda: self.store.post("Oi", "Mensagem."),
            self.store.clear,
        ):
            with self.assertRaises(OwnerNotificationError) as caught:
                operation()
            self.assertEqual(caught.exception.reason, "notifications-store-corrupt")
            self.assertEqual(caught.exception.status, 503)
        self.assertEqual(self.path.read_bytes(), before)

    def test_oversized_and_wrong_schema_stores_are_corrupt(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b"x" * (owner_notifications.MAX_STORE_BYTES + 1))
        with self.assertRaises(OwnerNotificationError) as caught:
            self.store.list()
        self.assertEqual(caught.exception.reason, "notifications-store-corrupt")

        self.path.write_text(
            json.dumps({"schema": "outro/1", "entries": []}), encoding="utf-8"
        )
        with self.assertRaises(OwnerNotificationError) as caught:
            self.store.list()
        self.assertEqual(caught.exception.reason, "notifications-store-corrupt")

    def test_symlinked_store_path_is_refused(self):
        target = Path(self.tmp.name) / "alvo.json"
        target.write_text("{}", encoding="utf-8")
        self.path.parent.mkdir(parents=True)
        self.path.symlink_to(target)
        with self.assertRaises(OwnerNotificationError) as caught:
            self.store.post("Oi", "Mensagem.")
        self.assertEqual(caught.exception.reason, "notifications-store-path-invalid")
        self.assertEqual(target.read_text(encoding="utf-8"), "{}")

    def test_concurrent_producers_do_not_lose_posts(self):
        stores = [OwnerNotificationStore(self.path) for _ in range(4)]

        def produce(store, base):
            for index in range(10):
                store.post(f"Produtor {base}-{index}", "Mensagem.")

        threads = [
            threading.Thread(target=produce, args=(store, base))
            for base, store in enumerate(stores)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        entries = self.store.list()
        self.assertEqual(len(entries), 40)
        self.assertEqual(len({entry["id"] for entry in entries}), 40)
        created = [entry["createdAt"] for entry in entries]
        self.assertEqual(created, sorted(created, reverse=True))

    def test_default_path_follows_owner_state_root(self):
        self.assertEqual(
            default_notifications_path({"ORDAX_PORTABLE_STATE_ROOT": "/state"}),
            Path("/state/ordax/notifications.json"),
        )
        self.assertEqual(
            default_notifications_path(
                {"ORDAX_OWNER_NOTIFICATIONS_PATH": "/tmp/x.json"}
            ),
            Path("/tmp/x.json"),
        )

    def test_cli_post_list_dismiss_clear(self):
        def run(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = owner_notifications.main(["--store", str(self.path), *argv])
            return code, json.loads(out.getvalue()) if out.getvalue() else None

        code, entry = run("post", "Backup concluído", "Cópia salva.", "--level", "success")
        self.assertEqual(code, 0)
        self.assertEqual(entry["level"], "success")
        code, entries = run("list")
        self.assertEqual([item["id"] for item in entries], [entry["id"]])
        code, result = run("dismiss", entry["id"])
        self.assertEqual(result, {"dismissed": True})
        run("post", "Outra", "Mensagem.")
        code, result = run("clear")
        self.assertEqual(result, {"cleared": 1})

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = owner_notifications.main(
                ["--store", str(self.path), "post", "x" * 97, "Mensagem."]
            )
        self.assertEqual(code, 1)
        self.assertIn("notification-title-invalid", err.getvalue())

    def test_cli_post_with_destination_round_trips_and_target_alone_refused(self):
        def run(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = owner_notifications.main(["--store", str(self.path), *argv])
            return code, json.loads(out.getvalue()) if out.getvalue() else None

        code, entry = run(
            "post", "Atualização aplicada", "Nova entrega ativa.",
            "--destination-app", "system", "--destination-target", "updates",
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            entry["destination"], {"appId": "system", "target": "updates"}
        )
        code, entries = run("list")
        self.assertEqual(
            entries[0]["destination"], {"appId": "system", "target": "updates"}
        )

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = owner_notifications.main(
                ["--store", str(self.path), "post", "Título", "Mensagem.",
                 "--destination-target", "updates"]
            )
        self.assertEqual(code, 1)
        self.assertIn("notification-destination-invalid", err.getvalue())

    @unittest.skipUnless(shutil.which("node"), "node indisponível")
    def test_snapshot_entries_satisfy_the_js_notifications_contract(self):
        # The notification center validates every snapshot through
        # validateNotificationsSnapshot; host entries must pass as-is.
        self.store.post("Backup concluído", "Cópia salva.", level="success")
        self.store.post(
            "Atualização disponível",
            "Entrega nova pronta.",
            source_id="updates",
            destination={"appId": "settings", "target": "updates"},
        )
        snapshot = self.store.snapshot()
        script = """
import { validateNotificationsSnapshot } from "./system/contracts/notifications.mjs";
let raw = "";
process.stdin.on("data", (chunk) => { raw += chunk; });
process.stdin.on("end", () => {
  const host = JSON.parse(raw);
  const snapshot = validateNotificationsSnapshot({
    persistence: host.persistence,
    policyPersistence: "session",
    doNotDisturb: false,
    disabledSources: [],
    entries: host.entries,
  });
  process.stdout.write(JSON.stringify({
    unreadCount: snapshot.unreadCount,
    ids: snapshot.entries.map((entry) => entry.id),
  }));
});
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            input=json.dumps(snapshot),
            capture_output=True,
            text=True,
            cwd=ROOT,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        validated = json.loads(result.stdout)
        self.assertEqual(validated["unreadCount"], 2)
        self.assertEqual(
            validated["ids"], [entry["id"] for entry in snapshot["entries"]]
        )


if __name__ == "__main__":
    unittest.main()
