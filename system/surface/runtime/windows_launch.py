#!/usr/bin/env python3
"""Starts one Windows program in a room of its own.

windows_launch.py ENGINE.erofs HOME_DIR SHARED_DIR RUNTIME_DIR FONTS_DIR PROGRAM [--document=FILE] [ARGUMENT...]

PROGRAM is a file of the owner's (.exe or .msi) or, once installed, its path in C:.
Without one ("") it only gets C: ready for this engine.
FILE is one of the owner's for an installed program: %1 in the arguments is its
place in the room, where it can only be read unless it is in the shared folder.

The room is the one forge_launch.py builds: a private mount namespace, the
read-only engine as root, an ordinary user and no way back to root. Wine is not
a sandbox, so the room is what keeps the owner's files away from the program.

The other paths are the ones PID 1 sees. Inside: /app the program, read-only (its
folder, only its own files when it lies loose among the owner's, or nothing when
it is installed), /home/ordax the Windows disk C:, /home/ordax/Downloads the one
folder shared with the owner.

ORDAX_WINDOWS_LINKS is the path of a FIFO for the web addresses a program
opens: Wine hands them to "xdg-open", which here only writes them down. Anything
in the room can write there; whoever reads decides what an address is.

Wine starts processes that outlive the program. They all live in a process
namespace of their own, so when this process ends nothing of them is left.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import signal
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I leaves it out
import forge_launch as room  # noqa: E402

LOOSE = "/run/ordax-windows"
CLONE_NEWPID = 0x20000000
MAIN_FOLDERS = ("Documentos", "Imagens", "Downloads", "Projetos", "home")
# What a program without a folder of its own brings along: its data under its own
# name (jogo.exe, jogo.pck, jogo_Data). Never a document: whoever names a program
# could name it after one of the owner's.
DATA_FILES = (".bin", ".cab", ".cfg", ".dat", ".dll", ".exe.config", ".ini", ".mst", ".pak", ".pck")
DATA_FOLDER = "_data"
DOCUMENT = "--document="
PREFIX = f"{room.HOME}/windows"
DISK = f"{PREFIX}/drive_c"
WINE = "/opt/wine/bin/wine"
WINESERVER = "/opt/wine/bin/wineserver"
WINE_INF = "/opt/wine/share/wine/wine.inf"  # its date is the engine's release
# Two Direct3D in the engine: DXVK, on Vulkan, for a graphics card whose driver
# can run it, and Wine's own, on OpenGL, for all the others.
DIRECT3D = "/opt/direct3d"
LINKS = "/run/ordax"
# The engine has no shell. This one is the base's, whole in one file, and bound
# where nothing of the program's looks for it.
SHELL = "/bin/busybox"
OPENER = b"""#!/run/ordax/busybox sh
LC_ALL=C
case $1 in http://*|https://*) ;; *) exit 1 ;; esac
[ ${#1} -lt 2048 ] && printf '%s\\n' "$1" >/run/ordax/links
"""
LAST_WORDS = 10  # seconds for Wine to write its registry
# msiexec's codes for given up by the owner and for done, restart Windows; a
# process keeps only their last byte.
MSI_FINE = {code & 0xFF for code in (1602, 1641, 3010)}
USER_DIRS = b"".join(b'XDG_%s_DIR="$HOME/Downloads"\n' % name for name in
                     (b"DESKTOP", b"DOCUMENTS", b"DOWNLOAD", b"PICTURES", b"MUSIC", b"VIDEOS"))


def is_loose(program: str) -> bool:
    """Directly in one of the owner's own folders: its neighbours are not its own."""
    return os.path.basename(os.path.dirname(program)) in MAIN_FOLDERS


def its_data(program: str, neighbours: list[str]) -> list[str]:
    stem = os.path.splitext(program)[0].lower()  # Windows does not tell capitals apart
    wanted = {stem + end for end in (*DATA_FILES, DATA_FOLDER)}
    return sorted(name for name in neighbours if name.lower() in wanted)


def is_installed(program: str) -> bool:
    return program.startswith("C:\\")


def is_msi(program: str) -> bool:
    return program.lower().endswith(".msi")


def folder_of(program: str) -> str:
    """Where it starts, inside the room: many programs look for their files there."""
    return "/".join([DISK, *program.split("\\")[1:-1]]) if is_installed(program) else "/app"


def wine_command(program: str, arguments: list[str]) -> list[str]:
    if is_installed(program):
        return [WINE, program, *arguments]
    place = f"Z:\\app\\{os.path.basename(program)}"
    return [WINE, "msiexec", "/i", place] if is_msi(program) else [WINE, place]


def place_of(document: str, shared: str) -> str:
    """The document as the program sees it."""
    inside = os.path.relpath(document, shared)
    place = f"/app/{os.path.basename(document)}" if inside.startswith("../") else f"{room.HOME}/Downloads/{inside}"
    return "Z:" + place.replace("/", "\\")


def let_read(place: int) -> None:
    """Files saved by the desktop belong to root alone. What is not root's needs
    nothing, and a file with a second name may be one the owner keeps elsewhere:
    both stay as they are."""
    about = os.fstat(place)
    folder = stat.S_ISDIR(about.st_mode)
    if about.st_uid != os.geteuid() or not folder and (about.st_nlink != 1 or not stat.S_ISREG(about.st_mode)):
        return
    os.fchown(place, -1, room.USER_ID)
    os.fchmod(place, about.st_mode & 0o777 | (0o050 if folder else 0o040))


def let_read_all(folder: int) -> None:
    let_read(folder)
    for _parent, folders, files, at in os.fwalk(".", dir_fd=folder):
        for name in (*folders, *files):
            with contextlib.suppress(OSError):  # a link, or gone meanwhile
                with room.reach(at, name, kind=os.O_RDONLY) as place:
                    let_read(place)


def share_user_folders() -> None:
    """Meus Documentos and the like are the shared folder, not a place to lose files.

    Done by the room's own user: a program that spoiled its folder spoils only that."""
    with contextlib.suppress(OSError):
        os.makedirs(f"{room.HOME}/.config", 0o700, exist_ok=True)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(f"{room.HOME}/.config/user-dirs.dirs")  # never opened: a pipe there would wait forever
        with open(f"{room.HOME}/.config/user-dirs.dirs", "xb") as handle:
            handle.write(USER_DIRS)


def environment() -> dict[str, str]:
    kept = room.environment()
    for name in ("ORDAX_FORGE", "FORGE_HOME", "GDK_BACKEND"):
        kept.pop(name, None)
    # No menus or file types written, and none of the questions about Mono and Gecko.
    return {**kept, "LANG": "pt_BR.UTF-8", "PATH": f"{LINKS}:/opt/wine/bin:/usr/bin:/bin", "WINEPREFIX": PREFIX,
            "WINEDLLOVERRIDES": "winemenubuilder.exe=d;mscoree=d;mshtml=d", "WINEDEBUG": "-all,err+all",
            "DXVK_LOG_LEVEL": "warn", "DXVK_LOG_PATH": "none",  # no log files beside the program
            # Windows' own drivers take old and new OpenGL words in one shader, and programs count on it.
            "force_compat_shaders": "true"}


def run(command: list[str], values: dict[str, str]) -> int:
    child = os.fork()
    if child == 0:
        try:
            signal.pthread_sigmask(signal.SIG_SETMASK, ())
            os.execve(command[0], command, values)
        finally:
            os._exit(127)
    return child


def wait_for(child: int) -> int:
    """This is the first process of the room: it also collects the orphans."""
    while True:
        ended, status = os.wait()
        if ended == child:
            return os.waitstatus_to_exitcode(status)


def note(name: str) -> str:
    """One line of a file of C:'s folder, whatever a program left under its name."""
    with contextlib.suppress(OSError, ValueError):
        with open(os.open(f"{PREFIX}/{name}", os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as file:
            return file.read(32).decode("ascii").strip()
    return ""


def prepare(values: dict[str, str]) -> int:
    """C: made, or brought up to date after a new engine: a minute or more, unseen
    (the engine's Wine has no window for it). Wine notes the release when it
    begins; the last note is ours, so that one cut short starts again."""
    release = str(int(os.stat(WINE_INF).st_mtime))
    updated = note(".update-timestamp") == release
    if updated and note(".ordax-ready") == release:
        return 0
    code = wait_for(run([WINE, "wineboot", "-u" if updated else "--init"], values))
    wait_for(run([WINESERVER, "-w"], values))
    if code == 0:
        with contextlib.suppress(OSError):
            os.unlink(f"{PREFIX}/.ordax-ready")
        # Without the note, the next start only does it once more.
        with contextlib.suppress(OSError), open(f"{PREFIX}/.ordax-ready", "xb") as file:
            file.write(release.encode())  # no alphabet can be imported here
    return code


def direct3d(values: dict[str, str], card: str) -> str:
    """Asked at every start: the disk may be in another computer, or the card may have changed."""
    asked = [f"{DIRECT3D}/has-vulkan", *(["any"] if card == "any" else [])]
    return f"{DIRECT3D}/{'vulkan' if wait_for(run(asked, values)) == 0 else 'opengl'}"


def live(command: list[str] | None, fine: set[int]) -> int:
    """The program from start to end; asked to stop, Wine closes everything first."""
    values = environment()
    def stop(*_arguments: object) -> None:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGALRM, lambda *_ignored: os._exit(143))
        signal.alarm(LAST_WORDS)
        wait_for(run([WINESERVER, "-k"], values))
        wait_for(run([WINESERVER, "-w"], values))
        os._exit(143)

    signal.signal(signal.SIGTERM, stop)
    # "any" is for the proof (smoke/prove_program.sh): the processor counts as a card.
    values["WINEDLLPATH"] = direct3d(values, os.environ.get("ORDAX_WINDOWS_CARD", ""))
    ready = prepare(values)  # C: gets a place for each library that is found now
    if command is None:
        return min(abs(ready), 125)
    code = wait_for(run(command, values))
    # An installer starts the real program and leaves: the room stays for it.
    wait_for(run([WINESERVER, "-w"], values))
    return 0 if code in fine else min(abs(code), 125)


def outside(child: int) -> int:
    """Waits for the room and hands over the order to stop."""
    signal.signal(signal.SIGTERM, lambda *_arguments: os.kill(child, signal.SIGTERM))
    return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])


def alone() -> str:
    """An /app with nothing of the owner's in it."""
    os.makedirs(LOOSE, 0o755, exist_ok=True)
    room.mount("app", LOOSE, "tmpfs", room.MS_NOSUID | room.MS_NODEV, "mode=755,size=64k")
    return LOOSE


def furnish(program: str, document: str | None, *places: str) -> None:
    """The room with the program in it: the very file and folder that were checked,
    whatever another room puts under their names meanwhile."""
    _home, shared, *_others = places
    if not program or is_installed(program):
        if document is None or not os.path.relpath(document, shared).startswith("../"):
            room.furnish(alone(), *places)
            return
        program = document  # alone in /app, as a program that lies loose
    # No room can replace the shared folder or what is above it; the rest of the way it might.
    top = os.path.commonpath([shared, program])
    *steps, name = os.path.relpath(program, top).split("/")
    with room.reach(top, *steps) as folder, room.reach(folder, name, kind=os.O_RDONLY) as file:
        if document is None and not is_loose(program):
            let_read_all(folder)
            room.furnish(room.opened(folder), *places)
            return
        with contextlib.ExitStack() as held:
            parts = {name: file}
            for data in its_data(name, os.listdir(folder)) if document is None else ():
                with contextlib.suppress(OSError):  # a link, or gone meanwhile
                    parts[data] = held.enter_context(room.reach(folder, data, kind=os.O_RDONLY))
            app = alone()
            for part, place in parts.items():
                if stat.S_ISDIR(os.fstat(place).st_mode):
                    let_read_all(place)
                    os.mkdir(f"{app}/{part}", 0o755)
                else:
                    let_read(place)
                    open(f"{app}/{part}", "w").close()
            room.furnish(app, *places)
            for part, place in parts.items():
                room.bind(room.opened(place), f"{room.ROOM}/app/{part}", room.MS_RDONLY | room.MS_NOSUID | room.MS_NODEV)


def let_open_links(links: str) -> None:
    """The opener is root's, and the room can only write to the other end."""
    os.chown(links, -1, room.USER_ID)
    os.chmod(links, 0o020)
    folder = f"{room.ROOM}{LINKS}"
    os.mkdir(folder)
    os.chmod(folder, 0o755)
    with open(f"{folder}/xdg-open", "xb") as opener:
        opener.write(OPENER)
    os.chmod(f"{folder}/xdg-open", 0o755)
    for name in ("busybox", "links"):
        open(f"{folder}/{name}", "xb").close()
    room.bind(SHELL, f"{folder}/busybox", room.MS_RDONLY | room.MS_NOSUID | room.MS_NODEV)
    room.bind(links, f"{folder}/links", room.MS_NOSUID | room.MS_NODEV | room.MS_NOEXEC)


def main(arguments: list[str]) -> None:
    engine, home, shared, runtime, fonts, program, *extra = arguments
    document = extra.pop(0)[len(DOCUMENT):] if extra and extra[0].startswith(DOCUMENT) else None
    if document:
        extra = [one.replace("%1", place_of(document, shared)) for one in extra]
    os.umask(0o027)
    os.chdir(room.HOST_ROOT)
    os.chroot(".")
    os.unshare(room.CLONE_NEWNS | CLONE_NEWPID)
    child = os.fork()
    if child:
        sys.exit(outside(child))
    room.mount("none", "/", None, room.MS_REC | room.MS_PRIVATE)
    os.makedirs(room.ROOM, 0o755, exist_ok=True)
    room.attach_engine(engine)
    furnish(program, document, home, shared, runtime, fonts)
    links = os.environ.get("ORDAX_WINDOWS_LINKS", "")
    if links:
        let_open_links(links)
    room.enter("/app")
    room.leave_root()
    share_user_folders()
    os.chdir(folder_of(program))
    os._exit(live(wine_command(program, extra) if program else None, MSI_FINE if is_msi(program) else set()))


if __name__ == "__main__":
    main(sys.argv[1:])
