"""Office files and .zip are read apart from the host, and only ever described."""
import base64
import http.client
import io
import json
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
import zipfile
import zlib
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


def compound(streams):
    """An Office 97 container: the small streams share one, the others have sectors of their own."""
    end, sectors, small, places, following = 0xFFFFFFFE, [], b"", {}, []

    def keep(data):
        at, count = len(following), -(-len(data) // 512)
        sectors.append(data.ljust(count * 512, b"\0"))
        following.extend([*range(at + 1, at + count), end] if count else [])
        return at if count else end

    links = []
    for name, data in streams.items():
        if len(data) < 4096:
            count = -(-len(data) // 64)
            places[name] = len(links), len(data)
            links += [*range(len(links) + 1, len(links) + count), end]
            small += data.ljust(count * 64, b"\0")
        else:
            places[name] = keep(data), len(data)
    entries = [("Root Entry", 5, 0xFFFFFFFF, 1, keep(small), len(small))]
    entries += [(name, 2, at + 2 if at + 1 < len(places) else 0xFFFFFFFF, 0xFFFFFFFF, *place) for at, (name, place) in enumerate(places.items())]
    folder = keep(b"".join(
        name.encode("utf-16-le").ljust(64, b"\0") + struct.pack("<HBB3I", len(name) * 2 + 2, kind, 1, 0xFFFFFFFF, after, child)
        + bytes(36) + struct.pack("<IQ", at, size) for name, kind, after, child, at, size in entries))
    small_table = keep(struct.pack(f"<{len(links)}I", *links).ljust(-(-len(links) // 128) * 512, b"\xff"))
    first = len(following)
    count = -(-(first + first // 100 + 2) // 128)
    following.extend([0xFFFFFFFD] * count)
    table = struct.pack(f"<{len(following)}I", *following).ljust(count * 512, b"\xff")
    # Past 109 sectors of table, the rest of their list has sectors of its own.
    listed, more, extra = [*range(first, first + count)], b"", end
    if count > 109:
        extra, rest = first + count, listed[109:]
        for at in range(0, len(rest), 127):
            group = rest[at:at + 127]
            after = extra + at // 127 + 1 if at + 127 < len(rest) else end
            more += struct.pack("<128I", *group, *[0xFFFFFFFF] * (127 - len(group)), after)
    head = documents.COMPOUND + bytes(16) + struct.pack("<5H", 62, 3, 0xFFFE, 9, 6) + bytes(10)
    head += struct.pack("<8I", count, folder, 0, 4096, small_table, len(links) // 128 + 1, extra, len(more) // 512)
    return head + struct.pack("<109I", *(listed + [0xFFFFFFFF] * 109)[:109]) + b"".join(sectors) + table + more


def records(*items):
    return b"".join(struct.pack("<HH", kind, len(body)) + body for kind, body in items)


def old_book(settings, *sheets):
    """An Excel 97 book: its own records, then each sheet as (name, state, records)."""
    opening = (0x809, struct.pack("<HH", 0x600, 5) + bytes(12))
    names = [(0x85, struct.pack("<IBBBB", 0, state, 0, len(name), 0) + name.encode("latin-1")) for name, state, _items in sheets]
    at = len(records(opening, *settings, *names, (0x0A, b"")))
    bodies = [records(opening, *items, (0x0A, b"")) for _name, _state, items in sheets]
    for turn, body in enumerate(bodies):
        names[turn] = 0x85, struct.pack("<I", at) + names[turn][1][4:]
        at += len(body)
    return io.BytesIO(compound({"Workbook": records(opening, *settings, *names, (0x0A, b"")) + b"".join(bodies)}))


def cell(row, column, style, body):
    return struct.pack("<3H", row, column, style) + body


def odf(kind, body, styles="", **extra):
    names = "".join(f' xmlns:{short}="urn:{long}"' for short, long in (
        ("office", "office"), ("table", "table"), ("text", "text"), ("style", "style"), ("fo", "fo"), ("xlink", "xlink"),
        ("draw", "oasis:names:tc:opendocument:xmlns:drawing:1.0"), ("presentation", "presentation")))
    return package({"mimetype": f"application/vnd.oasis.opendocument.{kind}",
                    "content.xml": f"<office:document-content{names}><office:automatic-styles>{styles}</office:automatic-styles>"
                                   f"<office:body><office:{kind}>{body}</office:{kind}></office:body></office:document-content>", **extra})


# Made by LibreOffice: a heading, a page number field, a list, a table with empty cells, a centred line.
OLD_TEXT = zlib.decompress(base64.b64decode(
    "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"))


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

    def test_an_old_sheet_shows_what_a_new_one_would(self):
        long = "ação" * 10
        shared = [(0xFC, struct.pack("<II", 3, 3) + struct.pack("<HB", 4, 0) + b"zero"
                   # Letters of two bytes, with looks and extras after them, and the record ends in the middle.
                   + struct.pack("<HBHI", 40, 13, 1, 3) + long[:15].encode("utf-16-le")),
                  (0x3C, b"\0" + long[15:].encode("latin-1") + b"\1\2"), (0x3C, b"\3\4abc" + struct.pack("<HB", 3, 1) + "€uá".encode("utf-16-le"))]
        money = '"R$" #,##0.00'
        settings = [(0x22, b"\0\0"), (0x41E, struct.pack("<HHB", 164, len(money), 0) + money.encode()),
                    *((0xE0, struct.pack("<HH", 0, look) + bytes(16)) for look in (0, 14, 164, 10)), *shared]
        squeezed = struct.pack("<HI", 2, (123450 << 2) | 3) + struct.pack("<HI", 0, (-7 << 2 & 0xFFFFFFFF) | 2)
        items = [(0x203, cell(1, 1, 1, struct.pack("<d", 46386))), (0xBD, struct.pack("<HH", 1, 2) + squeezed + struct.pack("<H", 3)),
                 (0x27E, cell(1, 4, 3, struct.pack("<I", struct.unpack("<Q", struct.pack("<d", 0.125))[0] >> 32))),
                 (0x809, struct.pack("<HH", 0x600, 0x20) + bytes(12)), (0x203, cell(0, 0, 0, bytes(8))), (0x0A, b""),
                 (0xFD, cell(2, 0, 0, struct.pack("<I", 1))), (0xFD, cell(2, 1, 0, struct.pack("<I", 2))),
                 (0x06, cell(3, 0, 0, b"\0" * 6 + b"\xff\xff" + bytes(8))), (0x207, struct.pack("<HB", 2, 0) + b"\xe9!"),
                 (0x06, cell(3, 1, 0, b"\1\0\1\0\0\0\xff\xff" + bytes(8))), (0x205, cell(3, 2, 0, b"\x07\1")),
                 (0x06, cell(3, 3, 0, struct.pack("<d", 2.5) + bytes(8))), (0x204, cell(3, 4, 0, struct.pack("<HB", 2, 0) + b"ab")),
                 (0x203, cell(3, 100, 0, bytes(8)))]
        found = documents.describe(old_book(settings, ("Oculta", 1, []), ("Um", 0, []), ("Março", 0, items)), ".xls", 1)
        self.assertEqual((found["parts"], found["part"], found["more"]), (["Um", "Março"], 1, True))
        self.assertEqual(found["rows"], [[], ["", {"n": "30/12/2026"}, {"n": "R$ 1.234,50"}, {"n": "-7"}, {"n": "12,50%"}], [long, "€uá"],
                                         ["é!", "VERDADEIRO", "#DIV/0!", {"n": "2,5"}, "ab"]])
        mac = old_book([(0x22, b"\1\0"), (0xE0, struct.pack("<HH", 0, 14))],
                       ("Um", 0, [(0x203, cell(at, 0, 0, struct.pack("<d", 1))) for at in range(2001)]))
        found = documents.describe(mac, ".xls")
        self.assertEqual((found["rows"][0], len(found["rows"]), found["more"]), ([{"n": "02/01/1904"}], 2000, True))

    def test_an_old_text_keeps_titles_lists_tables_and_what_fields_gave(self):
        found = documents.describe(io.BytesIO(OLD_TEXT), ".docx")
        self.assertEqual([(block["kind"], block.get("runs")) for block in found["blocks"] if block["kind"] != "table"], [
            ("h1", [["", "Cláusula"]]), ("p", [["", "pág 1 – “fim” 😀"]]), ("li", [["", "item"]]), ("p", [["", "depois"]])])
        self.assertEqual([[cell[0]["runs"] for cell in row] for row in found["blocks"][3]["rows"]], [[[["", "a"]], []], [[], [["", "é"]]]])
        self.assertEqual(found["blocks"][4]["align"], "center")

    def test_an_old_file_whose_tables_run_in_circles_ends(self):
        for at in range(0, len(OLD_TEXT) - 512, 512):
            for value in (0, 1, 0xFFFFFFFF):
                hurt = OLD_TEXT[:at] + struct.pack("<I", value) * 128 + OLD_TEXT[at + 512:]
                try:
                    documents.describe(io.BytesIO(hurt), ".doc")
                except documents.Unreadable:
                    pass

    def test_a_libreoffice_sheet_never_opens_its_empty_repeats(self):
        styles = '<style:style style:name="t9" style:family="table"><style:table-properties table:display="false"/></style:style>'
        far = '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="16384"/></table:table-row>'
        body = (f'<table:table table:name="Oculta" table:style-name="t9">{far}</table:table><table:table table:name="Um">'
                '<table:table-row table:number-rows-repeated="2"><table:table-cell table:number-columns-repeated="2"/>'
                '<table:table-cell office:value-type="currency" office:value="5" table:number-columns-repeated="2"><office:annotation>'
                '<text:p>nota</text:p></office:annotation><text:p>R$ 5,00</text:p></table:table-cell><table:table-cell table:number-columns-repeated="16380"/>'
                '</table:table-row><table:table-header-rows><table:table-row><table:table-cell office:value-type="string"><text:p>a<text:s text:c="2"/>b</text:p>'
                '<text:p>c</text:p></table:table-cell><table:table-cell office:value-type="date" office:date-value="2026-12-30T08:15:00"/>'
                '<table:table-cell office:value-type="percentage" office:value="0.5"/><table:table-cell office:value-type="boolean" office:boolean-value="true"/>'
                f'</table:table-row></table:table-header-rows>{far}</table:table><table:table table:name="Dois"/>')
        found = documents.describe(odf("spreadsheet", body, styles), ".ods")
        five = {"n": "R$ 5,00"}
        self.assertEqual((found["parts"], found["part"], found["more"]), (["Um", "Dois"], 0, False))
        self.assertEqual(found["rows"], [["", "", five, five]] * 2 + [["a  b\nc", {"n": "30/12/2026 08:15"}, {"n": "50,00%"}, "VERDADEIRO"]])
        self.assertEqual(documents.describe(odf("spreadsheet", body, styles), ".ods", 1)["rows"], [])
        full = far.replace("/></table:table-row>", "><text:p>x</text:p></table:table-cell></table:table-row>")
        found = documents.describe(odf("spreadsheet", f'<table:table table:name="Um">{full}</table:table>'), ".xls")
        self.assertEqual((len(found["rows"]), len(found["rows"][0]), found["more"]), (2000, 100, True))

    def test_a_libreoffice_text_keeps_its_looks(self):
        styles = ('<style:style style:name="T1" style:family="text"><style:text-properties fo:font-weight="bold"/></style:style>'
                  '<style:style style:name="P1" style:family="paragraph" style:parent-style-name="P1"><style:paragraph-properties fo:text-align="end"/>'
                  '<style:text-properties fo:font-style="italic"/></style:style>')
        body = ('<text:tracked-changes><text:p>apagado</text:p></text:tracked-changes><text:h text:outline-level="2">Título</text:h>'
                '<text:p text:style-name="P1">um <text:span text:style-name="T1">dois</text:span><text:note><text:p>pé</text:p></text:note></text:p>'
                '<text:list><text:list-item><text:p>item</text:p></text:list-item></text:list>'
                '<table:table><table:table-row><table:table-cell table:number-columns-repeated="2"><text:p>x</text:p></table:table-cell></table:table-row></table:table>'
                '<text:p>foto<draw:frame><draw:image xlink:href="Pictures/a.svm"/><draw:image xlink:href="Pictures/a.png"/></draw:frame></text:p>')
        found = documents.describe(odf("text", body, styles, **{"Pictures/a.png": b"PNG"}), ".doc")["blocks"]
        plain = {"kind": "p", "runs": [["", "x"]]}
        self.assertEqual(found, [
            {"kind": "h2", "runs": [["", "Título"]]}, {"kind": "p", "runs": [["i", "um "], ["bi", "dois"]], "align": "right"},
            {"kind": "li", "runs": [["", "item"]]}, {"kind": "table", "rows": [[[plain], [plain]]]},
            {"kind": "p", "runs": [["", "foto"]]}, {"kind": "image", "src": "data:image/png;base64,UE5H"}])

    def test_a_libreoffice_presentation_shows_titles_lines_and_pictures(self):
        body = ('<draw:page><draw:frame presentation:class="title"><draw:text-box><text:p>Olá</text:p></draw:text-box></draw:frame>'
                '<draw:frame><draw:text-box><text:list><text:list-item><text:p>um</text:p></text:list-item></text:list></draw:text-box></draw:frame>'
                '<draw:frame><draw:image xlink:href="Pictures/a.png"/></draw:frame>'
                '<presentation:notes><draw:frame><draw:text-box><text:p>segredo</text:p></draw:text-box></draw:frame></presentation:notes></draw:page>')
        found = documents.describe(odf("presentation", body, **{"Pictures/a.png": b"PNG"}), ".odp")
        self.assertEqual(found["slides"], [{"title": "Olá", "lines": ["um"], "images": ["data:image/png;base64,UE5H"]}])

    def test_the_name_does_not_decide_what_the_file_is(self):
        self.assertEqual(documents.describe(sheet('<row r="1"><c r="A1"><v>7</v></c></row>'), ".doc")["rows"], [[{"n": "7"}]])
        self.assertEqual(documents.describe(old_book([], ("Um", 0, [])), ".xlsx")["kind"], "sheet")

    def test_what_cannot_be_shown_says_why(self):
        for made, ending, reason in ((io.BytesIO(compound({"EncryptedPackage": b"x"})), ".docx", "locked"), (io.BytesIO(b"nada"), ".xlsx", "broken"),
                                     (io.BytesIO(b""), ".zip", "broken"), (io.BytesIO(compound({"PowerPoint Document": b"x"})), ".ppt", "old"),
                                     (io.BytesIO(b"\xef\xbb\xbf\r\n<html>"), ".xls", "other"), (io.BytesIO(b"{\\rtf1"), ".doc", "other"),
                                     (io.BytesIO(b"a\tb\r\n1\t2"), ".xls", "other"), (io.BytesIO(compound({"Book": b"x"})), ".xls", "other"),
                                     (io.BytesIO(documents.COMPOUND + b"0" * 600), ".doc", "broken"),
                                     (old_book([(0x2F, bytes(6))], ("Um", 0, [])), ".xls", "locked"),
                                     (io.BytesIO(OLD_TEXT[:5000]), ".doc", "broken"),
                                     (odf("graphics", ""), ".odt", "other"),
                                     (odf("text", "", **{"META-INF/manifest.xml": "<m><encryption-data/></m>"}), ".odt", "locked"),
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
            Path(home, "velho.ppt").write_bytes(compound({"PowerPoint Document": b"x"}))
            Path(home, "velho.doc").write_bytes(OLD_TEXT)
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
                self.assertEqual(ask("document?path=/velho.ppt"), (422, b'{"reason":"old"}'))
                self.assertEqual(json.loads(ask("document?path=/velho.doc")[1])["kind"], "text")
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
