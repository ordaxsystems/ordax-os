"""What a Windows program is, which ones are installed in the Windows disk and
which files each one opens.

Installers say where a program is with shortcuts (.lnk) in the Start Menu and on
the Desktop. They are read here without Wine. Untrusted programs wrote them and
everything around them, and the desktop reads them as root: no link of the disk
is ever followed, every size is checked, and a shortcut counts only when it leads
to a real program inside C:.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import struct
from typing import Iterator, NamedTuple

DISK = ["windows", "drive_c"]  # C:, below the home of the Windows programs
MENU = ["Microsoft", "Windows", "Start Menu"]
MOST_ENTRIES = 5000
MOST_PROGRAMS = 200
DEEPEST = 12
MOST_BYTES = 256 << 10  # of one shortcut; real ones have a few KB
LONGEST_PATH = 1024
FOLDER = os.O_RDONLY | os.O_DIRECTORY
FILE = os.O_RDONLY | os.O_NONBLOCK  # a pipe left there must not hold the desktop
LINK_START = bytes.fromhex("4c000000 0114020000000000c000000000000046")
HAS_ID_LIST, HAS_PLACE, HAS_NAME, HAS_RELATIVE, HAS_FOLDER, HAS_ARGUMENTS = (1 << bit for bit in range(6))
UNICODE = 1 << 7
ANSI = "cp1252"  # what Wine writes with Portuguese
_MACHINES = {0x014C: "32", 0x8664: "64"}
_REMOVES = re.compile(r"unins|desinstal", re.IGNORECASE)
# The registry, as Wine keeps it: text, with the kinds of file under Classes.
REGISTRIES = ("system.reg", "user.reg")  # the second one is the person's and wins
MOST_REGISTRY = 64 << 20
_CLASS = re.compile(r"\[Software\\\\Classes\\\\(.+?)\]")
# Where newer programs say it, instead of taking the ending for themselves.
_OFFERED = re.compile(r"\[Software\\\\.+\\\\Capabilities\\\\FileAssociations\]", re.IGNORECASE)
_OFFER = re.compile(r'"(\.[^"\\]+)"="([^"]+)"')
_OPEN = "\\shell\\open\\command"
_ESCAPE = re.compile(r"\\(x[0-9a-f]{1,4}|.)")
_ENDING = re.compile(r"\.[a-z0-9_-]{1,16}")
# Opening one of these is running it: never as a document.
_RUNS = {".exe", ".msi", ".com", ".bat", ".cmd", ".scr", ".pif", ".lnk", ".url", ".reg", ".js", ".jse", ".vbs", ".vbe", ".wsf", ".hta",
         ".cpl", ".dll", ".inf", ".ps1", ".jar"}
_PIECES = re.compile(r'\\*"|\\+|[ \t]+|[^\\" \t]+')


class Refused(Exception):
    """The reason, in words for the owner."""


class Program(NamedTuple):
    id: str
    name: str
    target: str  # C:\..., spelled as on the disk
    arguments: tuple[str, ...]
    removes: bool  # takes a program away instead of opening it


def _open_file(path: str, _flags: int) -> int:
    """Whoever shares the folder can change what has this name after it was found."""
    file = os.open(path, FILE | os.O_NOFOLLOW | os.O_CLOEXEC)
    if not stat.S_ISREG(os.fstat(file).st_mode):
        os.close(file)
        raise Refused("Este arquivo mudou enquanto o OrdaX o abria. Tente de novo.")
    return file


def check_program(path: Path | int) -> str:
    """ "32" or "64"; the content decides, never the name."""
    with open(path, "rb", opener=_open_file) as handle:
        start = handle.read(64)
        if len(start) < 64 or start[:2] != b"MZ":
            raise Refused("Este arquivo não é um programa do Windows, apesar do nome.")
        handle.seek(struct.unpack_from("<I", start, 60)[0])
        header = handle.read(24)
    if len(header) < 24 or header[:4] != b"PE\0\0":
        raise Refused("Este programa é antigo demais (MS-DOS ou Windows 3) ou está incompleto.")
    machine, flags = struct.unpack_from("<H", header, 4)[0], struct.unpack_from("<H", header, 22)[0]
    if machine not in _MACHINES:
        raise Refused("Este programa foi feito para outro tipo de processador.")
    if flags & 0x2000 or not flags & 0x0002:
        raise Refused("Este arquivo é uma parte de um programa, não o programa.")
    return _MACHINES[machine]


def check_installer(path: Path) -> None:
    """A .msi is an OLE2 file, like the old Office documents."""
    with open(path, "rb", opener=_open_file) as handle:
        if handle.read(8) != bytes.fromhex("d0cf11e0a1b11ae1"):
            raise Refused("Este arquivo não é um instalador do Windows, apesar do nome.")


def _piece(data: bytes, at: int, size: int) -> bytes:
    if at + size > len(data):
        raise ValueError("the shortcut is cut short")
    return data[at:at + size]


def _number(data: bytes, at: int, size: int = 4) -> int:
    return int.from_bytes(_piece(data, at, size), "little")


def _text(data: bytes, at: int, wide: bool) -> str:
    """A path, up to the zero that ends it."""
    step = 2 if wide else 1
    for end in range(at, min(at + LONGEST_PATH * step, len(data) - step + 1), step):
        if not any(data[end:end + step]):
            return data[at:end].decode("utf-16-le" if wide else ANSI)
    raise ValueError("a path of the shortcut has no end")


def _place(info: bytes) -> str:
    """The path of the target, in two parts that Windows joins."""
    if not _number(info, 8) & 1:
        raise ValueError("the shortcut leads to another computer")
    wide = _number(info, 4) >= 0x24
    base, rest = (0x1C, 0x20) if wide else (0x10, 0x18)
    return _text(info, _number(info, base), wide) + _text(info, _number(info, rest), wide)


def read_shortcut(data: bytes) -> tuple[str, str]:
    """The target and the arguments of a .lnk (Microsoft's MS-SHLLINK); ValueError when it is not whole."""
    if _piece(data, 0, 76)[:20] != LINK_START:
        raise ValueError("this is not a shortcut")
    flags, at = _number(data, 20), 76
    if not flags & HAS_PLACE:
        raise ValueError("the shortcut does not lead to a file")
    if flags & HAS_ID_LIST:
        at += 2 + _number(data, at, 2)
    size = _number(data, at)
    target = _place(_piece(data, at, size))
    at += size
    width, coding = (2, "utf-16-le") if flags & UNICODE else (1, ANSI)
    for present in (HAS_NAME, HAS_RELATIVE, HAS_FOLDER, HAS_ARGUMENTS):
        text = ""
        if flags & present:
            size = _number(data, at, 2) * width
            text = _piece(data, at + 2, size).decode(coding)
            at += 2 + size
    return target, text.partition("\0")[0]


def split_arguments(line: str) -> tuple[str, ...]:
    """As Windows does it: quotes keep spaces, and a backslash only counts before a quote."""
    found: list[str] = []
    word, quoted = None, False
    for piece in _PIECES.findall(line):
        if piece[0] in " \t" and not quoted:
            if word is not None:
                found.append(word)
            word = None
        elif piece[-1] == '"':
            slashes = len(piece) - 1
            word = (word or "") + "\\" * (slashes // 2)
            if slashes % 2:
                word += '"'
            else:
                quoted = not quoted
        else:
            word = (word or "") + piece
    return tuple(found if word is None else [*found, word])


def _spelled(folder: int, name: str) -> str:
    """The name as it is on the disk: Windows does not tell capitals apart."""
    try:
        os.stat(name, dir_fd=folder, follow_symlinks=False)
        return name
    except FileNotFoundError:
        with os.scandir(folder) as entries:
            for _count, entry in zip(range(MOST_ENTRIES), entries):
                if entry.name.lower() == name.lower():
                    return entry.name
        raise


def _reach(top: int, names: list[str], kind: int) -> tuple[int, list[str]]:
    """Opens what is below top, one step at a time: a link in the way ends it."""
    at, real = os.dup(top), []
    try:
        for step, name in enumerate(names, 1):
            real.append(_spelled(at, name))
            inner = os.open(real[-1], (kind if step == len(names) else FOLDER) | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=at)
            os.close(at)
            at = inner
        return at, real
    except BaseException:
        os.close(at)
        raise


def _shortcuts(top: int, start: list[str], deep: bool) -> Iterator[list[str]]:
    waiting, seen = [start], 0
    while waiting:
        names = waiting.pop()
        try:
            folder, names = _reach(top, names, FOLDER)
        except OSError:
            continue
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    seen += 1
                    if seen > MOST_ENTRIES:
                        return
                    if entry.name.lower().endswith(".lnk"):
                        yield [*names, entry.name]
                    # What starts with Windows is there a second time.
                    elif deep and len(names) < DEEPEST and entry.name.lower() != "startup" \
                            and entry.is_dir(follow_symlinks=False):
                        waiting.append([*names, entry.name])
        finally:
            os.close(folder)


def _program(disk: int, top: int, names: list[str]) -> Program:
    """ValueError, OSError or Refused when the shortcut does not lead to a program in C:."""
    link, _names = _reach(top, names, FILE)
    with open(link, "rb") as handle:
        about = os.fstat(link)
        if not stat.S_ISREG(about.st_mode) or about.st_size > MOST_BYTES:
            raise ValueError("this is not a shortcut")
        target, line = read_shortcut(handle.read(MOST_BYTES))
    drive, *steps = re.split(r"[\\/]+", target)
    if drive.lower() != "c:" or not steps or {".", "..", ""} & set(steps) or "\0" in target:
        raise ValueError("the shortcut does not lead to a file of C:")
    # Only programs: no manuals, pages of the web or tools of Windows itself.
    if not steps[-1].lower().endswith(".exe") or steps[0].lower() == "windows":
        raise ValueError("the shortcut does not lead to a program")
    program, steps = _reach(disk, steps, FILE)
    if not stat.S_ISREG(os.fstat(program).st_mode):
        os.close(program)
        raise ValueError("the shortcut does not lead to a file")
    check_program(program)
    name = "".join(letter for letter in names[-1][:-4] if letter.isprintable()).strip() or steps[-1][:-4]
    return Program("/".join(names), name, "\\".join(["C:", *steps]), split_arguments(line),
                   bool(_REMOVES.search(name) or _REMOVES.search(steps[-1])))


def installed(home: Path, shared: Path) -> list[Program]:
    """The programs in C:, by name. In the room the owner's Desktop is the shared folder."""
    opened: list[int] = []
    found: dict[tuple, Program] = {}
    try:
        opened.append(os.open(home, FOLDER | os.O_NOFOLLOW | os.O_CLOEXEC))
        opened.append(_reach(opened[0], DISK, FOLDER)[0])
        disk = opened[1]
        users, _names = _reach(disk, ["users"], FOLDER)
        opened.append(users)
        with os.scandir(users) as entries:
            people = [entry.name for _count, entry in zip(range(DEEPEST), entries)]
        places = [(disk, ["ProgramData", *MENU], True),
                  *((disk, ["users", name, "AppData", "Roaming", *MENU], True) for name in people),
                  *((disk, ["users", name, "Desktop"], False) for name in people)]
        try:
            opened.append(os.open(shared, FOLDER | os.O_NOFOLLOW | os.O_CLOEXEC))
            places.append((opened[-1], [], False))
        except OSError:
            pass  # no program ran yet
        for top, start, deep in places:
            for names in _shortcuts(top, start, deep):
                try:
                    program = _program(disk, top, names)
                except (OSError, ValueError, Refused):
                    continue
                found.setdefault((program.target.lower(), program.arguments), program)
    except OSError:
        pass  # nothing was installed yet
    finally:
        for folder in opened:
            os.close(folder)
    return sorted(found.values(), key=lambda program: program.name.lower())[:MOST_PROGRAMS]


def _classes(lines: Iterator[str]) -> Iterator[tuple[str, str, bool]]:
    """Each class of files with its unnamed value, and each offer to open an
    ending with the class it names."""
    name, offering = None, False
    for line in lines:
        if line.startswith("["):
            found = _CLASS.match(line)
            name = _plain(found[1]) if found else None
            offering = bool(_OFFERED.match(line))
        elif name is not None and line.startswith('@="'):
            yield name, _plain(line.rstrip()[3:-1]), False
        elif offering and (offer := _OFFER.match(line)):
            yield offer[1], _plain(offer[2]), True


def _plain(text: str) -> str:
    return _ESCAPE.sub(lambda found: chr(int(found[1][1:], 16)) if len(found[1]) > 1 else found[1], text)


def opens(home: Path, programs: list[Program]) -> dict[str, Program]:
    """For each ending (".stl") the installed program that said it opens it, with
    "%1" among its arguments for the file."""
    kinds: dict[str, str] = {}
    offers: dict[str, str] = {}
    commands: dict[str, str] = {}
    for registry in REGISTRIES:
        try:
            top = os.open(home, FOLDER | os.O_NOFOLLOW | os.O_CLOEXEC)
            try:
                file, _names = _reach(top, [DISK[0], registry], FILE)
            finally:
                os.close(top)
            with open(file, encoding="utf-8", errors="replace") as lines:
                about = os.fstat(file)
                if not stat.S_ISREG(about.st_mode) or about.st_size > MOST_REGISTRY:
                    continue
                for name, value, offered in _classes(lines):
                    name = name.lower()
                    if name.endswith(_OPEN):
                        commands[name[:-len(_OPEN)]] = value
                    elif _ENDING.fullmatch(name) and name not in _RUNS:
                        (offers if offered else kinds)[name] = value.lower()
        except (OSError, ValueError):
            continue  # nothing was installed yet
    known = {program.target.lower(): program for program in programs if not program.removes}
    found = {}
    # Who took the ending comes last and wins over who only offered to open it.
    for ending, kind in [*offers.items(), *kinds.items()]:
        target, *arguments = split_arguments(commands.get(kind, "")) or ("",)
        program = known.get(target.lower())
        if program is None:
            continue
        arguments = [re.sub("%[lLvV]", "%1", one) for one in arguments if one != "%*"]
        if not any("%1" in one for one in arguments):
            arguments.append("%1")
        found[ending] = program._replace(arguments=tuple(arguments))
    return found
