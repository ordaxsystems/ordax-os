"""Strict OrdaX Internet download destination policy."""
from __future__ import annotations
import os
import re
import stat
import unicodedata

# The filesystem, quota and free space determine download capacity. There is
# deliberately no per-file byte ceiling: SSD/HD installations may download
# multi-gigabyte archives without staging them in RAM.
MIN_FILESYSTEM_RESERVE_BYTES = 32 * 1024 * 1024
MAX_FILESYSTEM_RESERVE_BYTES = 1024 * 1024 * 1024


class DownloadStorageSpaceError(ValueError):
    """Insufficient storage on the actual download filesystem."""


def available_download_bytes(directory: str) -> int:
    """Usable bytes beyond a small proportional filesystem safety reserve.

    f_bavail, unlike f_bfree, honors blocks reserved by the filesystem for
    privileged/system operations. Keep an additional 1% of the volume (bounded
    to 32 MiB–1 GiB) so a download cannot exhaust normal user-space metadata.
    This is a free-space safeguard, not an artificial file-size limit.
    """
    stats = os.statvfs(directory)
    block_size = stats.f_frsize or stats.f_bsize
    if block_size <= 0 or stats.f_blocks <= 0:
        raise DownloadStorageSpaceError("download filesystem capacity unavailable")
    total = stats.f_blocks * block_size
    available = stats.f_bavail * block_size
    reserve = min(MAX_FILESYSTEM_RESERVE_BYTES, max(MIN_FILESYSTEM_RESERVE_BYTES, total // 100))
    return max(0, available - reserve)


def ensure_download_space(directory: str, required_bytes: int | None = None) -> int:
    """Fail closed if known payload or unknown-size streaming cannot fit."""
    if required_bytes is not None and (
        isinstance(required_bytes, bool) or not isinstance(required_bytes, int)
        or required_bytes < 0
    ):
        raise ValueError("invalid download length")
    available = available_download_bytes(directory)
    if available <= 0 or (required_bytes is not None and required_bytes > available):
        raise DownloadStorageSpaceError("not enough free disk space for download")
    return available

MAX_DOWNLOAD_NAME_BYTES = 120  # prefix download-<16-hex>- keeps full filename below 255 bytes
OPAQUE_ID_RE = re.compile(r"^download-[0-9a-f]{16}$")

def _truncate_utf8(value: str, budget: int) -> str:
    encoded = value.encode("utf-8")[:budget]
    return encoded.decode("utf-8", errors="ignore").rstrip(" ._")

def safe_download_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("invalid filename")
    filename = unicodedata.normalize("NFC", value.replace("\\", "/").split("/")[-1])
    # Keep the owner's real name (accents included); only characters that
    # are unsafe on disk or spoof display (controls, bidi overrides,
    # separators) become underscores.
    filename = "".join(
        char if (char.isalnum() or char in " ._-") else "_"
        for char in filename
    ).strip(" ._")
    if not filename:
        return "download.bin"
    if len(filename.encode("utf-8")) > MAX_DOWNLOAD_NAME_BYTES:
        stem, dot, extension = filename.rpartition(".")
        if dot and stem and 0 < len(extension.encode("utf-8")) <= 16:
            keep = MAX_DOWNLOAD_NAME_BYTES - len(extension.encode("utf-8")) - 1
            filename = f"{_truncate_utf8(stem, keep)}.{extension}"
        else:
            filename = _truncate_utf8(filename, MAX_DOWNLOAD_NAME_BYTES)
    return filename or "download.bin"

def download_destination(user_root: str, download_id: str, suggested_name: object) -> tuple[str, str]:
    if not isinstance(download_id, str) or OPAQUE_ID_RE.fullmatch(download_id) is None:
        raise ValueError("invalid download identifier")
    root = os.path.abspath(user_root)
    folder = os.path.join(root, "Downloads")
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    info = os.lstat(folder)
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise ValueError("unsafe downloads directory")
    if stat.S_IMODE(info.st_mode) != 0o700:
        os.chmod(folder, 0o700)
    filename = f"{download_id}-{safe_download_name(suggested_name)}"
    path = os.path.join(folder, filename)
    if os.path.lexists(path):
        raise FileExistsError("download destination already exists")
    return path, filename

def verified_download(path: str, declared_bytes: int | None = None) -> int:
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_size < 0:
        raise ValueError("download destination invalid")
    # A finished signal with fewer bytes than the declared length is a
    # truncated file, never a saved download. Larger is allowed: the
    # engine may store the decoded body of a compressed response.
    if declared_bytes is not None and info.st_size < declared_bytes:
        raise ValueError("download truncated")
    os.chmod(path, 0o600, follow_symlinks=False)
    return info.st_size
