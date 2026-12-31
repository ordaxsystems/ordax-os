#!/usr/bin/env python3
"""Starts the Forge browser, or Chrome (owner_chrome.py), in a room of its own.

forge_launch.py ENGINE.erofs APP_DIR HOME_DIR DOWNLOADS_DIR RUNTIME_DIR FONTS_DIR [chromium flags...]

The engine is a read-only glibc image, unrelated to the Surface's musl
libraries. This process mounts it in a private mount namespace, so everything
disappears with the browser, makes it the root, gives up root for an ordinary
user and becomes Electron. Chromium's own sandbox needs both: it refuses a
root user and a plain chroot.

Paths are the ones PID 1 sees. Inside: /app the program (read-only,
the engine starts /app/apps/desktop),
/home/ordax its data, /home/ordax/Downloads the owner's Downloads folder.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import sys

USER_ID = 1200
HOST_ROOT = os.environ.get("ORDAX_FORGE_HOST_ROOT", "/proc/1/root")
ROOM = "/run/ordax-forge/root"
CHROME_TMP = "/run/ordax-chrome/tmp"
CACHE = "/run/ordax-forge/cache"
CACHES = ("Cache", "Code Cache", "Shared Dictionary", "GPUCache")
CACHE_MEMORY = 6 << 30
CLONE_NEWNS = 0x00020000
MS_RDONLY, MS_NOSUID, MS_NODEV, MS_NOEXEC, MS_REMOUNT = 1, 2, 4, 8, 32
MS_BIND, MS_REC, MS_PRIVATE = 4096, 16384, 1 << 18
MNT_DETACH = 2
PIVOT_ROOT = 155  # x86-64
PR_SET_PDEATHSIG, PR_SET_NO_NEW_PRIVS = 1, 38
SIGTERM = 15
DEVICES = ("null", "zero", "full", "random", "urandom", "tty")

libc = ctypes.CDLL(None, use_errno=True)


def check(result: int, what: str) -> None:
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, f"{what}: {os.strerror(code)}")


def mount(source: str, target: str, kind: str | None, flags: int, data: str | None = None) -> None:
    check(libc.mount(source.encode(), target.encode(), kind.encode() if kind else None,
                     ctypes.c_ulong(flags), data.encode() if data else None), f"mount {target}")


def bind(source: str, target: str, flags: int = MS_NOSUID | MS_NODEV) -> None:
    mount(source, target, None, MS_BIND)
    mount("none", target, None, MS_BIND | MS_REMOUNT | flags)


def give(path: str, mode: int) -> None:
    """Lets the browser's group use one device or socket of the desktop."""
    os.chown(path, -1, USER_ID)
    os.chmod(path, mode)


def attach_engine(image: str) -> None:
    pid = os.spawnv(os.P_WAIT, "/bin/busybox", ["busybox", "mount", "-t", "erofs", "-o", "ro,nosuid,nodev,loop", image, ROOM])
    if pid != 0:
        raise OSError(f"the engine did not mount ({pid})")


def devices() -> None:
    mount("dev", f"{ROOM}/dev", "tmpfs", MS_NOSUID | MS_NOEXEC, "mode=755,size=64k")
    for name in DEVICES:
        open(f"{ROOM}/dev/{name}", "w").close()
        mount(f"/dev/{name}", f"{ROOM}/dev/{name}", None, MS_BIND)
    os.mkdir(f"{ROOM}/dev/shm")
    mount("shm", f"{ROOM}/dev/shm", "tmpfs", MS_NOSUID | MS_NODEV, "mode=1777")
    os.symlink("/proc/self/fd", f"{ROOM}/dev/fd")
    os.mkdir(f"{ROOM}/dev/dri")
    os.chmod(f"{ROOM}/dev/dri", 0o755)  # closed to the browser's user it found no graphics card and drew by hand
    if os.path.isdir("/dev/dri"):
        for name in sorted(os.listdir("/dev/dri")):
            if name.startswith("renderD"):
                give(f"/dev/dri/{name}", 0o660)
                open(f"{ROOM}/dev/dri/{name}", "w").close()
                mount(f"/dev/dri/{name}", f"{ROOM}/dev/dri/{name}", None, MS_BIND)


def sockets(runtime: str) -> None:
    """The screen and the sound; nothing else of the desktop's private folder."""
    room = f"{ROOM}/run/user"
    os.chown(room, USER_ID, USER_ID)
    for source, name in ((f"{runtime}/wayland-0", "wayland-0"), (f"{runtime}/audio/pulse/native", "pulse")):
        if os.path.exists(source):
            give(source, 0o770)
            open(f"{room}/{name}", "w").close()
            mount(source, f"{room}/{name}", None, MS_BIND)


def memory_available() -> int:
    with open("/proc/meminfo", "rb") as handle:
        for line in handle:
            if line.startswith(b"MemAvailable:"):
                return int(line.split()[1]) * 1024
    return 0


def caches_in_memory(home: str) -> None:
    """What pages can fetch again stays off a slow USB stick, on a computer with
    memory to spare. Logins, history and what sites keep are not touched."""
    if memory_available() < CACHE_MEMORY:
        return
    partitions = f"{home}/.config/Forge/Partitions"
    for partition in sorted(os.listdir(partitions)) if os.path.isdir(partitions) else ():
        for name in CACHES:
            kept, fresh = f"{partitions}/{partition}/{name}", f"{CACHE}/{partition}/{name}"
            if os.path.islink(f"{partitions}/{partition}") or os.path.islink(kept) or not os.path.isdir(kept):
                continue
            shutil.rmtree(kept, ignore_errors=True)
            for path in (kept, fresh):
                os.makedirs(path, 0o700, exist_ok=True)
                os.chown(path, USER_ID, USER_ID)
            bind(fresh, kept)


def is_chrome(app: str) -> bool:
    return os.path.isfile(f"{app}/chrome")


def furnish(app: str, home: str, downloads: str, runtime: str, fonts: str) -> None:
    devices()
    mount("proc", f"{ROOM}/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC, "hidepid=2")
    mount("/sys", f"{ROOM}/sys", None, MS_BIND)  # Mesa looks up the graphics card there
    mount("none", f"{ROOM}/sys", None, MS_BIND | MS_REMOUNT | MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC)
    if is_chrome(app):  # a second start finds the open one here and hands it the page
        os.makedirs(CHROME_TMP, 0o700, exist_ok=True)
        os.chown(CHROME_TMP, USER_ID, USER_ID)
        bind(CHROME_TMP, f"{ROOM}/tmp")
    else:
        mount("tmp", f"{ROOM}/tmp", "tmpfs", MS_NOSUID | MS_NODEV, "mode=1777")
    mount("run", f"{ROOM}/run", "tmpfs", MS_NOSUID | MS_NODEV, "mode=755,size=1m")
    os.makedirs(f"{ROOM}/run/user", 0o700)
    os.mkdir(f"{ROOM}/run/old")
    sockets(runtime)
    bind(app, f"{ROOM}/app", MS_RDONLY | MS_NOSUID | MS_NODEV)
    if os.path.isdir(fonts):
        bind(fonts, f"{ROOM}/usr/share/fonts", MS_RDONLY | MS_NOSUID | MS_NODEV)
    for path in (home, f"{home}/Downloads"):
        os.makedirs(path, 0o700, exist_ok=True)
        os.chown(path, USER_ID, USER_ID)
    if not is_chrome(app):
        caches_in_memory(home)
    mount(home, f"{ROOM}/home/ordax", None, MS_BIND | MS_REC)
    mount("none", f"{ROOM}/home/ordax", None, MS_BIND | MS_REMOUNT | MS_NOSUID | MS_NODEV)
    os.makedirs(downloads, 0o700, exist_ok=True)
    os.chown(downloads, -1, USER_ID)
    os.chmod(downloads, 0o2770)  # what it saves there still belongs to the folder's group
    bind(downloads, f"{ROOM}/home/ordax/Downloads")
    if os.path.exists("/etc/resolv.conf"):
        bind(os.path.realpath("/etc/resolv.conf"), f"{ROOM}/etc/resolv.conf", MS_RDONLY | MS_NOSUID | MS_NODEV)


def environment() -> dict[str, str]:
    kept = {name: os.environ[name] for name in
            ("TZ", "LANG", "http_proxy", "https_proxy", "no_proxy", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY")
            if name in os.environ}
    return {"LANG": "pt_BR.UTF-8", **kept, "HOME": "/home/ordax", "USER": "ordax", "PATH": "/usr/bin:/bin",
            "XDG_RUNTIME_DIR": "/run/user", "WAYLAND_DISPLAY": "wayland-0", "PULSE_SERVER": "unix:/run/user/pulse",
            "XDG_SESSION_TYPE": "wayland", "GDK_BACKEND": "wayland", "ORDAX_FORGE": "1", "FORGE_HOME": "/home/ordax/forge"}


def enter(folder: str) -> None:
    """The room becomes the root; the desktop is no longer reachable from it."""
    os.chdir(ROOM)
    check(libc.syscall(PIVOT_ROOT, b".", b"run/old"), "pivot_root")
    os.chroot(".")
    os.chdir(folder)
    check(libc.umount2(b"/run/old", MNT_DETACH), "umount the desktop")
    os.rmdir("/run/old")
    try:
        # Short of memory, a page goes before the desktop. No text file here:
        # Python's codecs stayed in the root that is gone.
        score = os.open("/proc/self/oom_score_adj", os.O_WRONLY)
        os.write(score, b"200")
        os.close(score)
    except OSError:
        pass


def leave_root() -> None:
    os.setgroups([])
    os.setresgid(USER_ID, USER_ID, USER_ID)
    os.setresuid(USER_ID, USER_ID, USER_ID)
    check(libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0), "no_new_privs")
    # Changing user clears it: the browser never outlives the desktop.
    check(libc.prctl(PR_SET_PDEATHSIG, SIGTERM, 0, 0, 0), "pdeathsig")


def main(arguments: list[str]) -> None:
    engine, app, home, downloads, runtime, fonts = arguments[:6]
    os.umask(0o027)
    # Leaving the runtime's chroot first: a user namespace is refused inside one.
    os.chdir(HOST_ROOT)
    os.chroot(".")
    os.unshare(CLONE_NEWNS)
    mount("none", "/", None, MS_REC | MS_PRIVATE)
    os.makedirs(ROOM, 0o755, exist_ok=True)
    attach_engine(engine)
    furnish(app, home, downloads, runtime, fonts)
    enter("/app")
    leave_root()
    program = "/app/chrome" if is_chrome("/app") else "/opt/electron/electron"
    os.execve(program, [program, "--ozone-platform=wayland", *arguments[6:]], environment())


if __name__ == "__main__":
    main(sys.argv[1:])
