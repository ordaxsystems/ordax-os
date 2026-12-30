#!/usr/bin/env python3
"""Join the delta to the extracted base and write the EROFS: assemble.py WORK OUT

Prints one line per item with its size in the same EROFS format, checks
that every file has all its libraries and ends with the image's sha256.
"""
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("surface_build", HERE.parent / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

LIB = "usr/lib/"
GST = LIB + "gstreamer-1.0/"
# item: {package built by build.sh: files it contributes (glob patterns)}
ITEMS = {
    "hardware video": {
        "libva": [LIB + "libva.so.*", LIB + "libva-drm.so.*"],
        "i965": [LIB + "va/i965_drv_video.so"],
        "gstva": [LIB + "libgstva-1.0.so.*", GST + "libgstva.so"],
    },
    "camera": {
        "gudev": [LIB + "libgudev-1.0.so.*"],
        "gstbase": [GST + "libgstvideorate.so"],
        "gstgood": [GST + "libgstvideo4linux2.so", GST + "libgstjpeg.so"],
    },
    "fonts": {"fonts": ["usr/share/fonts/ordax/*.ttf"]},
    "print": {
        "libusb": [LIB + "libusb-1.0.so.*"],
        "lcms": [LIB + "liblcms2.so.*"],
        "qpdf": [LIB + "libqpdf.so.*"],
        "poppler": [LIB + "libpoppler.so.*", LIB + "libpoppler-cpp.so.*"],
        "cups": ["etc/**/*", LIB + "libcups*.so.*", LIB + "cups/**/*", "usr/bin/*", "usr/sbin/*",
                 "usr/share/cups/**/*"],
        "cups-filters": [LIB + "libcupsfilters.so.*", LIB + "libfontembed.so.*", LIB + "cups/**/*",
                         "usr/bin/driverless*", "usr/share/cups/**/*"],
    },
    "audio": {
        "ogg": [LIB + "libogg.so.*"],
        "vorbis": [LIB + "libvorbis.so.*", LIB + "libvorbisenc.so.*"],
        "gstbase": [GST + "libgstogg.so", GST + "libgstvorbis.so"],
        "gstgood": [GST + "libgstid3demux.so"],
    },
    "bluetooth": {
        "readline": [LIB + "libreadline.so.*"],
        "sbc": [LIB + "libsbc.so.*"],
        "bluez": ["etc/bluetooth/*", LIB + "libbluetooth.so.*", "usr/bin/bluetoothctl",
                  "usr/libexec/bluetooth/bluetoothd", "usr/share/dbus-1/system.d/*"],
        "pipewire": [LIB + "spa-0.2/bluez5/*", "usr/share/spa-0.2/bluez5/*"],
    },
}
# Web pages, developer tools, test files, legacy PPDs and the network
# printer browser: driverless queues use none of them.
DROP = re.compile(
    r"usr/bin/(ippeveprinter|ipptool|ppd.*|cups-config|cupstestppd)|usr/sbin/cups-browsed"
    r"|usr/lib/cups/(cgi-bin|backend/implicitclass|daemon/cups-lpd)(/.*)?"
    r"|usr/share/cups/(doc-root|examples|ipptool|templates|drv|data/form_.*)(/.*)?|etc/cups/.*\.(default|conf)")


def files_of(work: Path, item: str) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for package, patterns in ITEMS[item].items():
        top = work / "i" / package
        for pattern in patterns:
            hits = [p for p in top.glob(pattern) if p.is_symlink() or p.is_file()]
            names = {str(p.relative_to(top)): p for p in hits}
            keep = {n: p for n, p in names.items() if not DROP.fullmatch(n)}
            if not hits:
                raise SystemExit(f"{package} did not provide {pattern}")
            found.update(keep)
    return dict(sorted(found.items()))


def is_elf(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(4) == b"\x7fELF"


def install(files: dict[str, Path], root: Path, replace: bool = False) -> None:
    for name, source in files.items():
        target = root / name
        if (target.exists() or target.is_symlink()) and not replace:
            raise SystemExit(f"already in the base runtime: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            target.symlink_to(os.readlink(source))
            continue
        shutil.copyfile(source, target)
        # cupsd runs a backend as root when others cannot read it (ipp, lpd).
        target.chmod(source.stat().st_mode & 0o777)
        if is_elf(target):
            subprocess.run(["strip", "--strip-unneeded", target], check=True)


def erofs(root: Path, image: Path) -> None:
    image.unlink(missing_ok=True)
    # Image identity follows its content, as in build.py.
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        name = str(path.relative_to(root)).encode()
        if path.is_symlink():
            digest.update(b"l" + name + b"\0" + os.readlink(path).encode())
        elif path.is_file():
            digest.update(b"f%o" % path.stat().st_mode + name + b"\0" + hashlib.sha256(path.read_bytes()).digest())
        else:
            digest.update(b"d" + name)
    subprocess.run([
        "mkfs.erofs", "--quiet", f"-z{build.EROFS_COMPRESSION},{build.EROFS_COMPRESSION_LEVEL}",
        "-C", str(build.EROFS_MAX_PCLUSTER_BYTES), "-T", "0",
        "-U", str(build.uuid.uuid5(build.UUID_NAMESPACE, digest.hexdigest())),
        "-L", "ORDAX-SURFACE", "--all-root", str(image), str(root)], check=True, stdout=subprocess.DEVNULL)


def check_libraries(root: Path, files: list[str]) -> None:
    provided = {p.name for d in ("lib", "usr/lib") for p in (root / d).iterdir()}
    for name in files:
        path = root / name
        if path.is_symlink() or not is_elf(path):
            continue
        dynamic = subprocess.run(["readelf", "-dW", path], capture_output=True, text=True, check=True).stdout
        missing = set(re.findall(r"\(NEEDED\).*\[(.+)\]", dynamic)) - provided
        if missing:
            raise SystemExit(f"{name} needs {sorted(missing)}")


def main() -> None:
    work, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    root, scratch = work / "root", work / "item"
    shutil.rmtree(root, ignore_errors=True)
    subprocess.run(["cp", "-a", work / "base", root], check=True)
    added: list[str] = []
    for item in ITEMS:
        files = files_of(work, item)
        shutil.rmtree(scratch, ignore_errors=True)
        install(files, scratch)
        erofs(scratch, work / "item.erofs")
        print(f"{item}: {len(files)} files, {(work / 'item.erofs').stat().st_size / 1e6:.2f} MB")
        install(files, root)
        added += files
    shutil.rmtree(scratch)
    (work / "item.erofs").unlink()
    rule = root / "lib/udev/rules.d/70-usb-printers.rules"
    shutil.copyfile(work / "s/buildroot/package/cups/70-usb-printers.rules", rule)
    # The users Buildroot's cups package creates.
    for name, line in (("passwd", "lp:x:104:7::/var/spool/lpd:/bin/false"), ("group", "lpadmin:x:108:"),
                       ("shadow", "lp:*:::::::")):
        path = root / "etc" / name
        text = path.read_text()
        key = line.split(":")
        taken = {row.split(":")[2] for row in text.splitlines()} if name != "shadow" else set()
        if text.startswith(key[0] + ":") or f"\n{key[0]}:" in text or key[2] in taken:
            raise SystemExit(f"/etc/{name} already has {key[0]} or its id")
        path.write_text(text.rstrip("\n") + "\n" + line + "\n")
    check_libraries(root, added)
    # A stale font cache would be rebuilt at every boot. It is keyed by the
    # directory times, which are 0 in the image.
    fonts = root / "usr/share/fonts"
    for path in [fonts, *fonts.rglob("*")]:
        os.utime(path, (0, 0))
    shutil.rmtree(root / "var/cache/fontconfig")
    (root / "var/cache/fontconfig").mkdir()
    subprocess.run(["env", "-i", "PATH=/usr/sbin:/usr/bin:/bin", "SOURCE_DATE_EPOCH=0", "chroot", root, "/usr/bin/fc-cache", "-s"], check=True)
    shutil.rmtree(root / "root/.cache", ignore_errors=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    erofs(root, out)
    subprocess.run(["fsck.erofs", str(out)], check=True, stdout=subprocess.DEVNULL)
    print(f"{out}: {out.stat().st_size} bytes, sha256 {build.sha256_file(out)}")


main()
