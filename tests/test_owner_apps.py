import base64
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
from owner_apps import OwnerApps, OwnerAppsError  # noqa: E402


class OwnerAppsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        self.apps = OwnerApps(self.state)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mail_draft_send_queues_honestly_without_smtp(self):
        draft = self.apps.dispatch({"action": "mail.draft", "to": "a@b.c", "subject": "Oi", "body": "corpo"})["message"]
        sent = self.apps.dispatch({"action": "mail.send", "to": "a@b.c", "subject": "Oi", "body": "corpo", "id": draft["id"]})
        self.assertFalse(sent["delivered"])
        self.assertIn("queued-locally", sent["reason"])
        self.assertEqual(sent["message"]["folder"], "outbox")
        self.assertEqual(self.apps.mail_list("drafts")["messages"], [])
        self.assertEqual(len(self.apps.mail_list("outbox")["messages"]), 1)

    def test_mail_import_eml_and_update_delete(self):
        eml = b"From: x@y.z\r\nTo: dono@ordax\r\nSubject: Teste\r\n\r\nOla mundo\r\n"
        msg = self.apps.mail_import_eml(base64.b64encode(eml).decode())["message"]
        self.assertEqual(msg["subject"], "Teste")
        self.assertIn("Ola mundo", msg["body"])
        self.apps.mail_update(msg["id"], read=True, starred=True)
        got = self.apps.mail_get(msg["id"])["message"]
        self.assertTrue(got["read"] and got["starred"])
        # First delete only moves to trash: the message survives and can be
        # restored; deleting it again, already in trash, removes it for good.
        first = self.apps.mail_delete(msg["id"])
        self.assertTrue(first["trashed"])
        self.assertEqual(self.apps.mail_get(msg["id"])["message"]["folder"], "trash")
        self.assertEqual(len(self.apps.mail_list("trash")["messages"]), 1)
        self.apps.mail_update(msg["id"], folder="inbox")
        self.assertEqual(self.apps.mail_get(msg["id"])["message"]["folder"], "inbox")
        self.apps.mail_delete(msg["id"])
        second = self.apps.mail_delete(msg["id"])
        self.assertFalse(second["trashed"])
        with self.assertRaises(OwnerAppsError):
            self.apps.mail_get(msg["id"])

    def test_chat_roundtrip(self):
        conv = self.apps.chat_create("Família")["conversation"]
        self.apps.chat_send(conv["id"], "oi")
        full = self.apps.chat_get(conv["id"])["conversation"]
        self.assertEqual(full["messages"][0]["text"], "oi")
        self.assertEqual(self.apps.chat_list()["conversations"][0]["messageCount"], 1)

    def test_chat_malformed_entries_never_crash_the_store(self):
        import json as _json
        store = self.state / "ordax" / "apps-data"
        store.mkdir(parents=True, exist_ok=True)
        good_id, other_id = "a" * 32, "b" * 32
        (store / "chat.json").write_text(_json.dumps([
            "oops",
            {"title": "sem id", "messages": []},
            {"id": good_id, "title": "Boa", "updatedAt": "ontem",
             "messages": ["lixo", {"id": "m1", "text": "oi"}, {"id": "m2", "text": 42}]},
            {"id": other_id, "title": "Outra", "updatedAt": 5, "messages": "oops"},
            {"id": good_id, "title": "Duplicada", "messages": []},
        ]), encoding="utf-8")
        listed = self.apps.chat_list()
        self.assertEqual([c["id"] for c in listed["conversations"]], [other_id, good_id])
        self.assertEqual(listed["droppedEntries"], 5)
        good = next(c for c in listed["conversations"] if c["id"] == good_id)
        self.assertEqual(good["messageCount"], 2)
        self.assertEqual(good["lastMessage"], "")
        sent = self.apps.chat_send(good_id, "nova")
        self.assertEqual(sent["message"]["text"], "nova")
        full = self.apps.chat_get(good_id)["conversation"]
        self.assertEqual([m.get("text") for m in full["messages"]], ["oi", 42, "nova"])
        saved = _json.loads((store / "chat.json").read_text(encoding="utf-8"))
        self.assertTrue(all(isinstance(c, dict) and isinstance(c["messages"], list) for c in saved))
        self.assertNotIn("droppedEntries", self.apps.chat_list())
        self.apps.chat_delete(other_id)
        with self.assertRaises(OwnerAppsError):
            self.apps.chat_get(other_id)

    def test_media_photos_scan_and_playlist(self):
        media = self.state / "ordax" / "media"
        media.mkdir(parents=True)
        (media / "musica.mp3").write_bytes(b"ID3")
        (media / "filme.mp4").write_bytes(b"\x00\x00")
        (media / "foto.png").write_bytes(b"\x89PNG")
        items = self.apps.media_list()["items"]
        self.assertEqual({i["kind"] for i in items}, {"audio", "video"})
        self.assertEqual(len(self.apps.photos_list()["items"]), 1)
        playlist = self.apps.playlist_save("Favoritas", [items[0]["id"]])["playlist"]
        self.assertEqual(self.apps.media_list()["playlists"][0]["id"], playlist["id"])

    def test_scan_id_stable_across_rename_and_move(self):
        import shutil
        media = self.state / "ordax" / "media"
        media.mkdir(parents=True)
        original = media / "ferias.jpg"
        original.write_bytes(b"x")
        before = self.apps.photos_list()["items"][0]
        playlist = self.apps.playlist_save("Favoritas", [before["id"]])["playlist"]
        # Rename and move inside the stick: same file, same id, and the
        # stored playlist reference still resolves to it.
        renamed = media / "ferias-2026.jpg"
        original.rename(renamed)
        subdir = media / "viagem"
        subdir.mkdir()
        moved = subdir / renamed.name
        renamed.rename(moved)
        after = self.apps.photos_list()["items"][0]
        self.assertEqual(after["id"], before["id"])
        self.assertEqual(after["path"], str(moved))
        self.assertIn(playlist["itemIds"][0], [i["id"] for i in self.apps.photos_list()["items"]])
        # A copy is a new file and gets a new id.
        copy = media / "copia.jpg"
        shutil.copyfile(moved, copy)
        ids = {i["name"]: i["id"] for i in self.apps.photos_list()["items"]}
        self.assertNotEqual(ids["copia.jpg"], before["id"])

    def test_gallery_scan_symlink_hidden_duplicate_roots_and_formats(self):
        import os
        media = self.state / "ordax" / "media"
        media.mkdir(parents=True)
        outside = self.state / "outside"
        outside.mkdir()
        (outside / "segredo.jpg").write_bytes(b"x")
        (media / "link.jpg").symlink_to(outside / "segredo.jpg")
        (media / ".thumbnails").mkdir()
        (media / ".thumbnails" / "mini.jpg").write_bytes(b"x")
        for name in ("normal.jpg", "celular.heic", "web.avif", "scan.tiff"):
            (media / name).write_bytes(b"x")
        os.utime(media / "normal.jpg", (1000, 1000))
        os.utime(media / "web.avif", (1500, 1500))
        os.utime(media / "scan.tiff", (1600, 1600))
        os.utime(media / "celular.heic", (2000, 2000))
        apps = OwnerApps(self.state, media_roots=[media, media])
        result = apps.photos_list()
        names = [i["name"] for i in result["items"]]
        self.assertEqual(names[0], "celular.heic")  # newest first
        self.assertEqual(sorted(names), ["celular.heic", "normal.jpg", "scan.tiff", "web.avif"])
        self.assertEqual(result["total"], 4)
        self.assertFalse(result["truncated"])

    def test_gallery_truncation_keeps_newest_and_search_sees_past_limit(self):
        import os
        media = self.state / "ordax" / "media"
        media.mkdir(parents=True)
        for n in range(2100):
            p = media / f"a{n:04d}.jpg"
            p.write_bytes(b"x")
            os.utime(p, (1000 + n, 1000 + n))
        newest = media / "zz-nova.jpg"
        newest.write_bytes(b"x")
        os.utime(newest, (9999999, 9999999))
        result = self.apps.photos_list()
        self.assertEqual(len(result["items"]), 2000)
        self.assertEqual(result["items"][0]["name"], "zz-nova.jpg")
        self.assertEqual(result["total"], 2101)
        self.assertTrue(result["truncated"])
        self.assertEqual([i["name"] for i in self.apps.photos_list("zz-nova")["items"]],
                         ["zz-nova.jpg"])


    def test_photo_save_edited_validates_magic(self):
        png = base64.b64encode(b"\x89PNG\r\n\x1a\nrest").decode()
        saved = self.apps.photo_save_edited("foto-editada.png", png)
        self.assertTrue(Path(saved["path"]).is_file())
        with self.assertRaises(OwnerAppsError):
            self.apps.photo_save_edited("x.png", base64.b64encode(b"notimage").decode())
        with self.assertRaises(OwnerAppsError):
            self.apps.photo_save_edited("../evil.png", png.replace("PNG", "PNG")) if False else self.apps.photo_save_edited("evil.exe", png)

    def test_docs_crud_export(self):
        doc = self.apps.doc_save("Nota", "um dois três")["document"]
        self.assertEqual(self.apps.docs_list()["documents"][0]["words"], 3)
        exported = self.apps.doc_export(doc["id"], "md")
        self.assertIn("# Nota", exported["content"])
        self.assertEqual(exported["filename"], "Nota.md")
        self.assertEqual(self.apps.doc_export(doc["id"], "html")["filename"], "Nota.html")
        self.assertTrue(self.apps.doc_export(doc["id"], "txt")["filename"].endswith(".txt"))
        self.apps.doc_save("Nota 2", "novo", doc_id=doc["id"])
        self.assertEqual(self.apps.doc_get(doc["id"])["document"]["title"], "Nota 2")
        self.apps.doc_delete(doc["id"])
        self.assertEqual(self.apps.docs_list()["documents"], [])

    def test_concurrent_saves_from_fresh_instances_lose_nothing(self):
        # Host builds a fresh OwnerApps per request on a threading server.
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda i: OwnerApps(self.state).doc_save(f"d{i}", "x"),
                          range(32)))
        self.assertEqual(len(self.apps.docs_list()["documents"]), 32)

    def test_corrupt_store_quarantined_not_overwritten(self):
        self.apps.doc_save("antes", "x")
        store = self.state / "ordax/apps-data/documents.json"
        store.write_text("{corrupt-bytes", encoding="utf-8")
        self.assertEqual(self.apps.docs_list()["documents"], [])
        self.apps.doc_save("depois", "y")
        quarantined = list(store.parent.glob("documents.corrupt-*.json"))
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(quarantined[0].read_text(encoding="utf-8"),
                         "{corrupt-bytes")
        self.assertEqual(len(self.apps.docs_list()["documents"]), 1)

    def test_wrong_shape_store_quarantined(self):
        store_dir = self.state / "ordax/apps-data"
        store_dir.mkdir(parents=True)
        (store_dir / "chat.json").write_text('["not-a-dict"]', encoding="utf-8")
        self.assertEqual(self.apps.chat_list()["conversations"], [])
        self.assertEqual(len(list(store_dir.glob("chat.corrupt-*.json"))), 1)

    def test_photo_magic_must_match_extension(self):
        png = base64.b64encode(b"\x89PNG\r\n\x1a\nrest").decode()
        wav = base64.b64encode(b"RIFFxxxxWAVEfmt ").decode()
        with self.assertRaises(OwnerAppsError):
            self.apps.photo_save_edited("x.jpg", png)
        with self.assertRaises(OwnerAppsError):
            self.apps.photo_save_edited("x.webp", wav)
        webp = base64.b64encode(b"RIFFxxxxWEBPVP8 ").decode()
        self.assertTrue(Path(self.apps.photo_save_edited("x.webp", webp)["path"]).is_file())

    def test_mail_import_dedupe_date_attachments_html(self):
        eml = (b"From: x@y.z\r\nTo: dono@ordax\r\nSubject: HTML\r\n"
               b"Message-ID: <abc@x>\r\nDate: Mon, 01 Jan 2024 10:00:00 -0300\r\n"
               b"MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=B\r\n\r\n"
               b"--B\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
               b"<p>Ola <b>mundo</b></p>\r\n"
               b"--B\r\nContent-Type: text/plain; name=nota.txt\r\n"
               b"Content-Disposition: attachment; filename=nota.txt\r\n\r\n"
               b"anexo\r\n--B--\r\n")
        raw = base64.b64encode(eml).decode()
        first = self.apps.mail_import_eml(raw)
        second = self.apps.mail_import_eml(raw)
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(len(self.apps.mail_list("inbox")["messages"]), 1)
        msg = first["message"]
        self.assertEqual(msg["createdAt"], 1704114000)
        self.assertIn("Ola", msg["body"])
        self.assertNotIn("<p>", msg["body"])
        self.assertEqual(msg["attachments"][0]["name"], "nota.txt")

    def test_mail_header_injection_rejected_not_queued(self):
        with self.assertRaises(OwnerAppsError):
            self.apps.mail_send(to="a@b.c\r\nBcc: x@y.z", subject="oi")
        with self.assertRaises(OwnerAppsError):
            self.apps.mail_send(to="a@b.c", subject="oi\nX: y")
        self.assertEqual(self.apps.mail_list("outbox")["messages"], [])

    def test_scan_dedupes_roots_and_skips_symlinks(self):
        media = self.state / "ordax" / "media"
        media.mkdir(parents=True)
        (media / "musica.mp3").write_bytes(b"ID3")
        outside = self.state / "outside.mp3"
        outside.write_bytes(b"ID3")
        (media / "link.mp3").symlink_to(outside)
        apps = OwnerApps(self.state, media_roots=[media, media])
        items = apps.media_list()["items"]
        self.assertEqual([i["name"] for i in items], ["musica.mp3"])

    def test_playlist_dedupes_and_validates_ids(self):
        item = "a" * 32
        playlist = self.apps.playlist_save("P", [item, item])["playlist"]
        self.assertEqual(playlist["itemIds"], [item])
        with self.assertRaises(OwnerAppsError):
            self.apps.playlist_save("P", ["../evil"])

    def test_doc_export_filename_has_extension(self):
        doc = self.apps.doc_save("Minha Nota", "corpo")["document"]
        self.assertEqual(self.apps.doc_export(doc["id"], "md")["filename"],
                         "Minha-Nota.md")
    def test_sheet_and_slides_roundtrip_export(self):
        sheet = self.apps.dispatch({"action": "docs.save", "title": "Vendas", "kind": "sheet",
            "rows": [["item", "qtd"], ["peça, rara", 2], ["=2+2", -3.5]]})["document"]
        self.assertEqual(sheet["kind"], "sheet")
        listed = self.apps.docs_list("peça")["documents"]
        self.assertEqual(listed[0]["kind"], "sheet")
        self.assertNotIn("rows", listed[0])
        csv_out = self.apps.doc_export(sheet["id"], "csv")["content"]
        self.assertIn('"peça, rara",2', csv_out)
        self.assertIn("'=2+2,-3.5", csv_out)  # formula injection neutralized
        self.assertIn("| item | qtd |", self.apps.doc_export(sheet["id"], "md")["content"])
        slides = self.apps.doc_save("Pitch", kind="slides",
            slides=[{"title": "Capa", "body": "oi"}, {"title": "Fim", "body": ""}])["document"]
        self.assertIn("<section><h2>Capa</h2>", self.apps.doc_export(slides["id"], "html")["content"])
        with self.assertRaises(OwnerAppsError):
            self.apps.doc_export(slides["id"], "csv")
        with self.assertRaises(OwnerAppsError):
            self.apps.doc_save("X", kind="sheet", rows=[[{"nested": 1}]])
        with self.assertRaises(OwnerAppsError):
            self.apps.doc_save("X", kind="video")
        # Switching kind drops the stale payload.
        moved = self.apps.doc_save("Vendas", "texto", doc_id=sheet["id"])["document"]
        self.assertEqual(moved["kind"], "text")
        self.assertNotIn("rows", moved)

    def test_stored_malformed_slides_sanitized_on_read(self):
        # Slides written outside doc_save (older writer, hand edit, partial
        # write) are not validated on the way in; reading must sanitize
        # them instead of crashing the whole documents surface.
        import json as _json
        store = self.state / "ordax" / "apps-data"
        store.mkdir(parents=True)
        (store / "documents.json").write_text(_json.dumps([
            {"id": "a" * 32, "title": "Pitch", "kind": "slides", "updatedAt": 3,
             "slides": [{"title": "Capa", "body": "oi"}, "slide-solto",
                        {"title": 42, "body": "x"}, {"body": "sem titulo"}, None]},
            {"id": "b" * 32, "title": "Deck2", "kind": "slides", "updatedAt": 2,
             "slides": "nao-e-lista"},
            {"id": "c" * 32, "title": "Ok", "kind": "slides", "updatedAt": 1,
             "slides": [{"title": "Bom", "body": "tudo certo"}]},
        ]), encoding="utf-8")
        listed = {d["id"]: d for d in self.apps.docs_list()["documents"]}
        self.assertEqual(len(listed), 3)
        self.assertEqual(listed["a" * 32]["preview"], "Capa")
        self.assertEqual(listed["a" * 32]["words"], 5)
        self.assertEqual(listed["b" * 32]["words"], 0)
        got = self.apps.doc_get("a" * 32)["document"]
        self.assertEqual(got["slides"], [{"title": "Capa", "body": "oi"},
                                         {"title": "", "body": "x"},
                                         {"title": "", "body": "sem titulo"}])
        html = self.apps.doc_export("a" * 32, "html")["content"]
        self.assertIn("<section><h2>Capa</h2>", html)
        self.assertEqual(html.count("<section>"), 3)
        self.assertNotIn("<section>", self.apps.doc_export("b" * 32, "md")["content"])
        self.assertIn("## Bom", self.apps.doc_export("c" * 32, "md")["content"])

    def test_sheet_rejects_non_finite_numbers(self):
        # NaN was already refused; +/-inf slipped through and json.dumps
        # persisted it as the bare token Infinity, which strict JSON
        # parsers (the browser's JSON.parse) reject outright.
        for bad in (float("inf"), float("-inf"), float("nan")):
            with self.assertRaises(OwnerAppsError):
                self.apps.doc_save("X", kind="sheet", rows=[[bad]])
        # Nothing was persisted and finite numbers still round-trip.
        self.assertEqual(self.apps.docs_list()["documents"], [])
        ok = self.apps.doc_save("Ok", kind="sheet", rows=[[1.5, -3.5, 2]])["document"]
        self.assertEqual(self.apps.doc_get(ok["id"])["document"]["rows"], [[1.5, -3.5, 2]])

    def test_unknown_action_rejected(self):
        with self.assertRaises(OwnerAppsError):
            self.apps.dispatch({"action": "nope"})

    # -- photo thumbnails (host-generated) --------------------------------
    def _fake_runner(self, calls, *, returncode=0):
        def run(argv, timeout):
            calls.append(argv)
            if returncode == 0:
                Path(argv[-1]).write_bytes(b"\xff\xd8thumb")
            return type("R", (), {"returncode": returncode})()
        return run

    def _photo(self, name="foto.jpg"):
        media = self.state / "ordax" / "media"
        media.mkdir(parents=True, exist_ok=True)
        photo = media / name
        photo.write_bytes(b"\xff\xd8original-bytes")
        return photo

    def test_thumbnail_generated_once_then_cached_and_invalidated_on_change(self):
        photo = self._photo()
        calls = []
        apps = OwnerApps(self.state, thumb_runner=self._fake_runner(calls))
        thumb = apps.photo_thumbnail(photo)
        self.assertEqual(thumb.read_bytes(), b"\xff\xd8thumb")
        self.assertIn("thumbs", str(thumb))
        self.assertEqual(len(calls), 1)
        self.assertIn("scale=", calls[0][calls[0].index("-vf") + 1])
        self.assertEqual(apps.photo_thumbnail(photo), thumb)
        self.assertEqual(len(calls), 1)  # cache hit: ffmpeg not re-run
        photo.write_bytes(b"\xff\xd8changed-content-longer")
        apps.photo_thumbnail(photo)
        self.assertEqual(len(calls), 2)  # size/mtime changed: regenerated

    def test_thumbnail_rejects_outside_roots_missing_and_svg(self):
        apps = OwnerApps(self.state, thumb_runner=self._fake_runner([]))
        outside = self.state / "fora.jpg"
        outside.write_bytes(b"\xff\xd8")
        for bad in (outside, self.state / "ordax" / "media" / "nada.jpg"):
            with self.assertRaises(OwnerAppsError) as ctx:
                apps.photo_thumbnail(bad)
            self.assertEqual(ctx.exception.reason, "photo-thumbnail-not-found")
        svg = self._photo("icone.svg")
        with self.assertRaises(OwnerAppsError) as ctx:
            apps.photo_thumbnail(svg)
        self.assertEqual(ctx.exception.reason, "photo-thumbnail-unsupported")

    def test_thumbnail_failure_is_named_and_leaves_no_cache(self):
        photo = self._photo()
        apps = OwnerApps(self.state, thumb_runner=self._fake_runner([], returncode=1))
        with self.assertRaises(OwnerAppsError) as ctx:
            apps.photo_thumbnail(photo)
        self.assertEqual(ctx.exception.reason, "photo-thumbnail-failed")
        thumbs = self.state / "ordax" / "apps-data" / "thumbs"
        self.assertEqual(list(thumbs.glob("*.jpg")), [])

        def boom(argv, timeout):
            raise FileNotFoundError("ffmpeg")
        apps = OwnerApps(self.state, thumb_runner=boom)
        with self.assertRaises(OwnerAppsError) as ctx:
            apps.photo_thumbnail(photo)
        self.assertEqual(ctx.exception.reason, "photo-thumbnail-unavailable")


if __name__ == "__main__":
    unittest.main()
