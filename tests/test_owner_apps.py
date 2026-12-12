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
        self.apps.mail_delete(msg["id"])
        with self.assertRaises(OwnerAppsError):
            self.apps.mail_get(msg["id"])

    def test_chat_roundtrip(self):
        conv = self.apps.chat_create("Família")["conversation"]
        self.apps.chat_send(conv["id"], "oi")
        full = self.apps.chat_get(conv["id"])["conversation"]
        self.assertEqual(full["messages"][0]["text"], "oi")
        self.assertEqual(self.apps.chat_list()["conversations"][0]["messageCount"], 1)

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

    def test_unknown_action_rejected(self):
        with self.assertRaises(OwnerAppsError):
            self.apps.dispatch({"action": "nope"})


if __name__ == "__main__":
    unittest.main()
