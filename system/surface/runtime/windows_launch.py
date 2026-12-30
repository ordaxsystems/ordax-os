#!/usr/bin/env python3
"""Starts one Windows program in a room of its own.

windows_launch.py ENGINE.erofs HOME_DIR SHARED_DIR RUNTIME_DIR FONTS_DIR PROGRAM.exe

The room is the one forge_launch.py builds: a private mount namespace, the
read-only engine as root, an ordinary user and no way back to root. Wine is not
a sandbox, so the room is what keeps the owner's files away from the program.

Paths are the ones PID 1 sees. Inside: /app the program, read-only (its folder,
or only the file when it lies loose among the owner's files), /home/ordax the
Windows disk C:, /home/ordax/Downloads the one folder shared with the owner.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I leaves it out
import forge_launch as room  # noqa: E402

LOOSE = "/run/ordax-windows"
MAIN_FOLDERS = ("Documentos", "Imagens", "Downloads")
USER_FOLDERS = ("DESKTOP", "DOCUMENTS", "DOWNLOAD", "PICTURES", "MUSIC", "VIDEOS")


def is_loose(program: str) -> bool:
    """Directly in Documentos, Imagens or Downloads: its neighbours are not its own."""
    return os.path.basename(os.path.dirname(program)) in MAIN_FOLDERS


def let_read(path: str) -> None:
    """Files saved by the desktop belong to root alone; links are never followed."""
    if os.path.islink(path):
        return
    os.chown(path, -1, room.USER_ID)
    os.chmod(path, os.stat(path).st_mode & 0o777 | (0o050 if os.path.isdir(path) else 0o040))


def let_read_all(folder: str) -> None:
    let_read(folder)
    for parent, folders, files in os.walk(folder):
        for name in (*folders, *files):
            let_read(os.path.join(parent, name))


def prepare_home(home: str) -> None:
    """Meus Documentos and the like are the shared folder, not a place to lose files."""
    config = f"{home}/.config"
    os.makedirs(config, 0o700, exist_ok=True)
    with open(f"{config}/user-dirs.dirs", "w", encoding="ascii") as handle:
        handle.writelines(f'XDG_{name}_DIR="$HOME/Downloads"\n' for name in USER_FOLDERS)
    for path in (home, config, f"{config}/user-dirs.dirs"):
        os.chown(path, room.USER_ID, room.USER_ID)


def environment() -> dict[str, str]:
    kept = room.environment()
    for name in ("ORDAX_FORGE", "FORGE_HOME", "GDK_BACKEND"):
        kept.pop(name, None)
    # No menus or file types written, and none of the questions about Mono and Gecko.
    return {**kept, "LANG": "pt_BR.UTF-8", "PATH": "/opt/wine/bin:/usr/bin:/bin", "WINEPREFIX": "/home/ordax/windows",
            "WINEDLLOVERRIDES": "winemenubuilder.exe=d;mscoree=d;mshtml=d", "WINEDEBUG": "-all,err+all"}


def main(arguments: list[str]) -> None:
    engine, home, shared, runtime, fonts, program = arguments
    os.umask(0o027)
    os.chdir(room.HOST_ROOT)
    os.chroot(".")
    os.unshare(room.CLONE_NEWNS)
    room.mount("none", "/", None, room.MS_REC | room.MS_PRIVATE)
    os.makedirs(room.ROOM, 0o755, exist_ok=True)
    os.makedirs(home, 0o700, exist_ok=True)
    prepare_home(home)
    name = os.path.basename(program)
    if is_loose(program):
        let_read(program)
        os.makedirs(LOOSE, 0o755, exist_ok=True)
        room.mount("app", LOOSE, "tmpfs", room.MS_NOSUID | room.MS_NODEV, "mode=755,size=64k")
        open(f"{LOOSE}/{name}", "w").close()
        app = LOOSE
    else:
        app = os.path.dirname(program)
        let_read_all(app)
    room.attach_engine(engine)
    room.furnish(app, home, shared, runtime, fonts)
    if app == LOOSE:
        room.bind(program, f"{room.ROOM}/app/{name}", room.MS_RDONLY | room.MS_NOSUID | room.MS_NODEV)
    room.enter("/app")
    room.leave_root()
    wine = "/opt/wine/bin/wine"
    os.execve(wine, [wine, f"Z:\\app\\{name}"], environment())


if __name__ == "__main__":
    main(sys.argv[1:])
