import base64
import sys
import tempfile
import unittest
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

    def test_unknown_action_rejected(self):
        with self.assertRaises(OwnerAppsError):
            self.apps.dispatch({"action": "nope"})


if __name__ == "__main__":
    unittest.main()
