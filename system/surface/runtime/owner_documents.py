#!/usr/bin/env python3
"""Shows Word, Excel and PowerPoint files, and what is inside a .zip.

Nothing is changed: the file is read and its text, tables and pictures are
described as plain data. Files like these come from strangers, so the reading
happens in another process that has no privilege, gets the open file and
nothing else, and is stopped when it takes too much memory or time.

The same text runs on both sides: imported by the host, and as the program of
that other process. It must stay on the standard library alone.
"""
from __future__ import annotations

import base64
import datetime
import json
import os
import posixpath
import re
import stat
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

PATH = "/__ordax/native/document"
KINDS = {".docx": "text", ".docm": "text", ".xlsx": "sheet", ".xlsm": "sheet",
         ".pptx": "slides", ".pptm": "slides", ".zip": "archive"}
OLD = (".doc", ".xls", ".ppt")
MIB = 1024 * 1024
MAX_FILE = 1024 * MIB
MAX_MEMORY = 512 * MIB
MAX_SECONDS = 40
MAX_PART = 24 * MIB
MAX_INDEX = 16 * MIB
MAX_ANSWER = 24 * MIB
MAX_ROWS, MAX_COLUMNS, MAX_CELL = 2000, 100, 2000
MAX_BLOCKS, MAX_ENTRIES, MAX_SLIDES = 5000, 3000, 300
MAX_PICTURE, MAX_PICTURES = 4 * MIB, 12 * MIB
PICTURES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
# Office writes the same tags under two families of names: only the tag counts.
RELATION = ("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}",
            "{http://purl.oclc.org/ooxml/officeDocument/relationships}")


class Unreadable(Exception):
    """The reason is one of: old, locked, broken, big, slow, busy."""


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
        _kind, place = links.get(relation(element, "embed") or "", ("", ""))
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


# .zip

def read_archive(bundle: zipfile.ZipFile) -> dict:
    files = [info for info in bundle.infolist() if not info.is_dir()]
    return {"kind": "archive", "count": len(files), "size": sum(info.file_size for info in files),
            "locked": any(info.flag_bits & 1 for info in files), "more": len(files) > MAX_ENTRIES,
            "entries": [{"name": entry_name(info), "size": info.file_size} for info in files[:MAX_ENTRIES]]}


def describe(handle, ending: str, part: int = 0) -> dict:
    if ending in OLD:
        raise Unreadable("old")
    kind = KINDS[ending]
    with open_zip(handle) as bundle:
        try:
            if kind == "archive":
                return read_archive(bundle)
            package = Package(bundle)
            return read_text(package) if kind == "text" else read_slides(package) if kind == "slides" else read_sheet(package, part)
        except Unreadable:
            raise
        except MemoryError:
            raise Unreadable("big") from None
        except (ET.ParseError, zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, KeyError, ValueError,
                IndexError, EOFError, OSError):
            raise Unreadable("broken") from None


def main(arguments: list[str]) -> int:
    """The other process: the file is its input and the description its output."""
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_SECONDS, MAX_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        answer = describe(sys.stdin.buffer, arguments[0], int(arguments[1]))
    except Unreadable as error:
        answer = {"reason": str(error)}
    except (MemoryError, RecursionError):
        answer = {"reason": "big"}
    sys.stdout.write(json.dumps(answer, separators=(",", ":")))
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
