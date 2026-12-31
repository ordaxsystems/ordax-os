"""Office files and .zip are read apart from the host, and only ever described."""
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1] / "system/surface/runtime"
sys.path.insert(0, str(RUNTIME))
import owner_disk_copy  # noqa: E402
import owner_documents as documents  # noqa: E402
import native_host_server as native_host  # noqa: E402

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
KIND = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"


def package(parts, compression=zipfile.ZIP_DEFLATED):
    made = io.BytesIO()
    with zipfile.ZipFile(made, "w", compression) as bundle:
        for name, text in parts.items():
            bundle.writestr(name, text)
    made.seek(0)
    return made


def links(*items):
    return "<Relationships>" + "".join(
        f'<Relationship Id="r{at}" Type="{KIND}{kind}" Target="{target}"/>' for at, (kind, target) in enumerate(items)) + "</Relationships>"


def sheet(rows, **extra):
    return package({
        "_rels/.rels": links(("officeDocument", "xl/workbook.xml")),
        "xl/workbook.xml": f'<workbook {S} {R}><sheets><sheet name="Um" r:id="r0"/><sheet name="Dois" r:id="r0"/>'
                           '<sheet name="Oculta" state="hidden" r:id="r0"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": links(("worksheet", "worksheets/a.xml"), ("styles", "styles.xml"), ("sharedStrings", "/xl/s.xml")),
        "xl/styles.xml": f'<styleSheet {S}><numFmts><numFmt numFmtId="164" formatCode="&quot;R$&quot; #,##0.00"/></numFmts>'
                         '<cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/></cellXfs></styleSheet>',
        "xl/s.xml": f"<sst {S}><si><t>zero</t></si><si><r><t>ri</t></r><r><t>co</t></r></si></sst>",
        "xl/worksheets/a.xml": f"<worksheet {S}><sheetData>{rows}</sheetData></worksheet>", **extra})


class DocumentTests(unittest.TestCase):
    def test_a_sheet_shows_dates_money_and_shared_text_in_their_places(self):
        found = documents.describe(sheet(
            '<row r="2"><c r="B2" t="s"><v>1</v></c><c r="C2" s="1"><v>46386</v></c><c r="D2" s="2"><v>-1234.5</v></c>'
            '<c r="E2"><v>2026</v></c><c r="F2" t="b"><v>1</v></c></row><row r="1048576"/>'), ".xlsx", 1)
        self.assertEqual((found["parts"], found["part"], found["more"]), (["Um", "Dois"], 1, False))
        self.assertEqual(found["rows"], [[], ["", "rico", {"n": "30/12/2026"}, {"n": "-R$ 1.234,50"}, {"n": "2026"}, "VERDADEIRO"]])

    def test_a_long_sheet_says_it_goes_on(self):
        rows = "".join(f'<row r="{at}"><c r="A{at}"><v>{at}</v></c></row>' for at in range(1, 2100))
        found = documents.describe(sheet(rows), ".xlsx")
        self.assertEqual((len(found["rows"]), found["more"]), (2000, True))

    def test_numbers_are_written_the_way_people_read_them(self):
        start = documents.datetime.datetime(1899, 12, 30)
        for value, code, shown in ((0.125, "0.0%", "12,5%"), (1234567, "#,##0", "1.234.567"), (0.1 + 0.2, "General", "0,3"),
                                   (1.5, "h:mm", "12:00"), (1.5, "[h]:mm:ss", "36:00"), (5, "0.##", "5"), (-0.001, "0.00", "0,00")):
            self.assertEqual(documents.show_number(value, code, start), shown, code)

    def test_a_text_keeps_titles_looks_lists_tables_and_pictures(self):
        body = ('<w:p><w:pPr><w:pStyle w:val="Titulo1"/></w:pPr><w:r><w:t>Contrato</w:t></w:r></w:p>'
                '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>forte</w:t></w:r><w:r><w:rPr><w:b w:val="0"/></w:rPr><w:t> e fraco</w:t></w:r>'
                '<w:del><w:r><w:t>apagado</w:t></w:r></w:del></w:p>'
                '<w:p><w:pPr><w:numPr/></w:pPr><w:r><w:t>item</w:t></w:r></w:p>'
                '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>célula</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                '<w:p><w:r><w:drawing><blip r:embed="r1"/></w:drawing></w:r></w:p>')
        found = documents.describe(package({
            "_rels/.rels": links(("officeDocument", "word/document.xml")),
            "word/_rels/document.xml.rels": links(("styles", "styles.xml"), ("image", "media/a.png")),
            "word/styles.xml": f'<w:styles {W}><w:style w:styleId="Titulo1"><w:name w:val="heading 1"/></w:style></w:styles>',
            "word/media/a.png": b"PNG", "word/document.xml": f"<w:document {W} {R}><w:body>{body}</w:body></w:document>"}), ".docx")
        self.assertEqual([(block["kind"], block.get("runs")) for block in found["blocks"][:3]], [
            ("h1", [["", "Contrato"]]), ("p", [["b", "forte"], ["", " e fraco"]]), ("li", [["", "item"]])])
        self.assertEqual(found["blocks"][3]["rows"][0][0][0]["runs"], [["", "célula"]])
        self.assertEqual(found["blocks"][5], {"kind": "image", "src": "data:image/png;base64,UE5H"})

    def test_what_cannot_be_shown_says_why(self):
        for made, ending, reason in ((io.BytesIO(b"\xd0\xcf\x11\xe0" + b"0" * 99), ".docx", "locked"), (io.BytesIO(b"nada"), ".xlsx", "broken"),
                                     (io.BytesIO(b""), ".zip", "broken"), (io.BytesIO(b"x"), ".doc", "old"),
                                     (package({"a": "b"}), ".pptx", "broken"),
                                     (sheet("", **{"xl/styles.xml": "<a"}), ".xlsx", "broken")):
            with self.subTest(ending=ending, reason=reason), self.assertRaisesRegex(documents.Unreadable, reason):
                documents.describe(made, ending)

    def test_the_other_process_answers_and_a_bomb_does_not_reach_the_host(self):
        reader = documents.Reader()
        with tempfile.TemporaryFile() as handle:
            handle.write(sheet('<row r="1"><c r="A1"><v>7</v></c></row>').read())
            handle.flush()
            self.assertEqual(json.loads(reader.read(handle.fileno(), ".xlsx", 0))["rows"], [[{"n": "7"}]])
        with tempfile.TemporaryFile() as handle:
            handle.write(package({"_rels/.rels": b" " * (documents.MAX_PART + 9)}).read())
            handle.flush()
            with self.assertRaisesRegex(documents.Unreadable, "big"):
                reader.read(handle.fileno(), ".docx", 0)

    def test_a_request_names_one_path_and_a_part(self):
        self.assertEqual(documents.requested("/x?path=%2Fa.xlsx&part=2"), ("/a.xlsx", 2))
        self.assertEqual(documents.requested("/x?path=%2Fa.docx"), ("/a.docx", 0))
        for wrong in ("/x", "/x?part=1", "/x?path=%2Fa&part=-1", "/x?path=%2Fa&path=%2Fb", "/x?path=%2Fa&other=1"):
            with self.subTest(wrong), self.assertRaises(ValueError):
                documents.requested(wrong)


class UnpackTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name, "home")
        (self.home / "Downloads").mkdir(parents=True)
        patch = mock.patch.object(owner_disk_copy, "KEEP_FREE", 0)
        patch.start()
        self.addCleanup(patch.stop)
        self.copy = owner_disk_copy.DiskCopy(str(self.home))

    def unpack(self, made, name="fotos.zip"):
        (self.home / "Downloads" / name).write_bytes(made.read())
        self.copy.unpack(f"/Downloads/{name}")
        end = time.monotonic() + 20
        while self.copy.state["state"] == "running" and time.monotonic() < end:
            time.sleep(0.01)
        return self.copy.state

    def tree(self):
        return sorted(str(place.relative_to(self.home / "Downloads")) for place in (self.home / "Downloads").rglob("*"))

    def test_it_opens_beside_the_zip_and_nothing_leaves_the_new_folder(self):
        link = zipfile.ZipInfo("atalho")
        link.external_attr = 0o120777 << 16
        made = io.BytesIO()
        with zipfile.ZipFile(made, "w") as bundle:
            for name in ("a/b/um.txt", "../fora.txt", "/etc/fora.txt", "a/../../fora.txt", "vazia/", "janela\\dois.txt"):
                bundle.writestr(name, "oi")
            bundle.writestr(link, "/etc/passwd")
        made.seek(0)
        state = self.unpack(made)
        self.assertEqual((state["state"], state["skipped"], state["unpack"]), ("done", 4, True))
        self.assertEqual(self.tree(), ["fotos", "fotos.zip", "fotos/a", "fotos/a/b", "fotos/a/b/um.txt", "fotos/janela",
                                       "fotos/janela/dois.txt", "fotos/vazia"])
        self.assertEqual(os.listdir(self.home), ["Downloads"])
        made.seek(0)
        self.unpack(made)
        self.assertIn("fotos (2)/a/b/um.txt", self.tree())

    def test_accents_written_by_windows_are_understood(self):
        made = package({"a?ao.txt": "x"}).read().replace(b"a?ao", b"a\x87ao")
        self.assertEqual(self.unpack(io.BytesIO(made))["state"], "done")
        self.assertIn("fotos/açao.txt", self.tree())

    def test_a_locked_broken_or_huge_zip_leaves_nothing_behind(self):
        locked = bytearray(package({"a": "b"}).read())
        locked[locked.index(b"PK\x01\x02") + 8] |= 1
        self.assertEqual(self.unpack(io.BytesIO(bytes(locked)))["state"], "locked")
        self.assertEqual(self.unpack(io.BytesIO(b"nada"))["state"], "broken")
        with mock.patch.object(owner_disk_copy, "KEEP_FREE", 1 << 60):
            self.assertEqual(self.unpack(package({"a": "b"}))["state"], "full")
        self.assertEqual(self.tree(), ["fotos.zip"])

    def test_a_damaged_item_costs_only_itself(self):
        made = package({"bom.txt": "bom", "ruim.txt": "original"}, zipfile.ZIP_STORED).read().replace(b"original", b"estragou")
        state = self.unpack(io.BytesIO(made))
        self.assertEqual((state["state"], state["skipped"]), ("done", 1))
        self.assertEqual(self.tree(), ["fotos", "fotos.zip", "fotos/bom.txt"])


class DocumentHttpTests(unittest.TestCase):
    def test_the_page_gets_the_document_only_unlocked_and_on_the_owner_usb(self):
        with tempfile.TemporaryDirectory() as home:
            Path(home, "conta.xlsx").write_bytes(sheet('<row r="1"><c r="A1"><v>7</v></c></row>').read())
            Path(home, "velho.doc").write_bytes(b"x")
            Path(home, "senha.txt").write_bytes(b"x")
            os.symlink("/etc/passwd", Path(home, "fora.zip"))
            Path(home, "z.zip").write_bytes(package({"dentro.txt": "oi"}).read())
            server = native_host.NativeHostServer(
                ("127.0.0.1", 0), native_host.NativeHostHandler, user_root=home,
                power_request_path=f"{home}/power", network_session_dir=home)
            server.local_session_locked = False
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()

            def ask(target, body=None):
                connection = http.client.HTTPConnection(*server.server_address, timeout=30)
                try:
                    connection.request("POST" if body else "GET", f"/__ordax/native/{target}", body and json.dumps(body),
                                       {"Content-Type": "application/json"} if body else {})
                    response = connection.getresponse()
                    return response.status, response.read()
                finally:
                    connection.close()

            try:
                self.assertEqual(ask("document?path=/conta.xlsx")[0], 404)
                server.owner_dev_apps = object()
                status, answer = ask("document?path=/conta.xlsx&part=0")
                self.assertEqual((status, json.loads(answer)["rows"]), (200, [[{"n": "7"}]]))
                self.assertEqual(ask("document?path=/velho.doc"), (422, b'{"reason":"old"}'))
                self.assertEqual([ask(f"document?path=/{name}")[0] for name in ("senha.txt", "nada.zip", "../a.zip", "a.zip&x=1")],
                                 [415, 404, 400, 400])
                self.assertNotEqual(ask("document?path=/fora.zip")[0], 200)
                server.external_disks, server.disk_copy = object(), owner_disk_copy.DiskCopy(home)
                with mock.patch.object(owner_disk_copy, "KEEP_FREE", 0):
                    self.assertEqual(ask("external-disks", {"action": "unpack", "path": "/z.zip"})[0], 202)
                    end = time.monotonic() + 10
                    while server.disk_copy.state["state"] == "running" and time.monotonic() < end:
                        time.sleep(0.01)
                self.assertEqual(Path(home, "z/dentro.txt").read_text(), "oi")
                self.assertEqual(ask("external-disks", {"action": "unpack", "path": "/conta.xlsx"})[0], 400)
                server.local_session_locked = True
                self.assertEqual(ask("document?path=/conta.xlsx")[0], 423)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
