#!/usr/bin/env python3
"""Starts one game made with Godot, from its package (.pck), in a room of its own.

godot_launch.py ENGINE.erofs PLAYER_DIR HOME_DIR RUNTIME_DIR FONTS_DIR PACK [opengl]

The room is the one forge_launch.py builds: a private mount namespace, the
read-only glibc image as root (the one of the Windows programs, for its graphics
drivers), an ordinary user and no way back to root. A game is a program: the room
is what keeps the owner's files away from it.

Inside: /app the player and the package, read-only, and /home/ordax what the game
saves. Godot opens by itself the package with its own name beside it, and reads
override.cfg there: that is where the window gets the name the compositor knows.
A file of the owner's with the name of the package and the ending .cfg goes
first in it, for choices of Godot's own such as the renderer.

"opengl" is for a card on which this game failed with Vulkan.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import signal
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I leaves it out
import forge_launch as room  # noqa: E402
import windows_launch as programs  # noqa: E402

APP_ID = "ordax-games"
PLACE = "/run/ordax-games"
PLAYER = "godot"
CURSOR = "libwayland-cursor.so.0"  # Godot wants it, and the image has no use for it
HAS_VULKAN = "/opt/direct3d/has-vulkan"
OPENGL = ("--rendering-method", "gl_compatibility", "--rendering-driver", "opengl3")
INPUTS = "/sys/class/input"
GAMEPAD, JOYSTICK = 0x130, 0x120  # BTN_GAMEPAD and BTN_JOYSTICK
MAX_CHOICES = 1 << 16
# The log is written line by line: how fast it ran is there also after a game is ended.
OURS = f'\n[application]\n\nconfig/name="{APP_ID}"\nrun/flush_stdout_on_print=true\n'.encode()
READ_ONLY = room.MS_RDONLY | room.MS_NOSUID | room.MS_NODEV


def is_gamepad(keys: bytes) -> bool:
    """keys as sysfs tells them: the highest 64 first."""
    words = [int(word, 16) for word in keys.split()][::-1]
    return any(len(words) > key // 64 and words[key // 64] >> key % 64 & 1 for key in (GAMEPAD, JOYSTICK))


def gamepads(inputs: str = INPUTS) -> list[str]:
    """Only controllers: a game never hears the keyboard while another window has it."""
    found = []
    with contextlib.suppress(OSError):
        for name in sorted(os.listdir(inputs)):
            if name.startswith("event"):
                with contextlib.suppress(OSError, ValueError):
                    if is_gamepad(Path(inputs, name, "device/capabilities/key").read_bytes()):  # no alphabet can be imported here
                        found.append(name)
    return found


def let_play(names: list[str]) -> None:
    folder = f"{room.ROOM}/dev/input"
    os.mkdir(folder)
    os.chmod(folder, 0o755)
    for name in names:
        with contextlib.suppress(OSError):  # unplugged meanwhile
            room.give(f"/dev/input/{name}", 0o660)
            open(f"{folder}/{name}", "xb").close()
            room.mount(f"/dev/input/{name}", f"{folder}/{name}", None, room.MS_BIND)


def choices(folder: int, name: str) -> bytes:
    """The owner's own, when there are any; ours last, so that they count."""
    with contextlib.suppress(OSError):
        with room.reach(folder, name, kind=os.O_RDONLY) as place:
            return os.read(place, MAX_CHOICES) + OURS
    return OURS


def furnish(pack: str, player: str, home: str, runtime: str, fonts: str) -> None:
    """The very package that was checked, whatever gets its name meanwhile."""
    os.makedirs(PLACE, 0o755, exist_ok=True)
    room.mount("app", PLACE, "tmpfs", room.MS_NOSUID | room.MS_NODEV, "mode=755,size=256k")
    os.makedirs(home, 0o700, exist_ok=True)
    folder, name = os.path.split(pack)
    with room.reach(folder) as around, room.reach(around, name, kind=os.O_RDONLY) as package:
        if not os.fstat(package).st_mode & 0o004:  # one that everybody reads stays as it is
            programs.let_read(package)
        with open(f"{PLACE}/override.cfg", "xb") as file:
            file.write(choices(around, os.path.splitext(name)[0] + ".cfg"))
        os.chmod(f"{PLACE}/override.cfg", 0o644)
        for part in (PLAYER, f"{PLAYER}.pck", CURSOR):
            open(f"{PLACE}/{part}", "xb").close()
        # A game has nothing to share: the folder for that is one of its own.
        room.furnish(PLACE, home, f"{home}/Downloads", runtime, fonts)
        room.bind(f"{player}/{PLAYER}", f"{room.ROOM}/app/{PLAYER}", READ_ONLY)
        room.bind(f"{player}/{CURSOR}", f"{room.ROOM}/app/{CURSOR}", READ_ONLY)
        room.bind(room.opened(package), f"{room.ROOM}/app/{PLAYER}.pck", READ_ONLY)


def environment() -> dict[str, str]:
    kept = room.environment()
    for name in ("ORDAX_FORGE", "FORGE_HOME", "GDK_BACKEND"):
        kept.pop(name, None)
    return {**kept, "LD_LIBRARY_PATH": "/app"}


def command(opengl: bool) -> list[str]:
    """How fast it runs goes to the log, once a second: the owner's card decides, not a promise."""
    return [f"/app/{PLAYER}", "--display-driver", "wayland", "--print-fps", *(OPENGL if opengl else ())]


def main(arguments: list[str]) -> None:
    engine, player, home, runtime, fonts, pack, *extra = arguments
    os.umask(0o027)
    os.chdir(room.HOST_ROOT)
    os.chroot(".")
    os.unshare(room.CLONE_NEWNS | programs.CLONE_NEWPID)
    child = os.fork()
    if child:
        sys.exit(min(abs(programs.outside(child)), 125))
    room.mount("none", "/", None, room.MS_REC | room.MS_PRIVATE)
    os.makedirs(room.ROOM, 0o755, exist_ok=True)
    room.attach_engine(engine)
    pads = gamepads()
    furnish(pack, player, home, runtime, fonts)
    let_play(pads)
    room.enter("/app")
    room.leave_root()
    values = environment()
    game = 0

    def stop(*_arguments: object) -> None:
        if game:
            os.kill(game, signal.SIGTERM)
        else:
            os._exit(143)

    signal.signal(signal.SIGTERM, stop)
    # Without a card that can, Vulkan would draw on the processor.
    card = ["any"] if os.environ.get("ORDAX_GAMES_CARD") == "any" else []  # for the proof
    opengl = "opengl" in extra or programs.wait_for(programs.run([HAS_VULKAN, *card], values)) != 0
    game = programs.run(command(opengl), values)
    os._exit(min(abs(programs.wait_for(game)), 125))


if __name__ == "__main__":
    main(sys.argv[1:])
