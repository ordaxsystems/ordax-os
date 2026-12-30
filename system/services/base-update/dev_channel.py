#!/usr/bin/env python3
"""Acquire a published OrdaX development Base candidate.

Development mode deliberately uses the public repository as its authority:
the exact requested commit when published, otherwise the nearest compatible
ancestor, the nearest published descendant (>= requested), or the most recent
published candidate. Whatever is chosen, its manifest and every asset are
fully hash-verified before use; resolution never relabels an artifact.
Production release signing remains a separate path.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tarfile
import time
import urllib.error
import urllib.request

SCHEMA = "prototype-ordax.dev-base-candidate/5"
PREVIOUS_SCHEMA = "prototype-ordax.dev-base-candidate/4"
LEGACY_SCHEMA = "prototype-ordax.dev-base-candidate/3"
COMPRESSED_SCHEMAS = {SCHEMA, PREVIOUS_SCHEMA}
REPOSITORY = "ordaxsystems/ordax-os"
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
MAX_MANIFEST_BYTES = 64 * 1024
MAX_KERNEL_BYTES = 64 * 1024 * 1024
MAX_INITRAMFS_BYTES = 128 * 1024 * 1024
MAX_ROOTFS_BYTES = 384 * 1024 * 1024
MAX_SURFACE_RUNTIME_BYTES = 2 * 1024 * 1024 * 1024
MIN_FREE_RESERVE_BYTES = 128 * 1024 * 1024
MAX_ROOTFS_EXPANDED_BYTES = 320 * 1024 * 1024
MAX_ROOTFS_MEMBERS = 200_000
ROOTFS_MARKER = ".ordax-rootfs-commit"
REQUIRED_ROOTFS_PATHS = (
    "bin/busybox",
    "bin/sh",
    "usr/bin/git",
    "sbin/ordax-dev-init",
    "sbin/ordax-hotplug",
    "usr/local/bin/ordax-network",
    "usr/local/bin/ordax-pull",
    "usr/local/bin/ordax-checkout-exchange",
    "usr/local/bin/ordax-usb-mountattr",
    "usr/local/bin/ordax-rollback",
    "usr/local/bin/ordax-run",
)
REQUIRED_ROOTFS_DIRS = (
    "state",
    "workspace",
    "home",
    "proc",
    "sys",
    "dev",
    "run",
)
DOWNLOAD_TIMEOUT_SECONDS = 45
ROOTFS_DOWNLOAD_TIMEOUT_SECONDS = 180
SURFACE_RUNTIME_DOWNLOAD_TIMEOUT_SECONDS = 900
# The urlopen timeout bounds a single socket operation only. A peer that
# keeps dribbling bytes inside every window would hold a download open
# forever, so each transfer as a whole also gets a budget: the
# per-operation timeout as grace plus the expected size at a minimum
# sustained rate.
DOWNLOAD_MIN_RATE_BYTES_PER_SECOND = 512 * 1024
MAX_RESOLUTION_HISTORY = 4096
MAX_PUBLISHED_REFS = 4096
IMPACT_POLICY = Path(__file__).resolve().with_name("dev-impact.awk")
IMPACT_POLICY_REPO_PATH = "system/services/base-update/dev-impact.awk"
HELPER_MANIFEST_REPO_PATH = "system/services/base-update/dev-helper-manifest.tsv"
RESOLUTION_STATE_NAME = "dev-base-resolution.json"
SURFACE_RUNTIME_OFFLINE_RELATIVE = Path(
    "runtime/native-surface/offline/native-surface-runtime.erofs"
)
SURFACE_RUNTIME_PIN_RELATIVE = Path(
    "runtime/native-surface/offline/owner-surface-runtime.sha256"
)
# The pin records the absolute on-device path so the initramfs handoff can
# run ``sha256sum -c`` after binding /state, exactly like the seeded pin.
SURFACE_RUNTIME_DEVICE_PATH = (
    "/state/ordax/runtime/native-surface/offline/native-surface-runtime.erofs"
)


class DevBaseChannelError(RuntimeError):
    pass


class DevBaseCandidateUnavailable(DevBaseChannelError):
    pass


class DevBaseCandidateNotPublished(DevBaseCandidateUnavailable):
    """Only an observed HTTP 404 permits compatible release discovery."""


def candidate_tag(source_commit: str) -> str:
    if SHA40_RE.fullmatch(source_commit) is None:
        raise DevBaseChannelError("development Base source commit is invalid")
    return f"ordax-dev-base-{source_commit}"


def manifest_url(source_commit: str) -> str:
    tag = candidate_tag(source_commit)
    return (
        f"https://github.com/{REPOSITORY}/releases/download/"
        f"{tag}/dev-base.json"
    )


def _validate_binding(value: object, name: str, source_commit: str) -> dict:
    if not isinstance(value, dict) or set(value) != {"name", "url", "sha256", "size"}:
        raise DevBaseChannelError(f"development Base {name} binding is malformed")
    if value["name"] != name:
        raise DevBaseChannelError(f"development Base {name} name is invalid")
    tag = candidate_tag(source_commit)
    expected_url = (
        f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"
    )
    if value["url"] != expected_url:
        raise DevBaseChannelError(f"development Base {name} URL is not canonical")
    digest = value["sha256"]
    size = value["size"]
    if not isinstance(digest, str) or SHA256_RE.fullmatch(digest) is None:
        raise DevBaseChannelError(f"development Base {name} SHA-256 is invalid")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise DevBaseChannelError(f"development Base {name} size is invalid")
    return value


def _validate_rootfs_content(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {"name", "sha256", "size"}:
        raise DevBaseChannelError("development Base rootfs content binding is malformed")
    if value["name"] != "rootfs.tar":
        raise DevBaseChannelError("development Base rootfs content name is invalid")
    if not isinstance(value["sha256"], str) or SHA256_RE.fullmatch(value["sha256"]) is None:
        raise DevBaseChannelError("development Base rootfs content SHA-256 is invalid")
    size = value["size"]
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise DevBaseChannelError("development Base rootfs content size is invalid")
    if size > MAX_ROOTFS_BYTES:
        raise DevBaseChannelError("development Base rootfs content exceeds size limit")
    return value


def rootfs_transport_binding(manifest: dict) -> dict:
    """Return the downloaded asset binding for both current and legacy manifests."""
    if manifest.get("$schema") in COMPRESSED_SCHEMAS:
        return manifest["rootfs_transport"]
    return manifest["rootfs"]


def rootfs_is_compressed(manifest: dict) -> bool:
    return manifest.get("$schema") in COMPRESSED_SCHEMAS


def rootfs_candidate_files(manifest: dict) -> tuple[str, ...]:
    files = [
        "dev-base.json", "vmlinuz", "initrd.gz",
        rootfs_transport_binding(manifest)["name"],
    ]
    if manifest.get("$schema") == SCHEMA:
        files.append(manifest["surface_runtime"]["name"])
    return tuple(files)


def validate_manifest(value: object, expected_commit: str) -> dict:
    candidate_tag(expected_commit)
    common = {
        "$schema",
        "status",
        "source_repository",
        "source_commit",
        "tag",
        "activation",
        "rootfs_activation",
        "manual_usb_rewrite_required",
        "kernel",
        "initramfs",
    }
    if isinstance(value, dict) and value.get("$schema") == LEGACY_SCHEMA:
        expected = common | {"rootfs"}
    elif isinstance(value, dict) and value.get("$schema") == PREVIOUS_SCHEMA:
        expected = common | {"rootfs", "rootfs_transport"}
    elif isinstance(value, dict) and value.get("$schema") == SCHEMA:
        expected = common | {"rootfs", "rootfs_transport", "surface_runtime"}
    else:
        raise DevBaseChannelError("unsupported development Base manifest")
    if not isinstance(value, dict) or set(value) != expected:
        raise DevBaseChannelError("development Base manifest fields are not canonical")
    if value["status"] != "development-candidate":
        raise DevBaseChannelError("unsupported development Base manifest")
    if value["source_repository"] != REPOSITORY:
        raise DevBaseChannelError("development Base repository identity is invalid")
    if value["source_commit"] != expected_commit:
        raise DevBaseChannelError("development Base commit does not match requested checkout")
    if value["tag"] != candidate_tag(expected_commit):
        raise DevBaseChannelError("development Base tag does not match requested checkout")
    if value["activation"] != "inactive-slot-next-boot":
        raise DevBaseChannelError("development Base activation policy is invalid")
    if value["rootfs_activation"] != "slot-coupled-one-shot-health-gated":
        raise DevBaseChannelError("development Base rootfs activation policy is invalid")
    if value["manual_usb_rewrite_required"] is not False:
        raise DevBaseChannelError("development Base unexpectedly requires USB rewrite")
    _validate_binding(value["kernel"], "vmlinuz", expected_commit)
    _validate_binding(value["initramfs"], "initrd.gz", expected_commit)
    if value["$schema"] == LEGACY_SCHEMA:
        _validate_binding(value["rootfs"], "rootfs.tar", expected_commit)
        rootfs_content_size = value["rootfs"]["size"]
    else:
        _validate_rootfs_content(value["rootfs"])
        _validate_binding(value["rootfs_transport"], "rootfs.tar.gz", expected_commit)
        rootfs_content_size = value["rootfs"]["size"]
        if value["$schema"] == SCHEMA:
            _validate_binding(
                value["surface_runtime"], "native-surface-runtime.erofs", expected_commit
            )
            if value["surface_runtime"]["size"] > MAX_SURFACE_RUNTIME_BYTES:
                raise DevBaseChannelError("development Base Surface runtime exceeds size limit")
    if value["kernel"]["size"] > MAX_KERNEL_BYTES:
        raise DevBaseChannelError("development Base kernel exceeds size limit")
    if value["initramfs"]["size"] > MAX_INITRAMFS_BYTES:
        raise DevBaseChannelError("development Base initramfs exceeds size limit")
    if rootfs_content_size > MAX_ROOTFS_BYTES:
        raise DevBaseChannelError("development Base rootfs exceeds size limit")
    return value


def _download_budget_seconds(expected_size: int, grace_seconds: float) -> float:
    return grace_seconds + (
        expected_size / DOWNLOAD_MIN_RATE_BYTES_PER_SECOND
    )


def _check_download_deadline(
    *,
    clock,
    started: float,
    budget_seconds: float,
    received: int,
    expected_size: int,
) -> None:
    elapsed = clock() - started
    if elapsed > budget_seconds:
        raise DevBaseChannelError(
            "development Base download deadline exceeded: "
            f"{received}/{expected_size} bytes in {elapsed:.0f}s "
            f"(budget {budget_seconds:.0f}s at minimum sustained rate)"
        )


def _fetch_bytes(
    url: str,
    max_bytes: int,
    *,
    opener=urllib.request.urlopen,
    clock=time.monotonic,
) -> bytes:
    try:
        response = opener(url, timeout=DOWNLOAD_TIMEOUT_SECONDS)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise DevBaseCandidateNotPublished("development Base candidate is not published yet") from exc
        raise DevBaseChannelError(f"development Base download returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise DevBaseCandidateUnavailable("development Base channel is temporarily unavailable") from exc

    budget_seconds = _download_budget_seconds(max_bytes, DOWNLOAD_TIMEOUT_SECONDS)
    started = clock()
    try:
        status = getattr(response, "status", 200)
        final_url = response.geturl()
        if status != 200:
            if status == 404:
                raise DevBaseCandidateNotPublished("development Base candidate is not published yet")
            raise DevBaseChannelError(f"development Base download returned HTTP {status}")
        if not isinstance(final_url, str) or not final_url.startswith("https://"):
            raise DevBaseChannelError("development Base download left HTTPS")
        chunks = []
        received = 0
        while received <= max_bytes:
            _check_download_deadline(
                clock=clock,
                started=started,
                budget_seconds=budget_seconds,
                received=received,
                expected_size=max_bytes,
            )
            try:
                chunk = response.read(min(1024 * 1024, max_bytes + 1 - received))
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise DevBaseCandidateUnavailable(
                    "development Base manifest download was interrupted"
                ) from exc
            if not chunk:
                break
            chunks.append(chunk)
            received += len(chunk)
        payload = b"".join(chunks)
        if len(payload) > max_bytes:
            raise DevBaseChannelError("development Base download exceeds size limit")
        return payload
    finally:
        try:
            response.close()
        except Exception:
            pass


def _verify_payload(payload: bytes, binding: dict, label: str) -> None:
    if len(payload) != binding["size"]:
        raise DevBaseChannelError(f"development Base {label} size mismatch")
    if hashlib.sha256(payload).hexdigest() != binding["sha256"]:
        raise DevBaseChannelError(f"development Base {label} SHA-256 mismatch")


def _download_binding_to_path(
    binding: dict,
    destination: Path,
    max_bytes: int,
    *,
    opener=urllib.request.urlopen,
    timeout_seconds: int,
    clock=time.monotonic,
) -> None:
    url = binding["url"]
    try:
        response = opener(url, timeout=timeout_seconds)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise DevBaseCandidateNotPublished("development Base candidate is not published yet") from exc
        raise DevBaseChannelError(f"development Base download returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise DevBaseCandidateUnavailable("development Base channel is temporarily unavailable") from exc

    descriptor = -1
    try:
        status = getattr(response, "status", 200)
        final_url = response.geturl()
        if status != 200:
            if status == 404:
                raise DevBaseCandidateNotPublished("development Base candidate is not published yet")
            raise DevBaseChannelError(f"development Base download returned HTTP {status}")
        if not isinstance(final_url, str) or not final_url.startswith("https://"):
            raise DevBaseChannelError("development Base download left HTTPS")

        descriptor = os.open(
            destination,
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_BINARY", 0),
            0o600,
        )
        digest = hashlib.sha256()
        total = 0
        budget_seconds = _download_budget_seconds(binding["size"], timeout_seconds)
        started = clock()
        while True:
            _check_download_deadline(
                clock=clock,
                started=started,
                budget_seconds=budget_seconds,
                received=total,
                expected_size=binding["size"],
            )
            try:
                chunk = response.read(1024 * 1024)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise DevBaseCandidateUnavailable(
                    "development Base asset download was interrupted"
                ) from exc
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise DevBaseChannelError("development Base download exceeds size limit")
            offset = 0
            while offset < len(chunk):
                written = os.write(descriptor, chunk[offset:])
                if written <= 0:
                    raise DevBaseChannelError("development Base streamed write made no progress")
                offset += written
            digest.update(chunk)
        if total != binding["size"]:
            raise DevBaseChannelError("development Base rootfs size mismatch")
        if digest.hexdigest() != binding["sha256"]:
            raise DevBaseChannelError("development Base rootfs SHA-256 mismatch")
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
    except Exception:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            destination.unlink()
        except FileNotFoundError:
            pass
        raise
    finally:
        try:
            response.close()
        except Exception:
            pass


def _write_synced(path: Path, payload: bytes, mode: int = 0o600) -> None:
    descriptor = os.open(
        path,
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0),
        mode,
    )
    try:
        offset = 0
        while offset < len(payload):
            written = os.write(descriptor, payload[offset:])
            if written <= 0:
                raise DevBaseChannelError("development Base candidate write made no progress")
            offset += written
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _fsync_dir(path: Path) -> None:
    # Windows exposes no directory fd fsync via os.open. For acquisition
    # only, files are individually flushed, then the immutable directory is
    # published with a write-through native move and reverified by hash.
    # Keep the full POSIX directory barrier on the booted OrdaX OS.
    if os.name == "nt":
        return
    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0),
    )
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _publish_candidate_directory(source: Path, target: Path) -> None:
    if os.name != "nt":
        try:
            os.rename(source, target)
        except OSError as exc:
            # rename(2) reports a lost publication race (the target candidate
            # directory already exists and is not empty) as EEXIST/ENOTEMPTY,
            # never as FileExistsError. Give POSIX the contract the Windows
            # branch below already guarantees, so callers can validate the
            # winning owner's bytes instead of crashing on a raw OSError.
            if exc.errno in (errno.EEXIST, errno.ENOTEMPTY):
                raise FileExistsError(
                    exc.errno, "immutable development Base already exists", str(target),
                ) from exc
            raise
        return
    # MOVEFILE_WRITE_THROUGH; deliberately omit REPLACE_EXISTING.
    # Promotion remains within one parent directory and one filesystem.
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.MoveFileExW.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
    kernel.MoveFileExW.restype = ctypes.c_int
    if not kernel.MoveFileExW(str(source), str(target), 0x00000008):
        error = ctypes.get_last_error()
        if error in (80, 183):
            raise FileExistsError(error, "immutable development Base already exists", str(target))
        raise OSError(error, "development Base directory promotion failed", str(target))


def _canonical_archive_path(value: str) -> bool:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        return False
    path = PurePosixPath(value)
    return (
        not path.is_absolute()
        and path.as_posix() == value
        and all(part not in (".", "..") for part in path.parts)
    )


def _confined_symlink_target(member_name: str, linkname: str) -> str:
    if not _canonical_archive_path(member_name):
        raise DevBaseChannelError("development rootfs archive has unsafe symlink path")
    if (
        not isinstance(linkname, str)
        or not linkname
        or "\\" in linkname
        or "\x00" in linkname
    ):
        raise DevBaseChannelError("development rootfs archive has unsafe symlink target")

    # An absolute target is interpreted relative to the archive root, never
    # to the host filesystem: this archive is a self-contained rootfs whose
    # members only become a filesystem below a versioned slot directory, so
    # "/lib/firmware/x" inside the archive can only mean the member
    # "lib/firmware/x". Legitimate producers (e.g. the pinned Buildroot
    # linux-firmware directory copies) ship such root-relative links; the
    # materialized-tree check re-resolves every link against the slot root
    # and still rejects any link that lands outside it.
    if PurePosixPath(linkname).is_absolute():
        parts: list[str] = []
        raw_parts = linkname.split("/")[1:]
    else:
        parts = list(PurePosixPath(member_name).parent.parts)
        raw_parts = linkname.split("/")
    for part in raw_parts:
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise DevBaseChannelError("development rootfs archive has unsafe symlink escape")
            parts.pop()
            continue
        parts.append(part)
    if not parts:
        raise DevBaseChannelError("development rootfs archive has unsafe symlink target")
    normalized = PurePosixPath(*parts).as_posix()
    if not _canonical_archive_path(normalized):
        raise DevBaseChannelError("development rootfs archive has unsafe symlink target")
    return normalized


def _rootfs_extract_filter(member: tarfile.TarInfo, dest_path: str) -> tarfile.TarInfo:
    """Extraction filter for an already-validated rootfs archive.

    ``tarfile``'s ``data`` filter rejects absolute link targets outright,
    but this consumer validates the archive first: an absolute target is
    confined to the archive root by ``_confined_symlink_target`` and the
    materialized tree is re-verified against the slot root afterwards.
    Everything else keeps the ``data`` filter's fail-closed behavior.
    """
    if (member.issym() or member.islnk()) and PurePosixPath(
        member.linkname
    ).is_absolute():
        _confined_symlink_target(member.name, member.linkname)
        return tarfile.tar_filter(member, dest_path)
    return tarfile.data_filter(member, dest_path)


def _validate_symlink_graph(seen: set[str], symlinks: dict[str, str]) -> None:
    for name, target in symlinks.items():
        if target not in seen:
            raise DevBaseChannelError(
                f"development rootfs archive has dangling symlink: {name}"
            )
        visited = {name}
        current = target
        while current in symlinks:
            if current in visited:
                raise DevBaseChannelError(
                    f"development rootfs archive has symlink loop: {name}"
                )
            visited.add(current)
            current = symlinks[current]
            if current not in seen:
                raise DevBaseChannelError(
                    f"development rootfs archive has dangling symlink: {name}"
                )


def _validate_rootfs_archive(
    path: Path, *, compressed: bool = False,
) -> list[tarfile.TarInfo]:
    members: list[tarfile.TarInfo] = []
    seen: set[str] = set()
    regular_modes: dict[str, int] = {}
    symlinks: dict[str, str] = {}
    unique_payload_bytes = 0
    try:
        with tarfile.open(path, "r:gz" if compressed else "r:") as archive:
            for member in archive.getmembers():
                name = member.name
                if not _canonical_archive_path(name) or name in seen:
                    raise DevBaseChannelError(
                        "development rootfs archive contains unsafe or duplicate path"
                    )
                seen.add(name)
                members.append(member)
                if len(members) > MAX_ROOTFS_MEMBERS:
                    raise DevBaseChannelError("development rootfs archive has too many members")
                if member.isdir():
                    if member.size != 0 or member.linkname:
                        raise DevBaseChannelError("development rootfs directory is malformed")
                elif member.isreg():
                    if member.linkname:
                        raise DevBaseChannelError("development rootfs regular member has a link target")
                    unique_payload_bytes += member.size
                    if unique_payload_bytes > MAX_ROOTFS_EXPANDED_BYTES:
                        raise DevBaseChannelError(
                            "development rootfs expanded bytes exceed channel limit"
                        )
                    regular_modes[name] = member.mode
                elif member.islnk():
                    target = member.linkname
                    if (not _canonical_archive_path(target) or target not in regular_modes
                            or member.size != 0 or member.mode != regular_modes[target]):
                        raise DevBaseChannelError("development rootfs archive has unsafe hardlink")
                elif member.issym():
                    if member.size != 0:
                        raise DevBaseChannelError("development rootfs archive has malformed symlink")
                    symlinks[name] = _confined_symlink_target(name, member.linkname)
                else:
                    raise DevBaseChannelError(
                        f"development rootfs archive contains unsafe member: {name}"
                    )
    except (tarfile.TarError, OSError, EOFError, gzip.BadGzipFile) as exc:
        raise DevBaseChannelError("development rootfs archive is invalid") from exc

    _validate_symlink_graph(seen, symlinks)
    missing = sorted(set(REQUIRED_ROOTFS_PATHS) - seen)
    if missing:
        raise DevBaseChannelError(
            f"development rootfs archive is missing required files: {missing}"
        )
    directories = {member.name for member in members if member.isdir()}
    missing_dirs = sorted(set(REQUIRED_ROOTFS_DIRS) - directories)
    if missing_dirs:
        raise DevBaseChannelError(
            f"development rootfs archive is missing required directories: {missing_dirs}"
        )
    return members


def validate_rootfs_archive(path: Path, manifest: dict) -> list[tarfile.TarInfo]:
    return _validate_rootfs_archive(path, compressed=rootfs_is_compressed(manifest))


def open_rootfs_archive(path: Path, manifest: dict):
    return tarfile.open(
        path, "r:gz" if rootfs_is_compressed(manifest) else "r:"
    )


def verify_rootfs_content(path: Path, manifest: dict) -> None:
    """Verify the uncompressed Buildroot tar identity without staging it on disk."""
    expected = manifest["rootfs"]
    opener = gzip.open if rootfs_is_compressed(manifest) else open
    digest = hashlib.sha256()
    total = 0
    try:
        with opener(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                total += len(chunk)
                if total > MAX_ROOTFS_BYTES:
                    raise DevBaseChannelError(
                        "development Base rootfs content exceeds size limit"
                    )
                digest.update(chunk)
    except DevBaseChannelError:
        raise
    except (OSError, EOFError, gzip.BadGzipFile) as exc:
        raise DevBaseChannelError("development Base rootfs transport is corrupt") from exc
    if total != expected["size"]:
        raise DevBaseChannelError("development Base rootfs content size mismatch")
    if digest.hexdigest() != expected["sha256"]:
        raise DevBaseChannelError("development Base rootfs content SHA-256 mismatch")


class _DigestingReader:
    def __init__(self, source):
        self.source = source
        self.digest = hashlib.sha256()
        self.total = 0

    def read(self, size: int = -1) -> bytes:
        chunk = self.source.read(size)
        if chunk:
            self.total += len(chunk)
            if self.total > MAX_ROOTFS_BYTES:
                raise DevBaseChannelError(
                    "development Base rootfs content exceeds size limit"
                )
            self.digest.update(chunk)
        return chunk

    def tell(self) -> int:
        return self.total


def _extract_compressed_rootfs(
    archive_path: Path,
    destination: Path,
    expected: dict,
) -> None:
    """Stream gzip tar into an unpublished tree and verify before atomic publish."""
    try:
        with gzip.open(archive_path, "rb") as source:
            reader = _DigestingReader(source)
            with tarfile.open(fileobj=reader, mode="r|") as archive:
                archive.extractall(destination, filter=_rootfs_extract_filter)
                while reader.read(1024 * 1024):
                    pass
    except DevBaseChannelError:
        raise
    except (OSError, EOFError, gzip.BadGzipFile, tarfile.TarError) as exc:
        raise DevBaseChannelError("development Base rootfs transport is corrupt") from exc
    if reader.total != expected["size"]:
        raise DevBaseChannelError("development Base rootfs content size mismatch")
    if reader.digest.hexdigest() != expected["sha256"]:
        raise DevBaseChannelError("development Base rootfs content SHA-256 mismatch")


def materialize_rootfs_tar(
    source: Path, manifest: dict, destination: Path,
) -> None:
    """Create a temporary raw tar only for consumers that require random access."""
    expected = manifest["rootfs"]
    digest = hashlib.sha256()
    total = 0
    descriptor = -1
    opener = gzip.open if rootfs_is_compressed(manifest) else open
    try:
        with opener(source, "rb") as input_file:
            descriptor = os.open(
                destination,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL
                | getattr(os, "O_CLOEXEC", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_BINARY", 0),
                0o600,
            )
            while True:
                chunk = input_file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ROOTFS_BYTES:
                    raise DevBaseChannelError(
                        "development Base rootfs content exceeds size limit"
                    )
                digest.update(chunk)
                offset = 0
                while offset < len(chunk):
                    written = os.write(descriptor, chunk[offset:])
                    if written <= 0:
                        raise DevBaseChannelError(
                            "development Base rootfs copy made no progress"
                        )
                    offset += written
            os.fsync(descriptor)
            os.close(descriptor)
            descriptor = -1
    except Exception as exc:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            destination.unlink()
        except FileNotFoundError:
            pass
        if isinstance(exc, DevBaseChannelError):
            raise
        if isinstance(exc, (OSError, EOFError, gzip.BadGzipFile)):
            raise DevBaseChannelError("development Base rootfs transport is corrupt") from exc
        raise
    if total != expected["size"] or digest.hexdigest() != expected["sha256"]:
        destination.unlink()
        raise DevBaseChannelError("development Base rootfs content differs from manifest")
    try:
        _validate_rootfs_archive(destination)
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def _resolve_materialized_link(root: Path, relative: str, linkname: str) -> None:
    """Resolve a materialized symlink with the slot root as filesystem root.

    The tree below ``root`` is a self-contained rootfs that is only ever
    activated as a root filesystem, so an absolute target names a path
    inside the slot, never on the host — the same re-rooting
    ``_confined_symlink_target`` applies to archive members and the other
    in-repo resolvers (firmware policy, private component libraries) apply
    to their trees. Intermediate symlinks are followed under the same rule,
    so a chain cannot escape the slot, loop, or hide a dangling hop behind
    a confined first hop. Raises DevBaseChannelError unless the chain ends
    at an existing object strictly inside the slot.
    """
    if PurePosixPath(linkname).is_absolute():
        resolved: list[str] = []
        pending = linkname.split("/")[1:]
    else:
        resolved = list(PurePosixPath(relative).parent.parts)
        pending = linkname.split("/")
    hops = 0
    index = 0
    while index < len(pending):
        part = pending[index]
        index += 1
        if part in ("", "."):
            continue
        if part == "..":
            if not resolved:
                raise DevBaseChannelError(
                    f"versioned development rootfs has unsafe symlink: {relative}"
                )
            resolved.pop()
            continue
        resolved.append(part)
        candidate = root.joinpath(*resolved)
        if candidate.is_symlink():
            hops += 1
            if hops > 40:
                raise DevBaseChannelError(
                    f"versioned development rootfs has unsafe symlink: {relative}"
                )
            target = os.readlink(candidate)
            if not target or "\\" in target or "\x00" in target:
                raise DevBaseChannelError(
                    f"versioned development rootfs has unsafe symlink: {relative}"
                )
            if PurePosixPath(target).is_absolute():
                resolved = []
                pending = target.split("/")[1:] + pending[index:]
            else:
                resolved = resolved[:-1]
                pending = target.split("/") + pending[index:]
            index = 0
    if not resolved or not os.path.lexists(root.joinpath(*resolved)):
        raise DevBaseChannelError(
            f"versioned development rootfs has unsafe symlink: {relative}"
        )


def _verify_materialized_tree(path: Path) -> None:
    root = path.resolve(strict=True)
    for entry in path.rglob("*"):
        relative = entry.relative_to(path).as_posix()
        metadata = entry.lstat()
        if stat.S_ISDIR(metadata.st_mode) or stat.S_ISREG(metadata.st_mode):
            continue
        if stat.S_ISLNK(metadata.st_mode):
            linkname = os.readlink(entry)
            _confined_symlink_target(relative, linkname)
            _resolve_materialized_link(root, relative, linkname)
            continue
        raise DevBaseChannelError(
            f"versioned development rootfs has unsafe object: {relative}"
        )


def verify_versioned_rootfs(
    path: Path,
    source_commit: str,
) -> None:
    candidate_tag(source_commit)
    if path.is_symlink() or not path.is_dir():
        raise DevBaseChannelError("versioned development rootfs is unsafe")
    marker = path / ROOTFS_MARKER
    if marker.is_symlink() or not marker.is_file():
        raise DevBaseChannelError("versioned development rootfs marker is missing")
    try:
        marker_value = marker.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError) as exc:
        raise DevBaseChannelError("versioned development rootfs marker is unreadable") from exc
    if marker_value != source_commit:
        raise DevBaseChannelError("versioned development rootfs marker does not match commit")

    _verify_materialized_tree(path)
    for relative in REQUIRED_ROOTFS_PATHS:
        target = path / relative
        try:
            metadata = target.stat()
        except OSError as exc:
            raise DevBaseChannelError(
                f"versioned development rootfs required file is missing: {relative}"
            ) from exc
        if not stat.S_ISREG(metadata.st_mode):
            raise DevBaseChannelError(
                f"versioned development rootfs required file is unsafe: {relative}"
            )
        if metadata.st_mode & 0o111 == 0:
            raise DevBaseChannelError(
                f"versioned development rootfs required file is not executable: {relative}"
            )

    for relative in (*REQUIRED_ROOTFS_DIRS, ".ordax-base"):
        target = path / relative
        if target.is_symlink() or not target.is_dir():
            raise DevBaseChannelError(
                f"versioned development rootfs mountpoint is unsafe: {relative}"
            )


def materialize_versioned_rootfs(
    candidate_path: Path,
    source_commit: str,
    version_root: Path,
) -> tuple[Path, bool]:
    manifest = verify_materialized(candidate_path, source_commit)
    binding = rootfs_transport_binding(manifest)
    archive_path = candidate_path / binding["name"]
    _validate_rootfs_archive(archive_path, compressed=rootfs_is_compressed(manifest))

    version_root.mkdir(parents=True, exist_ok=True)
    if version_root.is_symlink() or not version_root.is_dir():
        raise DevBaseChannelError("development rootfs version store is unsafe")
    target = version_root / source_commit
    if target.exists():
        verify_versioned_rootfs(target, source_commit)
        return target, True

    temporary = Path(
        tempfile.mkdtemp(prefix=f".rootfs-{source_commit}-", dir=version_root)
    )
    committed = False
    try:
        if rootfs_is_compressed(manifest):
            _extract_compressed_rootfs(archive_path, temporary, manifest["rootfs"])
        else:
            with tarfile.open(archive_path, "r:") as archive:
                members = _validate_rootfs_archive(archive_path)
                archive.extractall(
                    temporary, members=members, filter=_rootfs_extract_filter
                )

        (temporary / ".ordax-base").mkdir(mode=0o700, exist_ok=False)
        _write_synced(
            temporary / ROOTFS_MARKER,
            (source_commit + "\n").encode("ascii"),
            0o600,
        )
        verify_versioned_rootfs(temporary, source_commit)
        _fsync_dir(temporary)
        if hasattr(os, "sync"):
            os.sync()
        os.rename(temporary, target)
        committed = True
        _fsync_dir(version_root)
    except FileExistsError:
        pass
    finally:
        if not committed and temporary.exists():
            shutil.rmtree(temporary)

    verify_versioned_rootfs(target, source_commit)
    return target, False


def verify_materialized(path: Path, expected_commit: str) -> dict:
    if path.is_symlink() or not path.is_dir():
        raise DevBaseChannelError("materialized development Base directory is unsafe")
    manifest_path = path / "dev-base.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise DevBaseChannelError("materialized development Base manifest is missing")
    try:
        manifest = validate_manifest(
            json.loads(manifest_path.read_text(encoding="utf-8")),
            expected_commit,
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise DevBaseChannelError("materialized development Base manifest is invalid") from exc

    expected_names = set(rootfs_candidate_files(manifest))
    actual_names = {child.name for child in path.iterdir()}
    if actual_names != expected_names:
        raise DevBaseChannelError("materialized development Base contains unexpected files")

    asset_checks = [
        ("kernel", MAX_KERNEL_BYTES),
        ("initramfs", MAX_INITRAMFS_BYTES),
    ]
    if manifest.get("$schema") == SCHEMA:
        asset_checks.append(("surface_runtime", MAX_SURFACE_RUNTIME_BYTES))
    for key, max_bytes in asset_checks:
        binding = manifest[key]
        asset = path / binding["name"]
        metadata = asset.lstat()
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise DevBaseChannelError(f"materialized development Base {key} is unsafe")
        if metadata.st_size <= 0 or metadata.st_size > max_bytes:
            raise DevBaseChannelError(f"materialized development Base {key} size is invalid")
        digest = hashlib.sha256()
        with asset.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if metadata.st_size != binding["size"] or digest.hexdigest() != binding["sha256"]:
            raise DevBaseChannelError(f"materialized development Base {key} differs from manifest")
    rootfs_binding = rootfs_transport_binding(manifest)
    asset = path / rootfs_binding["name"]
    metadata = asset.lstat()
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise DevBaseChannelError("materialized development Base rootfs is unsafe")
    if metadata.st_size <= 0 or metadata.st_size > MAX_ROOTFS_BYTES:
        raise DevBaseChannelError("materialized development Base rootfs size is invalid")
    digest = hashlib.sha256()
    with asset.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if metadata.st_size != rootfs_binding["size"] or digest.hexdigest() != rootfs_binding["sha256"]:
        raise DevBaseChannelError("materialized development Base rootfs differs from manifest")
    verify_rootfs_content(asset, manifest)
    return manifest


def _reuse_bound_asset(
    destination_root: Path,
    target: Path,
    binding: dict,
    destination: Path,
) -> bool:
    """Reuse bytes from existing exact-commit slots, never their authority.

    The freshly acquired manifest for the requested commit owns size and SHA-256.
    A donor is only a byte source; its commit, manifest and filename grant no
    authorization. Copy and hash the same opened regular file into the private
    staging directory; never hardlink mutable slots or publish partial bytes.
    """
    for candidate in destination_root.iterdir():
        if candidate == target or SHA40_RE.fullmatch(candidate.name) is None:
            continue
        if candidate.is_symlink() or not candidate.is_dir():
            continue
        donor = candidate / binding["name"]
        try:
            metadata = donor.lstat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size != binding["size"]:
                continue
            descriptor = os.open(
                donor,
                os.O_RDONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0)
                | getattr(os, "O_NONBLOCK", 0)
                | getattr(os, "O_BINARY", 0),
            )
        except OSError:
            continue

        accepted = False
        try:
            with os.fdopen(descriptor, "rb") as source:
                opened = os.fstat(source.fileno())
                if (not stat.S_ISREG(opened.st_mode)
                        or not os.path.samestat(metadata, opened)
                        or opened.st_size != binding["size"]):
                    continue
                with destination.open("xb") as output:
                    remaining = binding["size"]
                    digest = hashlib.sha256()
                    while remaining:
                        chunk = source.read(min(1024 * 1024, remaining))
                        if not chunk:
                            break
                        output.write(chunk)
                        digest.update(chunk)
                        remaining -= len(chunk)
                    if remaining or source.read(1) or digest.hexdigest() != binding["sha256"]:
                        continue
                    output.flush()
                    os.fsync(output.fileno())
                    accepted = True
        finally:
            if not accepted:
                destination.unlink(missing_ok=True)
        if accepted:
            return True
    return False



def _git_bytes(worktree: Path, *arguments: str, git_bin: str = "git") -> bytes:
    try:
        return subprocess.check_output(
            [git_bin, "-C", str(worktree), *arguments],
            stderr=subprocess.PIPE,
            timeout=45,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise DevBaseChannelError("development Base Git evidence unavailable") from exc


def _published_source_commits(worktree: Path, *, git_bin: str) -> set[str]:
    # The existing immutable release tags are discovery only. A tag is not
    # authority to download or activate bytes without its exact manifest.
    remote = f"https://github.com/{REPOSITORY}.git"
    if _git_bytes(worktree, "remote", "get-url", "origin", git_bin=git_bin).decode().strip() != remote:
        raise DevBaseChannelError("development Base resolution origin is not canonical")
    raw = _git_bytes(
        worktree, "ls-remote", "--tags", "origin",
        "refs/tags/ordax-dev-base-*", git_bin=git_bin,
    )
    rows = raw.splitlines()
    # Annotated Git tags have both a tag-object ref and a peeled ^{} commit.
    # --refs hides the peeled record, incorrectly rejecting valid releases.
    if len(rows) > MAX_PUBLISHED_REFS:
        raise DevBaseChannelError("development Base release discovery exceeds bounded scope")
    direct: dict[str, str] = {}
    peeled: dict[str, str] = {}
    for row in rows:
        match = re.fullmatch(
            rb"([0-9a-f]{40})\trefs/tags/ordax-dev-base-([0-9a-f]{40})(\^\{\})?",
            row,
        )
        if match is None:
            continue
        target = match.group(1).decode("ascii")
        source = match.group(2).decode("ascii")
        bindings = peeled if match.group(3) is not None else direct
        if source in bindings and bindings[source] != target:
            raise DevBaseChannelError("development Base tag discovery is ambiguous")
        bindings[source] = target

    # The tag name, resolved commit and later exact-commit manifest must agree.
    # Never trust a peeled record without its corresponding tag reference.
    return {
        source for source, target in direct.items()
        if target == source or peeled.get(source) == source
    }

def prove_compatible_source(
    worktree: Path,
    artifact_commit: str,
    requested_commit: str,
    *,
    git_bin: str = "git",
    awk_bin: str = "awk",
) -> bool:
    """Prove Base compatibility without relabeling an artifact or invoking build."""
    candidate_tag(artifact_commit)
    candidate_tag(requested_commit)
    if artifact_commit == requested_commit:
        return True
    try:
        ancestor = subprocess.run(
            [git_bin, "-C", str(worktree), "merge-base", "--is-ancestor",
             artifact_commit, requested_commit],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=45,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise DevBaseChannelError("development Base ancestry evidence unavailable") from exc
    if ancestor.returncode == 1:
        return False
    if ancestor.returncode != 0:
        raise DevBaseChannelError("development Base ancestry evidence unavailable")
    # Require the installed policy to match the requested immutable Git blob.
    # Windows core.autocrlf checks out text files with CRLF; compare their
    # canonical LF representation, but execute only the exact Git blob below.
    canonical_policy = _git_bytes(
        worktree, "show", f"{requested_commit}:{IMPACT_POLICY_REPO_PATH}",
        git_bin=git_bin,
    )
    installed_policy = IMPACT_POLICY.read_bytes()
    if os.name == "nt":
        installed_policy = installed_policy.replace(b"\r\n", b"\n")
    if canonical_policy != installed_policy:
        raise DevBaseChannelError("development Base impact policy differs from requested source")
    manifest = _git_bytes(
        worktree, "show", f"{requested_commit}:{HELPER_MANIFEST_REPO_PATH}",
        git_bin=git_bin,
    )
    raw = _git_bytes(
        worktree, "diff", "--name-only", "-z", "--no-renames",
        artifact_commit, requested_commit, "--", git_bin=git_bin,
    )
    if raw and not raw.endswith(b"\0"):
        raise DevBaseChannelError("development Base changed paths are incomplete")
    paths = raw.split(b"\0")[:-1] if raw else []
    # A changed native prerequisite inventory cannot be presumed compatible.
    if HELPER_MANIFEST_REPO_PATH.encode() in paths:
        return False
    if any(not path or b"\n" in path or b"\r" in path for path in paths):
        raise DevBaseChannelError("development Base changed path is ambiguous")
    with tempfile.TemporaryDirectory(prefix="ordax-base-impact-") as temp:
        policy_path = Path(temp) / "dev-impact.awk"
        policy_path.write_bytes(canonical_policy)
        manifest_path = Path(temp) / "helpers.tsv"
        manifest_path.write_bytes(manifest)
        try:
            impact = subprocess.check_output(
                [awk_bin, "-f", str(policy_path), str(manifest_path), "-"],
                input=b"\n".join(paths) + b"\n", stderr=subprocess.PIPE, timeout=20,
            ).strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise DevBaseChannelError("development Base compatibility evidence unavailable") from exc
    if impact not in (b"0", b"1"):
        raise DevBaseChannelError("development Base impact evidence is invalid")
    return impact == b"0"


def _published_manifest(source_commit: str, *, opener) -> bytes:
    payload = _fetch_bytes(manifest_url(source_commit), MAX_MANIFEST_BYTES, opener=opener)
    try:
        validate_manifest(json.loads(payload.decode("utf-8")), source_commit)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise DevBaseChannelError("development Base manifest is invalid JSON") from exc
    return payload


def _is_ancestor(worktree: Path, ancestor: str, descendant: str, *, git_bin: str) -> bool:
    try:
        result = subprocess.run(
            [git_bin, "-C", str(worktree), "merge-base", "--is-ancestor",
             ancestor, descendant],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _commit_distance(worktree: Path, base: str, candidate: str, *, git_bin: str) -> int | None:
    try:
        raw = _git_bytes(
            worktree, "rev-list", "--count", f"{base}..{candidate}", "--",
            git_bin=git_bin,
        )
        return int(raw.decode("ascii").strip())
    except (DevBaseChannelError, UnicodeError, ValueError):
        return None


def _committer_epoch(worktree: Path, candidate: str, *, git_bin: str) -> int | None:
    try:
        raw = _git_bytes(
            worktree, "show", "-s", "--format=%ct", candidate, "--",
            git_bin=git_bin,
        )
        return int(raw.decode("ascii").strip())
    except (DevBaseChannelError, UnicodeError, ValueError):
        return None


def resolve_published_source_detailed(
    source_commit: str,
    worktree: Path,
    *,
    opener=urllib.request.urlopen,
    git_bin: str = "git",
    awk_bin: str = "awk",
) -> dict:
    """Resolve a published Base for a request, keeping both SHAs and the why.

    Order: exact commit; nearest compatible first-parent ancestor (no
    low-level diff); nearest published descendant (>= requested, so it
    contains the requested low-level change); most recent published
    candidate known to the local history. A request therefore never stays
    armed forever just because CI did not publish that exact SHA. Every
    candidate still has to present a valid exact-commit manifest here and
    fully hash-verified assets in acquire() before anything is installed.
    """
    candidate_tag(source_commit)
    try:
        return {
            "requested_source_commit": source_commit,
            "source_commit": source_commit,
            "relation": "exact",
            "reason": "exact-commit-published",
            "manifest_bytes": _published_manifest(source_commit, opener=opener),
        }
    except DevBaseCandidateNotPublished:
        pass
    published = _published_source_commits(worktree, git_bin=git_bin)
    history = _git_bytes(
        worktree, "rev-list", "--first-parent",
        f"--max-count={MAX_RESOLUTION_HISTORY}", source_commit, "--",
        git_bin=git_bin,
    ).decode("ascii").splitlines()
    if not history or history[0] != source_commit:
        raise DevBaseChannelError("development Base requested Git identity unavailable")
    for candidate in history[1:]:
        if candidate not in published:
            continue
        if not prove_compatible_source(
            worktree, candidate, source_commit, git_bin=git_bin, awk_bin=awk_bin,
        ):
            # An older ancestor might have an identical tree after a revert;
            # do not assume incompatibility is monotone across Git history.
            continue
        try:
            return {
                "requested_source_commit": source_commit,
                "source_commit": candidate,
                "relation": "compatible-ancestor",
                "reason": "exact-unpublished-compatible-ancestor",
                "manifest_bytes": _published_manifest(candidate, opener=opener),
            }
        except DevBaseCandidateNotPublished:
            continue
    # Published descendant: contains the requested change, so the Base is
    # at least as new as asked. Nearest first; unknown objects are skipped.
    descendants = []
    for candidate in published:
        if candidate == source_commit:
            continue
        if not _is_ancestor(worktree, source_commit, candidate, git_bin=git_bin):
            continue
        distance = _commit_distance(worktree, source_commit, candidate, git_bin=git_bin)
        if distance is not None:
            descendants.append((distance, candidate))
    for _distance, candidate in sorted(descendants):
        try:
            return {
                "requested_source_commit": source_commit,
                "source_commit": candidate,
                "relation": "newer-published",
                "reason": "exact-unpublished-newer-published",
                "manifest_bytes": _published_manifest(candidate, opener=opener),
            }
        except DevBaseCandidateNotPublished:
            continue
    # Nothing orderable against the request: take the most recent published
    # candidate the local history knows, instead of waiting forever. The
    # relation is recorded in the resolution state so the UI can say so.
    dated = []
    for candidate in published:
        epoch = _committer_epoch(worktree, candidate, git_bin=git_bin)
        if epoch is not None:
            dated.append((epoch, candidate))
    for _epoch, candidate in sorted(dated, reverse=True):
        try:
            return {
                "requested_source_commit": source_commit,
                "source_commit": candidate,
                "relation": "latest-published",
                "reason": "exact-unpublished-latest-published",
                "manifest_bytes": _published_manifest(candidate, opener=opener),
            }
        except DevBaseCandidateNotPublished:
            continue
    raise DevBaseCandidateUnavailable(
        "no published development Base candidate is known to the channel"
    )


def resolve_published_source(
    source_commit: str,
    worktree: Path,
    *,
    opener=urllib.request.urlopen,
    git_bin: str = "git",
    awk_bin: str = "awk",
) -> tuple[str, bytes]:
    """Resolve the published Base for a request, keeping both SHAs."""
    detailed = resolve_published_source_detailed(
        source_commit, worktree, opener=opener, git_bin=git_bin, awk_bin=awk_bin,
    )
    return detailed["source_commit"], detailed["manifest_bytes"]


def resolution_state_path(destination_root: Path) -> Path:
    """State lives beside the candidate cache, visible to host and UI."""
    return destination_root.parent / RESOLUTION_STATE_NAME


def write_resolution_state(
    destination_root: Path,
    *,
    requested_source_commit: str,
    source_commit: str | None,
    relation: str,
    reason: str,
    now_epoch: int | None = None,
) -> dict:
    """Persist how long a request has waited and why, for the UI.

    first_seen_epoch is preserved while the same request stays unresolved,
    so age_seconds is the real waiting time, not time since last poll.
    """
    now = int(time.time()) if now_epoch is None else int(now_epoch)
    path = resolution_state_path(destination_root)
    first_seen = now
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(previous, dict)
            and previous.get("requested_source_commit") == requested_source_commit
            and isinstance(previous.get("first_seen_epoch"), int)
            and previous["first_seen_epoch"] <= now
        ):
            first_seen = previous["first_seen_epoch"]
    except (OSError, UnicodeError, json.JSONDecodeError):
        pass
    state = {
        "$schema": "prototype-ordax.dev-base-resolution/1",
        "requested_source_commit": requested_source_commit,
        "source_commit": source_commit,
        "relation": relation,
        "reason": reason,
        "first_seen_epoch": first_seen,
        "updated_epoch": now,
        "age_seconds": max(0, now - first_seen),
        "waiting": source_commit is None,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.unlink(missing_ok=True)
    _write_synced(
        temporary,
        (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    os.replace(temporary, path)
    _fsync_dir(path.parent)
    return state


def install_surface_runtime(
    candidate_path: Path,
    source_commit: str,
    state_root: Path,
) -> dict:
    """Install a verified candidate Surface runtime + pin into offline state.

    This is the activation-time half: the candidate cache already holds the
    /5 EROFS, but the initramfs mounts state/.../offline, which until now
    only ever contained the image-seeded runtime. Copy is hash-verified
    against the manifest binding and published by atomic rename; the pin is
    written after the image so a crash never pins bytes that are not there.
    Candidates without a Surface runtime (schema /3-/4) are a no-op.
    """
    manifest = verify_materialized(candidate_path, source_commit)
    if manifest.get("$schema") != SCHEMA:
        return {"status": "no-surface-runtime", "source_commit": source_commit,
                "installed": False, "reused": False}
    binding = manifest["surface_runtime"]
    source = candidate_path / binding["name"]
    offline_dir = state_root / SURFACE_RUNTIME_OFFLINE_RELATIVE.parent
    offline_dir.mkdir(parents=True, exist_ok=True)
    if offline_dir.is_symlink() or not offline_dir.is_dir():
        raise DevBaseChannelError("Surface runtime offline directory is unsafe")
    destination = state_root / SURFACE_RUNTIME_OFFLINE_RELATIVE
    pin = state_root / SURFACE_RUNTIME_PIN_RELATIVE
    pin_payload = f"{binding['sha256']}  {SURFACE_RUNTIME_DEVICE_PATH}\n".encode("ascii")

    def _current_matches() -> bool:
        if destination.is_symlink() or not destination.is_file():
            return False
        if destination.stat().st_size != binding["size"]:
            return False
        digest = hashlib.sha256()
        with destination.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest() == binding["sha256"]

    reused = _current_matches()
    if not reused:
        temporary = offline_dir / f".native-surface-runtime.erofs.tmp-{os.getpid()}"
        temporary.unlink(missing_ok=True)
        digest = hashlib.sha256()
        total = 0
        try:
            try:
                # Same filesystem: a second name for the cached image. A copy
                # would need its 330 MB free again, which a 4 GB stick lacks.
                os.link(source, temporary)
                output = None
            except OSError:
                output = temporary.open("xb")
            with source.open("rb") as input_file, output or contextlib.nullcontext():
                for chunk in iter(lambda: input_file.read(1024 * 1024), b""):
                    if output is not None:
                        output.write(chunk)
                    digest.update(chunk)
                    total += len(chunk)
                if output is not None:
                    output.flush()
                    os.fsync(output.fileno())
            if total != binding["size"] or digest.hexdigest() != binding["sha256"]:
                raise DevBaseChannelError(
                    "installed Surface runtime differs from candidate binding"
                )
            os.replace(temporary, destination)
            _fsync_dir(offline_dir)
        finally:
            temporary.unlink(missing_ok=True)
    if pin.is_symlink() or not pin.is_file() or pin.read_bytes() != pin_payload:
        temporary_pin = offline_dir / f".owner-surface-runtime.sha256.tmp-{os.getpid()}"
        temporary_pin.unlink(missing_ok=True)
        try:
            _write_synced(temporary_pin, pin_payload, 0o644)
            os.replace(temporary_pin, pin)
            _fsync_dir(offline_dir)
        finally:
            temporary_pin.unlink(missing_ok=True)
    # Seed the boot-time verify cache with what this install just verified
    # byte-for-byte (copy digest or _current_matches full hash). Without
    # this, the first boot after every surface install/update misses the
    # cache in the initramfs and pays a full BusyBox sha256 of the image
    # (~17s on the LOG-A143 stick) for an image the installer itself had
    # already hashed seconds earlier. The boot still requires the pin sha
    # to equal the cached sha, so a later image/pin swap still misses.
    destination_stat = destination.stat()
    verify_cache = offline_dir / ".erofs-verify-cache"
    verify_cache_payload = (
        f"sha256={binding['sha256']}\n"
        f"size={destination_stat.st_size}\n"
        f"mtime={int(destination_stat.st_mtime)}\n"
    ).encode("ascii")
    if verify_cache.is_symlink() or not verify_cache.is_file() \
            or verify_cache.read_bytes() != verify_cache_payload:
        temporary_cache = offline_dir / f".erofs-verify-cache.tmp-{os.getpid()}"
        temporary_cache.unlink(missing_ok=True)
        try:
            _write_synced(temporary_cache, verify_cache_payload, 0o644)
            os.replace(temporary_cache, verify_cache)
            _fsync_dir(offline_dir)
        finally:
            temporary_cache.unlink(missing_ok=True)
    return {
        "status": "installed",
        "source_commit": source_commit,
        "installed": True,
        "reused": reused,
        "sha256": binding["sha256"],
        "path": str(destination),
        "pin_path": str(pin),
    }

def _require_free_space(root: Path, manifest: dict, keys: list[str]) -> None:
    """Refuse a download that would fill the stick the system runs from.

    Counts the transfer plus the unpacked rootfs and keeps a reserve: on a full
    ext4 the running Surface can no longer save state either.
    """
    needed = MIN_FREE_RESERVE_BYTES
    for key in keys:
        needed += (rootfs_transport_binding(manifest) if key == "rootfs" else manifest[key])["size"]
    if rootfs_is_compressed(manifest):
        needed += manifest["rootfs"]["size"]
    available = shutil.disk_usage(root).free
    if available < needed:
        raise DevBaseChannelError(
            f"not enough free space for the development Base: {available} of {needed} bytes")


def acquire(
    source_commit: str,
    destination_root: Path,
    *,
    opener=urllib.request.urlopen,
    _manifest_bytes: bytes | None = None,
) -> tuple[Path, bool]:
    candidate_tag(source_commit)
    destination_root.mkdir(parents=True, exist_ok=True)
    if destination_root.is_symlink() or not destination_root.is_dir():
        raise DevBaseChannelError("development Base candidate root is unsafe")

    target = destination_root / source_commit
    if target.exists():
        verify_materialized(target, source_commit)
        return target, True

    manifest_bytes = (_manifest_bytes if _manifest_bytes is not None
                      else _published_manifest(source_commit, opener=opener))
    try:
        manifest = validate_manifest(
            json.loads(manifest_bytes.decode("utf-8")),
            source_commit,
        )
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise DevBaseChannelError("development Base manifest is invalid JSON") from exc

    temporary = Path(
        tempfile.mkdtemp(
            prefix=f".staging-{source_commit}-",
            dir=destination_root,
        )
    )
    committed = False
    try:
        acquire_checks = [
            ("kernel", MAX_KERNEL_BYTES),
            ("initramfs", MAX_INITRAMFS_BYTES),
            ("rootfs", MAX_ROOTFS_BYTES),
        ]
        if manifest.get("$schema") == SCHEMA:
            acquire_checks.append(("surface_runtime", MAX_SURFACE_RUNTIME_BYTES))
        _require_free_space(destination_root, manifest, [key for key, _max in acquire_checks])
        for key, max_bytes in acquire_checks:
            binding = (
                rootfs_transport_binding(manifest)
                if key == "rootfs" else manifest[key]
            )
            destination = temporary / binding["name"]
            reused_asset = _reuse_bound_asset(
                destination_root, target, binding, destination,
            )
            if not reused_asset:
                if key in ("rootfs", "surface_runtime"):
                    _download_binding_to_path(
                        binding, destination, max_bytes, opener=opener,
                        timeout_seconds=(
                            ROOTFS_DOWNLOAD_TIMEOUT_SECONDS
                            if key == "rootfs"
                            else SURFACE_RUNTIME_DOWNLOAD_TIMEOUT_SECONDS
                        ),
                    )
                else:
                    payload = _fetch_bytes(binding["url"], max_bytes, opener=opener)
                    _verify_payload(payload, binding, key)
                    _write_synced(destination, payload)
            if key == "rootfs":
                verify_rootfs_content(destination, manifest)
        _write_synced(temporary / "dev-base.json", manifest_bytes)
        _fsync_dir(temporary)
        _publish_candidate_directory(temporary, target)
        committed = True
        _fsync_dir(destination_root)
    except FileExistsError:
        # A concurrent owner won the race. Its bytes still have to validate.
        pass
    finally:
        if not committed and temporary.exists():
            shutil.rmtree(temporary)

    verify_materialized(target, source_commit)
    return target, False


def import_verified_candidate(
    source: Path, source_commit: str, destination_root: Path,
) -> tuple[Path, bool]:
    """Copy already acquired Base bytes; never authorize boot or activation.

    The caller must authenticate the original OS-owned manifest through the
    published HTTPS channel before invoking this offline transport primitive.
    This function only enforces immutable bytes, hash readback and atomicity.
    """
    candidate_tag(source_commit)
    manifest = verify_materialized(source, source_commit)
    destination_root.mkdir(parents=True, exist_ok=True)
    if destination_root.is_symlink() or not destination_root.is_dir():
        raise DevBaseChannelError("development Base transport root is unsafe")
    target = destination_root / source_commit
    if target.exists() or target.is_symlink():
        verify_materialized(target, source_commit)
        return target, True

    temporary = Path(
        tempfile.mkdtemp(prefix=f".staging-{source_commit}-", dir=destination_root)
    )
    committed = False
    try:
        for name in rootfs_candidate_files(manifest):
            origin = source / name
            metadata = origin.lstat()
            if not stat.S_ISREG(metadata.st_mode):
                raise DevBaseChannelError("development Base transport source changed type")
            with origin.open("rb") as input_file:
                with (temporary / name).open("xb") as output:
                    shutil.copyfileobj(input_file, output, length=1024 * 1024)
                    output.flush()
                    os.fsync(output.fileno())
        verify_materialized(temporary, source_commit)
        _fsync_dir(temporary)
        _publish_candidate_directory(temporary, target)
        committed = True
        _fsync_dir(destination_root)
    except FileExistsError:
        pass
    finally:
        if not committed and temporary.exists():
            shutil.rmtree(temporary)
    verify_materialized(target, source_commit)
    return target, False


def adopt_published_media(
    media: Path, source_commit: str, destination_root: Path,
    *, published_manifest_bytes: bytes,
) -> tuple[Path, bool]:
    """Use USB bytes only after the OS authenticated the release over HTTPS.

    The media manifest is untrusted, despite valid self-declared SHA hashes;
    it must be byte-identical to the canonical published manifest. The copy
    is verified again after import into private ext4 state, before activation.
    """
    candidate_tag(source_commit)
    trusted = validate_manifest(
        json.loads(published_manifest_bytes.decode("utf-8")), source_commit,
    )
    if media.is_symlink() or not media.is_dir():
        raise DevBaseChannelError("USB Base candidate is not a safe directory")
    manifest = media / "dev-base.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise DevBaseChannelError("USB Base manifest is not a regular file")
    if manifest.read_bytes() != published_manifest_bytes:
        raise DevBaseChannelError("USB Base manifest differs from published authority")
    if verify_materialized(media, source_commit) != trusted:
        raise DevBaseChannelError("USB Base content differs from published authority")
    target, reused = import_verified_candidate(media, source_commit, destination_root)
    if verify_materialized(target, source_commit) != trusted:
        raise DevBaseChannelError("imported USB Base differs from published authority")
    return target, reused


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-commit", required=True)
    parser.add_argument(
        "--destination-root",
        type=Path,
        default=Path("/state/ordax/base-update/dev-candidates"),
    )
    parser.add_argument("--version-root", type=Path)
    parser.add_argument("--compatible-worktree", type=Path,
                        help="resolve published compatible Base using canonical Git history")
    parser.add_argument("--resolve-only", action="store_true",
                        help="verify release compatibility without writing or downloading binaries")
    parser.add_argument("--acquire-only", action="store_true",
                        help="acquire verified archives without extracting the versioned rootfs")
    parser.add_argument("--import-only", action="store_true",
                        help="copy an already acquired candidate as a non-activating transport")
    parser.add_argument("--source-directory", type=Path,
                        help="already verified candidate directory for --import-only")
    parser.add_argument("--usb-media-root", type=Path,
                        help="readonly verified same-disk ORDAX-DATA candidate root")
    parser.add_argument("--ready-pair", action="store_true",
                        help="emit verified artifact and requested SHA on two lines for the Base owner")
    parser.add_argument("--install-surface-runtime-only", action="store_true",
                        help="install verified candidate Surface runtime + pin into offline state (activation time)")
    parser.add_argument("--state-root", type=Path,
                        help="OrdaX state root for --install-surface-runtime-only")
    parser.add_argument("--git-bin", default="git")
    parser.add_argument("--awk-bin", default="awk")
    args = parser.parse_args()
    if args.resolve_only and args.compatible_worktree is None:
        parser.error("--resolve-only requires --compatible-worktree")
    if args.resolve_only and args.acquire_only:
        parser.error("--resolve-only and --acquire-only are mutually exclusive")
    if args.ready_pair and (args.resolve_only or args.acquire_only or args.import_only):
        parser.error("--ready-pair requires acquisition and rootfs materialization")
    if args.usb_media_root is not None and (
        args.import_only or args.resolve_only or args.compatible_worktree is None
    ):
        parser.error("--usb-media-root requires canonical compatible worktree and full acquisition")
    if args.install_surface_runtime_only and (
        args.state_root is None or args.resolve_only or args.acquire_only
        or args.import_only or args.ready_pair or args.compatible_worktree is not None
        or args.usb_media_root is not None or args.version_root is not None
    ):
        parser.error("--install-surface-runtime-only requires --state-root and an acquired candidate")
    if args.state_root is not None and not args.install_surface_runtime_only:
        parser.error("--state-root requires --install-surface-runtime-only")
    if args.import_only:
        if (args.source_directory is None or args.acquire_only or args.resolve_only
                or args.compatible_worktree is not None or args.version_root is not None):
            parser.error("--import-only requires an exact source directory without acquisition")
    elif args.source_directory is not None:
        parser.error("--source-directory requires --import-only")
    try:
        if args.install_surface_runtime_only:
            result = install_surface_runtime(
                args.destination_root / args.source_commit,
                args.source_commit,
                args.state_root,
            )
            print(json.dumps(result, sort_keys=True))
            return 0
        if args.import_only:
            destination, reused = import_verified_candidate(
                args.source_directory, args.source_commit, args.destination_root,
            )
            print(json.dumps({
                "status": "imported-not-activated", "source_commit": args.source_commit,
                "path": str(destination), "reused": reused,
            }, sort_keys=True))
            return 0
        requested_commit = args.source_commit
        artifact_commit = requested_commit
        manifest_bytes = None
        relation = "exact"
        reason = "exact-commit-cached"
        if args.compatible_worktree is not None and (
            args.resolve_only or not (args.destination_root / requested_commit).exists()
        ):
            detailed = resolve_published_source_detailed(
                requested_commit, args.compatible_worktree,
                git_bin=args.git_bin, awk_bin=args.awk_bin,
            )
            artifact_commit = detailed["source_commit"]
            manifest_bytes = detailed["manifest_bytes"]
            relation = detailed["relation"]
            reason = detailed["reason"]
        if args.resolve_only:
            print(json.dumps({
                "status": "resolved",
                "requested_source_commit": requested_commit,
                "source_commit": artifact_commit,
                "exact_source": requested_commit == artifact_commit,
                "relation": relation,
                "reason": reason,
            }, sort_keys=True))
            return 0
        resolution_state = None
        source = (args.usb_media_root / artifact_commit
                  if args.usb_media_root is not None else None)
        if source is not None and (source.exists() or source.is_symlink()):
            if manifest_bytes is None:
                manifest_bytes = _published_manifest(artifact_commit, opener=urllib.request.urlopen)
            path, reused = adopt_published_media(
                source, artifact_commit, args.destination_root,
                published_manifest_bytes=manifest_bytes,
            )
        else:
            path, reused = acquire(
                artifact_commit, args.destination_root, _manifest_bytes=manifest_bytes,
            )
        # Expose waiting age/reason beside the cache for host/UI, only after
        # verified acquisition. State is observability only: a write failure
        # never blocks the ready receipt.
        try:
            resolution_state = write_resolution_state(
                args.destination_root,
                requested_source_commit=requested_commit,
                source_commit=artifact_commit,
                relation=relation,
                reason=reason,
            )
        except OSError as exc:
            print(f"dev-base-channel: resolution state unavailable: {exc}",
                  file=sys.stderr)
        if args.acquire_only:
            print(json.dumps({
                "status": "acquired", "source_commit": artifact_commit,
                "requested_source_commit": requested_commit,
                "relation": relation, "reason": reason,
                "age_seconds": (resolution_state or {}).get("age_seconds"),
                "path": str(path), "reused": reused,
            }, sort_keys=True))
            return 0
        if args.version_root is not None:
            version_root = args.version_root
        elif Path("/.ordax-base/versions").is_dir():
            version_root = Path("/.ordax-base/versions")
        else:
            version_root = Path("/versions")
        rootfs_path, rootfs_reused = materialize_versioned_rootfs(
            path,
            artifact_commit,
            version_root,
        )
        if args.ready_pair:
            # The existing ready receipt is atomic: artifact first, request second.
            # No progress flag is emitted until both materializations validate.
            print(artifact_commit)
            print(requested_commit)
            return 0
        print(json.dumps({
            "status": "ready",
            "source_commit": artifact_commit,
            "requested_source_commit": requested_commit,
            "relation": relation,
            "reason": reason,
            "age_seconds": (resolution_state or {}).get("age_seconds"),
            "path": str(path),
            "reused": reused,
            "rootfs_path": str(rootfs_path),
            "rootfs_reused": rootfs_reused,
        }, sort_keys=True))
        return 0
    except DevBaseCandidateUnavailable as exc:
        if not args.resolve_only and not args.import_only:
            try:
                write_resolution_state(
                    args.destination_root,
                    requested_source_commit=args.source_commit,
                    source_commit=None,
                    relation="waiting",
                    reason="no-published-candidate-known",
                )
            except OSError:
                pass
        print(f"dev-base-channel: WAIT: {exc}", file=sys.stderr)
        return 2
    except (DevBaseChannelError, OSError) as exc:
        print(f"dev-base-channel: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
