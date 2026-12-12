#!/usr/bin/env python3
"""Owner-direct local app distribution without catalog authority.

This is the reusable half of the store-local-install surface: the host
(``native_host_server.install_local_app``) already installs a directory from
the checkout / state roots, but rejects ``http(s)://`` sources and has no
list/uninstall. This module adds exactly those three operations so the
coordinator only has to wire endpoints:

* :func:`install_local_app_from_url` -- bounded download of a ``.zip`` or
  ``.tar.gz`` archive from an owner-supplied http/https URL, safe extraction
  (no path traversal, no symlinks/hardlinks/devices, no setuid), atomic swap
  into ``<install_root>/local/<appId>``.
* :func:`list_local_apps` -- inventory of ``<install_root>/local``.
* :func:`uninstall_local_app` -- removal with a persisted receipt.

Nothing here verifies a signature and nothing may claim otherwise: every
receipt and result carries ``verified: False`` plus the same warning string
the host uses, and a payload claiming ``verified: True`` is rejected. The
owner must acknowledge the warning (``warningAcknowledged: True``) exactly as
with the directory install. There is no catalog authority, allowlist, or
permission grant in this module; endpoint authorization stays with the host.

Layout and receipts deliberately mirror ``install_local_app`` so both paths
produce interchangeable installs: destination ``<install_root>/local/<appId>``
and a ``.ordax-local-install.json`` receipt inside the app directory with
schema ``ordax.store-local-install/1``.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import stat
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path
from urllib import error, parse, request

__all__ = [
    "APP_ID_RE",
    "MAX_ARCHIVE_ENTRIES",
    "MAX_DOWNLOAD_BYTES",
    "MAX_EXTRACTED_BYTES",
    "OWNER_LOCAL_INSTALL_WARNING",
    "RECEIPT_FILENAME",
    "OwnerLocalAppError",
    "install_local_app_from_url",
    "list_local_apps",
    "uninstall_local_app",
]

# Same warning / bound / id rule as native_host_server.install_local_app.
OWNER_LOCAL_INSTALL_WARNING = (
    "Instalação local sem verificação de assinatura do catálogo."
)
MAX_DOWNLOAD_BYTES = 256 * 1024 * 1024
MAX_EXTRACTED_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 10_000
MAX_MEMBER_PATH_CHARS = 1024
MAX_MEMBER_DEPTH = 32
MAX_RECEIPT_BYTES = 64 * 1024
DEFAULT_TIMEOUT_SECONDS = 30
RECEIPT_FILENAME = ".ordax-local-install.json"
UNINSTALL_RECEIPT_DIRNAME = ".uninstall-receipts"
APP_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
_USER_AGENT = "OrdaX-Owner-Local-Install/1"
_CHUNK_BYTES = 1024 * 1024


class OwnerLocalAppError(ValueError):
    """Named, HTTP-mappable failure (same shape as host LocalInstallError)."""

    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------

def _validate_app_id(app_id: object) -> str:
    if not isinstance(app_id, str) or not APP_ID_RE.fullmatch(app_id):
        raise OwnerLocalAppError("local-install-app-id-invalid")
    return app_id


def _local_root(install_root: object, *, create: bool = False) -> Path:
    if not isinstance(install_root, (str, os.PathLike)) or not str(install_root):
        raise OwnerLocalAppError("local-install-root-invalid", 503)
    root = Path(install_root) / "local"
    if root.is_symlink():
        # Never write/delete through a redirected local root.
        raise OwnerLocalAppError("local-install-root-invalid", 503)
    if create:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if root.is_symlink() or not root.is_dir():
            raise OwnerLocalAppError("local-install-root-invalid", 503)
    return root


def _redact_url(url: str) -> str:
    """URL safe to persist/display: signed query strings are credentials."""
    parsed = parse.urlsplit(url)
    return parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def _read_receipt(app_dir: Path) -> dict | None:
    receipt_path = app_dir / RECEIPT_FILENAME
    try:
        if receipt_path.is_symlink() or not receipt_path.is_file():
            return None
        if receipt_path.stat().st_size > MAX_RECEIPT_BYTES:
            return None
        payload = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("schema") != "ordax.store-local-install/1":
        return None
    if payload.get("appId") != app_dir.name:
        return None
    return payload


def _receipt_view(app_dir: Path, receipt: dict | None) -> dict:
    view = {
        "appId": app_dir.name,
        # Never trust a receipt on disk to upgrade trust.
        "verified": False,
        "warning": OWNER_LOCAL_INSTALL_WARNING,
        "installPath": str(app_dir),
        "receiptPresent": receipt is not None,
        "source": None,
        "installedAt": None,
        "format": None,
        "archiveSha256": None,
    }
    if receipt is not None:
        if isinstance(receipt.get("source"), str):
            view["source"] = receipt["source"]
        if isinstance(receipt.get("installedAt"), int):
            view["installedAt"] = receipt["installedAt"]
        if receipt.get("format") in {"zip", "tar.gz"}:
            view["format"] = receipt["format"]
        digest = receipt.get("archiveSha256")
        if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest):
            view["archiveSha256"] = digest
    return view


# --------------------------------------------------------------------------
# List / uninstall
# --------------------------------------------------------------------------

def list_local_apps(install_root) -> dict:
    """Inventory ``<install_root>/local``; a missing root lists as empty.

    Staging/backup dot-directories and entries whose name is not a valid app
    id are not apps and are skipped. An app with a missing/corrupt receipt is
    still listed (it is on disk) with ``receiptPresent: False`` and always
    ``verified: False``.
    """
    root = _local_root(install_root)
    apps: list[dict] = []
    if root.is_dir():
        for entry in sorted(root.iterdir(), key=lambda item: item.name):
            if entry.name.startswith(".") or not APP_ID_RE.fullmatch(entry.name):
                continue
            if entry.is_symlink() or not entry.is_dir():
                continue
            apps.append(_receipt_view(entry, _read_receipt(entry)))
    return {
        "schema": "ordax.store-local-install-list/1",
        "state": "listed",
        "verified": False,
        "warning": OWNER_LOCAL_INSTALL_WARNING,
        "apps": apps,
    }


def uninstall_local_app(app_id, *, install_root, now=None) -> dict:
    """Remove ``<install_root>/local/<app_id>`` and return/persist a receipt.

    The receipt is written to
    ``<install_root>/local/.uninstall-receipts/<appId>.<removedAt>.json``
    (outside the app directory, so it survives the removal) and also returned.
    A symlinked app directory is refused rather than followed.
    """
    app_id = _validate_app_id(app_id)
    root = _local_root(install_root)
    destination = root / app_id
    if destination.is_symlink():
        raise OwnerLocalAppError("local-uninstall-app-is-symlink", 403)
    if not destination.is_dir():
        raise OwnerLocalAppError("local-uninstall-app-not-found", 404)
    if destination.resolve().parent != root.resolve():
        raise OwnerLocalAppError("local-uninstall-app-outside-root", 403)

    previous = _receipt_view(destination, _read_receipt(destination))
    removed_at = int(time.time() if now is None else now)
    receipt = {
        "schema": "ordax.store-local-uninstall/1",
        "state": "uninstalled",
        "appId": app_id,
        "verified": False,
        "warning": OWNER_LOCAL_INSTALL_WARNING,
        "source": previous["source"],
        "installedAt": previous["installedAt"],
        "removedAt": removed_at,
        "installPath": str(destination),
    }

    # Move aside first: if persisting the receipt fails, put the app back
    # instead of deleting it without a record.
    trash = root / f".{app_id}.uninstalling.{os.getpid()}.{secrets.token_hex(4)}"
    os.replace(destination, trash)
    try:
        receipts_dir = root / UNINSTALL_RECEIPT_DIRNAME
        if receipts_dir.is_symlink():
            raise OwnerLocalAppError("local-install-root-invalid", 503)
        receipts_dir.mkdir(exist_ok=True, mode=0o700)
        receipt_path = receipts_dir / f"{app_id}.{removed_at}.json"
        if receipt_path.exists():
            receipt_path = receipts_dir / (
                f"{app_id}.{removed_at}.{secrets.token_hex(4)}.json"
            )
        receipt["receiptPath"] = str(receipt_path)
        _fd = os.open(receipt_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                      | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(_fd, "w", encoding="utf-8") as _handle:
            _handle.write(json.dumps(receipt, ensure_ascii=False,
                                     sort_keys=True) + "\n")
    except BaseException:
        if not destination.exists():
            os.replace(trash, destination)
        raise
    shutil.rmtree(trash)
    return receipt


# --------------------------------------------------------------------------
# Install from URL
# --------------------------------------------------------------------------

def _validate_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise OwnerLocalAppError("local-install-url-invalid")
    url = value.strip()
    if any(ord(char) <= 0x20 or ord(char) == 0x7F for char in url):
        raise OwnerLocalAppError("local-install-url-invalid")
    parsed = parse.urlsplit(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise OwnerLocalAppError("local-install-url-invalid")
    if parsed.username or parsed.password:
        # Credentials in the URL would end up in logs/receipts; refuse them.
        raise OwnerLocalAppError("local-install-url-credentials-rejected")
    try:
        _ = parsed.port
    except ValueError:
        raise OwnerLocalAppError("local-install-url-invalid") from None
    # A fragment is never sent to the server; drop it rather than persist it.
    return parse.urlunsplit(
        (parsed.scheme.lower(), parsed.netloc, parsed.path, parsed.query, "")
    )


def _derive_app_id(url: str) -> str:
    filename = parse.unquote(parse.urlsplit(url).path.rsplit("/", 1)[-1])
    lowered = filename.lower()
    for suffix in (".tar.gz", ".tgz", ".zip"):
        if lowered.endswith(suffix):
            filename = filename[: -len(suffix)]
            break
    candidate = re.sub(r"[^a-z0-9]+", "-", filename.lower()).strip("-")
    candidate = candidate[:64].rstrip("-")
    if not APP_ID_RE.fullmatch(candidate):
        raise OwnerLocalAppError("local-install-app-id-invalid")
    return candidate


def _validate_bound(value: object, ceiling: int, reason: str) -> int:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or value <= 0
        or value > ceiling
    ):
        raise OwnerLocalAppError(reason, 503)
    return value


def _download(url: str, target: Path, *, opener, timeout_seconds: int,
              max_download_bytes: int) -> tuple[int, str, str]:
    """Stream ``url`` to ``target`` bounded; return (bytes, sha256, final_url)."""
    req = request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/zip, application/gzip, application/octet-stream",
            "Accept-Encoding": "identity",
            "User-Agent": _USER_AGENT,
        },
    )
    transport = opener if opener is not None else request.build_opener()
    open_fn = getattr(transport, "open", transport)
    try:
        response = open_fn(req, timeout=timeout_seconds)
    except error.HTTPError as exc:
        raise OwnerLocalAppError("local-install-download-failed", 502) from exc
    except (error.URLError, OSError, TimeoutError) as exc:
        raise OwnerLocalAppError("local-install-download-failed", 502) from exc

    digest = hashlib.sha256()
    total = 0
    try:
        status = getattr(response, "status", 200)
        if status != 200:
            raise OwnerLocalAppError("local-install-download-failed", 502)
        final_url = response.geturl() if hasattr(response, "geturl") else url
        # Redirects are allowed (release hosts need them) but must stay on
        # http/https without embedded credentials.
        final_url = _validate_url(final_url)
        headers = getattr(response, "headers", None)
        declared = headers.get("Content-Length") if headers is not None else None
        if declared is not None:
            try:
                declared_bytes = int(declared)
            except (TypeError, ValueError):
                declared_bytes = -1
            if declared_bytes > max_download_bytes:
                raise OwnerLocalAppError("local-install-download-too-large", 413)
        with open(target, "wb") as handle:
            while True:
                chunk = response.read(_CHUNK_BYTES)
                if not chunk:
                    break
                if not isinstance(chunk, (bytes, bytearray)):
                    raise OwnerLocalAppError("local-install-download-failed", 502)
                total += len(chunk)
                if total > max_download_bytes:
                    raise OwnerLocalAppError(
                        "local-install-download-too-large", 413
                    )
                digest.update(chunk)
                handle.write(chunk)
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()
    if total == 0:
        raise OwnerLocalAppError("local-install-download-empty", 502)
    return total, digest.hexdigest(), final_url


def _validate_member_path(name: object) -> tuple[str, ...] | None:
    """Return safe path components, or None for a pure directory marker.

    Rejects absolute paths, ``..``/``.``/empty components, backslashes
    (Windows traversal), drive prefixes, NUL, overlong/deep paths.
    """
    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        raise OwnerLocalAppError("local-install-archive-unsafe-path")
    if name.startswith("/") or re.match(r"^[a-zA-Z]:", name):
        raise OwnerLocalAppError("local-install-archive-unsafe-path")
    if len(name) > MAX_MEMBER_PATH_CHARS:
        raise OwnerLocalAppError("local-install-archive-unsafe-path")
    parts = name.rstrip("/").split("/")
    if not parts or len(parts) > MAX_MEMBER_DEPTH:
        raise OwnerLocalAppError("local-install-archive-unsafe-path")
    for part in parts:
        if part in {"", ".", ".."}:
            raise OwnerLocalAppError("local-install-archive-unsafe-path")
    return tuple(parts)


def _strip_wrapper_root(members: list[tuple[tuple[str, ...], bool]]):
    """Strip one shared top-level directory (``repo-main/index.html``).

    Returns (prefix_to_strip_or_None). Only when every entry lives under the
    same top-level component and at least one entry is nested below it.
    """
    tops = {parts[0] for parts, _is_dir in members}
    if len(tops) != 1:
        return None
    if not any(len(parts) > 1 for parts, _is_dir in members):
        return None
    return next(iter(tops))


def _write_member(staging: Path, parts: tuple[str, ...], source,
                  *, executable: bool, budget: list[int]) -> int:
    destination = staging.joinpath(*parts)
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    written = 0
    with open(destination, "wb") as handle:
        while True:
            chunk = source.read(_CHUNK_BYTES)
            if not chunk:
                break
            written += len(chunk)
            budget[0] -= len(chunk)
            if budget[0] < 0:
                raise OwnerLocalAppError("local-install-archive-too-large", 413)
            handle.write(chunk)
    # Archive modes are never trusted beyond the executable bit: no
    # setuid/setgid/sticky, no group/other write.
    os.chmod(destination, 0o700 if executable else 0o600)
    return written


def _extract_zip(archive: Path, staging: Path, max_extracted_bytes: int):
    try:
        bundle = zipfile.ZipFile(archive)
    except (zipfile.BadZipFile, OSError):
        raise OwnerLocalAppError("local-install-archive-invalid") from None
    with bundle:
        infos = bundle.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRIES:
            raise OwnerLocalAppError("local-install-archive-too-many-entries", 413)
        members: list[tuple[tuple[str, ...], bool]] = []
        seen: set[tuple[str, ...]] = set()
        declared_total = 0
        for info in infos:
            parts = _validate_member_path(info.filename)
            is_dir = info.is_dir()
            mode = (info.external_attr >> 16) & 0xFFFF
            file_type = stat.S_IFMT(mode) if mode else 0
            if file_type and file_type not in {stat.S_IFREG, stat.S_IFDIR}:
                # Symlink/fifo/device/socket entries are never materialized.
                raise OwnerLocalAppError("local-install-archive-unsafe-entry")
            if info.flag_bits & 0x1:
                raise OwnerLocalAppError("local-install-archive-encrypted")
            if parts in seen:
                raise OwnerLocalAppError("local-install-archive-duplicate-entry")
            seen.add(parts)
            if not is_dir:
                declared_total += info.file_size
                if declared_total > max_extracted_bytes:
                    raise OwnerLocalAppError(
                        "local-install-archive-too-large", 413
                    )
            members.append((parts, is_dir))
        prefix = _strip_wrapper_root(members)
        budget = [max_extracted_bytes]
        extracted = 0
        file_count = 0
        for info, (parts, is_dir) in zip(infos, members):
            if prefix is not None:
                parts = parts[1:]
                if not parts:
                    continue
            if is_dir:
                staging.joinpath(*parts).mkdir(parents=True, exist_ok=True)
                continue
            mode = (info.external_attr >> 16) & 0xFFFF
            try:
                with bundle.open(info, "r") as source:
                    extracted += _write_member(
                        staging, parts, source,
                        executable=bool(mode & 0o111), budget=budget,
                    )
            except OwnerLocalAppError:
                raise
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError):
                raise OwnerLocalAppError(
                    "local-install-archive-invalid"
                ) from None
            file_count += 1
    return file_count, extracted, prefix


def _extract_tar_gz(archive: Path, staging: Path, max_extracted_bytes: int):
    try:
        bundle = tarfile.open(archive, "r:gz")
    except (tarfile.TarError, OSError, EOFError):
        raise OwnerLocalAppError("local-install-archive-invalid") from None
    with bundle:
        entries = []
        seen: set[tuple[str, ...]] = set()
        declared_total = 0
        try:
            for member in bundle:
                if len(entries) >= MAX_ARCHIVE_ENTRIES:
                    raise OwnerLocalAppError(
                        "local-install-archive-too-many-entries", 413
                    )
                parts = _validate_member_path(member.name)
                if member.issym() or member.islnk() or member.linkname:
                    raise OwnerLocalAppError("local-install-archive-unsafe-entry")
                if not (member.isfile() or member.isdir()):
                    # Devices, fifos, sparse/pax extensions, etc.
                    raise OwnerLocalAppError("local-install-archive-unsafe-entry")
                if parts in seen:
                    raise OwnerLocalAppError(
                        "local-install-archive-duplicate-entry"
                    )
                seen.add(parts)
                if member.isfile():
                    if member.size < 0:
                        raise OwnerLocalAppError("local-install-archive-invalid")
                    declared_total += member.size
                    if declared_total > max_extracted_bytes:
                        raise OwnerLocalAppError(
                            "local-install-archive-too-large", 413
                        )
                entries.append((member, parts))
        except OwnerLocalAppError:
            raise
        except (tarfile.TarError, OSError, EOFError):
            raise OwnerLocalAppError("local-install-archive-invalid") from None

        prefix = _strip_wrapper_root(
            [(parts, member.isdir()) for member, parts in entries]
        )
        budget = [max_extracted_bytes]
        extracted = 0
        file_count = 0
        for member, parts in entries:
            if prefix is not None:
                parts = parts[1:]
                if not parts:
                    continue
            if member.isdir():
                staging.joinpath(*parts).mkdir(parents=True, exist_ok=True)
                continue
            source = bundle.extractfile(member)
            if source is None:
                raise OwnerLocalAppError("local-install-archive-invalid")
            with source:
                extracted += _write_member(
                    staging, parts, source,
                    executable=bool(member.mode & 0o111), budget=budget,
                )
            file_count += 1
    return file_count, extracted, prefix


def _extract_archive(archive: Path, staging: Path, max_extracted_bytes: int):
    """Detect format by magic bytes only; extensions/Content-Type lie."""
    with open(archive, "rb") as handle:
        magic = handle.read(4)
    if magic[:2] == b"PK" and magic[2:4] in {b"\x03\x04", b"\x05\x06"}:
        return "zip", *_extract_zip(archive, staging, max_extracted_bytes)
    if magic[:2] == b"\x1f\x8b":
        return "tar.gz", *_extract_tar_gz(archive, staging, max_extracted_bytes)
    raise OwnerLocalAppError("local-install-archive-unsupported", 415)


def install_local_app_from_url(payload, *, install_root, opener=None,
                               timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
                               max_download_bytes=MAX_DOWNLOAD_BYTES,
                               max_extracted_bytes=MAX_EXTRACTED_BYTES,
                               now=None) -> dict:
    """Install an owner-supplied http/https ``.zip``/``.tar.gz`` app archive.

    ``payload`` mirrors the host's local-install request so the coordinator
    can forward it unchanged: ``{"source": url, "appId": optional,
    "warningAcknowledged": True, "verified": False}`` (``"url"`` is accepted
    as an alias for ``"source"``). ``appId`` defaults to the archive filename
    stem. ``opener`` is injectable for tests: an object with
    ``open(request, timeout=...)`` (like ``urllib``'s ``OpenerDirector``) or a
    callable with that signature, returning a response with ``status``,
    ``headers``, ``geturl()``, ``read(n)`` and ``close()``.

    The persisted receipt/result ``source`` has any query string removed, so
    signed download URLs are never stored. Reinstalling an existing appId
    atomically replaces it, restoring the previous install on failure.
    """
    if not isinstance(payload, dict):
        raise OwnerLocalAppError("local-install-request-invalid")
    if payload.get("warningAcknowledged") is not True:
        raise OwnerLocalAppError("local-install-warning-not-acknowledged")
    if payload.get("verified") is True:
        raise OwnerLocalAppError("local-install-verified-claim-rejected")
    if (
        not isinstance(timeout_seconds, int)
        or isinstance(timeout_seconds, bool)
        or timeout_seconds <= 0
        or timeout_seconds > 120
    ):
        raise OwnerLocalAppError("local-install-timeout-invalid", 503)
    max_download_bytes = _validate_bound(
        max_download_bytes, MAX_DOWNLOAD_BYTES, "local-install-bound-invalid"
    )
    max_extracted_bytes = _validate_bound(
        max_extracted_bytes, MAX_EXTRACTED_BYTES, "local-install-bound-invalid"
    )

    url = _validate_url(payload.get("source", payload.get("url")))
    app_id = payload.get("appId")
    app_id = _validate_app_id(app_id) if app_id else _derive_app_id(url)

    root = _local_root(install_root, create=True)
    destination = root / app_id
    if destination.is_symlink():
        raise OwnerLocalAppError("local-install-destination-is-symlink", 403)

    token = f"{os.getpid()}.{secrets.token_hex(4)}"
    archive_path = root / f".{app_id}.download.{token}"
    staging = Path(tempfile.mkdtemp(prefix=f".{app_id}.tmp.", dir=root))
    previous = root / f".{app_id}.previous.{token}"
    try:
        archive_bytes, archive_sha256, final_url = _download(
            url, archive_path, opener=opener,
            timeout_seconds=timeout_seconds,
            max_download_bytes=max_download_bytes,
        )
        archive_format, file_count, extracted_bytes, wrapper = _extract_archive(
            archive_path, staging, max_extracted_bytes
        )
        if file_count == 0:
            raise OwnerLocalAppError("local-install-archive-empty")
        receipt = {
            "schema": "ordax.store-local-install/1",
            "appId": app_id,
            "source": _redact_url(url),
            "sourceHadQuery": bool(parse.urlsplit(url).query),
            "finalSource": _redact_url(final_url),
            "kind": "url",
            "format": archive_format,
            "archiveBytes": archive_bytes,
            "archiveSha256": archive_sha256,
            "extractedBytes": extracted_bytes,
            "fileCount": file_count,
            "archiveRootStripped": wrapper,
            "verified": False,
            "warning": OWNER_LOCAL_INSTALL_WARNING,
            "installedAt": int(time.time() if now is None else now),
        }
        # Our receipt always wins over one shipped inside the archive,
        # and never inherits an executable/world-readable archive mode.
        _receipt = staging / RECEIPT_FILENAME
        _receipt.unlink(missing_ok=True)
        _fd = os.open(_receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                      | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(_fd, "w", encoding="utf-8") as _handle:
            _handle.write(
                json.dumps(receipt, ensure_ascii=False, sort_keys=True) + "\n")
        if destination.exists():
            os.replace(destination, previous)
        try:
            os.replace(staging, destination)
        except OSError:
            if previous.exists() and not destination.exists():
                os.replace(previous, destination)
            raise
        if previous.exists():
            shutil.rmtree(previous, ignore_errors=True)
    finally:
        archive_path.unlink(missing_ok=True)
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if previous.exists() and destination.exists():
            shutil.rmtree(previous, ignore_errors=True)
    return {
        "schema": "ordax.store-local-install-result/1",
        "state": "installed",
        "appId": app_id,
        "verified": False,
        "warning": OWNER_LOCAL_INSTALL_WARNING,
        "source": receipt["source"],
        "format": archive_format,
        "archiveBytes": archive_bytes,
        "archiveSha256": archive_sha256,
        "extractedBytes": extracted_bytes,
        "fileCount": file_count,
        "installPath": str(destination),
    }
