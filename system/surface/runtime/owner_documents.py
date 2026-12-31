#!/usr/bin/env python3
"""Shows Word, Excel, PowerPoint and LibreOffice files, and what is inside a .zip.

Nothing is changed: the file is read and its text, tables and pictures are
described as plain data. Files like these come from strangers, so the reading
happens in another process that has no privilege, gets the open file and
nothing else, and is stopped when it takes too much memory or time.

The same text runs on both sides: imported by the host, and as the program of
that other process. It must stay on the standard library alone.
"""
from __future__ import annotations

import array
import base64
import bisect
import datetime
import json
import math
import os
import posixpath
import re
import stat
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

PATH = "/__ordax/native/document"
KINDS = {".docx": "text", ".docm": "text", ".xlsx": "sheet", ".xlsm": "sheet",
         ".pptx": "slides", ".pptm": "slides", ".zip": "archive",
         ".doc": "text", ".xls": "sheet", ".ppt": "slides", ".odt": "text", ".ods": "sheet", ".odp": "slides"}
MIB = 1024 * 1024
MAX_FILE = 1024 * MIB
MAX_MEMORY = 512 * MIB
MAX_SECONDS = 40
MAX_PART = 24 * MIB
MAX_INDEX = 16 * MIB
MAX_STREAM = 96 * MIB
MAX_LETTERS = 4_000_000
MAX_ANSWER = 24 * MIB
MAX_ROWS, MAX_COLUMNS, MAX_CELL = 2000, 100, 2000
MAX_BLOCKS, MAX_ENTRIES, MAX_SLIDES = 5000, 3000, 300
MAX_PICTURE, MAX_PICTURES = 4 * MIB, 12 * MIB
PICTURES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
# Office writes the same tags under two families of names: only the tag counts.
RELATION = ("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}",
            "{http://purl.oclc.org/ooxml/officeDocument/relationships}")


class Unreadable(Exception):
    """The reason is one of: old, other, locked, broken, big, slow, busy."""


def check_index(handle) -> None:
    """The list of what is inside is read whole into memory: refuse an absurd one."""
    size = handle.seek(0, os.SEEK_END)
    handle.seek(max(0, size - 65557))
    tail = handle.read()
    handle.seek(0)
    at = tail.rfind(b"PK\x05\x06")
    if at < 0 or len(tail) < at + 22:
        raise Unreadable("locked" if handle.read(4) == b"\xd0\xcf\x11\xe0" else "broken")
    if int.from_bytes(tail[at + 12:at + 16], "little") > MAX_INDEX:
        raise Unreadable("big")


def open_zip(handle) -> zipfile.ZipFile:
    check_index(handle)
    try:
        return zipfile.ZipFile(handle)
    except (zipfile.BadZipFile, NotImplementedError, ValueError, EOFError):
        raise Unreadable("broken") from None


def entry_name(info: zipfile.ZipInfo) -> str:
    """Windows writes accents its own way, and does not say so."""
    name = info.orig_filename.split("\0")[0]
    if not info.flag_bits & 0x800:
        try:
            raw = name.encode("cp437")
            try:
                name = raw.decode("utf-8")
            except UnicodeDecodeError:
                name = raw.decode("cp850")
        except UnicodeError:
            pass
    return name.replace("\\", "/")


def is_link(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def tag(element) -> str:
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


def attribute(element, name: str) -> str | None:
    for key, value in element.attrib.items():
        if key.rpartition("}")[2] == name:
            return value
    return None


def relation(element, name: str = "id") -> str | None:
    return next((element.get(family + name) for family in RELATION if element.get(family + name)), None)


def children(element, name: str):
    return [child for child in element if tag(child) == name]


def first(element, name: str):
    return next((child for child in element if tag(child) == name), None)


class Package:
    """An Office file: a zip whose parts point at each other."""

    def __init__(self, bundle: zipfile.ZipFile) -> None:
        self.bundle = bundle
        self.names = set(bundle.namelist())
        self.pictures = 0

    def bytes(self, name: str, limit: int = MAX_PART) -> bytes:
        with self.bundle.open(name) as part:
            data = part.read(limit + 1)
        if len(data) > limit:
            raise Unreadable("big")
        return data

    def xml(self, name: str):
        return ET.fromstring(self.bytes(name))

    def links(self, name: str) -> dict[str, tuple[str, str]]:
        """What a part points at: identifier -> (kind, part)."""
        folder, _slash, leaf = name.rpartition("/")
        listing = posixpath.join(folder, "_rels", leaf + ".rels")
        if listing not in self.names:
            return {}
        found = {}
        for item in self.xml(listing):
            target = item.get("Target", "")
            if item.get("TargetMode") == "External" or not target:
                continue
            place = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
            found[item.get("Id", "")] = (item.get("Type", "").rpartition("/")[2], place)
        return found

    def main(self) -> str:
        for kind, place in self.links("").values():
            if kind == "officeDocument" and place in self.names:
                return place
        raise Unreadable("broken")

    def picture(self, links: dict, element) -> str | None:
        """The picture a drawing shows, ready for the page."""
        return self.shown(links.get(relation(element, "embed") or "", ("", ""))[1])

    def shown(self, place: str) -> str | None:
        mime = PICTURES.get(posixpath.splitext(place)[1].lower())
        if mime is None or place not in self.names:
            return None
        size = self.bundle.getinfo(place).file_size
        if size > MAX_PICTURE or self.pictures + size > MAX_PICTURES:
            return None
        self.pictures += size
        return f"data:{mime};base64,{base64.b64encode(self.bytes(place, MAX_PICTURE)).decode('ascii')}"


# Word

def _styles(package: Package, links: dict) -> dict[str, str]:
    place = next((place for kind, place in links.values() if kind == "styles" and place in package.names), None)
    found = {}
    for style in children(package.xml(place), "style") if place else ():
        name = first(style, "name")
        found[attribute(style, "styleId") or ""] = (attribute(name, "val") or "").lower() if name is not None else ""
    return found


def _is_on(properties, name: str) -> bool:
    mark = first(properties, name) if properties is not None else None
    return mark is not None and (attribute(mark, "val") or "1") not in ("0", "false", "none")


def _pieces(paragraph, package: Package, links: dict):
    """The text of a paragraph in order, each piece with its look, and pictures."""
    waiting = [paragraph]
    while waiting:
        element = waiting.pop()
        kind = tag(element)
        # Fallback repeats, for old programs, what was already said.
        if kind in ("Fallback", "del", "moveFrom", "pPr"):
            continue
        if kind == "r":
            properties = first(element, "rPr")
            look = "".join(letter for letter, name in (("b", "b"), ("i", "i"), ("u", "u"), ("s", "strike"))
                           if _is_on(properties, name))
            text = ""
            for child in element:
                name = tag(child)
                if name == "t":
                    text += child.text or ""
                elif name == "tab":
                    text += "\t"
                elif name in ("br", "cr"):
                    text += "\n"
                elif name == "noBreakHyphen":
                    text += "-"
                elif name in ("drawing", "pict", "AlternateContent"):
                    for blip in child.iter():
                        if tag(blip) == "blip":
                            source = package.picture(links, blip)
                            if source:
                                yield "image", source
            if text:
                yield look, text
        else:
            waiting.extend(reversed(element))


def _paragraph(element, package: Package, links: dict, styles: dict) -> list[dict]:
    properties = first(element, "pPr")
    style = first(properties, "pStyle") if properties is not None else None
    name = styles.get(attribute(style, "val") or "", "") if style is not None else ""
    heading = re.fullmatch(r"heading ([1-9])", name)
    kind = f"h{min(int(heading[1]), 4)}" if heading else "h1" if name == "title" else "p"
    if kind == "p" and (name.startswith("list ") or (properties is not None and first(properties, "numPr") is not None)):
        kind = "li"
    side = first(properties, "jc") if properties is not None else None
    align = {"center": "center", "right": "right", "end": "right"}.get(attribute(side, "val") or "") if side is not None else None
    runs, pictures = [], []
    for look, text in _pieces(element, package, links):
        if look == "image":
            pictures.append({"kind": "image", "src": text})
        elif runs and runs[-1][0] == look:
            runs[-1][1] += text
        else:
            runs.append([look, text])
    return [{"kind": kind, "runs": runs, **({"align": align} if align else {})}, *pictures]


def _blocks(parent, package: Package, links: dict, styles: dict, room: int) -> list[dict]:
    found: list[dict] = []
    for element in parent:
        if len(found) >= room:
            break
        kind = tag(element)
        if kind == "p":
            found.extend(_paragraph(element, package, links, styles))
        elif kind == "tbl":
            rows = []
            for row in children(element, "tr")[:MAX_ROWS]:
                rows.append([_blocks(cell, package, links, styles, 200) for cell in children(row, "tc")[:MAX_COLUMNS]])
            found.append({"kind": "table", "rows": rows})
        elif kind == "sdt":
            inside = first(element, "sdtContent")
            if inside is not None:
                found.extend(_blocks(inside, package, links, styles, room - len(found)))
    return found


def read_text(package: Package) -> dict:
    main = package.main()
    links = package.links(main)
    body = first(package.xml(main), "body")
    if body is None:
        raise Unreadable("broken")
    blocks = _blocks(body, package, links, _styles(package, links), MAX_BLOCKS + 1)
    return {"kind": "text", "blocks": blocks[:MAX_BLOCKS], "more": len(blocks) > MAX_BLOCKS}


# Excel

def _group(whole: str) -> str:
    return re.sub(r"(?<=\d)(?=(\d{3})+$)", ".", whole)


def show_number(value: float, code: str, start: datetime.datetime) -> str:
    """The number the way the sheet shows it, for the formats people use."""
    if not math.isfinite(value):
        return "#NUM!"
    code = code.split(";")[0]
    money = "R$ " if "R$" in code else "US$ " if "$" in re.sub(r"\[\$[^\]]*-[^\]]*\]", "", code) else ""
    plain = re.sub(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]', "", code)
    if re.search(r"[ymdhs]", plain, re.I) and plain.lower() != "general":
        try:
            moment = start + datetime.timedelta(seconds=round(value * 86400))
        except (OverflowError, ValueError):
            return repr(value)
        day = moment.strftime("%d/%m/%Y") if re.search(r"[yd]", plain, re.I) else ""
        hour = moment.strftime("%H:%M:%S" if re.search(r"s", plain, re.I) else "%H:%M") if re.search(r"h|s", plain, re.I) else ""
        if "[h" in code.lower():
            minutes = round(value * 1440)
            hour = f"{minutes // 60}:{minutes % 60:02d}"
        return " ".join(filter(None, (day, hour))) or moment.strftime("%m/%Y")
    percent = "%" in plain
    shape = re.search(r"[0#?][0#?,]*(?:\.([0#?]+))?", plain)
    if shape is None or "E" in plain.upper().replace("GENERAL", ""):
        text = str(int(value)) if value == int(value) and abs(value) < 1e15 else format(value, ".10g")
        return money + text.replace(".", ",")
    scaled = value * 100 if percent else value
    digits = shape[1] or ""
    text = format(abs(scaled), f".{min(len(digits), 15)}f")
    whole, _dot, rest = text.partition(".")
    if digits.rstrip("#") != digits:
        rest = rest.rstrip("0").ljust(len(digits.rstrip("#")), "0")
    if "," in shape[0]:
        whole = _group(whole)
    sign = "-" if scaled < 0 and re.search(r"[1-9]", text) else ""
    return f"{sign}{money}{whole}{',' + rest if rest else ''}{'%' if percent else ''}"


BUILT_IN = {1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%", 14: "d/m/y", 15: "d/m/y", 16: "d/m/y",
            17: "m/y", 18: "h:m", 19: "h:m:s", 20: "h:m", 21: "h:m:s", 22: "d/m/y h:m", 37: "#,##0", 38: "#,##0",
            39: "#,##0.00", 40: "#,##0.00", 41: "#,##0", 42: "#,##0", 43: "#,##0.00", 44: "#,##0.00", 45: "h:m:s", 46: "[h]:m:s", 47: "h:m:s"}


def _looks(package: Package, links: dict) -> list[str]:
    """For each style of the book, how it writes a number."""
    place = next((place for kind, place in links.values() if kind == "styles" and place in package.names), None)
    if place is None:
        return []
    root = package.xml(place)
    own = {attribute(item, "numFmtId"): attribute(item, "formatCode") or ""
           for item in (first(root, "numFmts") if first(root, "numFmts") is not None else ())}
    uses = first(root, "cellXfs")
    return [own.get(attribute(item, "numFmtId")) or BUILT_IN.get(int(attribute(item, "numFmtId") or 0), "General")
            for item in (uses if uses is not None else ())]


def _column(reference: str) -> int:
    number = 0
    for letter in reference:
        if not letter.isalpha():
            break
        number = number * 26 + ord(letter.upper()) - 64
    return number - 1


def _said(element) -> str:
    """Text of a cell, without the reading help some languages add."""
    return "".join(child.text or "" if tag(child) == "t" else
                   "".join(part.text or "" for part in child if tag(part) == "t") if tag(child) == "r" else ""
                   for child in element)


def read_sheet(package: Package, part: int) -> dict:
    main = package.main()
    links = package.links(main)
    book = package.xml(main)
    settings = first(book, "workbookPr")
    start = datetime.datetime(1904, 1, 1) if settings is not None and attribute(settings, "date1904") in ("1", "true") \
        else datetime.datetime(1899, 12, 30)
    listed = first(book, "sheets")
    sheets = [(attribute(item, "name") or "", links.get(relation(item) or "", ("", "")))
              for item in (listed if listed is not None else ()) if attribute(item, "state") in (None, "visible")]
    sheets = [(name, place) for name, (kind, place) in sheets if kind == "worksheet" and place in package.names]
    if not sheets:
        raise Unreadable("broken")
    part = part if part < len(sheets) else 0
    looks = _looks(package, links)
    rows: list[list] = []
    shared: dict[int, list[tuple[int, int]]] = {}
    more = False
    with package.bundle.open(sheets[part][1]) as source:
        waiting = ET.iterparse(source, events=("start", "end"))
        holder = None
        for event, element in waiting:
            name = tag(element)
            if event == "start":
                holder = element if name == "sheetData" else holder
                continue
            if name == "sheetData":
                break
            if name != "row":
                continue
            at = int(attribute(element, "r") or len(rows) + 1) - 1
            cells = children(element, "c")
            if at >= MAX_ROWS:
                more = more or bool(cells)
                break
            # Only what says something counts: a sheet may colour a million empty rows.
            line: list = []
            for cell in cells:
                column = _column(attribute(cell, "r") or "") if attribute(cell, "r") else len(line)
                if column >= MAX_COLUMNS:
                    more = True
                    break
                kind = attribute(cell, "t") or "n"
                value = first(cell, "v")
                text = value.text if value is not None else None
                if kind == "inlineStr":
                    inside = first(cell, "is")
                    shown = _said(inside)[:MAX_CELL] if inside is not None else ""
                elif text is None:
                    continue
                elif kind == "s":
                    shared.setdefault(int(text), []).append((at, column))
                    shown = ""
                elif kind == "b":
                    shown = "VERDADEIRO" if text == "1" else "FALSO"
                elif kind == "n":
                    style = int(attribute(cell, "s") or 0)
                    shown = {"n": show_number(float(text), looks[style] if style < len(looks) else "General", start)}
                else:
                    shown = text[:MAX_CELL]
                line.extend([""] * (column - len(line)))
                line.append(shown)
            if line:
                rows.extend([] for _ in range(at - len(rows)))
                rows.append(line)
            if holder is not None:
                holder.clear()
    place = next((place for kind, place in links.values() if kind == "sharedStrings" and place in package.names), None)
    if shared and place:
        with package.bundle.open(place) as source:
            number, root = 0, None
            for event, element in ET.iterparse(source, events=("start", "end")):
                if event == "start":
                    root = element if root is None else root
                elif tag(element) == "si":
                    for row, column in shared.pop(number, ()):
                        rows[row][column] = _said(element)[:MAX_CELL]
                    number += 1
                    root.clear()
                    if not shared:
                        break
    return {"kind": "sheet", "parts": [name for name, _place in sheets], "part": part, "rows": rows, "more": more}


# PowerPoint

def read_slides(package: Package) -> dict:
    main = package.main()
    links = package.links(main)
    order = first(package.xml(main), "sldIdLst")
    places = [links.get(relation(item) or "", ("", ""))[1] for item in (order if order is not None else ())]
    places = [place for place in places if place in package.names]
    slides = []
    for place in places[:MAX_SLIDES]:
        near = package.links(place)
        title, lines, pictures = "", [], []
        for shape in package.xml(place).iter():
            kind = tag(shape)
            if kind == "blip":
                source = package.picture(near, shape)
                if source:
                    pictures.append(source)
            if kind != "txBody":
                continue
            said = []
            for paragraph in children(shape, "p"):
                text = "".join(part.text or "" if tag(part) == "t" else "\n" if tag(part) == "br" else "" for part in paragraph.iter())
                if text.strip():
                    said.append(text)
            lines.append(said)
        for shape in package.xml(place).iter():
            if tag(shape) == "sp" and any(tag(item) == "ph" and item.get("type") in ("title", "ctrTitle") for item in shape.iter()):
                title = " ".join("".join(part.text or "" for part in shape.iter() if tag(part) == "t").split())
                break
        flat = [line for said in lines for line in said]
        if title and flat and " ".join(flat[0].split()) == title:
            flat = flat[1:]
        slides.append({"title": title, "lines": flat, "images": pictures})
    return {"kind": "slides", "slides": slides, "more": len(places) > MAX_SLIDES}


# LibreOffice

ODF_KINDS = {"text": "text", "spreadsheet": "sheet", "presentation": "slides"}
ODF_MARKS = {"font-weight": "b", "font-style": "i", "text-underline-style": "u", "text-line-through-style": "s"}
ODF_SILENT = ("note", "annotation", "ruby-text", "tracked-changes", "notes")


def odf_kind(package: Package) -> str | None:
    manifest = "META-INF/manifest.xml"
    if manifest in package.names and any(tag(item) == "encryption-data" for item in package.xml(manifest).iter()):
        raise Unreadable("locked")
    if "mimetype" not in package.names:
        return None
    said = package.bytes("mimetype").decode("ascii", "replace").partition("opendocument.")[2]
    if said.partition("-")[0].strip() not in ODF_KINDS:
        raise Unreadable("other")
    return ODF_KINDS[said.partition("-")[0].strip()]


def _odf_styles(package: Package, content) -> dict:
    """(family, name) -> (parent, looks it turns on or off, side)."""
    groups = [first(content, "automatic-styles")]
    if "styles.xml" in package.names:
        groups.append(first(package.xml("styles.xml"), "styles"))
    found = {}
    for style in (style for group in groups if group is not None for style in children(group, "style")):
        looks, side = {}, None
        for item in style:
            if tag(item) == "text-properties":
                looks = {ODF_MARKS[name]: value not in ("normal", "none") for name, value in
                         ((key.rpartition("}")[2], value) for key, value in item.attrib.items()) if name in ODF_MARKS}
            elif tag(item) == "paragraph-properties":
                side = attribute(item, "text-align")
        found[attribute(style, "family"), attribute(style, "name")] = attribute(style, "parent-style-name"), looks, side
    return found


def _odf_style(styles: dict, family: str, name: str | None, look: str = "") -> tuple[str, str | None, bool]:
    """Look, side, and whether it is a title: a style completes itself with its parents."""
    looks, side, title = {}, None, False
    for _step in range(20):
        title = title or name == "Title"
        if (family, name) not in styles:
            break
        name, own, own_side = styles[family, name]
        looks, side = own | looks, side or own_side
    return "".join(letter for letter in "bius" if looks.get(letter, letter in look)), side, title


def _odf_pieces(element, styles: dict, look: str = ""):
    """The text of a paragraph in order, each piece with its look, and what is drawn in it."""
    if element.text:
        yield look, re.sub(r"[ \t\r\n]+", " ", element.text)
    for child in element:
        kind = tag(child)
        if kind == "s":
            yield look, " " * min(int(attribute(child, "c") or 1), 100)
        elif kind in ("tab", "line-break"):
            yield look, "\t" if kind == "tab" else "\n"
        elif ":drawing:" in child.tag:
            yield "drawn", child
        elif kind not in ODF_SILENT:
            yield from _odf_pieces(child, styles, _odf_style(styles, "text", attribute(child, "style-name"), look)[0] if kind == "span" else look)
        if child.tail:
            yield look, re.sub(r"[ \t\r\n]+", " ", child.tail)


def _odf_said(element) -> str:
    return "".join(text for look, text in _odf_pieces(element, {}) if look != "drawn")


def _odf_picture(package: Package, frame) -> str | None:
    """A frame offers the same picture in several formats: the first that can be shown."""
    return next(filter(None, (package.shown(posixpath.normpath(attribute(image, "href") or "")) for image in children(frame, "image"))), None)


def _odf_repeat(element, name: str) -> int:
    return max(1, int(attribute(element, name) or 1))


def _odf_rows(table):
    for item in table:
        if tag(item) == "table-row":
            yield item
        elif tag(item) in ("table-header-rows", "table-rows", "table-row-group"):
            yield from _odf_rows(item)


def _odf_paragraph(element, package: Package, styles: dict, listed: bool) -> list[dict]:
    look, side, title = _odf_style(styles, "paragraph", attribute(element, "style-name"))
    kind = "h1" if title else "li" if listed else "p"
    if tag(element) == "h":
        kind = f"h{min(_odf_repeat(element, 'outline-level'), 4)}"
    runs, drawn = [], []
    # A heading already stands out: only what differs inside it is marked.
    for look, text in _odf_pieces(element, styles, "" if kind[0] == "h" else look):
        if look == "drawn":
            drawn.extend(_odf_blocks([text], package, styles, 200))
        elif runs and runs[-1][0] == look:
            runs[-1][1] += text
        else:
            runs.append([look, text])
    align = {"center": "center", "right": "right", "end": "right"}.get(side or "")
    return [{"kind": kind, "runs": runs, **({"align": align} if align else {})}, *drawn]


def _odf_blocks(parent, package: Package, styles: dict, room: int, listed: bool = False) -> list[dict]:
    found: list[dict] = []
    for element in parent:
        if len(found) >= room:
            break
        kind = tag(element)
        if kind in ("p", "h"):
            found.extend(_odf_paragraph(element, package, styles, listed))
        elif kind == "table":
            rows: list[list] = []
            for row in _odf_rows(element):
                line: list = []
                for cell in row:
                    if tag(cell) in ("table-cell", "covered-table-cell") and len(line) < MAX_COLUMNS:
                        times = min(_odf_repeat(cell, "number-columns-repeated"), MAX_COLUMNS - len(line))
                        line.extend([_odf_blocks(cell, package, styles, 200)] * times)
                rows.extend([line] * min(_odf_repeat(row, "number-rows-repeated"), MAX_ROWS - len(rows)))
                if len(rows) >= MAX_ROWS:
                    break
            found.append({"kind": "table", "rows": rows})
        elif kind == "frame":
            source = _odf_picture(package, element)
            if source:
                found.append({"kind": "image", "src": source})
            for box in children(element, "text-box"):
                found.extend(_odf_blocks(box, package, styles, room - len(found)))
        elif kind not in ODF_SILENT:
            found.extend(_odf_blocks(element, package, styles, room - len(found), listed or kind == "list"))
    return found


def _odf_body(package: Package, kind: str):
    content = package.xml("content.xml")
    body = first(content, "body")
    inside = first(body, kind) if body is not None else None
    if inside is None:
        raise Unreadable("broken")
    return content, inside


def read_odt(package: Package) -> dict:
    content, inside = _odf_body(package, "text")
    blocks = _odf_blocks(inside, package, _odf_styles(package, content), MAX_BLOCKS + 1)
    return {"kind": "text", "blocks": blocks[:MAX_BLOCKS], "more": len(blocks) > MAX_BLOCKS}


def read_odp(package: Package) -> dict:
    pages = children(_odf_body(package, "presentation")[1], "page")
    slides = []
    for page in pages[:MAX_SLIDES]:
        title, lines, pictures = "", [], []
        waiting = [page]
        while waiting:
            element = waiting.pop()
            kind = tag(element)
            if kind in ("p", "h"):
                lines.append(_odf_said(element))
            if kind == "frame":
                source = _odf_picture(package, element)
                if source:
                    pictures.append(source)
                if attribute(element, "class") == "title" and not title:
                    title = " ".join(" ".join(_odf_said(item) for item in element.iter() if tag(item) in ("p", "h")).split())
                    if title:
                        continue
            waiting.extend(item for item in reversed(element) if tag(item) not in ODF_SILENT)
        slides.append({"title": title, "lines": [line for line in lines if line.strip()], "images": pictures})
    return {"kind": "slides", "slides": slides, "more": len(pages) > MAX_SLIDES}


def _odf_cell(cell) -> str | dict:
    """The file keeps each value beside the text it was showing: the text comes first."""
    kind = attribute(cell, "value-type") or "string"
    shown = "\n".join(_odf_said(item) for item in children(cell, "p"))[:MAX_CELL]
    if kind == "boolean" and not shown:
        return "VERDADEIRO" if attribute(cell, "boolean-value") == "true" else "FALSO"
    if kind in ("string", "boolean"):
        return shown or (attribute(cell, "string-value") or "")[:MAX_CELL]
    if not shown and kind == "date":
        day, _t, hour = (attribute(cell, "date-value") or "")[:16].partition("T")
        shown = " ".join(filter(None, ("/".join(reversed(day.split("-"))), hour)))
    elif not shown and kind == "time":
        shown = ":".join(re.findall(r"\d+", attribute(cell, "time-value") or "")[:3])
    elif not shown and attribute(cell, "value"):
        look = {"percentage": "0.00%", "currency": "#,##0.00"}.get(kind, "General")
        shown = show_number(float(attribute(cell, "value")), look, datetime.datetime.min)
    return {"n": shown} if shown else ""


def _odf_line(row) -> tuple[list, bool]:
    """The cells of a row, and whether it goes on. Empty ones may be said to repeat for thousands of columns."""
    line, column, wider = [], 0, False
    for cell in row:
        if tag(cell) not in ("table-cell", "covered-table-cell"):
            continue
        times, shown = _odf_repeat(cell, "number-columns-repeated"), _odf_cell(cell)
        if shown and column < MAX_COLUMNS:
            line.extend([""] * (column - len(line)))
            line.extend([shown] * min(times, MAX_COLUMNS - column))
        column += times
        wider = wider or (bool(shown) and column > MAX_COLUMNS)
    return line, wider


def read_ods(package: Package, part: int) -> dict:
    parts: list[str] = []
    rows: list[list] = []
    hidden, above = set(), []
    chosen = more = False
    at = 0
    with package.bundle.open("content.xml") as source:
        for event, element in ET.iterparse(source, events=("start", "end")):
            kind = tag(element)
            if event == "start":
                if kind == "table" and tag(above[-1]) == "spreadsheet":
                    seen = attribute(element, "style-name") not in hidden
                    chosen = seen and len(parts) == part
                    if seen:
                        parts.append(attribute(element, "name") or "")
                above.append(element)
                continue
            above.pop()
            if kind == "style" and any(attribute(item, "display") == "false" for item in children(element, "table-properties")):
                hidden.add(attribute(element, "name"))
            # A table drawn inside a cell has rows too, and they are not the sheet's.
            if kind != "table-row" or any(tag(item) == "table-row" for item in above):
                continue
            if chosen:
                line, wider = _odf_line(element)
                times = _odf_repeat(element, "number-rows-repeated")
                if line and at < MAX_ROWS:
                    rows.extend([] for _ in range(at - len(rows)))
                    rows.extend([line] * min(times, MAX_ROWS - at))
                at += times
                more = more or wider or (bool(line) and at > MAX_ROWS)
            above[-1].clear()
    if not parts:
        raise Unreadable("broken")
    if part >= len(parts):
        return read_ods(package, 0)
    return {"kind": "sheet", "parts": parts, "part": part, "rows": rows, "more": more}


# Office 97-2003

COMPOUND = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _table(data: bytes) -> array.array:
    numbers = array.array("I", data)
    if sys.byteorder == "big":
        numbers.byteswap()
    return numbers


class Compound:
    """The old container: a small disk inside a file, whose tables say where each piece goes on.

    No chain is followed for longer than its table, so one that bites its tail ends.
    """

    def __init__(self, handle) -> None:
        self.handle = handle
        size = handle.seek(0, os.SEEK_END)
        handle.seek(0)
        head = handle.read(512)
        self.shift = struct.unpack_from("<H", head, 30)[0]
        if self.shift not in (9, 12):
            raise Unreadable("broken")
        total, each = size >> self.shift, 1 << self.shift - 2
        needed = total // each + 1
        folder, _signature, _cutoff, small, _count, following = struct.unpack_from("<6I", head, 48)
        places = list(struct.unpack_from("<109I", head, 76))
        while following < total and len(places) < needed:
            *listed, following = struct.unpack(f"<{each}I", self.sectors([following]))
            places.extend(listed)
        self.next = _table(b"".join(self.sectors([place]) for place in places[:needed] if place < total))
        self.small_next = _table(self.sectors(self.chain(self.next, small, MAX_INDEX >> self.shift)))
        entries = self.sectors(self.chain(self.next, folder, MAX_INDEX >> self.shift))
        self.streams: dict[str, tuple[int, int]] = {}
        # Only the top folder: a document may carry others inside, with the same names.
        waiting, seen = [struct.unpack_from("<I", entries, 76)[0]], set()
        while waiting:
            at = waiting.pop()
            if at in seen or at >= len(entries) // 128:
                continue
            seen.add(at)
            length, kind, left, right = struct.unpack_from("<HBx2I", entries, at * 128 + 64)
            waiting += left, right
            if kind == 2:
                name = entries[at * 128:at * 128 + max(0, min(length, 64) - 2)].decode("utf-16-le", "replace")
                self.streams[name.lower()] = self.place(entries, at)
        start, size = self.place(entries, 0)
        self.small = self.sectors(self.chain(self.next, start, self.count(size, 1 << self.shift)))

    @staticmethod
    def place(entries: bytes, at: int) -> tuple[int, int]:
        return struct.unpack_from("<2I", entries, at * 128 + 116)

    @staticmethod
    def count(size: int, each: int) -> int:
        if size > MAX_STREAM:
            raise Unreadable("big")
        return (size + each - 1) // each

    @staticmethod
    def chain(table, at: int, count: int) -> list[int]:
        found: list[int] = []
        while at < len(table) and len(found) < min(count, len(table)):
            found.append(at)
            at = table[at]
        return found

    def sectors(self, numbers: list[int]) -> bytes:
        found, start = [], 0
        for at in range(1, len(numbers) + 1):
            if at == len(numbers) or numbers[at] != numbers[at - 1] + 1:
                self.handle.seek(numbers[start] + 1 << self.shift)
                found.append(self.handle.read(at - start << self.shift))
                start = at
        return b"".join(found)

    def stream(self, name: str) -> bytes:
        start, size = self.streams[name]
        if size < 4096:
            data = b"".join(self.small[at * 64:at * 64 + 64] for at in self.chain(self.small_next, start, self.count(size, 64)))
        else:
            data = self.sectors(self.chain(self.next, start, self.count(size, 1 << self.shift)))
        if len(data) < size:
            raise Unreadable("broken")
        return data[:size]


def read_compound(compound: Compound, part: int) -> dict:
    names = compound.streams
    if "encryptedpackage" in names:
        raise Unreadable("locked")
    if "workbook" in names:
        return read_xls(compound.stream("workbook"), part)
    if "worddocument" in names:
        return read_doc(compound)
    raise Unreadable("old" if "powerpoint document" in names else "other")


# Excel 97-2003

XLS_ERRORS = {0: "#NULL!", 7: "#DIV/0!", 15: "#VALUE!", 23: "#REF!", 29: "#NAME?", 36: "#NUM!", 42: "#N/A"}


def _records(data: bytes, at: int = 0):
    while at + 4 <= len(data):
        kind, size = struct.unpack_from("<HH", data, at)
        yield kind, data[at + 4:at + 4 + size]
        at += 4 + size


def _letters(data: bytes, wide: int) -> str:
    return data.decode("utf-16-le", "replace") if wide else data.decode("latin-1")


def _xls_text(data: bytes, at: int, size: int = 2) -> str:
    count, flags = int.from_bytes(data[at:at + size], "little"), data[at + size]
    at += size + 1 + (2 if flags & 8 else 0) + (4 if flags & 4 else 0)
    return _letters(data[at:at + (count << (flags & 1))], flags & 1)


def _xls_shared(parts: list[bytes]):
    """The texts of the book. One may go on in the next record, which says again how wide its letters are."""
    turn, at = 0, 8
    for _text in range(struct.unpack_from("<I", parts[0], 4)[0]):
        while turn < len(parts) and at >= len(parts[turn]):
            at -= len(parts[turn])
            turn += 1
        if turn == len(parts):
            return
        count, flags = struct.unpack_from("<HB", parts[turn], at)
        at += 3
        after = 0
        if flags & 8:
            after += struct.unpack_from("<H", parts[turn], at)[0] * 4
            at += 2
        if flags & 4:
            after += struct.unpack_from("<I", parts[turn], at)[0]
            at += 4
        text = ""
        while True:
            wide = flags & 1
            piece = parts[turn][at:at + (count << wide)]
            text += _letters(piece, wide)
            at += len(piece)
            count -= len(piece) >> wide
            if count <= 0:
                break
            turn += 1
            flags, at = parts[turn][0], 1
        yield text
        at += after


def _xls_short(raw: int) -> float:
    """A number squeezed in 30 bits: a whole one, or the start of a common one."""
    value = float((raw ^ 0x80000000) - 0x80000000 >> 2) if raw & 2 else struct.unpack("<d", struct.pack("<Q", (raw & 0xFFFFFFFC) << 32))[0]
    return value / 100 if raw & 1 else value


def read_xls(book: bytes, part: int) -> dict:
    kind, version = struct.unpack_from("<H2xH", book)
    if kind != 0x809:
        raise Unreadable("broken")
    if version != 0x600:
        raise Unreadable("other")
    start = datetime.datetime(1899, 12, 30)
    formats: dict[int, str] = {}
    looks: list[int] = []
    sheets: list[tuple[str, int]] = []
    texts: list[bytes] = []
    before = 0
    for kind, body in _records(book):
        if kind == 0x3C and before == 0xFC:
            texts.append(body)
            continue
        before = kind
        if kind == 0x0A:
            break
        if kind == 0x2F:
            raise Unreadable("locked")
        if kind == 0x22 and body[:1] == b"\1":
            start = datetime.datetime(1904, 1, 1)
        elif kind == 0x41E:
            formats[struct.unpack_from("<H", body)[0]] = _xls_text(body, 2)[:255]
        elif kind == 0xE0:
            looks.append(struct.unpack_from("<H", body, 2)[0])
        elif kind == 0x85 and body[4] & 3 == 0 and body[5] == 0:
            sheets.append((_xls_text(body, 6, 1), struct.unpack_from("<I", body)[0]))
        elif kind == 0xFC:
            texts = [body]
    if not sheets:
        raise Unreadable("broken")
    part = part if part < len(sheets) else 0
    cells: dict[int, dict] = {}
    shared: dict[int, list[tuple[int, int]]] = {}
    more = False

    def number(style: int, value: float) -> dict:
        look = looks[style] if style < len(looks) else 0
        return {"n": show_number(value, formats.get(look) or BUILT_IN.get(look, "General"), start)}

    def put(row: int, column: int, shown) -> None:
        nonlocal more
        if column < MAX_COLUMNS:
            cells.setdefault(row, {})[column] = shown
        else:
            more = True

    if book[sheets[part][1]:sheets[part][1] + 2] != b"\x09\x08":
        raise Unreadable("broken")
    depth, formula = 0, None
    for kind, body in _records(book, sheets[part][1]):
        # A chart on the sheet is a whole sheet of its own in the middle of the records.
        depth += (kind == 0x809) - (kind == 0x0A)
        if depth < 1:
            break
        if depth > 1:
            continue
        if kind == 0x207 and formula:
            put(*formula, _xls_text(body, 0)[:MAX_CELL])
            formula = None
        if kind not in (0x06, 0xBD, 0xD6, 0xFD, 0x203, 0x204, 0x205, 0x27E):
            continue
        row, column, style = struct.unpack_from("<3H", body)
        if row >= MAX_ROWS:
            more = True
            break
        if kind == 0x27E:
            put(row, column, number(style, _xls_short(struct.unpack_from("<I", body, 6)[0])))
        elif kind == 0xBD:
            for step, (style, raw) in enumerate(struct.iter_unpack("<HI", body[4:4 + (len(body) - 6) // 6 * 6])):
                put(row, column + step, number(style, _xls_short(raw)))
        elif kind == 0xFD:
            put(row, column, "")
            if column < MAX_COLUMNS:
                shared.setdefault(struct.unpack_from("<I", body, 6)[0], []).append((row, column))
        elif kind in (0x204, 0xD6):
            put(row, column, _xls_text(body, 6)[:MAX_CELL])
        elif kind == 0x205 or (kind == 0x06 and body[12:14] == b"\xff\xff"):
            # What a formula gave, when it is not a number: 0 a text that comes next, 1 yes or no, 2 an error.
            given, value = (body[7] + 1, body[6]) if kind == 0x205 else (body[6], body[8])
            formula = (row, column) if given == 0 else None
            if given in (1, 2):
                put(row, column, XLS_ERRORS.get(value, "#N/A") if given == 2 else "VERDADEIRO" if value else "FALSO")
        else:
            put(row, column, number(style, struct.unpack_from("<d", body, 6)[0]))
    if shared and texts:
        for at, text in enumerate(_xls_shared(texts)):
            for row, column in shared.pop(at, ()):
                cells[row][column] = text[:MAX_CELL]
            if not shared:
                break
    rows: list[list] = [[] for _ in range(max(cells, default=-1) + 1)]
    for row, line in cells.items():
        rows[row] = [line.get(column, "") for column in range(max(line) + 1)]
    return {"kind": "sheet", "parts": [name for name, _at in sheets], "part": part, "rows": rows, "more": more}


# Word 97-2003

DOC_LETTERS = {**dict.fromkeys(range(32)), 9: "\t", 11: "\n", 14: "\n", 30: "-"}
IN_TABLE, ROW_END, INNER_ROW_END, IN_LIST, SIDE, OLD_SIDE, ELSEWHERE = 0x2416, 0x2417, 0x244C, 0x460B, 0x2461, 0x2403, (0x6645, 0x6646)


def _doc_properties(data: bytes) -> dict[int, int]:
    """What a paragraph says of itself: property -> value, for the ones with a short value."""
    found, at = {}, 0
    while at + 3 <= len(data):
        code = struct.unpack_from("<H", data, at)[0]
        size = (1, 1, 2, 4, 2, 2, 0, 3)[code >> 13]
        at += 2
        if size:
            found[code] = int.from_bytes(data[at:at + size], "little")
        else:
            # The drawing of a table row is the only one whose length takes two bytes.
            size = int.from_bytes(data[at:at + 2], "little") + 1 if code == 0xD608 else data[at] + 1
        at += size
    return found


def _doc_paragraphs(word: bytes, table: bytes) -> tuple[list[int], list[tuple[int, dict]]]:
    """Where each paragraph starts in the file, and beside it its style and properties."""
    start, size = struct.unpack_from("<2I", word, 0x102)
    count = max(0, min(size, len(table) - start) - 4) // 8
    found = {}
    for page in set(struct.unpack_from(f"<{count}I", table, start + 4 * (count + 1)) if count else ()):
        page = word[(page & 0x3FFFFF) * 512:][:512]
        runs = page[511] if len(page) == 512 else 0
        for at in range(min(runs, 29)):
            place = page[4 * (runs + 1) + 13 * at] * 2
            if not place:
                continue
            length = page[place] * 2 - 1
            if length < 0:
                place += 1
                length = page[place] * 2
            said = page[place + 1:place + 1 + length]
            found[struct.unpack_from("<I", page, 4 * at)[0]] = int.from_bytes(said[:2], "little"), _doc_properties(said[2:])
    starts = sorted(found)
    return starts, [found[at] for at in starts]


def _doc_pieces(word: bytes, table: bytes):
    """The text up to each mark, and where in the file the mark is. The edits left it in pieces."""
    left = min(struct.unpack_from("<I", word, 0x4C)[0], MAX_LETTERS)
    at, size = struct.unpack_from("<2I", word, 0x1A2)
    while table[at] == 1:
        at += 3 + struct.unpack_from("<H", table, at + 1)[0]
    if table[at] != 2:
        raise Unreadable("broken")
    count = (min(struct.unpack_from("<I", table, at + 1)[0], len(table) - at - 5) - 4) // 12
    marks = struct.unpack_from(f"<{count + 1}I", table, at + 5)
    for turn in range(count):
        length = min(marks[turn + 1] - marks[turn], left)
        if length <= 0:
            continue
        left -= length
        place = struct.unpack_from("<I", table, at + 5 + 4 * (count + 1) + 8 * turn + 2)[0]
        wide = not place & 0x40000000
        place = place & 0x3FFFFFFF if wide else (place & 0x3FFFFFFF) // 2
        data = word[place:place + (length << wide)]
        for found in re.finditer(r"[^\x07\x0c\r\x13-\x15]*[\x07\x0c\r\x13-\x15]?", data.decode("utf-16-le" if wide else "cp1252", "replace")):
            text = found[0]
            place += len(text.encode("utf-16-le", "surrogatepass")) if wide else len(text)
            yield text, place - 1 - wide


def read_doc(compound: Compound) -> dict:
    word = compound.stream("worddocument")
    mark, version, flags = struct.unpack_from("<2H6xH", word)
    if mark != 0xA5EC or version < 0xC1:
        raise Unreadable("other" if mark in (0xA5DC, 0xA5EC) else "broken")
    if flags & 0x100:
        raise Unreadable("locked")
    table = compound.stream("1table" if flags & 0x200 else "0table")
    starts, properties = _doc_paragraphs(word, table)
    blocks: list[dict] = []
    rows: list[list] = []
    row: list[list] = []
    cell: list[dict] = []
    fields: list[bool] = []
    said, recipes = "", 0

    def end_table() -> None:
        nonlocal rows, row, cell
        if cell:
            row.append(cell)
        if row:
            rows.append(row)
        if rows:
            blocks.append({"kind": "table", "rows": rows[:MAX_ROWS]})
        rows, row, cell = [], [], []

    for part, place in _doc_pieces(word, table):
        end = part[-1:]
        # A field is its recipe, then a mark, then what it gave: only the last is read.
        if not recipes:
            said += part.translate(DOC_LETTERS)
        if end == "\x13":
            fields.append(True)
            recipes += 1
        elif end in ("\x14", "\x15") and fields:
            recipes -= fields.pop()
            if end == "\x14":
                fields.append(False)
        if end not in ("\x07", "\x0c", "\r") or recipes:
            continue
        at = bisect.bisect_right(starts, place) - 1
        style, own = properties[at] if at >= 0 else (0, {})
        if end == "\x07" and (own.get(ROW_END) or any(code in own for code in ELSEWHERE)):
            rows.append(row)
            row, cell, said = [], [], ""
            continue
        if own.get(INNER_ROW_END):
            said = ""
            continue
        side = {1: "center", 2: "right"}.get(own.get(SIDE, own.get(OLD_SIDE)))
        kind = f"h{min(style, 4)}" if 1 <= style <= 9 else "li" if own.get(IN_LIST) else "p"
        block = {"kind": kind, "runs": [["", said]] if said else [], **({"align": side} if side else {})}
        said = ""
        if end == "\x07":
            row.append([*cell, block])
            cell = []
            if len(row) >= MAX_COLUMNS:
                rows.append(row)
                row = []
        elif own.get(IN_TABLE):
            cell.append(block)
        else:
            end_table()
            blocks.append(block)
        if len(blocks) > MAX_BLOCKS:
            break
    end_table()
    if said.strip():
        blocks.append({"kind": "p", "runs": [["", said]]})
    return {"kind": "text", "blocks": blocks[:MAX_BLOCKS],
            "more": len(blocks) > MAX_BLOCKS or struct.unpack_from("<I", word, 0x4C)[0] > MAX_LETTERS}


# .zip

def read_archive(bundle: zipfile.ZipFile) -> dict:
    files = [info for info in bundle.infolist() if not info.is_dir()]
    return {"kind": "archive", "count": len(files), "size": sum(info.file_size for info in files),
            "locked": any(info.flag_bits & 1 for info in files), "more": len(files) > MAX_ENTRIES,
            "entries": [{"name": entry_name(info), "size": info.file_size} for info in files[:MAX_ENTRIES]]}


def read_package(package: Package, kind: str, part: int) -> dict:
    """What is inside decides the reader: people rename files."""
    if "content.xml" in package.names:
        kind = odf_kind(package) or kind
        return read_odt(package) if kind == "text" else read_odp(package) if kind == "slides" else read_ods(package, part)
    kind = {"word": "text", "xl": "sheet", "ppt": "slides"}.get(package.main().partition("/")[0], kind)
    return read_text(package) if kind == "text" else read_slides(package) if kind == "slides" else read_sheet(package, part)


def is_other(head: bytes) -> bool:
    """A web page, an RTF, a PDF or plain text that carries the name of an Office file."""
    return head.startswith((b"{\\rtf", b"%PDF", b"\xff\xfe", b"\xfe\xff")) or head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<") \
        or (b"\n" in head and not re.search(rb"[\x00-\x08\x0e-\x1f]", head))


def describe(handle, ending: str, part: int = 0) -> dict:
    kind = KINDS[ending]
    try:
        handle.seek(0)
        head = handle.read(512)
        if kind != "archive" and head.startswith(COMPOUND):
            return read_compound(Compound(handle), part)
        if kind != "archive" and is_other(head):
            raise Unreadable("other")
        with open_zip(handle) as bundle:
            return read_archive(bundle) if kind == "archive" else read_package(Package(bundle), kind, part)
    except MemoryError:
        raise Unreadable("big") from None
    except (ET.ParseError, zipfile.BadZipFile, zlib.error, struct.error, NotImplementedError, RuntimeError, LookupError, ValueError,
            OverflowError, EOFError, OSError):
        raise Unreadable("broken") from None


def main(arguments: list[str]) -> int:
    """The other process: the file is its input and the description its output."""
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_SECONDS, MAX_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        text = json.dumps(describe(sys.stdin.buffer, arguments[0], int(arguments[1])), separators=(",", ":"))
    except Unreadable as error:
        text = json.dumps({"reason": str(error)}, separators=(",", ":"))
    except (MemoryError, RecursionError):
        text = ""
    sys.stdout.write(text if 0 < len(text) <= MAX_ANSWER else '{"reason":"big"}')
    return 0


class Reader:
    """Asks the other process, one file at a time."""

    def __init__(self, python: str = sys.executable) -> None:
        import threading
        self.python = python
        self.program = Path(__file__).read_text(encoding="utf-8")
        self.turn = threading.Lock()

    def read(self, descriptor: int, ending: str, part: int) -> bytes:
        import subprocess
        if os.fstat(descriptor).st_size > MAX_FILE:
            raise Unreadable("big")
        if not self.turn.acquire(timeout=MAX_SECONDS):
            raise Unreadable("busy")
        nobody = {"user": 65534, "group": 65534, "extra_groups": []} if os.geteuid() == 0 else {}
        try:
            done = subprocess.run(
                [self.python, "-I", "-S", "-c", self.program, ending, str(part)], stdin=descriptor, capture_output=True,
                timeout=MAX_SECONDS, cwd="/", env={"LANG": "C.UTF-8", "PYTHONUTF8": "1"}, **nobody)
        except subprocess.TimeoutExpired:
            raise Unreadable("slow") from None
        finally:
            self.turn.release()
        if done.returncode != 0 or len(done.stdout) > MAX_ANSWER:
            raise Unreadable("slow" if done.returncode < 0 else "big")
        if done.stdout.startswith(b'{"reason":'):
            raise Unreadable(json.loads(done.stdout)["reason"])
        return done.stdout


def requested(target: str) -> tuple[str, int]:
    from urllib.parse import parse_qs, urlsplit
    query = parse_qs(urlsplit(target).query, keep_blank_values=True, strict_parsing=True)
    if not {"path"} <= set(query) <= {"path", "part"} or any(len(value) != 1 for value in query.values()):
        raise ValueError("a document request has one path")
    part = query.get("part", ["0"])[0]
    if not re.fullmatch(r"[0-9]{1,4}", part):
        raise ValueError("invalid part")
    return query["path"][0], int(part)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
