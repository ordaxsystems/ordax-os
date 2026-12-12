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

    def test_mail_search_folds_tokens_and_ignores_record_internals(self):
        eml = ("From: João <joao@exemplo.com>\r\nTo: dono@exemplo.com\r\n"
               "Subject: Reunião de sexta\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
               "pauta: orçamento e viagem a København e Łódź").encode()
        self.apps.mail_import_eml(base64.b64encode(eml).decode())
        eml2 = b"From: Ana <ana@exemplo.com>\r\nTo: dono@exemplo.com\r\nSubject: Lista de compras\r\n\r\nleite e pao"
        self.apps.mail_import_eml(base64.b64encode(eml2).decode())

        def subjects(query):
            return [m["subject"] for m in self.apps.mail_list("inbox", query)["messages"]]
        # Typed form (no accents, OSK-friendly) finds the stored form.
        self.assertEqual(subjects("reuniao"), ["Reunião de sexta"])
        self.assertEqual(subjects("REUNIÃO"), ["Reunião de sexta"])
        # Every token must match, in any order — not one contiguous phrase.
        self.assertEqual(subjects("sexta reuniao"), ["Reunião de sexta"])
        self.assertEqual(subjects("orcamento reuniao"), ["Reunião de sexta"])
        # Letters Unicode does not decompose fold by the expansion table.
        self.assertEqual(subjects("kobenhavn"), ["Reunião de sexta"])
        self.assertEqual(subjects("lodz"), ["Reunião de sexta"])
        # Sender/body are searched too; absent term stays absent.
        self.assertEqual(subjects("joao"), ["Reunião de sexta"])
        self.assertEqual(subjects("leite"), ["Lista de compras"])
        self.assertEqual(subjects("inexistente"), [])
        # Record internals are not content: folder, field names and flags
        # matched every message before this fix.
        self.assertEqual(subjects("inbox"), [])
        self.assertEqual(subjects("false"), [])
        self.assertEqual(subjects("subject"), [])
        # Total is the folder count before the filter.
        result = self.apps.mail_list("inbox", "reuniao")
        self.assertEqual(result["total"], 2)
        self.assertEqual(len(self.apps.mail_list("inbox")["messages"]), 2)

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

    def test_chat_title_needs_a_visible_char_and_no_bidi_controls(self):
        for invisible in ("\u200b", "\u0301\u0302", "\ufeff", "\u00ad"):
            with self.assertRaises(OwnerAppsError) as ctx:
                self.apps.chat_create(invisible)
            self.assertEqual(ctx.exception.reason, "title-required")
        for spoof in ("Família\u202eoculto", "Chat\u2066x\u2069"):
            with self.assertRaises(OwnerAppsError) as ctx:
                self.apps.chat_create(spoof)
            self.assertEqual(ctx.exception.reason, "title-invalid")
        self.assertEqual(self.apps.chat_list()["conversations"], [])
        # Visible titles keep working, incl. format chars inside emoji.
        conv = self.apps.chat_create("Família 👨\u200d👩\u200d👧")["conversation"]
        self.assertIn("Família", conv["title"])
        # The same rule guards the other required single-line fields.
        with self.assertRaises(OwnerAppsError):
            self.apps.doc_save("\u200b", "corpo")
        with self.assertRaises(OwnerAppsError):
            self.apps.playlist_save("\u202e", [])
        # Multi-line bodies are not identity fields: rule does not apply.
        self.apps.chat_send(conv["id"], "oi\u2066mundo\u2069")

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


    def test_media_search_folds_and_matches_folder(self):
        media = self.state / "ordax" / "media"
        album = media / "Reunião de Família"
        album.mkdir(parents=True)
        (album / "cancao.mp3").write_bytes(b"ID3")
        city = media / "København"
        city.mkdir()
        (city / "viagem.mp4").write_bytes(b"\x00\x00")
        (media / "aula.mp3").write_bytes(b"ID3")

        def names(query, **kwargs):
            return sorted(i["name"] for i in self.apps.media_list(query=query, **kwargs)["items"])

        # The typed form (no accents, no ø) finds the stored form.
        self.assertEqual(names("reuniao"), ["cancao.mp3"])
        self.assertEqual(names("kobenhavn"), ["viagem.mp4"])
        # Every token must match, in any order, across name + folder.
        self.assertEqual(names("familia reuniao"), ["cancao.mp3"])
        self.assertEqual(names("reuniao cancao"), ["cancao.mp3"])
        # The album folder itself is searchable.
        self.assertEqual(names("viagem kobenhavn"), ["viagem.mp4"])
        # Root components of the absolute path never match everything.
        self.assertEqual(names("media"), [])
        self.assertEqual(names("ordax"), [])
        # Absent terms stay absent; kind filter still applies first.
        self.assertEqual(names("inexistente"), [])
        self.assertEqual(names("reuniao", kind="video"), [])
        result = self.apps.media_list(query="reuniao")
        self.assertEqual(result["total"], 3)
        self.assertEqual(len(result["items"]), 1)

    def test_media_scan_reports_folder_relative_to_media_root(self):
        media = self.state / "ordax" / "media"
        album = media / "Reunião de Família"
        album.mkdir(parents=True)
        (album / "track01.mp3").write_bytes(b"ID3")
        (media / "aula.mp3").write_bytes(b"ID3")
        items = {i["name"]: i for i in self.apps.media_list()["items"]}
        # The folder carries the meaning the file name lacks; it is relative
        # to the media root so search never sees the absolute root parts.
        self.assertEqual(items["track01.mp3"]["folder"], "Reunião de Família")
        self.assertEqual(items["aula.mp3"]["folder"], "")

    def test_photos_search_folds_and_matches_album_folder(self):
        media = self.state / "ordax" / "media"
        album = media / "Aniversário da Mãe"
        album.mkdir(parents=True)
        (album / "IMG_0001.jpg").write_bytes(b"\xff\xd8")
        trip = media / "Viagem a København"
        trip.mkdir(parents=True)
        (trip / "IMG_0002.jpg").write_bytes(b"\xff\xd8")
        (media / "praia.jpg").write_bytes(b"\xff\xd8")

        def names(query):
            return sorted(i["name"] for i in self.apps.photos_list(query)["items"])
        # Typed form (no accents, OSK-friendly) finds the album folder.
        self.assertEqual(names("aniversario"), ["IMG_0001.jpg"])
        self.assertEqual(names("ANIVERSÁRIO"), ["IMG_0001.jpg"])
        # Every token must match, in any order, across name and folder.
        self.assertEqual(names("mae aniversario"), ["IMG_0001.jpg"])
        self.assertEqual(names("img_0001 aniversario"), ["IMG_0001.jpg"])
        # Letters Unicode does not decompose fold by the expansion table.
        self.assertEqual(names("kobenhavn"), ["IMG_0002.jpg"])
        # Filename still matches; absent term stays absent; the media
        # root's own components never match everything.
        self.assertEqual(names("praia"), ["praia.jpg"])
        self.assertEqual(names("media"), [])
        self.assertEqual(names("inexistente"), [])
        result = self.apps.photos_list("aniversario")
        self.assertEqual(result["total"], 3)
        self.assertEqual(len(self.apps.photos_list()["items"]), 3)

    def test_media_list_pairs_webvtt_sidecars(self):
        media = self.state / "ordax" / "media"
        media.mkdir(parents=True)
        (media / "aula.mp4").write_bytes(b"\x00\x00")
        (media / "aula.vtt").write_text("WEBVTT\n", encoding="utf-8")
        (media / "aula.pt-BR.vtt").write_text("WEBVTT\n", encoding="utf-8")
        (media / "aula.en.vtt").write_text("WEBVTT\n", encoding="utf-8")
        (media / "aula.final.vtt").write_text("WEBVTT\n", encoding="utf-8")
        (media / "outra.mp4").write_bytes(b"\x00\x00")
        (media / "musica.mp3").write_bytes(b"ID3")
        (media / "musica.vtt").write_text("WEBVTT\n", encoding="utf-8")
        items = {i["name"]: i for i in self.apps.media_list()["items"]}
        captions = items["aula.mp4"]["captions"]
        self.assertEqual([c["language"] for c in captions], ["en", "pt-BR", "und"])
        self.assertTrue(all(c["path"].endswith(".vtt") for c in captions))
        self.assertNotIn("captions", items["outra.mp4"])
        self.assertNotIn("captions", items["musica.mp3"])
        self.assertNotIn("aula.vtt", items)

    def test_media_playlist_search_filters_by_name_and_contained_items(self):
        media = self.state / "ordax" / "media"
        media.mkdir(parents=True)
        (media / "musica.mp3").write_bytes(b"ID3")
        (media / "filme.mp4").write_bytes(b"\x00\x00")
        items = {i["name"]: i for i in self.apps.media_list()["items"]}
        self.apps.playlist_save("Viagem a København", [items["filme.mp4"]["id"]])
        self.apps.playlist_save("Favoritas", [items["musica.mp3"]["id"]])

        def names(query):
            result = self.apps.media_list(query=query)
            self.assertEqual(result["playlistsTotal"], 2)
            return [p["name"] for p in result["playlists"]]

        self.assertEqual(names(""), ["Viagem a København", "Favoritas"])
        # Folded playlist name: the OSK-typed form finds the stored form.
        self.assertEqual(names("kobenhavn"), ["Viagem a København"])
        self.assertEqual(names("viagem kobenhavn"), ["Viagem a København"])
        # A playlist is also found by the name of an item it contains.
        self.assertEqual(names("filme"), ["Viagem a København"])
        self.assertEqual(names("musica"), ["Favoritas"])
        self.assertEqual(names("favoritas"), ["Favoritas"])
        # A term present nowhere matches no playlist (never all of them).
        self.assertEqual(names("inexistente"), [])

    def test_playlists_sanitized_at_store_boundary(self):
        import json as _json
        self.apps.root.mkdir(parents=True, exist_ok=True)
        good_id = "a" * 32
        lixo = [
            {"id": good_id, "name": "Boa", "itemIds": ["b" * 32, "b" * 32, 7, None],
             "createdAt": 1},
            "sou-uma-string",
            42,
            None,
            {"name": "sem id", "itemIds": []},
            {"id": 123, "name": "id numerico", "itemIds": []},
            {"id": good_id, "name": "duplicada", "itemIds": []},
            {"id": "c" * 32, "name": 9, "itemIds": "nao-e-lista"},
        ]
        (self.apps.root / "playlists.json").write_text(
            _json.dumps(lixo), encoding="utf-8")
        view = self.apps.media_list()
        self.assertEqual([p["id"] for p in view["playlists"]], [good_id])
        self.assertEqual(view["playlistsInvalid"], 7)
        boa = view["playlists"][0]
        self.assertEqual(boa["itemIds"], ["b" * 32])
        # salvar e apagar não derrubam com as entradas malformadas presentes
        nova = self.apps.playlist_save("Nova", [])["playlist"]
        self.assertEqual(self.apps.playlist_delete(nova["id"])["deleted"], nova["id"])
        self.apps.playlist_delete(good_id)
        # a escrita persiste só a lista saneada
        stored = _json.loads((self.apps.root / "playlists.json").read_text(encoding="utf-8"))
        self.assertEqual([p["id"] for p in stored], [])
        self.assertNotIn("playlistsInvalid", self.apps.media_list())

    def test_playlists_drop_undisplayable_titles_at_store_boundary(self):
        import json as _json
        self.apps.root.mkdir(parents=True, exist_ok=True)
        lixo = [
            {"id": "1" * 32, "name": "\u200b", "itemIds": []},
            {"id": "2" * 32, "name": "\u0301\u0302", "itemIds": []},
            {"id": "3" * 32, "name": "\ufeff", "itemIds": []},
            {"id": "4" * 32, "name": "\u00ad", "itemIds": []},
            {"id": "5" * 32, "name": "   ", "itemIds": []},
            {"id": "6" * 32, "name": "Favoritas\u202eoculto", "itemIds": []},
            {"id": "7" * 32, "name": "Rock\u2066x\u2069", "itemIds": []},
            {"id": "8" * 32, "itemIds": []},
            {"id": "9" * 32, "name": None, "itemIds": []},
            {"id": "a" * 32, "name": "Boa", "itemIds": []},
            {"id": "b" * 32, "name": "Família \U0001f468\u200d\U0001f469\u200d\U0001f467",
             "itemIds": []},
        ]
        (self.apps.root / "playlists.json").write_text(
            _json.dumps(lixo), encoding="utf-8")
        view = self.apps.media_list()
        self.assertEqual([p["name"] for p in view["playlists"]],
                         ["Boa", "Família \U0001f468\u200d\U0001f469\u200d\U0001f467"])
        self.assertEqual(view["playlistsInvalid"], 9)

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
        # Slides the editor grammar cannot represent are rejected at the
        # write SSOT: a line break in the title, a blank line inside the
        # body or a body starting with a blank line would silently split
        # the slide / truncate the title on the next open->save.
        for bad, reason in [
                ({"title": "A\nB", "body": "corpo"}, "slide-title-invalid"),
                ({"title": "A\rB", "body": "corpo"}, "slide-title-invalid"),
                ({"title": "T", "body": "p1\n\np2"}, "slide-body-invalid"),
                ({"title": "T", "body": "p1\n  \np2"}, "slide-body-invalid"),
                ({"title": "T", "body": "\ncomeca vazio"}, "slide-body-invalid")]:
            with self.assertRaises(OwnerAppsError) as ctx:
                self.apps.doc_save("X", kind="slides", slides=[bad])
            self.assertEqual(ctx.exception.reason, reason)
        # A representable multi-line body (single line breaks only) and an
        # empty slide still save untouched.
        ok = self.apps.doc_save("Ok", kind="slides", slides=[
            {"title": "T", "body": "linha1\nlinha2"}, {"title": "", "body": ""}])["document"]
        self.assertEqual(ok["slides"][1], {"title": "", "body": ""})
        with self.assertRaises(OwnerAppsError):
            self.apps.doc_save("X", kind="sheet", rows=[[{"nested": 1}]])
        with self.assertRaises(OwnerAppsError):
            self.apps.doc_save("X", kind="video")
        # Switching kind drops the stale payload.
        moved = self.apps.doc_save("Vendas", "texto", doc_id=sheet["id"])["document"]
        self.assertEqual(moved["kind"], "text")
        self.assertNotIn("rows", moved)

    def test_slides_html_export_preserves_lines_and_skips_empty(self):
        # A valid slide body has no blank line (the write SSOT rejects
        # one), so splitting paragraphs on "\n\n" could never split it:
        # every line landed in a single <p> with raw newlines, which
        # HTML rendering collapses to spaces, and an empty body still
        # produced a phantom <p></p>. Lines must survive as <br> and
        # empty bodies must render no paragraph at all.
        slides = self.apps.doc_save("Pitch", kind="slides", slides=[
            {"title": "Capa", "body": "linha1\n<b>dois</b>\nlinha3"},
            {"title": "Vazio", "body": ""},
            {"title": "Um", "body": "so uma linha"}])["document"]
        html = self.apps.doc_export(slides["id"], "html")["content"]
        self.assertIn(
            "<section><h2>Capa</h2>"
            "<p>linha1<br>&lt;b&gt;dois&lt;/b&gt;<br>linha3</p></section>",
            html)
        self.assertIn("<section><h2>Vazio</h2></section>", html)
        self.assertIn("<section><h2>Um</h2><p>so uma linha</p></section>", html)
        self.assertNotIn("<p></p>", html)
        self.assertNotIn("<p>linha1\n", html)
        # A stored malformed body (blank lines, only reachable bypassing
        # doc_save) still exports as separate paragraphs, with no empty
        # paragraph for the blank lines themselves.
        import json as _json
        store = self.state / "ordax" / "apps-data"
        store.mkdir(parents=True, exist_ok=True)
        (store / "documents.json").write_text(_json.dumps([
            {"id": "d" * 32, "title": "Velho", "kind": "slides", "updatedAt": 1,
             "slides": [{"title": "S", "body": "p1\n\n\np2\n"}]},
        ]), encoding="utf-8")
        old = self.apps.doc_export("d" * 32, "html")["content"]
        self.assertIn("<p>p1</p><p>p2</p>", old)
        self.assertNotIn("<p></p>", old)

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

    def test_doc_export_filename_fits_filesystem_and_avoids_device_names(self):
        # A 512-char title must not become a >255-byte filename: no
        # filesystem the owner uses (NTFS, exFAT stick, ext4) stores it.
        doc = self.apps.doc_save("a" * 512, "corpo")["document"]
        filename = self.apps.doc_export(doc["id"], "md")["filename"]
        self.assertLessEqual(len(filename.encode("utf-8")), 255)
        self.assertTrue(filename.endswith(".md"))
        self.assertGreater(len(filename), 200)
        # Accented titles cost 2 bytes per char in UTF-8; the cap is bytes,
        # and the cut must land on a character boundary (no mojibake).
        doc = self.apps.doc_save("á" * 300, "corpo")["document"]
        filename = self.apps.doc_export(doc["id"], "html")["filename"]
        self.assertLessEqual(len(filename.encode("utf-8")), 255)
        self.assertTrue(filename.endswith(".html"))
        self.assertEqual(set(filename[:-5]), {"á"})
        # Windows device stems are uncreatable even with an extension.
        for title in ("CON", "aux", "Lpt1", "nul.txt"):
            doc = self.apps.doc_save(title, "corpo")["document"]
            filename = self.apps.doc_export(doc["id"], "md")["filename"]
            stem = filename.rpartition(".")[0].split(".")[0].upper()
            self.assertNotIn(stem, {"CON", "PRN", "AUX", "NUL", "LPT1"})
        # Ordinary titles are untouched.
        doc = self.apps.doc_save("Relatório final", "corpo")["document"]
        self.assertEqual(self.apps.doc_export(doc["id"], "md")["filename"],
                         "Relatório-final.md")

    def test_doc_export_title_stays_on_its_own_line(self):
        doc = self.apps.doc_save("Relatório\n# Título Falso", "corpo")["document"]
        md = self.apps.doc_export(doc["id"], "md")["content"]
        # The embedded newline must not inject a second heading: the title
        # renders flattened on the single heading line.
        self.assertEqual(md, "# Relatório # Título Falso\n\ncorpo\n")
        txt = self.apps.doc_export(doc["id"], "txt")["content"]
        self.assertEqual(txt, "Relatório # Título Falso\n\ncorpo\n")
        spaced = self.apps.doc_save("Ata\tde  reunião", "x")["document"]
        self.assertIn("# Ata de reunião\n",
                      self.apps.doc_export(spaced["id"], "md")["content"])
        # Only the export rendering flattens; the stored title is untouched.
        self.assertEqual(self.apps.doc_get(doc["id"])["document"]["title"],
                         "Relatório\n# Título Falso")

    def test_docs_search_folds_accents_and_matches_any_token_order(self):
        self.apps.doc_save("Reunião de sexta", "pauta: orçamento e viagem a København")
        self.apps.doc_save("Lista de compras", "leite e pão")
        def titles(query):
            return [d["title"] for d in self.apps.docs_list(query)["documents"]]
        # Typed form (no accents, OSK-friendly) finds the stored form.
        self.assertEqual(titles("reuniao"), ["Reunião de sexta"])
        self.assertEqual(titles("REUNIÃO"), ["Reunião de sexta"])
        # Every token must match, in any order — not one contiguous phrase.
        self.assertEqual(titles("sexta reuniao"), ["Reunião de sexta"])
        self.assertEqual(titles("orcamento reuniao"), ["Reunião de sexta"])
        # Letters Unicode does not decompose fold by the expansion table.
        self.assertEqual(titles("kobenhavn"), ["Reunião de sexta"])
        # Body is searched too; absent term stays absent; total is pre-filter.
        self.assertEqual(titles("leite"), ["Lista de compras"])
        self.assertEqual(titles("inexistente"), [])
        result = self.apps.docs_list("reuniao")
        self.assertEqual(result["total"], 2)
        self.assertEqual(len(self.apps.docs_list()["documents"]), 2)

    def test_doc_export_html_preserves_lines_and_skips_empty_paragraphs(self):
        doc = self.apps.doc_save("Linhas", "linha1\nlinha2\n\nsegundo <b>parágrafo</b>")["document"]
        content = self.apps.doc_export(doc["id"], "html")["content"]
        self.assertIn("<p>linha1<br>linha2</p>", content)
        self.assertIn("<p>segundo &lt;b&gt;parágrafo&lt;/b&gt;</p>", content)
        empty = self.apps.doc_save("Vazio", "")["document"]
        self.assertNotIn("<p>", self.apps.doc_export(empty["id"], "html")["content"])
        crlf = self.apps.doc_save("CRLF", "para1\r\n\r\npara2")["document"]
        crlf_content = self.apps.doc_export(crlf["id"], "html")["content"]
        self.assertIn("<p>para1</p><p>para2</p>", crlf_content)
        edges = self.apps.doc_save("Bordas", "\n\nmeio\n\n\n\nfim\n\n")["document"]
        edges_content = self.apps.doc_export(edges["id"], "html")["content"]
        self.assertIn("<p>meio</p><p>fim</p>", edges_content)
        self.assertNotIn("<p></p>", edges_content)

    def test_sheet_csv_export_empty_and_formula_cells(self):
        # Regression for the old inline neutralization expression:
        # - an empty text cell matched `c[:1] in "=+@\t\r"` (the empty
        #   string is a substring of everything) and exported as a lone
        #   apostrophe, corrupting every blank cell in the sheet;
        # - a formula behind leading whitespace (" =2+2") slipped through
        #   unneutralized, while a legitimate pt-BR negative text cell
        #   ("-3,5") was corrupted into "'-3,5".
        sheet = self.apps.doc_save("Sonda", kind="sheet", rows=[
            ["item", "", "qtd"],
            ["", "=2+2", " =2+2"],
            ["-3,5", "-3.5", "-2+2"],
            [None, 2, "@SUM(A1:A2)"],
        ])["document"]
        csv_out = self.apps.doc_export(sheet["id"], "csv")["content"]
        lines = csv_out.split("\r\n")
        self.assertEqual(lines[0], "item,,qtd")          # empty stays empty
        self.assertEqual(lines[1], ",'=2+2,' =2+2")      # both formulas neutralized
        self.assertEqual(lines[2], '"-3,5",-3.5,\'-2+2')  # numbers kept (quoted: comma), formula not
        self.assertEqual(lines[3], ",2,'@SUM(A1:A2)")    # None -> "", @ neutralized

    def test_sheet_csv_export_grouped_ptbr_negative_is_number_not_formula(self):
        # The export "is a number" guard knew only the ungrouped pt-BR
        # form, so a grouped negative text cell ("-1.234,56") — which the
        # import grammar itself reads back as the number -1234.56 — was
        # apostrophe-prefixed as if it were a formula, the same corruption
        # the ungrouped "-3,5" case fixed. A grouped shape that is not a
        # number ("-1.234,56+2") stays neutralized.
        sheet = self.apps.doc_save("Sonda", kind="sheet", rows=[
            ["-1.234,56", "-1.234.567,89", "-1.234,56+2"],
        ])["document"]
        csv_out = self.apps.doc_export(sheet["id"], "csv")["content"]
        self.assertEqual(csv_out.split("\r\n")[0],
                         "\"-1.234,56\",\"-1.234.567,89\",\"'-1.234,56+2\"")

    def test_sheet_csv_import_roundtrips_own_export(self):
        # There was no way back in: docs.importCsv did not exist and the
        # editor's ";" textarea grammar mangled the system's own export
        # (rows collapsed into single cells, quotes and the neutralization
        # apostrophe kept as data).
        rows = [["item", "qtd", "preço"],
                ["peça, rara", 2, -3.5],
                ["=2+2", "texto; com ponto-e-vírgula", 10],
                ["", None, "007"]]
        sheet = self.apps.doc_save("Original", kind="sheet", rows=rows)["document"]
        csv_out = self.apps.doc_export(sheet["id"], "csv")["content"]
        back = self.apps.dispatch({"action": "docs.importCsv", "title": "Volta",
            "dataBase64": base64.b64encode(csv_out.encode("utf-8")).decode()})
        self.assertEqual(back["importedRows"], 4)
        self.assertEqual(back["importedColumns"], 3)
        self.assertEqual(back["document"]["kind"], "sheet")
        # None exports as "" and imports back as ""; everything else is
        # byte- and type-identical, formula text included.
        self.assertEqual(back["document"]["rows"],
                         [[("" if c is None else c) for c in row] for row in rows])

    def test_sheet_csv_import_ptbr_excel(self):
        # Excel on pt-BR Windows: ";" delimiter, decimal comma with "."
        # thousands grouping, Windows-1252 bytes, CRLF line endings.
        text = "item;qtd;total\r\npeça;2;1.234,56\r\ncaneta;10;3,5\r\n"
        back = self.apps.doc_import_csv(
            "Excel", base64.b64encode(text.encode("cp1252")).decode())
        self.assertEqual(back["document"]["rows"], [
            ["item", "qtd", "total"],
            ["peça", 2, 1234.56],
            ["caneta", 10, 3.5],
        ])

    def test_sheet_csv_import_bom_and_rejections(self):
        bom = b"\xef\xbb\xbf" + "a;b\n1;2\n".encode("utf-8")
        back = self.apps.doc_import_csv(
            "Bom", base64.b64encode(bom).decode())
        self.assertEqual(back["document"]["rows"], [["a", "b"], [1, 2]])
        for payload in ("!!!not-base64!!!", base64.b64encode(b"").decode()):
            with self.assertRaises(OwnerAppsError) as ctx:
                self.apps.doc_import_csv("X", payload)
            self.assertEqual(ctx.exception.reason, "sheet-import-invalid")
        with self.assertRaises(OwnerAppsError) as ctx:
            self.apps.doc_import_csv(
                "X", base64.b64encode(b"\r\n\r\n").decode())
        self.assertEqual(ctx.exception.reason, "sheet-import-empty")
        # Row/cell limits of the sheet store apply to imports too.
        big = ("x;" * 65 + "\n").encode("utf-8")
        with self.assertRaises(OwnerAppsError):
            self.apps.doc_import_csv("X", base64.b64encode(big).decode())

    def test_sheet_numeric_cell_digit_limit(self):
        # An integer cell shares the text cell's size bound, in digits.
        # Past CPython's int<->str conversion cap (4300 digits) int() and
        # json.dumps raise a bare ValueError; the store must reject by
        # name (document-rows-invalid) on every entry path instead.
        with self.assertRaises(OwnerAppsError) as ctx:
            self.apps.doc_save("X", kind="sheet", rows=[[10 ** 5000]])
        self.assertEqual(ctx.exception.reason, "document-rows-invalid")
        giant = ("v\n" + "9" * 5000 + "\n").encode("utf-8")
        with self.assertRaises(OwnerAppsError) as ctx:
            self.apps.doc_import_csv("X", base64.b64encode(giant).decode())
        self.assertEqual(ctx.exception.reason, "document-rows-invalid")
        # At the bound the integer still saves and round-trips exactly.
        edge = int("9" * 4096)
        saved = self.apps.doc_save("Edge", kind="sheet",
                                   rows=[[edge]])["document"]
        self.assertEqual(saved["rows"], [[edge]])
        back = self.apps.doc_import_csv(
            "EdgeCsv", base64.b64encode(
                ("v\n" + "9" * 4096 + "\n").encode("utf-8")).decode())
        self.assertEqual(back["document"]["rows"], [["v"], [edge]])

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
