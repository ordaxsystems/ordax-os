#!/usr/bin/env python3
"""Notas/tarefas locais do dono: CRUD, busca, feito/prazo, export, host."""

from __future__ import annotations

import importlib
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))
notes = importlib.import_module("owner_notes_tasks")
host = importlib.import_module("native_host_server")


class OwnerNotesModuleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "state"
        self.state.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_note_crud_search_and_permissions(self):
        created = notes.create_note(self.state, {"title": "Reunião", "body": "levar o pendrive"})
        note_id = created["note"]["id"]
        self.assertEqual(created["counts"], {"notes": 1, "tasks": 0, "openTasks": 0})
        store = notes.store_path(self.state)
        self.assertEqual(stat.S_IMODE(store.stat().st_mode), 0o600)
        # Busca sem acento/caixa, por título e por corpo.
        self.assertEqual(len(notes.list_notes_tasks(self.state, "reuniao")["notes"]), 1)
        self.assertEqual(len(notes.list_notes_tasks(self.state, "PENDRIVE")["notes"]), 1)
        self.assertEqual(notes.list_notes_tasks(self.state, "nada")["notes"], [])
        updated = notes.update_note(self.state, {"id": note_id, "body": "levar dois"})
        self.assertEqual(updated["note"]["body"], "levar dois")
        self.assertEqual(updated["note"]["title"], "Reunião")
        notes.delete_note(self.state, {"id": note_id})
        self.assertEqual(notes.list_notes_tasks(self.state)["counts"]["notes"], 0)
        with self.assertRaises(notes.OwnerNotesError) as ctx:
            notes.delete_note(self.state, {"id": note_id})
        self.assertEqual((ctx.exception.reason, ctx.exception.status), ("note-not-found", 404))

    def test_search_folds_letters_without_unicode_decomposition(self):
        # Letras que o NFKD não decompõe (ø, ł, æ, œ, ı) precisam casar
        # com a grafia digitável — é assim que o dono digita no OSK.
        notes.create_task(self.state, {"title": "Viagem a København e Łódź",
                                       "body": "ver a encyclopædia e œuvre"})
        notes.create_note(self.state, {"title": "Işık sokak", "body": ""})
        for query in ("kobenhavn", "lodz", "encyclopaedia", "oeuvre"):
            self.assertEqual(
                len(notes.list_notes_tasks(self.state, query, kind="tasks")["tasks"]), 1, query)
        self.assertEqual(
            len(notes.list_notes_tasks(self.state, "isik", kind="notes")["notes"]), 1)
        # E a grafia original continua encontrando o mesmo item.
        self.assertEqual(
            len(notes.list_notes_tasks(self.state, "København", kind="tasks")["tasks"]), 1)
        # Expansão não vira coringa: termo ausente segue sem resultado.
        self.assertEqual(notes.list_notes_tasks(self.state, "kobenhavn xpto")["tasks"], [])

    def test_title_needs_a_visible_char_and_no_bidi_controls(self):
        # Título sem nenhum caractere visível é título vazio na prática:
        # renderiza em branco na lista e some da busca (o fold apaga as
        # marcas e os formatos nem entram no texto exibido).
        for invisible in ("\u200b", "\u0301\u0302", "\ufeff", "\u00ad", " \u200b "):
            for create in (notes.create_note, notes.create_task):
                with self.assertRaises(notes.OwnerNotesError) as ctx:
                    create(self.state, {"title": invisible})
                self.assertEqual(ctx.exception.reason, "notes-title-required")
        # Controle bidirecional inverte/esconde o restante do título.
        for spoofed in ("Nota\u202aoculto", "Nota\u2066oculto\u2069"):
            with self.assertRaises(notes.OwnerNotesError) as ctx:
                notes.create_note(self.state, {"title": spoofed})
            self.assertEqual(ctx.exception.reason, "notes-title-invalid")
        # Update com título invisível também é recusado; o gravado fica.
        note = notes.create_note(self.state, {"title": "Visível"})["note"]
        with self.assertRaises(notes.OwnerNotesError) as ctx:
            notes.update_note(self.state, {"id": note["id"], "title": "\u200b"})
        self.assertEqual(ctx.exception.reason, "notes-title-required")
        self.assertEqual(notes.list_notes_tasks(self.state)["notes"][0]["title"], "Visível")
        # Título visível com marca/formato legítimos segue aceito.
        for ok in ("Reunião", "Café ☕", "família 👨‍👩‍👧", "«orçamento»"):
            notes.create_note(self.state, {"title": ok})
        self.assertEqual(notes.list_notes_tasks(self.state)["counts"]["notes"], 5)

    def test_task_done_due_order_and_validation(self):
        late = notes.create_task(self.state, {"title": "tarde", "due": "2026-12-20"})["task"]
        early = notes.create_task(self.state, {"title": "cedo", "due": "2026-12-13"})["task"]
        nodue = notes.create_task(self.state, {"title": "sem prazo"})["task"]
        view = notes.list_notes_tasks(self.state, kind="tasks")
        self.assertEqual([t["id"] for t in view["tasks"]], [early["id"], late["id"], nodue["id"]])
        self.assertEqual(view["notes"], [])
        done = notes.update_task(self.state, {"id": early["id"], "done": True})["task"]
        self.assertTrue(done["done"]); self.assertIsNotNone(done["completedAt"])
        view = notes.list_notes_tasks(self.state)
        self.assertEqual(view["tasks"][-1]["id"], early["id"])  # feita por último
        self.assertEqual(view["counts"]["openTasks"], 2)
        reopened = notes.update_task(self.state, {"id": early["id"], "done": False, "due": None})["task"]
        self.assertIsNone(reopened["completedAt"]); self.assertIsNone(reopened["due"])
        for payload, reason in (
            ({"title": "  "}, "notes-title-required"),
            ({"title": "x", "due": "amanhã"}, "task-due-invalid"),
            ({"title": "x" * 201}, "notes-title-invalid"),
        ):
            with self.assertRaises(notes.OwnerNotesError) as ctx:
                notes.create_task(self.state, payload)
            self.assertEqual(ctx.exception.reason, reason)
        with self.assertRaises(notes.OwnerNotesError) as ctx:
            notes.update_task(self.state, {"id": late["id"], "done": "sim"})
        self.assertEqual(ctx.exception.reason, "task-done-invalid")
        with self.assertRaises(notes.OwnerNotesError) as ctx:
            notes.handle_owner_notes_action(self.state, {"action": "apagar-tudo"})
        self.assertEqual(ctx.exception.reason, "notes-action-invalid")

    def test_task_overdue_is_computed_on_read_never_stored(self):
        past = notes.create_task(self.state, {"title": "vencida", "due": "2020-01-01"})["task"]
        today = notes.create_task(self.state, {
            "title": "hoje", "due": notes.datetime.now().date().isoformat()})["task"]
        future = notes.create_task(self.state, {"title": "futura", "due": "2999-01-01"})["task"]
        nodue = notes.create_task(self.state, {"title": "sem prazo"})["task"]
        past_dt = notes.create_task(self.state, {
            "title": "vencida hora", "due": "2020-01-01T00:00:00+00:00"})["task"]
        done = notes.create_task(self.state, {"title": "feita", "due": "2020-01-01"})["task"]
        notes.update_task(self.state, {"id": done["id"], "done": True})
        view = {t["id"]: t for t in notes.list_notes_tasks(self.state, kind="tasks")["tasks"]}
        self.assertTrue(view[past["id"]]["overdue"])       # data pura de ontem
        self.assertFalse(view[today["id"]]["overdue"])     # data pura de hoje: vence no fim do dia
        self.assertFalse(view[future["id"]]["overdue"])
        self.assertFalse(view[nodue["id"]]["overdue"])
        self.assertTrue(view[past_dt["id"]]["overdue"])    # datetime no passado
        self.assertFalse(view[done["id"]]["overdue"])      # feita nunca está atrasada
        # O campo é só da leitura: o arquivo gravado não o contém.
        stored = json.loads(notes.store_path(self.state).read_text(encoding="utf-8"))
        self.assertTrue(all("overdue" not in t for t in stored["tasks"]))
        # Valor ilegível gravado à mão nunca vira atrasada inventada.
        stored["tasks"].append({"id": "a" * 32, "title": "legado", "body": "",
                                "done": False, "due": "amanhã", "createdAt": "",
                                "updatedAt": "", "completedAt": None})
        notes.store_path(self.state).write_text(json.dumps(stored), encoding="utf-8")
        legacy = [t for t in notes.list_notes_tasks(self.state, kind="tasks")["tasks"]
                  if t["title"] == "legado"]
        self.assertEqual(legacy[0]["overdue"], False)

    def test_export_markdown_writes_private_file(self):
        notes.create_note(self.state, {"title": "Ideia", "body": "linha um\nlinha dois"})
        notes.create_task(self.state, {"title": "comprar cabo", "due": "2026-12-15"})
        done = notes.create_task(self.state, {"title": "feito"})["task"]
        notes.update_task(self.state, {"id": done["id"], "done": True})
        result = notes.export_markdown(self.state)
        self.assertIn("- [ ] comprar cabo (prazo: 2026-12-15)", result["markdown"])
        self.assertIn("- [x] feito", result["markdown"])
        self.assertIn("### Ideia\n\nlinha um\nlinha dois", result["markdown"])
        path = Path(result["path"])
        self.assertEqual(path.read_text(encoding="utf-8"), result["markdown"])
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertIn("exports", path.parts)
        again = notes.export_markdown(self.state)  # nunca sobrescreve
        self.assertNotEqual(again["path"], result["path"])

    def test_save_and_export_fsync_the_directory(self):
        # Sem fsync do diretório, o rename da store (e a criação do export)
        # pode se perder numa queda de energia apesar do fsync do arquivo:
        # a versão anterior ressuscita e a nota nova some em silêncio.
        real_fsync = os.fsync
        kinds = []

        def spy(fd):
            kinds.append("dir" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
            return real_fsync(fd)

        os.fsync = spy
        try:
            notes.create_note(self.state, {"title": "durável"})
            self.assertIn("dir", kinds)  # rename da store durável
            kinds.clear()
            notes.export_markdown(self.state)
            self.assertIn("dir", kinds)  # criação do export durável
        finally:
            os.fsync = real_fsync
        view = notes.list_notes_tasks(self.state)
        self.assertEqual([n["title"] for n in view["notes"]], ["durável"])

    def test_export_title_stays_on_its_own_line(self):
        note = notes.create_note(
            self.state, {"title": "Compras\n# Título Falso", "body": "leite"})["note"]
        task = notes.create_task(
            self.state, {"title": "Pagar conta\n- [x] tarefa falsa concluída"})["task"]
        notes.create_note(self.state, {"title": "Ata\tde  reunião", "body": ""})
        markdown = notes.export_markdown(self.state)["markdown"]
        # Nenhuma estrutura falsa nasce do título: sem H1 injetado e sem
        # linha de tarefa concluída que nunca existiu.
        self.assertNotIn("\n# Título Falso", markdown)
        self.assertNotIn("\n- [x] tarefa falsa concluída", markdown)
        self.assertIn("### Compras # Título Falso", markdown)
        self.assertIn("- [ ] Pagar conta - [x] tarefa falsa concluída", markdown)
        self.assertIn("### Ata de reunião", markdown)
        # União: a escrita já colapsa o título (comportamento landed na
        # main) e a renderização do export achata de novo por segurança
        # para registros legados/editados à mão — o gravado é a forma
        # colapsada, nunca a forma crua com quebra de linha.
        stored = {n["id"]: n for n in notes.list_notes_tasks(self.state)["notes"]}
        self.assertEqual(stored[note["id"]]["title"], "Compras # Título Falso")
        stored_tasks = {t["id"]: t for t in notes.list_notes_tasks(self.state)["tasks"]}
        self.assertEqual(
            stored_tasks[task["id"]]["title"], "Pagar conta - [x] tarefa falsa concluída")

    def test_corrupt_store_is_honest_and_preserved(self):
        store = notes.store_path(self.state)
        store.parent.mkdir(parents=True)
        store.write_text("{quebrado", encoding="utf-8")
        with self.assertRaises(notes.OwnerNotesError) as ctx:
            notes.list_notes_tasks(self.state)
        self.assertEqual(ctx.exception.reason, "notes-store-corrupt")
        with self.assertRaises(notes.OwnerNotesError):
            notes.create_note(self.state, {"title": "x"})
        self.assertEqual(store.read_text(encoding="utf-8"), "{quebrado")


    def test_due_order_by_instant_title_newline_and_bad_payload(self):
        notes.create_task(self.state, {"title": "utc",
                                       "due": "2026-01-01T08:00:00+00:00"})
        notes.create_task(self.state, {"title": "offset",
                                       "due": "2026-01-01T10:00:00+03:00"})
        titles = [t["title"] for t in
                  notes.list_notes_tasks(self.state, kind="tasks")["tasks"]]
        self.assertEqual(titles, ["offset", "utc"])  # 07:00Z before 08:00Z
        created = notes.create_note(self.state, {"title": "linha um\nlinha dois"})
        self.assertEqual(created["note"]["title"], "linha um linha dois")
        with self.assertRaises(notes.OwnerNotesError):
            notes.create_note(self.state, None)
        store = notes.store_path(self.state)
        data = json.loads(store.read_text(encoding="utf-8"))
        data["notes"][0]["updatedAt"] = 123
        store.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(notes.OwnerNotesError) as ctx:
            notes.list_notes_tasks(self.state)
        self.assertEqual(ctx.exception.reason, "notes-store-corrupt")


class OwnerNotesHostTests(unittest.TestCase):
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
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown(); self.thread.join(timeout=2)
        self.server.server_close(); self.temp.cleanup()

    def call(self, method, path, value=None):
        req = Request(f"{self.origin}{path}",
                      data=json.dumps(value).encode() if value is not None else None,
                      method=method, headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_endpoint_crud_search_export_without_account(self):
        status, body = self.call("POST", "/__ordax/native/owner-notes",
                                 {"action": "create-note", "title": "Nota do dono", "body": "sem conta"})
        self.assertEqual(status, 200, body)
        status, body = self.call("POST", "/__ordax/native/owner-notes",
                                 {"action": "create-task", "title": "testar boot", "due": "2026-12-14"})
        task_id = body["task"]["id"]
        status, body = self.call("GET", "/__ordax/native/owner-notes?q=boot&kind=tasks")
        self.assertEqual([t["id"] for t in body["tasks"]], [task_id])
        self.assertEqual(body["notes"], [])
        status, body = self.call("POST", "/__ordax/native/owner-notes",
                                 {"action": "update-task", "id": task_id, "done": True})
        self.assertTrue(body["task"]["done"])
        status, body = self.call("POST", "/__ordax/native/owner-notes", {"action": "export"})
        self.assertEqual(status, 200, body)
        self.assertTrue(Path(body["path"]).is_file())
        self.assertIn("Nota do dono", body["markdown"])
        status, body = self.call("POST", "/__ordax/native/owner-notes",
                                 {"action": "create-note", "title": ""})
        self.assertEqual((status, body["reason"]), (400, "notes-title-required"))
        status, body = self.call("POST", "/__ordax/native/owner-notes", {"action": "nope"})
        self.assertEqual((status, body["reason"]), (400, "notes-action-invalid"))
        # Persistiu no state/ (entra no backup do dono).
        self.assertTrue((self.state / "ordax" / "notes-tasks.json").is_file())


if __name__ == "__main__":
    unittest.main()
