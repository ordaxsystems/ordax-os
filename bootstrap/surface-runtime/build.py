#!/usr/bin/env python3
"""Build the one canonical Alpine-free OrdaX Surface runtime using Buildroot.

Physical media and Stable publication remain separately gated.
"""
from __future__ import annotations

import argparse
import codecs
import fcntl
import fnmatch
import hashlib
import json
import os
import posixpath
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = HERE / "source.json"
BASE_SOURCE = ROOT / "bootstrap/independent-base/source.json"
CONFIG = HERE / "configs/ordax_surface_defconfig"
UUID_NAMESPACE = uuid.UUID("9dc9e517-2e1e-54df-b408-49215ac9ab12")
# Slim EROFS: LZ4HC level 12 writes the same on-disk LZ4 format the
# kernel already decompresses (CONFIG_EROFS_FS_ZIP), so runtime read
# speed is unchanged; only mkfs time grows. The default physical
# cluster equals the 4 KiB block size, which caps the ratio on the
# large binaries that dominate this image (WebKitGTK, Mesa/LLVM,
# QEMU, podman); 64 KiB big-pcluster (kernel >= 5.13, pinned 6.6)
# is the documented size/sequential-read sweet spot for USB media.
EROFS_COMPRESSION = "lz4hc"
EROFS_COMPRESSION_LEVEL = 12
EROFS_MAX_PCLUSTER_BYTES = 65536

def _arch_profile():
    """Per-arch constants from bootstrap/arch/arch_profiles.py (SSOT)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ordax_arch_profiles", ROOT / "bootstrap/arch/arch_profiles.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    # Planned arch refuses named here instead of building/proving
    # x86_64 constants under an arm64 label.
    try:
        return module.require_implemented(what=Path(__file__).name)
    except module.ArchError as exc:
        raise SystemExit(str(exc)) from exc


ARCH = _arch_profile()

HASH = re.compile(r"[0-9a-f]{64}\Z")
SURFACE_NATIVE_PATHS = {
    "bin/udevadm": "usr/bin/udevadm",
    "usr/lib/udev/rules.d/60-input-id.rules": "lib/udev/rules.d/60-input-id.rules",
}
SURFACE_COMPAT_LINKS = {
    "bin/udevadm": "../usr/bin/udevadm",
    "usr/lib/udev/rules.d/60-input-id.rules": "../../../../lib/udev/rules.d/60-input-id.rules",
}


class SurfaceBuildError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SurfaceBuildError(f"cannot read contract {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise SurfaceBuildError(f"contract must be an object: {path}")
    return value


def contracts() -> tuple[dict, dict]:
    source = load_json(SOURCE)
    base = load_json(BASE_SOURCE)
    if source.get("$schema") != "prototype-ordax.surface-runtime-source/1":
        raise SurfaceBuildError("unexpected canonical Surface runtime schema")
    if source.get("status") != "candidate-not-promotable":
        raise SurfaceBuildError("canonical Surface runtime may not be promotable")
    if source.get("buildroot_source_contract") != BASE_SOURCE.relative_to(ROOT).as_posix():
        raise SurfaceBuildError("Buildroot source SSOT drift")
    if source.get("architecture") != "x86_64" or source.get("libc") != "musl":
        raise SurfaceBuildError("Surface runtime architecture/libc drift")
    if source.get("first_boot_offline_required") is not True:
        raise SurfaceBuildError("first Surface boot must remain offline-capable")
    if source.get("network_package_install_during_boot_allowed") is not False:
        raise SurfaceBuildError("boot-time package installation is forbidden")
    if source.get("package_manager_in_runtime_allowed") is not False:
        raise SurfaceBuildError("runtime package manager is forbidden")
    artifact = source.get("artifact")
    if not isinstance(artifact, dict):
        raise SurfaceBuildError("artifact contract missing")
    if artifact.get("filesystem") != "erofs" or artifact.get("compression") != EROFS_COMPRESSION:
        raise SurfaceBuildError("Surface runtime artifact must remain EROFS/LZ4HC")
    if artifact.get("max_pcluster_bytes") != EROFS_MAX_PCLUSTER_BYTES:
        raise SurfaceBuildError("Surface runtime EROFS cluster size drift")
    if artifact.get("label") != "ORDAX-SURFACE":
        raise SurfaceBuildError("Surface runtime label drift")
    if artifact.get("physical_artifact_authorized") is not False:
        raise SurfaceBuildError("physical artifact authorization forbidden")
    if artifact.get("stable_promotion_authorized") is not False:
        raise SurfaceBuildError("Stable promotion authorization forbidden")

    required = source.get("required_runtime_paths")
    forbidden = source.get("forbidden_runtime_paths")
    if not isinstance(required, list) or not required or not isinstance(forbidden, list) or not forbidden:
        raise SurfaceBuildError("runtime path policy missing")
    for group, paths in (("required", required), ("forbidden", forbidden)):
        if len(paths) != len(set(paths)):
            raise SurfaceBuildError(f"duplicate {group} runtime path")
        for path in paths:
            if not isinstance(path, str) or not path or path.startswith("/") or ".." in Path(path).parts:
                raise SurfaceBuildError(f"unsafe {group} runtime path: {path!r}")
    if set(required) & set(forbidden):
        raise SurfaceBuildError("runtime path policy overlaps")
    if not set(SURFACE_NATIVE_PATHS).issubset(required):
        raise SurfaceBuildError("Surface native/compatibility paths are not part of required runtime ABI")
    if not set(SURFACE_COMPAT_LINKS).issubset(required):
        raise SurfaceBuildError("Surface compatibility paths are not part of required runtime ABI")

    if base.get("$schema") != "prototype-ordax.independent-base-experiment/1":
        raise SurfaceBuildError("canonical Independent Base source contract changed")
    buildroot = base.get("buildroot")
    if not isinstance(buildroot, dict):
        raise SurfaceBuildError("canonical Buildroot source missing")
    expected_url = f"https://buildroot.org/downloads/buildroot-{buildroot.get('version', '')}.tar.xz"
    if buildroot.get("url") != expected_url or not HASH.fullmatch(str(buildroot.get("sha256", ""))):
        raise SurfaceBuildError("canonical Buildroot source is not pinned")
    return source, base


def run(argv: list[str], *, cwd: Path | None = None, bounded: bool = False) -> str:
    if bounded:
        try:
            with subprocess.Popen(
                argv,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            ) as process:
                assert process.stdout is not None
                # read() buffered 64 KiB silently, leaving a multi-hour
                # Buildroot/LLVM/WebKit job without progress diagnostics.
                # read1() exposes available bytes immediately; stream while
                # retaining only a bounded failure tail in memory.
                tail = bytearray()
                decoder = codecs.getincrementaldecoder("utf-8")("replace")
                for chunk in iter(lambda: process.stdout.read1(65536), b""):
                    tail.extend(chunk)
                    if len(tail) > 20000:
                        del tail[:-20000]
                    visible = decoder.decode(chunk)
                    if visible:
                        sys.stdout.write(visible)
                        sys.stdout.flush()
                remaining = decoder.decode(b"", final=True)
                if remaining:
                    sys.stdout.write(remaining)
                    sys.stdout.flush()
                code = process.wait()
        except OSError as exc:
            raise SurfaceBuildError(f"cannot run {' '.join(argv)}: {exc}") from exc
        output = bytes(tail).decode("utf-8", errors="replace")
        if code:
            raise SurfaceBuildError(f"{' '.join(argv)} failed ({code}):\n{output}")
        return output
    try:
        result = subprocess.run(argv, cwd=cwd, check=False, text=True, capture_output=True)
    except OSError as exc:
        raise SurfaceBuildError(f"cannot run {' '.join(argv)}: {exc}") from exc
    output = result.stdout + result.stderr
    if result.returncode:
        raise SurfaceBuildError(f"{' '.join(argv)} failed ({result.returncode}):\n{output[-20000:]}")
    return output


def source_archive(base: dict, cache: Path) -> Path:
    buildroot = base["buildroot"]
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / f"buildroot-{buildroot['version']}.tar.xz"
    expected = buildroot["sha256"]
    if target.is_file() and sha256_file(target) == expected:
        return target
    part = target.with_suffix(".part")
    part.unlink(missing_ok=True)
    try:
        with urllib.request.urlopen(buildroot["url"], timeout=120) as response:
            with part.open("wb") as stream:
                shutil.copyfileobj(response, stream)
        if sha256_file(part) != expected:
            raise SurfaceBuildError("Buildroot archive SHA-256 mismatch")
        part.replace(target)
        return target
    finally:
        part.unlink(missing_ok=True)


def safe_unpack(archive: Path, work: Path, version: str) -> Path:
    expected_root = f"buildroot-{version}"
    with tarfile.open(archive, "r:xz") as bundle:
        members = bundle.getmembers()
        symlink_names = {member.name for member in members if member.issym()}
        for member in members:
            parts = Path(member.name).parts
            if not parts or parts[0] != expected_root or ".." in parts or member.name.startswith("/"):
                raise SurfaceBuildError(f"unsafe Buildroot archive path: {member.name}")
            if any(member.name.startswith(link + "/") for link in symlink_names):
                raise SurfaceBuildError(f"Buildroot archive traversal through symlink: {member.name}")
        bundle.extractall(work, filter="fully_trusted")
    source = work / expected_root
    if not (source / "Makefile").is_file():
        raise SurfaceBuildError("Buildroot source tree incomplete")
    return source


def source_commit() -> str:
    value = os.environ.get("ORDAX_SOURCE_COMMIT", "").strip().lower()
    if not value:
        value = run(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).strip().lower()
    if re.fullmatch(r"[0-9a-f]{40}", value) is None:
        raise SurfaceBuildError("source commit must be lowercase 40-hex")
    return value


def normalized_member_name(name: str) -> str:
    # Only an explicit tar root entry may normalize to an empty path.
    while name.startswith("./"):
        name = name[2:]
    if name in ("", "."):
        return ""
    path = name.rstrip("/")
    if (
        name.startswith("/")
        or "\\" in name
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
        or any(part in ("", ".", "..") for part in path.split("/"))
    ):
        raise SurfaceBuildError(f"unsafe Surface runtime tar member: {name!r}")
    return path


def indexed_rootfs_members(archive: tarfile.TarFile) -> dict[str, tarfile.TarInfo]:
    """Never let a later tar member shadow an earlier verified member."""
    result: dict[str, tarfile.TarInfo] = {}
    for member in archive.getmembers():
        name = normalized_member_name(member.name)
        if not name:
            if not member.isdir():
                raise SurfaceBuildError("non-directory tar root entry")
            continue
        if name in result:
            raise SurfaceBuildError(f"duplicate Surface runtime tar member: {name}")
        result[name] = member
    return result


def _resolved_member(
    members: dict[str, tarfile.TarInfo], path: str
) -> tarfile.TarInfo | None:
    """Resolve a runtime path component by component through in-image links.

    A link may sit at any component, not only the last one: Buildroot's
    tzdata exposes whole zone directories through a single symlink
    (usr/share/zoneinfo/America -> posix/America), so the canonical zone
    paths have no tar member of their own yet resolve to real files.
    Returns the member the path resolves to, or None when some component
    has no target. Unsafe, cyclic or image-escaping links raise, as does
    traversal through a non-directory member.
    """
    seen: set[str] = set()
    parts = path.split("/")
    prefix: list[str] = []
    index = 0
    hops = 0
    while index < len(parts):
        candidate = "/".join([*prefix, parts[index]])
        member = members.get(candidate)
        last = index == len(parts) - 1
        if member is None:
            if last:
                return None
            # Tar producers are not required to record every directory;
            # keep walking and let the leaf lookup decide.
            prefix.append(parts[index])
            index += 1
            continue
        if member.isdir():
            if last:
                return member
            prefix.append(parts[index])
            index += 1
            continue
        if member.issym() or member.islnk():
            hops += 1
            if hops > 32:
                raise SurfaceBuildError(f"cyclic or overlong Surface runtime link: {path}")
            target = member.linkname
            if not target or "\\" in target or any(ord(char) < 32 for char in target):
                raise SurfaceBuildError(f"unsafe Surface runtime link target: {path}")
            if member.issym() and not target.startswith("/"):
                base = "/".join(prefix)
                joined = posixpath.join(base, target) if base else target
            else:
                # Absolute symlinks are image-relative; hardlink names
                # are already recorded relative to the image root.
                joined = target.lstrip("/")
            rest = parts[index + 1:]
            rewritten = posixpath.normpath("/".join([joined, *rest]) if rest else joined)
            rewritten = normalized_member_name(rewritten)
            if not rewritten:
                return None
            if rewritten in seen:
                raise SurfaceBuildError(f"cyclic or overlong Surface runtime link: {path}")
            seen.add(rewritten)
            parts = rewritten.split("/")
            prefix = []
            index = 0
            continue
        if last:
            return member
        raise SurfaceBuildError(f"Surface runtime required path is not a file: {path}")
    return None


def resolve_runtime_file(
    members: dict[str, tarfile.TarInfo], path: str
) -> tarfile.TarInfo:
    """Follow in-image file links; reject dangling, cyclic or escaping links."""
    member = _resolved_member(members, path)
    if member is None:
        raise SurfaceBuildError(f"Surface runtime required path has no target: {path}")
    if not member.isfile():
        raise SurfaceBuildError(f"Surface runtime required path is not a file: {path}")
    if member.size <= 0:
        raise SurfaceBuildError(f"Surface runtime required file is empty: {path}")
    return member


def _compat_symlink(path: str, target: str) -> tarfile.TarInfo:
    link = tarfile.TarInfo(path)
    link.type = tarfile.SYMTYPE
    link.linkname = target
    link.mode = 0o777
    link.uid = link.gid = 0
    link.uname = link.gname = ""
    link.mtime = 0
    return link


def ensure_surface_runtime_path_compatibility(rootfs_tar: Path) -> dict[str, str]:
    """Preserve the current Surface path ABI without changing OrdaX consumers.

    Buildroot 2026.08/eudev uses split-/usr in this profile: udevadm is native at
    /usr/bin while udev rules are native under /lib/udev/rules.d. Expose only
    the compatibility paths required by the current Surface ABI and keep those
    native Buildroot locations authoritative.
    """
    with tarfile.open(rootfs_tar, "r:") as archive:
        members = indexed_rootfs_members(archive)

    pending: list[tarfile.TarInfo] = []
    links: dict[str, str] = {}
    for exposed, native in SURFACE_NATIVE_PATHS.items():
        native_member = members.get(native)
        if native_member is None or not native_member.isfile():
            raise SurfaceBuildError(f"Buildroot eudev did not provide /{native} for Surface ABI")
        if exposed == native:
            continue
        current = members.get(exposed)
        link_target = SURFACE_COMPAT_LINKS[exposed]
        if current is not None:
            # A persistent O= build may resume after the compatibility links
            # were appended but before mkfs.erofs/provenance completed.
            # Accept only our exact link ABI; never append duplicate members.
            if not current.issym() or current.linkname != link_target:
                raise SurfaceBuildError(
                    f"Buildroot now provides /{exposed} differently; review compatibility binding before changing ABI"
                )
        else:
            pending.append(_compat_symlink(exposed, link_target))
        links[exposed] = link_target

    if pending:
        with tarfile.open(rootfs_tar, "a:") as archive:
            for link in pending:
                archive.addfile(link)
    return links


def inspect_rootfs_tar(rootfs_tar: Path, source: dict) -> dict:
    if not rootfs_tar.is_file() or rootfs_tar.is_symlink():
        raise SurfaceBuildError("Buildroot rootfs.tar missing")
    with tarfile.open(rootfs_tar, "r:") as archive:
        by_name = indexed_rootfs_members(archive)
    names = set(by_name)
    required = set(source["required_runtime_paths"])
    # Presence is resolvability, not a literal tar member name: a required
    # path may be reachable only through a directory symlink recorded as
    # its own member (Buildroot tzdata exposes usr/share/zoneinfo/America
    # as a symlink to posix/America, where the zone files actually live).
    missing = sorted(
        path for path in required if _resolved_member(by_name, path) is None
    )
    if missing:
        raise SurfaceBuildError(f"Buildroot Surface runtime missing required paths: {missing}")
    python_hashlib = [
        name for name in names
        if re.fullmatch(r"usr/lib/python3\.\d+/lib-dynload/_hashlib(?:\.[^/]+)?\.so", name)
    ]
    if len(python_hashlib) != 1:
        raise SurfaceBuildError("Buildroot Surface runtime must contain the Python OpenSSL _hashlib extension")
    resolve_runtime_file(by_name, python_hashlib[0])
    # Mesa 26 carries the Gallium drivers (i915/crocus/iris/softpipe/
    # virgl) inside one versioned megadriver library: libEGL links
    # libgallium_dri directly and the GBM DRI backend (usr/lib/gbm/
    # dri_gbm.so, a required path above) does the same, so EGL/GBM
    # never dlopen per-driver files. The legacy usr/lib/dri/*_dri.so
    # names are only materialized by the dril install script, which
    # upstream builds solely for GLX/X11 consumers (Mesa src/meson.
    # build gates targets/dril on glx=dri, x11 or xcb); this
    # Wayland-only profile ships none of those consumers, so the
    # names legitimately never exist. Guard the capability in the
    # form Mesa 26 actually installs: exactly one megadriver,
    # resolved to a nonempty in-image file.
    mesa_megadriver = [
        name for name in names
        if re.fullmatch(r"usr/lib/libgallium-\d+\.\d+\.\d+\.so", name)
    ]
    if len(mesa_megadriver) != 1:
        raise SurfaceBuildError("Buildroot Surface runtime must contain exactly one Mesa Gallium megadriver (usr/lib/libgallium-<version>.so)")
    resolve_runtime_file(by_name, mesa_megadriver[0])
    # Names alone are not proof: resolve required executables and typelibs
    # to nonempty in-image files, including Buildroot's legitimate symlinks.
    for path in required - set(SURFACE_COMPAT_LINKS):
        target = resolve_runtime_file(by_name, path)
        if path in {
            "usr/bin/cage", "usr/bin/python3",
            "usr/bin/grim", "usr/bin/wlrctl", "usr/bin/wtype",
            "usr/bin/wlr-randr",
            "usr/bin/seatd-launch", "sbin/udevd", "bin/busybox",
            "bin/sh", "bin/mount", "bin/umount",
            # Owner devtools: guaranteed binaries from pinned Buildroot
            # 2026.08 packages (see ordax_surface_defconfig comments).
            "usr/bin/ssh", "usr/sbin/sshd", "usr/bin/ssh-keygen",
            "usr/bin/rsync",
            "usr/bin/nano", "usr/bin/vim",
            "usr/bin/tmux", "usr/bin/curl", "usr/bin/wget", "usr/bin/make",
        } and target.mode & 0o111 == 0:
            raise SurfaceBuildError(f"Surface runtime executable is not executable: {path}")

    native_requirements = {
        "usr/bin/udevadm": "Buildroot native /usr/bin/udevadm is missing",
        "lib/udev/rules.d/60-input-id.rules": "Buildroot native input udev rule is missing",
    }
    for path, message in native_requirements.items():
        member = by_name.get(path)
        if member is None or not member.isfile():
            raise SurfaceBuildError(message)
    for path, target in SURFACE_COMPAT_LINKS.items():
        member = by_name.get(path)
        if member is None or not member.issym() or member.linkname != target:
            raise SurfaceBuildError(f"Surface /{path} ABI is not bound to native Buildroot path")

    forbidden_hits: list[str] = []
    for forbidden in source["forbidden_runtime_paths"]:
        for name in names:
            if name == forbidden or name.startswith(forbidden.rstrip("/") + "/"):
                forbidden_hits.append(name)
    for name in names:
        basename = Path(name).name
        if basename == "apk" or name.startswith("lib/apk/") or name.startswith("etc/apk/"):
            forbidden_hits.append(name)
    if forbidden_hits:
        raise SurfaceBuildError(f"Alpine/APK payload leaked into Buildroot runtime: {sorted(set(forbidden_hits))[:20]}")

    # Size inventory: without per-area bytes every slimming decision
    # was a guess and image growth had no regression signal. Regular
    # files only; hardlinks counted once per name is avoided by
    # counting link members at zero (tar stores their size as 0).
    file_sizes = {
        name: member.size for name, member in by_name.items() if member.isfile()
    }
    top_level: dict[str, int] = {}
    for name, size in file_sizes.items():
        top = name.split("/", 1)[0] if "/" in name else name
        top_level[top] = top_level.get(top, 0) + size
    largest = sorted(file_sizes.items(), key=lambda item: (-item[1], item[0]))[:25]
    return {
        "member_count": len(by_name),
        "rootfs_file_bytes": sum(file_sizes.values()),
        "top_level_bytes": dict(sorted(top_level.items(), key=lambda item: -item[1])),
        "largest_files": [{"path": name, "bytes": size} for name, size in largest],
        "required_runtime_paths": sorted(required),
        "compatibility_links": dict(SURFACE_COMPAT_LINKS),
        "forbidden_runtime_paths_absent": True,
        "apk_runtime_absent": True,
    }


GRAPHICAL_KCONFIG_REQUIRED = (
        f"{ARCH['buildrootSymbol']}=y",
        "BR2_TOOLCHAIN_BUILDROOT_MUSL=y",
        "BR2_SHARED_LIBS=y",
        "BR2_PACKAGE_EUDEV=y",
        "BR2_PACKAGE_CAGE=y",
        "BR2_PACKAGE_WLR_RANDR=y",
        "BR2_PACKAGE_ORDAX_GRIM=y",
        "BR2_PACKAGE_ORDAX_WLRCTL=y",
        "BR2_PACKAGE_ORDAX_WTYPE=y",
        "BR2_PACKAGE_ORDAX_WL_CLIPBOARD=y",
        "BR2_PACKAGE_WEBKITGTK=y",
        "BR2_PACKAGE_WEBKITGTK_WAYLAND=y",
        "BR2_PACKAGE_LIBGTK3=y",
        "BR2_PACKAGE_LIBGTK3_WAYLAND=y",
        "BR2_PACKAGE_PYTHON3=y",
        "BR2_PACKAGE_PYTHON3_SSL=y",
        "BR2_TARGET_TZ_INFO=y",
        "BR2_PACKAGE_TZDATA=y",
        "BR2_PACKAGE_XZ=y",
        "BR2_PACKAGE_BZIP2=y",
        "BR2_PACKAGE_GIT=y",
        "BR2_PACKAGE_LIBCURL=y",
        "BR2_PACKAGE_OPENSSL=y",
        "BR2_PACKAGE_LIBOPENSSL_BIN=y",
        "BR2_PACKAGE_LIBCURL_OPENSSL=y",
        "BR2_PACKAGE_PYTHON_GOBJECT=y",
        "BR2_PACKAGE_GOBJECT_INTROSPECTION=y",
        "BR2_PACKAGE_XKEYBOARD_CONFIG=y",
        "BR2_PACKAGE_MESA3D_LLVM=y",
        "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_I915=y",
        "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_CROCUS=y",
        "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_IRIS=y",
        "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_NOUVEAU=y",
        "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_SOFTPIPE=y",
        # virtio Gallium + EGL/GLES/GBM were selected in the defconfig
        # but ungated: a silent Kconfig drop shipped a runtime whose
        # only working EGL was Intel/software. AMD Gallium stays in the
        # full profile (lean trim, 2026-12-14).
        "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_VIRGL=y",
        "BR2_PACKAGE_MESA3D_OPENGL_EGL=y",
        "BR2_PACKAGE_MESA3D_OPENGL_ES=y",
        "BR2_PACKAGE_MESA3D_GBM=y",
        "BR2_PACKAGE_SEATD=y",
    "BR2_PACKAGE_WEBKITGTK_HTTPS=y",
    "BR2_PACKAGE_WEBKITGTK_SANDBOX=y",
    "BR2_PACKAGE_PIPEWIRE=y",
    "BR2_PACKAGE_LUA=y",
    "BR2_PACKAGE_LUA_5_4=y",
    "BR2_PACKAGE_WIREPLUMBER=y",
    "BR2_PACKAGE_DBUS=y",
    # Browser video (2026-12-27): a parser, decoder or sink dropped by
    # Kconfig makes MediaSource report the codec as unsupported, so the
    # whole closure is gated, not only WEBKITGTK_MULTIMEDIA.
    "BR2_PACKAGE_WEBKITGTK_MULTIMEDIA=y",
    "BR2_PACKAGE_WEBKITGTK_USE_GSTREAMER_GL=y",
    "BR2_PACKAGE_GSTREAMER1=y",
    "BR2_PACKAGE_GSTREAMER1_PLUGIN_REGISTRY=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_LIB_OPENGL_EGL=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_LIB_OPENGL_GLES2=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_LIB_OPENGL_WAYLAND=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_APP=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_GIO=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_OPUS=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_PLAYBACK=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_AUDIOPARSERS=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_AUTODETECT=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_INTERLEAVE=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_ISOMP4=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_MATROSKA=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_PULSE=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_VPX=y",
    "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_OPUS=y",
    "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_VIDEOPARSERS=y",
    "BR2_PACKAGE_GST1_LIBAV=y",
    "BR2_PACKAGE_FFMPEG=y",
    # Daily use (2026-12-28): hardware video, camera, fonts, audio files, printing, Bluetooth.
    "BR2_PACKAGE_LIBVA=y",
    "BR2_PACKAGE_LIBVA_INTEL_DRIVER=y",
    "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_VA=y",
    "BR2_PACKAGE_LIBGUDEV=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_V4L2=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_JPEG=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_VIDEORATE=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_OGG=y",
    "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_VORBIS=y",
    "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_ID3DEMUX=y",
    "BR2_PACKAGE_ORDAX_FONTS=y",
    "BR2_PACKAGE_LIBUSB=y",
    "BR2_PACKAGE_CUPS=y",
    "BR2_PACKAGE_CUPS_FILTERS=y",
    "BR2_PACKAGE_POPPLER=y",
    "BR2_PACKAGE_BLUEZ5_UTILS=y",
    "BR2_PACKAGE_BLUEZ5_UTILS_CLIENT=y",
    "BR2_PACKAGE_BLUEZ5_UTILS_PLUGINS_AUDIO=y",
    "BR2_PACKAGE_BLUEZ5_UTILS_PLUGINS_HID=y",
    # Owner devtools: resolved-config proof that no devtool symbol was
    # silently dropped by unmet depends in pinned Buildroot 2026.08.
    "BR2_PACKAGE_BUSYBOX_SHOW_OTHERS=y",
    "BR2_PACKAGE_OPENSSH=y",
    "BR2_PACKAGE_OPENSSH_CLIENT=y",
    "BR2_PACKAGE_OPENSSH_SERVER=y",
    "BR2_PACKAGE_OPENSSH_KEY_UTILS=y",
    "BR2_PACKAGE_RSYNC=y",
    "BR2_PACKAGE_NANO=y",
    "BR2_PACKAGE_VIM=y",
    "BR2_PACKAGE_TMUX=y",
    "BR2_PACKAGE_LIBCURL_CURL=y",
    "BR2_PACKAGE_WGET=y",
    "BR2_PACKAGE_MAKE=y",
)


def resolved_kconfig(path: Path) -> dict[str, str]:
    """Read exact active assignments, never substrings or commented options."""
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if not value or value.startswith("#") or not value.startswith("BR2_"):
            continue
        if "=" not in value:
            raise SurfaceBuildError(f"invalid resolved Buildroot option: {value!r}")
        key, assigned = value.split("=", 1)
        if key in values:
            raise SurfaceBuildError(f"duplicate resolved Buildroot option: {key}")
        values[key] = assigned
    return values


def verify_build_config(build_dir: Path) -> str:
    config = build_dir / ".config"
    if not config.is_file():
        raise SurfaceBuildError("Buildroot generated .config missing")
    settings = resolved_kconfig(config)
    missing = [marker for marker in GRAPHICAL_KCONFIG_REQUIRED if settings.get(marker.split("=", 1)[0]) != "y"]
    if missing:
        raise SurfaceBuildError(f"Buildroot resolved config lost Surface requirements: {missing}")
    if settings.get("BR2_ROOTFS_MERGED_USR") == "y":
        raise SurfaceBuildError("Surface eudev compatibility binding requires the validated split-/usr layout")
    if settings.get("BR2_STATIC_LIBS") == "y":
        raise SurfaceBuildError("graphical Surface runtime cannot use static-only toolchain")
    return sha256_file(config)


def erofs_identity(image: Path) -> dict[str, str]:
    output = run(["blkid", "-p", "-o", "export", str(image)])
    values: dict[str, str] = {}
    for line in output.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


PERSISTENT_WORKSPACE_SCHEMA = "prototype-ordax.surface-buildroot-workspace/1"
HOSTED_MAKE_TIMEOUT_MINUTES = 330
PERSISTENT_MAKE_TIMEOUT_MINUTES = 690


def surface_make_timeout_minutes(*, persistent: bool) -> int:
    """Select a bounded make budget before the corresponding CI deadline.

    Hosted runners are disposable and limited to a six-hour CI job. Only
    a deliberately configured --work-dir selects the resumable Buildroot O=
    mode with the twelve-hour self-hosted CI job budget.
    """
    return PERSISTENT_MAKE_TIMEOUT_MINUTES if persistent else HOSTED_MAKE_TIMEOUT_MINUTES
PERSISTENT_WORKSPACE_INPUTS = (
    HERE / "build.py",
    HERE / "prepare_config.py",
    SOURCE,
    BASE_SOURCE,
    ROOT / "bootstrap/kernel/source.json",
    CONFIG,
)


def workspace_identity(base: dict) -> dict:
    """A Buildroot output tree is reusable only with identical native inputs.

    Do not include Surface UI/Internet application source: those are injected
    into the composition outside this immutable graphical EROFS build.
    """
    return {
        "$schema": PERSISTENT_WORKSPACE_SCHEMA,
        "buildroot_version": base["buildroot"]["version"],
        "buildroot_archive_sha256": base["buildroot"]["sha256"],
        "environment": os.environ.get("ORDAX_COMPONENT_CACHE_ENVIRONMENT", "local-unpinned"),
        "inputs": {
            path.relative_to(ROOT).as_posix(): sha256_file(path)
            for path in PERSISTENT_WORKSPACE_INPUTS
        },
    }


def materialize_surface_workspace(archive: Path | None, base: dict, work: Path) -> Path:
    """Create once, or resume at exactly the original absolute workspace path.

    Interrupted extraction without a sealed marker is never silently trusted.
    A mismatched input or runner environment must be explicitly rebuilt in a
    different fingerprinted workspace; there is no implicit destructive clean.
    """
    record = workspace_identity(base)
    marker = work / ".ordax-surface-workspace.json"
    if marker.is_symlink():
        raise SurfaceBuildError("persistent Surface workspace receipt is unsafe")
    version = base["buildroot"]["version"]
    source = work / f"buildroot-{version}"
    if marker.exists():
        if not marker.is_file():
            raise SurfaceBuildError("persistent Surface workspace receipt is invalid")
        try:
            stored = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SurfaceBuildError("persistent Surface workspace receipt is corrupt") from exc
        if stored != record:
            raise SurfaceBuildError("persistent Surface workspace native inputs changed")
        if (source.is_symlink() or (source / "Makefile").is_symlink()
                or not (source / "Makefile").is_file()):
            raise SurfaceBuildError("persistent Surface Buildroot source tree is incomplete or redirected")
        return source
    if any(path.name != ".ordax-workspace.lock" for path in work.iterdir()):
        raise SurfaceBuildError("unsealed persistent Surface workspace cannot be resumed")
    if archive is None:
        raise SurfaceBuildError("first persistent Buildroot extraction requires a pinned archive")
    source = safe_unpack(archive, work, version)
    staged = work / ".ordax-surface-workspace.json.tmp"
    with staged.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    staged.replace(marker)
    return source


PERSISTENT_CONFIG_RECEIPT_SCHEMA = "prototype-ordax.surface-resolved-kconfig/1"


def prepare_surface_config(
    tree: Path, build_dir: Path, config: Path, work: Path, *,
    persistent: bool,
) -> str:
    """Skip Kconfig regeneration only after verifying an immutable receipt.

    Buildroot's defconfig rewrites .config and can invalidate its stamps.
    Never claim a resumable O= without an exact, locally sealed .config.
    """
    receipt = work / ".ordax-surface-resolved-config.json"
    resolved = build_dir / ".config"
    # A sealed .config cannot authorize an O= tree (or a generated
    # defconfig) redirected outside the trusted persistent workspace.
    if persistent and (build_dir.is_symlink() or config.is_symlink()):
        raise SurfaceBuildError("persistent Surface build directory or defconfig is redirected")
    if receipt.is_symlink() or resolved.is_symlink():
        raise SurfaceBuildError("persistent Surface config receipt is unsafe")
    source_sha = sha256_file(config)
    if persistent and receipt.exists():
        if not receipt.is_file() or not resolved.is_file():
            raise SurfaceBuildError("persistent Surface resolved config is missing")
        try:
            record = json.loads(receipt.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SurfaceBuildError("persistent Surface resolved config receipt corrupt") from exc
        if (record.get("$schema") != PERSISTENT_CONFIG_RECEIPT_SCHEMA
                or record.get("defconfig_sha256") != source_sha):
            raise SurfaceBuildError("persistent Surface resolved defconfig changed")
        actual = verify_build_config(build_dir)
        if record.get("resolved_config_sha256") != actual:
            raise SurfaceBuildError("persistent Surface resolved config bytes changed")
        return actual
    if persistent and (receipt.exists() or resolved.exists()):
        raise SurfaceBuildError("unsealed persistent Surface resolved config cannot be resumed")
    run([
        "make", "-C", str(tree), f"O={build_dir}",
        f"BR2_EXTERNAL={HERE / 'external'}",
        f"BR2_DEFCONFIG={config}", "defconfig",
    ])
    resolved_sha = verify_build_config(build_dir)
    if persistent:
        value = {
            "$schema": PERSISTENT_CONFIG_RECEIPT_SCHEMA,
            "defconfig_sha256": source_sha,
            "resolved_config_sha256": resolved_sha,
        }
        temporary = work / ".ordax-surface-resolved-config.json.tmp"
        if temporary.is_symlink():
            raise SurfaceBuildError("persistent Surface config temporary path is unsafe")
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(receipt)
    return resolved_sha


# --- Symbol sidecar (host-side crash symbolication) -----------------------
# The shipped EROFS keeps the Buildroot default stripped libraries; the
# defconfig is deliberately NOT switched to BR2_ENABLE_DEBUG /
# BR2_STRIP_none, because that would change the artifact the QEMU gate
# proves. Instead, when explicitly requested (--symbol-sidecar), the
# build retains the unstripped copies of the crash-relevant libraries
# from the Buildroot staging tree next to the artifact, each verified by
# GNU build-id against the stripped library that actually shipped in
# the rootfs. The sidecar is evidence for host-side addr2line/gdb use
# with a rescued core dump; it never enters the image and no consumer
# is required to fetch it. Symbolication stays host-side (no gdb in
# the image) by the decision recorded in the F49 audit.
SYMBOL_SIDECAR_SCHEMA = "prototype-ordax.surface-symbol-sidecar/1"
SYMBOL_SIDECAR_ARCHIVE = "surface-symbol-sidecar.tar"
SYMBOL_SIDECAR_MANIFEST = "surface-symbol-sidecar.json"
SYMBOL_SIDECAR_LIB_PATTERNS = (
    "libwebkit2gtk-*.so*",
    "libjavascriptcoregtk-*.so*",
    "libEGL.so*",
    "libgbm.so*",
    "libstdc++.so*",
    "*_dri.so",
)


def _elf_sections(stream) -> list[tuple[str, int, int, int]]:
    """(name, type, offset, size) per section of an ELF file stream."""
    stream.seek(0)
    ident = stream.read(16)
    if len(ident) != 16 or ident[:4] != b"\x7fELF":
        raise SurfaceBuildError("symbol sidecar candidate is not an ELF file")
    endian = "<" if ident[5] == 1 else ">"
    if ident[4] == 2:
        header = struct.unpack(endian + "HHIQQQIHHHHHH", stream.read(48))
        section_format, section_size = endian + "IIQQQQIIQQ", 64
    elif ident[4] == 1:
        header = struct.unpack(endian + "HHIIIIIHHHHHH", stream.read(40))
        section_format, section_size = endian + "IIIIIIIIII", 40
    else:
        raise SurfaceBuildError("symbol sidecar candidate has unknown ELF class")
    shoff, shentsize = header[5], header[10]
    shnum, shstrndx = header[11], header[12]
    if shoff == 0 or shentsize < section_size:
        return []

    def read_section(index: int) -> tuple[int, int, int, int, int, int]:
        stream.seek(shoff + index * shentsize)
        fields = struct.unpack(section_format, stream.read(section_size))
        return fields[0], fields[1], fields[4], fields[5], fields[6], fields[3]

    if shnum == 0:
        # Extended numbering: the real count is section 0's size field.
        shnum = read_section(0)[3]
    if shstrndx == 0xFFFF:
        shstrndx = read_section(0)[4]
    raw = [read_section(index) for index in range(shnum)]
    names = b""
    if 0 < shstrndx < len(raw):
        _, _, str_offset, str_size, _, _ = raw[shstrndx]
        stream.seek(str_offset)
        names = stream.read(str_size)

    def section_name(name_offset: int) -> str:
        end = names.find(b"\0", name_offset)
        if name_offset >= len(names) or end < 0:
            return ""
        return names[name_offset:end].decode("utf-8", "replace")

    return [
        (section_name(name), sh_type, offset, size)
        for name, sh_type, offset, size, _, _ in raw
    ]


def elf_build_id(stream) -> str | None:
    """GNU build-id (hex) from an ELF stream, or None when absent."""
    for _name, sh_type, offset, size in _elf_sections(stream):
        if sh_type != 7:  # SHT_NOTE
            continue
        stream.seek(offset)
        data = stream.read(size)
        position = 0
        while position + 12 <= len(data):
            namesz, descsz, note_type = struct.unpack_from("<III", data, position)
            name_start = position + 12
            desc_start = name_start + (namesz + 3) & ~3
            if desc_start + descsz > len(data):
                break
            if data[name_start:name_start + namesz].rstrip(b"\0") == b"GNU" and note_type == 3:
                return data[desc_start:desc_start + descsz].hex()
            position = desc_start + (descsz + 3) & ~3
    return None


def elf_file_build_id(path: Path) -> str | None:
    with path.open("rb") as stream:
        return elf_build_id(stream)


def elf_file_has_symtab(path: Path) -> bool:
    with path.open("rb") as stream:
        return any(name == ".symtab" for name, *_ in _elf_sections(stream))


def _sidecar_target_libraries(target_root: Path) -> dict[str, Path]:
    """Canonical runtime path -> shipped file for sidecar libraries."""
    lib_root = target_root / "usr" / "lib"
    if lib_root.is_symlink() or not lib_root.is_dir():
        raise SurfaceBuildError("Surface symbol sidecar target library tree is missing")
    found: dict[str, Path] = {}
    for path in sorted(lib_root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        if any(fnmatch.fnmatchcase(path.name, pattern)
               for pattern in SYMBOL_SIDECAR_LIB_PATTERNS):
            found[path.relative_to(target_root).as_posix()] = path
    return found


def collect_symbol_sidecar(
    *,
    target_root: Path,
    staging_root: Path,
    out_dir: Path,
    rootfs_tar_sha256: str,
    image: dict,
    resolved_config_sha256: str,
) -> dict:
    """Retain unstripped libraries verified by build-id next to the artifact.

    Every check runs before anything is written: a counterpart that is
    missing, stripped, or from another build fails the build by name
    instead of publishing a sidecar that would silently mislead a
    future symbolication.
    """
    targets = _sidecar_target_libraries(target_root)
    if not targets:
        raise SurfaceBuildError("Surface symbol sidecar found no shipped libraries to mirror")
    records: list[dict] = []
    for relative, target_path in sorted(targets.items()):
        staging_path = staging_root / relative
        if staging_path.is_symlink() or not staging_path.is_file():
            raise SurfaceBuildError(
                f"Surface symbol sidecar lacks an unstripped counterpart: {relative}")
        target_id = elf_file_build_id(target_path)
        if target_id is None:
            raise SurfaceBuildError(
                f"Surface symbol sidecar target library has no GNU build-id: {relative}")
        if elf_file_build_id(staging_path) != target_id:
            raise SurfaceBuildError(
                f"Surface symbol sidecar build-id mismatch: {relative}")
        if not elf_file_has_symtab(staging_path):
            raise SurfaceBuildError(
                f"Surface symbol sidecar counterpart is stripped: {relative}")
        stat = staging_path.stat()
        records.append({
            "path": relative,
            "member": relative,
            "build_id": target_id,
            "sha256": sha256_file(staging_path),
            "size": stat.st_size,
            "_staging_path": staging_path,
            "_inode": (stat.st_dev, stat.st_ino),
            "_mode": stat.st_mode & 0o777,
        })
    # Mesa DRI drivers are typically hardlinks to one megadriver: store
    # the bytes once and let the other runtime paths hardlink to it.
    canonical: dict[tuple[int, int], dict] = {}
    for record in records:
        canonical.setdefault(record["_inode"], record)
    archive_path = out_dir / SYMBOL_SIDECAR_ARCHIVE
    with tarfile.open(archive_path, "w") as archive:
        for record in records:
            info = tarfile.TarInfo(record["member"])
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            first = canonical[record["_inode"]]
            if first is record:
                info.type = tarfile.REGTYPE
                info.mode = record["_mode"]
                info.size = record["size"]
                with record["_staging_path"].open("rb") as stream:
                    archive.addfile(info, stream)
            else:
                info.type = tarfile.LNKTYPE
                info.linkname = first["member"]
                archive.addfile(info)
    manifest = {
        "$schema": SYMBOL_SIDECAR_SCHEMA,
        "rootfs_tar_sha256": rootfs_tar_sha256,
        "resolved_config_sha256": resolved_config_sha256,
        "image": {
            "name": image["name"],
            "sha256": image["sha256"],
            "uuid": image["uuid"],
        },
        "archive": {
            "name": SYMBOL_SIDECAR_ARCHIVE,
            "sha256": sha256_file(archive_path),
            "size": archive_path.stat().st_size,
        },
        "libraries": [
            {key: record[key] for key in ("path", "member", "build_id", "sha256", "size")}
            for record in records
        ],
    }
    manifest_path = out_dir / SYMBOL_SIDECAR_MANIFEST
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def validate_symbol_sidecar(out_dir: Path, provenance: dict) -> dict | None:
    """Verify a recorded sidecar against provenance; None when absent.

    Absence is the historical artifact shape and changes nothing. A
    sidecar that is present must be whole and keyed to this exact
    rootfs/image, or verification fails by name.
    """
    manifest_path = out_dir / SYMBOL_SIDECAR_MANIFEST
    if not manifest_path.exists() and not manifest_path.is_symlink():
        return None
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise SurfaceBuildError("Surface symbol sidecar manifest is missing or unsafe")
    manifest = load_json(manifest_path)
    if manifest.get("$schema") != SYMBOL_SIDECAR_SCHEMA:
        raise SurfaceBuildError("unexpected Surface symbol sidecar schema")
    if manifest.get("rootfs_tar_sha256") != provenance.get("rootfs_tar_sha256"):
        raise SurfaceBuildError("Surface symbol sidecar is keyed to another rootfs")
    image_meta = provenance.get("image") or {}
    sidecar_image = manifest.get("image") or {}
    if (sidecar_image.get("name") != image_meta.get("name")
            or sidecar_image.get("sha256") != image_meta.get("sha256")):
        raise SurfaceBuildError("Surface symbol sidecar is keyed to another image")
    archive_meta = manifest.get("archive") or {}
    archive_path = out_dir / SYMBOL_SIDECAR_ARCHIVE
    if (archive_meta.get("name") != SYMBOL_SIDECAR_ARCHIVE
            or archive_path.is_symlink() or not archive_path.is_file()
            or sha256_file(archive_path) != archive_meta.get("sha256")
            or archive_path.stat().st_size != archive_meta.get("size")):
        raise SurfaceBuildError("Surface symbol sidecar archive is missing or changed")
    libraries = manifest.get("libraries")
    if not isinstance(libraries, list) or not libraries:
        raise SurfaceBuildError("Surface symbol sidecar records no libraries")
    with tarfile.open(archive_path, "r:") as archive:
        members = {member.name: member for member in archive.getmembers()}
        for library in libraries:
            member = members.get(str(library.get("member", "")))
            seen: set[str] = set()
            while member is not None and (member.islnk() or member.issym()):
                if member.name in seen:
                    member = None
                    break
                seen.add(member.name)
                member = members.get(member.linkname)
            if member is None or not member.isfile():
                raise SurfaceBuildError(
                    f"Surface symbol sidecar member is missing: {library.get('path')}")
            stream = archive.extractfile(member)
            if stream is None:
                raise SurfaceBuildError(
                    f"Surface symbol sidecar member is unreadable: {library.get('path')}")
            digest = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
            if digest.hexdigest() != library.get("sha256"):
                raise SurfaceBuildError(
                    f"Surface symbol sidecar member bytes changed: {library.get('path')}")
            stream.seek(0)
            if elf_build_id(stream) != library.get("build_id"):
                raise SurfaceBuildError(
                    f"Surface symbol sidecar member build-id mismatch: {library.get('path')}")
    return manifest


def build(out_dir: Path, cache_dir: Path, jobs: int, *, persistent_work_dir: Path | None = None, symbol_sidecar: bool = False) -> dict:
    source, base = contracts()
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        raise SurfaceBuildError("Buildroot Surface candidate requires x86_64 Linux builder")
    if jobs < 1 or jobs > 64:
        raise SurfaceBuildError("jobs must be between 1 and 64")
    for program in ("make", "timeout", "mkfs.erofs", "fsck.erofs", "blkid"):
        if shutil.which(program) is None:
            raise SurfaceBuildError(f"required host build tool missing: {program}")
    if not CONFIG.is_file():
        raise SurfaceBuildError("Surface Buildroot defconfig missing")

    # Resolve only after rejecting redirected path components. Otherwise
    # Path.resolve() silently follows a symlinked artifact or download root,
    # allowing the producer to write outside its intended workspace even
    # though the final EROFS verifier correctly rejects the original link.
    for label, raw in (("output", out_dir), ("download cache", cache_dir)):
        path = Path(raw).absolute()
        if any(part.is_symlink() for part in (path, *path.parents)):
            raise SurfaceBuildError(f"Surface {label} path cannot be a symlink")
    out_dir = out_dir.resolve()
    cache_dir = cache_dir.resolve()
    if (out_dir == cache_dir or out_dir in cache_dir.parents
            or cache_dir in out_dir.parents):
        raise SurfaceBuildError("Surface output and download cache paths must be separate")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SurfaceBuildError("output directory must be empty")

    transient = persistent_work_dir is None
    work = None
    if not transient:
        work = Path(persistent_work_dir).absolute()
        # Reject redirected paths before resolve() follows an ancestor link.
        if any(part.is_symlink() for part in (work, *work.parents)):
            raise SurfaceBuildError("persistent Surface workspace cannot be a symlink")
        work = work.resolve(strict=False)
        # All three roots must be disjoint in both directions. An output or
        # download directory nested under the workspace would otherwise be
        # created first, poisoning the unsealed Buildroot resume path.
        if (work == out_dir or work == cache_dir
                or work in out_dir.parents or work in cache_dir.parents
                or out_dir in work.parents or cache_dir in work.parents):
            raise SurfaceBuildError("persistent Surface workspace must be separate from artifacts and cache")
        if work == ROOT or ROOT in work.parents:
            raise SurfaceBuildError("persistent workspace cannot write into the OS source")
    # No persistent workspace or cache roots are touched until the complete
    # path preflight succeeds.
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    lock_fd = None
    try:
        if transient:
            # Hosted CI supplies a stable, disposable path across attempts so
            # absolute compiler flags do not defeat ccache. It is never resumed.
            transient_root = os.environ.get("ORDAX_SURFACE_TRANSIENT_WORK_DIR")
            if transient_root:
                candidate = Path(transient_root)
                if not candidate.is_absolute() or any(
                    part.is_symlink() for part in (candidate, *candidate.parents)
                ):
                    raise SurfaceBuildError("transient Surface workspace path is unsafe")
                candidate = candidate.resolve()
                if any(candidate == root or candidate in root.parents or root in candidate.parents
                       for root in (out_dir, cache_dir, ROOT)):
                    raise SurfaceBuildError("transient Surface workspace must be separate from source, artifacts and cache")
                # Exclusive creation: never reuse or delete somebody else's tree.
                candidate.mkdir(mode=0o700, exist_ok=False)
                work = candidate
            else:
                work = Path(tempfile.mkdtemp(prefix="ordax-independent-surface-"))
        else:
            if work.is_symlink() or (work.exists() and not work.is_dir()):
                raise SurfaceBuildError("persistent Surface workspace path is unsafe")
            work.mkdir(parents=True, exist_ok=True, mode=0o700)
            # Refuse redirected child inputs before downloading the pinned
            # archive, regenerating Kconfig or invoking expensive make.
            if any((work / name).is_symlink() for name in
                   ("build", "ordax-surface-resolved.defconfig")):
                raise SurfaceBuildError("persistent Surface build paths are redirected")
            lock_file = work / ".ordax-workspace.lock"
            if lock_file.is_symlink():
                raise SurfaceBuildError("persistent workspace lock is unsafe")
            lock_fd = os.open(lock_file, os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise SurfaceBuildError("persistent Surface workspace is already building") from exc
        buildroot = base["buildroot"]
        # The sealed receipt identifies the exact pinned archive and all
        # native build inputs. A verified persistent workspace can resume
        # fully offline; initial extraction still fetches/verifies SHA-256.
        if transient:
            archive = source_archive(base, cache_dir)
            tree = safe_unpack(archive, work, buildroot["version"])
        else:
            receipt = work / ".ordax-surface-workspace.json"
            archive = None if receipt.exists() or receipt.is_symlink() else source_archive(base, cache_dir)
            tree = materialize_surface_workspace(archive, base, work)
        build_dir = work / "build"
        # The SSOT defconfig must stay immutable: resolve kernel headers into
        # a disposable build input, not into the checked-in source or cache key.
        config = CONFIG
        original = CONFIG.read_text(encoding="utf-8")
        if "BR2_KERNEL_HEADERS_VERSION=" not in original:
            config = work / "ordax-surface-resolved.defconfig"
            run([sys.executable, str(HERE / "prepare_config.py"), "materialize",
                 "--out", str(config)])
        resolved_config_sha = prepare_surface_config(
            tree, build_dir, config, work, persistent=not transient
        )
        # Leave 30 minutes before either CI job deadline for graceful
        # shutdown and verified cache/provenance publication. Only an explicit
        # resumable O= workspace permits the longer self-hosted budget.
        make_timeout_minutes = surface_make_timeout_minutes(persistent=not transient)
        print(
            f"ORDAX_SURFACE_MAKE_MODE={'persistent' if not transient else 'hosted'} "
            f"timeout_minutes={make_timeout_minutes}",
            flush=True,
        )
        # GNU timeout supervises the whole process group (no --foreground).
        run(["timeout", "--signal=TERM", "--kill-after=60s", f"{make_timeout_minutes}m",
             "make", "-C", str(tree), f"O={build_dir}",
             f"BR2_EXTERNAL={HERE / 'external'}", f"-j{jobs}"], bounded=True)
        resolved_config_sha_after = verify_build_config(build_dir)
        if resolved_config_sha_after != resolved_config_sha:
            raise SurfaceBuildError("Buildroot resolved config changed during build")

        rootfs_tar = build_dir / "images/rootfs.tar"
        compatibility_links = ensure_surface_runtime_path_compatibility(rootfs_tar)
        inventory = inspect_rootfs_tar(rootfs_tar, source)
        if inventory["compatibility_links"] != compatibility_links:
            raise SurfaceBuildError("Surface compatibility-link provenance drift")
        rootfs_sha = sha256_file(rootfs_tar)
        image_uuid = str(uuid.uuid5(UUID_NAMESPACE, rootfs_sha))
        image = out_dir / source["artifact"]["name"]
        run([
            "mkfs.erofs", "--tar=f",
            f"-z{EROFS_COMPRESSION},{EROFS_COMPRESSION_LEVEL}",
            "-C", str(EROFS_MAX_PCLUSTER_BYTES), "-T", "0",
            "-U", image_uuid, "-L", source["artifact"]["label"],
            "--all-root", str(image), str(rootfs_tar),
        ])
        run(["fsck.erofs", str(image)])
        identity = erofs_identity(image)
        if (
            identity.get("TYPE") != "erofs"
            or identity.get("LABEL") != source["artifact"]["label"]
            or identity.get("UUID", "").lower() != image_uuid
        ):
            raise SurfaceBuildError("generated Surface EROFS identity mismatch")

        provenance = {
            "$schema": "prototype-ordax.surface-runtime-provenance/1",
            "status": "candidate-not-promotable",
            "source_commit": source_commit(),
            "buildroot": {
                "version": buildroot["version"],
                "archive_sha256": buildroot["sha256"],
                "source_contract": source["buildroot_source_contract"],
            },
            "libc": source["libc"],
            "resolved_config_sha256": resolved_config_sha,
            "rootfs_tar_sha256": rootfs_sha,
            "runtime_inventory": inventory,
            "image": {
                "name": image.name,
                "filesystem": "erofs",
                "compression": EROFS_COMPRESSION,
                "compression_level": EROFS_COMPRESSION_LEVEL,
                "max_pcluster_bytes": EROFS_MAX_PCLUSTER_BYTES,
                "label": source["artifact"]["label"],
                "uuid": image_uuid,
                "sha256": sha256_file(image),
                "size": image.stat().st_size,
            },
            "first_boot_offline_required": True,
            "package_manager_present": False,
            "alpine_present": False,
            "physical_artifact_authorized": False,
            "stable_promotion_authorized": False,
        }
        destination = out_dir / "provenance.json"
        destination.write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if symbol_sidecar:
            # Opt-in only: the default build publishes exactly the
            # historical {EROFS, provenance.json} pair. The sidecar is
            # collected from this build's own O= tree (target holds the
            # stripped bytes that shipped; staging holds the unstripped
            # copies) and never feeds back into the image.
            collect_symbol_sidecar(
                target_root=build_dir / "target",
                staging_root=build_dir / "staging",
                out_dir=out_dir,
                rootfs_tar_sha256=rootfs_sha,
                image=provenance["image"],
                resolved_config_sha256=resolved_config_sha_after,
            )
        return provenance
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        if transient and work is not None:
            shutil.rmtree(work, ignore_errors=True)


def verify(out_dir: Path) -> dict:
    source, _ = contracts()
    # Reject redirected output roots before reading any candidate-owned bytes.
    # Following a symlink here could silently validate an unrelated EROFS.
    if any(part.is_symlink() for part in (out_dir, *out_dir.parents)) or not out_dir.is_dir():
        raise SurfaceBuildError("Surface output directory is missing or unsafe")
    provenance_path = out_dir / "provenance.json"
    if provenance_path.is_symlink() or not provenance_path.is_file():
        raise SurfaceBuildError("Surface provenance is missing or unsafe")
    provenance = load_json(provenance_path)
    if provenance.get("$schema") != "prototype-ordax.surface-runtime-provenance/1":
        raise SurfaceBuildError("unexpected provenance schema")
    if provenance.get("status") != "candidate-not-promotable":
        raise SurfaceBuildError("candidate status drift")
    if provenance.get("package_manager_present") is not False or provenance.get("alpine_present") is not False:
        raise SurfaceBuildError("candidate claims forbidden distribution payload")
    if provenance.get("physical_artifact_authorized") is not False or provenance.get("stable_promotion_authorized") is not False:
        raise SurfaceBuildError("candidate authorization drift")
    inventory = provenance.get("runtime_inventory", {})
    if inventory.get("compatibility_links") != SURFACE_COMPAT_LINKS:
        raise SurfaceBuildError("Surface compatibility binding is absent from provenance")
    if inventory.get("apk_runtime_absent") is not True or inventory.get("forbidden_runtime_paths_absent") is not True:
        raise SurfaceBuildError("runtime inventory does not prove Alpine/APK absence")
    image_meta = provenance.get("image")
    rootfs_digest = provenance.get("rootfs_tar_sha256")
    if not isinstance(image_meta, dict) or not isinstance(rootfs_digest, str) or not HASH.fullmatch(rootfs_digest):
        raise SurfaceBuildError("Surface runtime deterministic image provenance missing")
    artifact = source["artifact"]
    expected_uuid = str(uuid.uuid5(UUID_NAMESPACE, rootfs_digest))
    if (image_meta.get("name") != artifact["name"]
            or image_meta.get("filesystem") != "erofs"
            or image_meta.get("compression") != artifact["compression"]
            or image_meta.get("max_pcluster_bytes") != artifact["max_pcluster_bytes"]
            or image_meta.get("label") != artifact["label"]
            or image_meta.get("uuid") != expected_uuid):
        raise SurfaceBuildError("Surface runtime deterministic image metadata mismatch")
    image = out_dir / artifact["name"]
    if image.is_symlink() or not image.is_file() or sha256_file(image) != image_meta.get("sha256"):
        raise SurfaceBuildError("Surface runtime image digest or source mismatch")
    if image.stat().st_size != image_meta.get("size"):
        raise SurfaceBuildError("Surface runtime image size mismatch")
    run(["fsck.erofs", str(image)])
    identity = erofs_identity(image)
    if (identity.get("TYPE") != "erofs"
            or identity.get("LABEL") != artifact["label"]
            or identity.get("UUID", "").lower() != expected_uuid):
        raise SurfaceBuildError("Surface runtime EROFS identity/UUID mismatch")
    # A sidecar is optional evidence: absent changes nothing, present
    # must verify against this exact provenance.
    validate_symbol_sidecar(out_dir, provenance)
    return provenance


def check() -> None:
    source, base = contracts()
    text = CONFIG.read_text(encoding="utf-8")
    for forbidden in ("ALPINE", "APK", "BR2_PACKAGE_OPKG", "BR2_PACKAGE_RPM"):
        if forbidden in text.upper():
            raise SurfaceBuildError(f"forbidden distribution/package-manager marker in defconfig: {forbidden}")
    if source["build_profile"] != CONFIG.name:
        raise SurfaceBuildError("Surface Buildroot profile SSOT drift")
    if base["buildroot"]["version"] != "2026.08":
        raise SurfaceBuildError("Buildroot version changed; revalidate graphical profile before build")


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    build_parser = sub.add_parser("build")
    build_parser.add_argument("--out", type=Path, required=True)
    build_parser.add_argument("--cache", type=Path, required=True)
    build_parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    build_parser.add_argument("--work-dir", type=Path, help="Optional trusted persistent native Buildroot O= workspace")
    build_parser.add_argument("--symbol-sidecar", action="store_true",
                              help="Also retain the host-side symbol sidecar (unstripped libraries verified by build-id) next to the artifact; never changes the EROFS")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "check":
            check()
        elif args.command == "build":
            print(json.dumps(build(args.out, args.cache, args.jobs, persistent_work_dir=args.work_dir, symbol_sidecar=args.symbol_sidecar), sort_keys=True))
        elif args.command == "verify":
            print(json.dumps(verify(args.out), sort_keys=True))
        return 0
    except SurfaceBuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
