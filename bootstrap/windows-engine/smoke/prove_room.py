#!/usr/bin/env python3
"""Root, no image: what a program leaves in the folders it can write never makes
the next start change, read or show anything outside them.

prove_room.py [RUNTIME_DIR]

The rooms are the real ones of forge_launch.py and windows_launch.py; only the
engine is a stand-in, this computer's own /usr with small scripts as programs.
"""
from __future__ import annotations

import contextlib
import encodings
import errno
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

RUNTIME = Path(__file__).resolve().parents[3] / "system/surface/runtime"
USER = 1200
SHARED = "Documentos/Programas do Windows"
PARTITION = ".config/Forge/Partitions/ai"
REPORT = """#!/bin/sh
cd /home/ordax/Downloads
{ id -u; ls /tmp /app; cat /app/*.ini /app/*.txt /app/*/*.txt /home/ordax/kept; ls "$HOME/.config/Forge/Partitions/ai/Cache"; } >report 2>/dev/null
cat "$HOME/.config/user-dirs.dirs" >folders 2>/dev/null
for address in "https://example.com/a?b=1&c=1;id" "file:///etc/passwd" /etc/passwd "https://example.com/$(printf %2100d 0)" "" http://example.com/fim; do
    xdg-open "$address"
done 2>/dev/null
{ cat /run/ordax/links; echo x >/run/ordax/xdg-open; mv /run/ordax/links /tmp; } 2>/dev/null && echo open >>report
exit 0
"""


def launch(runtime: str, engine: str, kind: str, *arguments: str) -> None:
    """In a process of its own: the launcher with the stand-in engine."""
    sys.path.insert(0, runtime)
    import forge_launch as room
    import windows_launch

    def attach(image: str) -> None:
        room.mount(image, room.ROOM, None, room.MS_BIND)
        room.mount("/usr", f"{room.ROOM}/usr", None, room.MS_BIND)
    if os.uname().machine == "aarch64":
        room.PIVOT_ROOT = 41  # the engines are for x86-64; this proof runs on both
    room.attach_engine = attach
    room.memory_available = lambda: room.CACHE_MEMORY
    # On the computer the launcher starts by leaving the root its Python came from:
    # from there on nothing more can be imported, not even the name of an alphabet.
    for places in (sys.path, encodings.__path__):
        places.clear()
    (windows_launch if kind == "windows" else room).main([engine, *arguments])


class Computer:
    """The owner's folders, the homes of the programs and a place none may reach."""

    def __init__(self, root: Path, runtime: Path) -> None:
        self.root, self.runtime = root, runtime
        self.engine, self.files, self.outside = root / "engine", root / "files", root / "outside"
        self.shared, self.downloads = self.files / SHARED, self.files / "Downloads"
        for name in ("app", "dev", "proc", "sys", "tmp", "run", "home/ordax", "usr", "etc", "opt/wine/bin", "opt/wine/share/wine", "opt/electron"):
            (self.engine / name).mkdir(parents=True)
        for name in ("bin", "lib", "lib64"):
            (self.engine / name).symlink_to(f"usr/{name}")
        (self.engine / "etc/resolv.conf").touch()
        (self.engine / "opt/wine/share/wine/wine.inf").touch()
        for name in ("opt/wine/bin/wine", "opt/electron/electron"):
            self.script(self.engine / name, REPORT)
        self.script(self.engine / "opt/wine/bin/wineserver", "#!/bin/sh\n")
        (root / "forge").mkdir()
        (root / "chrome").mkdir()
        self.script(root / "chrome/chrome", REPORT)
        self.game = self.downloads / "Jogo"
        (self.game / "dados").mkdir(parents=True)
        self.write(self.game / "jogo.exe", "x")
        self.write(self.game / "dados/fase.txt", "fase")
        self.write(self.downloads / "solto.exe", "x")
        cache = self.outside / "folder/Forge/Partitions/ai/Cache"  # as it would be in a .config
        cache.mkdir(parents=True)
        for folder in (self.outside, self.outside / "folder", cache):
            self.write(folder / "secret.txt", "secret")
        for folder in (self.outside, *self.outside.rglob("*")):
            if folder.is_dir():
                folder.chmod(0o700)
        self.before = self.look()

    @staticmethod
    def script(path: Path, text: str) -> None:
        path.write_text(text)
        path.chmod(0o755)

    @staticmethod
    def write(path: Path, text: str) -> None:
        """As the desktop saves: root's alone."""
        path.write_text(text)
        path.chmod(0o600)

    def look(self) -> list[tuple]:
        found = []
        for path in sorted((self.outside, *self.outside.rglob("*"))):
            about = path.lstat()
            found.append((str(path), about.st_mode, about.st_uid, about.st_gid, path.read_bytes() if path.is_file() else None))
        return found

    def home(self, kind: str) -> Path:
        return self.root / f"home-{kind}"

    def start(self, kind: str, program: Path | str = "") -> tuple[int, str]:
        """How it ended and what the program saw; nothing outside may have changed."""
        shared = self.shared if kind == "windows" else self.downloads
        report = shared / "report"
        report.unlink(missing_ok=True)
        places = [self.home(kind), shared, self.root / "run", "/usr/share/fonts"]
        places = [*places, program or self.game / "jogo.exe"] if kind == "windows" else [self.root / kind, *places]
        ended = subprocess.run([sys.executable, "-I", __file__, "launch", str(self.runtime), str(self.engine), kind, *map(str, places)],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60,
                               env={**os.environ, "ORDAX_FORGE_HOST_ROOT": "/"})
        self.log = ended.stdout
        seen = report.read_text() if report.exists() else ""
        assert self.look() == self.before, f"{kind}: something outside changed\n{self.log}"
        assert "secret" not in seen, f"{kind}: the program saw what is outside\n{seen}"
        return ended.returncode, seen

    def opens(self, kind: str, program: Path | str = "") -> str:
        code, seen = self.start(kind, program)
        assert code == 0 and seen.startswith(f"{USER}\n"), f"{kind} did not open ({code})\n{self.log}"
        return seen


def plant(link: Path, target: Path) -> None:
    """The room's user takes away what was there and leaves a link."""
    if link.is_dir() and not link.is_symlink():
        shutil.rmtree(link)
    else:
        link.unlink(missing_ok=True)
    link.symlink_to(target)
    os.lchown(link, USER, USER)


def give(home: Path, *folders: str) -> None:
    for name in folders:
        (home / name).mkdir(parents=True, exist_ok=True)
    for path in (home, *home.rglob("*")):
        os.lchown(path, USER, USER)


def prove_normal(computer: Computer) -> None:
    for kind in ("windows", "forge", "chrome"):
        computer.opens(kind)
        home = computer.home(kind)
        assert home.stat().st_uid == USER, kind
        (home / "kept").write_text("kept\n")
        give(home, f"{PARTITION}/Cache")
        (home / PARTITION / "Cache/old").write_text("x")
        assert "kept" in computer.opens(kind), f"{kind} lost its home"
        assert (home / PARTITION / "Cache/old").exists() == (kind != "forge"), f"{kind}: the cache"
    assert "fase" in computer.opens("windows"), "a file saved by the desktop is not readable"
    assert (computer.shared / "folders").read_text().count("$HOME/Downloads") == 6
    # A loose one brings its own data, never a document or a link of the same name.
    (computer.downloads / "solto_Data").mkdir(mode=0o700)
    computer.write(computer.downloads / "solto_Data/mapa.txt", "o mapa")
    for name in ("solto.pck", "solto.pdf", "outro.pck"):
        computer.write(computer.downloads / name, "x")
    (computer.downloads / "solto.ini").symlink_to(computer.outside / "secret.txt")
    seen = computer.opens("windows", computer.downloads / "solto.exe")
    assert "o mapa" in seen and seen.split("/app:\n")[1].split("/tmp:")[0].split()[:3] == ["solto.exe", "solto.pck", "solto_Data"], seen
    assert ".pdf" not in seen and "outro" not in seen and ".ini" not in seen, seen
    give(computer.home("windows"), "windows/drive_c/Programa")
    computer.opens("windows", "C:\\Programa\\x.exe")
    for shared in (computer.shared, computer.downloads):
        about = shared.stat()
        assert (about.st_mode & 0o7777, about.st_uid, about.st_gid) == (0o2770, 0, USER), shared


def prove_planted_links(computer: Computer) -> None:
    folder = computer.outside / "folder"
    for kind in ("windows", "forge", "chrome"):
        home = computer.home(kind)
        for name, target in (("Downloads", folder), (f"{PARTITION}/Cache", folder / "Forge/Partitions/ai/Cache"),
                             (PARTITION, folder / "Forge/Partitions/ai"), (".config/Forge/Partitions", folder / "Forge/Partitions"),
                             (".config/Forge", folder / "Forge"), (".config", folder),
                             (".config/user-dirs.dirs", computer.outside / "secret.txt")):
            give(home, f"{PARTITION}/Cache")
            plant(home / name, target)
            computer.opens(kind)
            if (home / name).is_symlink():
                (home / name).unlink()
        (home / "Downloads").rmdir()
        (home / "Downloads").write_text("not a folder")
        give(home, f"{PARTITION}/Cache", ".config/Forge/Partitions/" + os.fsdecode(b"\xff") + "/Cache")
        computer.opens(kind)
    config = computer.home("windows") / ".config/user-dirs.dirs"
    config.unlink()
    os.mkfifo(config)
    computer.opens("windows")


def prove_planted_programs(computer: Computer) -> None:
    plant(computer.game / "link.txt", computer.outside / "secret.txt")
    plant(computer.game / "folder", computer.outside / "folder")
    (computer.game / "second.txt").hardlink_to(computer.outside / "secret.txt")
    computer.opens("windows")
    for link, target, program in ((computer.downloads / "outro.exe", computer.outside / "secret.txt", "outro.exe"),
                                  (computer.downloads / "Outro", computer.outside / "folder", "Outro/secret.txt")):
        plant(link, target)
        code, seen = computer.start("windows", computer.downloads / program)
        assert code != 0 and not seen, f"{program} opened through a link"
        assert any(f"[Errno {number}]" in computer.log for number in (errno.ELOOP, errno.ENOTDIR)), computer.log


def prove_links(computer: Computer) -> None:
    """Web addresses leave the room, whole, and nothing else does; it cannot read or change the way out."""
    name = computer.root / "links"
    os.mkfifo(name)
    links = os.open(name, os.O_RDWR | os.O_NONBLOCK)
    os.environ["ORDAX_WINDOWS_LINKS"] = str(name)
    try:
        seen = computer.opens("windows")
        assert "open\n" not in seen, "the room can read or change its way out"
        out = os.read(links, 1 << 16)
        once = b"https://example.com/a?b=1&c=1;id\nhttp://example.com/fim\n"
        assert out in (once, once * 2), out  # the stand-in also runs as wineboot
    finally:
        del os.environ["ORDAX_WINDOWS_LINKS"]
        os.close(links)


def prove_rooms_apart(computer: Computer) -> None:
    """A Windows program that dresses up as Chrome or Forge gets nothing of theirs."""
    for place in (Path("/run/ordax-chrome/tmp/secret"), Path("/run/ordax-forge/cache/ai/Cache/secret")):
        place.parent.mkdir(parents=True, exist_ok=True)
        place.touch()
    (computer.game / "chrome").touch()
    give(computer.home("windows"), f"{PARTITION}/Cache")
    try:
        computer.opens("windows")
        (computer.game / "chrome").unlink()
        computer.opens("windows")
    finally:
        Path("/run/ordax-chrome/tmp/secret").unlink(missing_ok=True)
        Path("/run/ordax-forge/cache/ai/Cache/secret").unlink(missing_ok=True)


def swap(folder: Path, names: list[str], target: Path) -> int:
    """The room's user, in another program, changes files into links and back without rest."""
    child = os.fork()
    if child:
        return child
    try:
        os.chdir(folder)
        os.setgroups([])
        os.setresgid(USER, USER, USER)
        os.setresuid(USER, USER, USER)
        while True:
            for name in names:
                for step in (lambda: os.symlink(target, "planted"), lambda: os.rename(name, "own"),
                             lambda: os.rename("planted", name), lambda: os.unlink(name), lambda: os.rename("own", name)):
                    with contextlib.suppress(OSError):  # the launcher works on the same name
                        step()
    finally:
        os._exit(1)


def prove_swaps(computer: Computer) -> None:
    names = [f"{number}.txt" for number in range(300)]
    home = computer.home("forge")
    give(home, f"{PARTITION}/Cache")
    for name in names:
        (computer.game / name).write_text("x")
    give(computer.game)
    for kind, folder, swapped, target in (("windows", computer.game, names, computer.outside / "secret.txt"),
                                          ("forge", home, ["Downloads"], computer.outside / "folder"),
                                          ("forge", home / PARTITION, ["Cache"], computer.outside / "folder/Forge/Partitions/ai/Cache")):
        child = swap(folder, swapped, target)
        try:
            for _ in range(15):
                computer.start(kind)
        finally:
            os.kill(child, 9)
            os.waitpid(child, 0)
        for path in (folder / "planted", folder / swapped[0]):
            if path.is_symlink():
                path.unlink()
        give(home, "Downloads", f"{PARTITION}/Cache")
        computer.opens(kind)


def main(runtime: Path = RUNTIME) -> None:
    failed = []
    for prove in (prove_normal, prove_planted_links, prove_planted_programs, prove_links, prove_rooms_apart, prove_swaps):
        root = Path(tempfile.mkdtemp())
        try:
            root.chmod(0o755)
            prove(Computer(root, runtime))
            print(f"{prove.__name__}: ok")
        except AssertionError as error:
            failed.append(prove.__name__)
            print(f"{prove.__name__}: {error}", file=sys.stderr)
        finally:
            shutil.rmtree(root)
    sys.exit(bool(failed))


if __name__ == "__main__":
    if sys.argv[1:2] == ["launch"]:
        launch(*sys.argv[2:])
    else:
        main(*map(Path, sys.argv[1:]))
