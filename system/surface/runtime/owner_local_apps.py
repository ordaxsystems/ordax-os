#!/usr/bin/env python3
"""Owner-direct local app distribution without catalog authority.

This is the reusable half of the store-local-install surface: the host
(``native_host_server.install_local_app``) already installs a directory from
the checkout / state roots, but rejects ``http(s)://`` sources and has no
list/uninstall. This module adds exactly those three operations so the
coordinator only has to wire endpoints:

* :func:`install_local_app_from_url` -- bounded download of a ``.zip``,
  ``.tar.gz``, ``.tar.xz`` or ``.tar.bz2`` archive from an owner-supplied
  http/https URL (the formats real payloads ship in: the pinned Wine
  source is ``.tar.xz``, Steam/Proton payloads are xz/bzip2 tars), safe
  extraction (no path traversal, no devices, no setuid; relative symlinks
  that resolve inside the app are preserved, created last so no member is
  ever written through one; hardlinks to a regular file inside the app
  are materialized as copies, never as inode aliases), atomic swap into
  ``<install_root>/local/<appId>``.
* :func:`list_local_apps` -- inventory of ``<install_root>/local``.
* :func:`uninstall_local_app` -- removal with a persisted receipt.
* :func:`reap_interrupted_installs` -- crash recovery for the install
  above: the destination directory is the commit point, so transient
  ``.previous`` / ``.tmp`` / ``.download`` entries left behind by a dead
  process are either rolled back (no destination: the swap never
  committed, so the ``.previous`` copy is the live install and goes
  back) or discarded (destination present: the swap committed and the
  leftovers are garbage). It runs at the start of every install and
  uninstall mutation.
* :func:`reap_interrupted_uninstalls` -- crash recovery for the removal
  above: the receipt is the commit point, so a ``.uninstalling.*`` staging
  directory left behind by a dead process is either rolled back (no
  receipt: the app was never committed as removed, put it back) or
  finished (receipt persisted: delete the staged copy). It runs at the
  start of every install/uninstall mutation, so an interrupted removal
  never leaks the app payload invisibly forever.
* :func:`local_app_bin_dirs` / :func:`owner_path_with_local_apps` -- the
  installed apps' executable directories, for the owner terminal/devtools
  ``PATH`` (an installed app the owner cannot run by name is not installed
  in any useful sense).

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
import threading
import time
import zipfile
from pathlib import Path
from urllib import error, parse, request

__all__ = [
    "APP_ID_RE",
    "INSTALL_SPACE_RESERVE_BYTES",
    "MAX_ARCHIVE_ENTRIES",
    "MAX_DOWNLOAD_BYTES",
    "MAX_EXTRACTED_BYTES",
    "OWNER_LOCAL_INSTALL_WARNING",
    "RECEIPT_FILENAME",
    "OwnerLocalAppError",
    "app_bin_dirs",
    "ensure_install_space",
    "install_local_app_from_url",
    "local_app_mutation_lock",
    "list_local_apps",
    "local_app_bin_dirs",
    "owner_path_with_local_apps",
    "reap_interrupted_installs",
    "reap_interrupted_uninstalls",
    "uninstall_local_app",
    "validate_internal_symlink_target",
]

# Same warning / bound / id rule as native_host_server.install_local_app.
OWNER_LOCAL_INSTALL_WARNING = (
    "Instalação local sem verificação de assinatura do catálogo."
)
# The cap exists to stop a runaway archive filling the state partition,
# not to decide which apps the owner may install: real desktop apps
# (Electron, Steam payloads, toolchains) routinely exceed the old
# 256 MiB. 2 GiB plus the free-space reserve below is the bound; the
# reserve is what actually protects updates/recovery from a full disk.
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024 * 1024
MAX_EXTRACTED_BYTES = 2 * 1024 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 100_000
INSTALL_SPACE_RESERVE_BYTES = 512 * 1024 * 1024
MAX_LOCAL_BIN_DIRS = 64
_MAX_SYMLINK_TARGET_CHARS = 1024
MAX_MEMBER_PATH_CHARS = 1024
MAX_MEMBER_DEPTH = 32
MAX_RECEIPT_BYTES = 64 * 1024
DEFAULT_TIMEOUT_SECONDS = 30
# A per-socket timeout never bounds a whole transfer: a peer that dribbles
# a few bytes inside every window keeps the download "alive" forever.
# The transfer also gets a total budget: the per-operation timeout as
# grace plus the expected size at a minimum sustained rate.
_DOWNLOAD_MIN_RATE_BYTES_PER_SECOND = 512 * 1024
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

_MUTATION_LOCKS: dict[tuple[str, str], threading.Lock] = {}
_MUTATION_LOCKS_GUARD = threading.Lock()


def local_app_mutation_lock(install_root, app_id):
    """Per-app lock serializing install/update/uninstall in this process.

    The host is threaded and creates no shared store object: without this,
    a reinstall and an uninstall of the same app interleave their
    move-aside/swap steps and can restore a half-removed tree or delete
    the fresh install. Different apps still proceed in parallel.
    """
    key = (str(Path(install_root).resolve()), _validate_app_id(app_id))
    with _MUTATION_LOCKS_GUARD:
        return _MUTATION_LOCKS.setdefault(key, threading.Lock())


def _remove_path(path: Path) -> None:
    """Remove a file, symlink, or tree; missing is fine, errors propagate."""
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path)


def _clear_shipped_receipt(staging: Path) -> None:
    """Drop any receipt shipped in the source, whatever its type.

    A directory (or symlink) named like our receipt used to crash the
    install with a raw IsADirectoryError; it is source content, never
    authority, so it is removed inside staging before ours is written.
    """
    _remove_path(staging / RECEIPT_FILENAME)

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


def ensure_install_space(path, needed_bytes, *,
                         reserve_bytes=INSTALL_SPACE_RESERVE_BYTES):
    """Refuse an install that would leave the partition without reserve.

    The byte cap alone cannot protect the disk (many apps, small stick);
    free space is the real bound. Returns free bytes, or None when the
    filesystem cannot be measured -- then the cap still applies and the
    install is not blocked by a measurement failure.
    """
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    # Reserve scales with the partition: a fixed 512 MiB would refuse
    # every install on a small state partition (or tmpfs) even with
    # room to spare, which is a barrier, not protection.
    reserve = min(reserve_bytes, usage.total // 20)
    if usage.free < max(0, int(needed_bytes)) + reserve:
        raise OwnerLocalAppError("local-install-insufficient-space", 507)
    return usage.free


def validate_internal_symlink_target(parts, target) -> str:
    """Return a safe relative symlink target or raise unsafe-entry.

    ``parts`` is the link's own path inside the app root. The target must
    be relative and, resolved lexically from the link's directory, stay
    inside the app root -- so ``bin/tool -> ../lib/tool`` and
    ``node_modules/.bin/x -> ../x/cli.js`` work, while absolute targets
    and ``../../etc`` escapes never materialize. Each link is checked
    from its own directory, and links are created only after every file
    (extraction) / copied as links (directory install), so no write ever
    travels through a link.
    """
    if (
        not isinstance(target, str)
        or not target
        or len(target) > _MAX_SYMLINK_TARGET_CHARS
        or "\x00" in target
        or "\\" in target
        or target.startswith("/")
        or re.match(r"^[a-zA-Z]:", target)
    ):
        raise OwnerLocalAppError("local-install-archive-unsafe-entry")
    resolved = list(parts[:-1])
    for component in target.split("/"):
        if component in {"", "."}:
            continue
        if component == "..":
            if not resolved:
                raise OwnerLocalAppError(
                    "local-install-archive-unsafe-entry")
            resolved.pop()
        else:
            resolved.append(component)
    return target


def _dir_has_executable(directory: Path, app_root: Path) -> bool:
    try:
        # Sorted so a game folder full of assets cannot hide its binary
        # behind arbitrary directory order; the cap only bounds the scan.
        entries = sorted(directory.iterdir(),
                         key=lambda item: item.name)[:2048]
    except OSError:
        return False
    for entry in entries:
        try:
            if not entry.is_file():
                continue
            if not entry.stat().st_mode & 0o100:
                continue
            # A PATH entry must not smuggle execution outside the app:
            # symlinked executables resolve inside the app root only.
            entry.resolve().relative_to(app_root.resolve())
        except (OSError, ValueError):
            continue
        return True
    return False


_MAX_APP_BIN_DIRS = 4
_MAX_APP_SUBDIRS_SCANNED = 64


def app_bin_dirs(app_dir) -> list[str]:
    """Executable dirs of one installed app, in launch priority order.

    Real payloads do not all put the binary in ``<app>/bin``: games ship
    as ``<app>/<Game>/<Game>.x86_64`` with assets beside it, distro-style
    packages as ``<app>/usr/bin`` and helpers under ``<app>/libexec``.
    Looking only at ``bin``/root made those installs invisible to the
    library PATH -- installed, listed, and impossible to run by name.
    Candidates: ``bin``, ``usr/bin``, ``libexec``, the app root, then
    immediate subdirectories (sorted, bounded) holding an executable.
    Symlinked dirs are never followed and executables must resolve
    inside the app (see :func:`_dir_has_executable`).
    """
    app_dir = Path(app_dir)
    if app_dir.is_symlink() or not app_dir.is_dir():
        return []
    candidates = [app_dir / "bin", app_dir / "usr" / "bin",
                  app_dir / "libexec", app_dir]
    dirs: list[str] = []
    for candidate in candidates:
        if candidate.is_symlink() or not candidate.is_dir():
            continue
        if _dir_has_executable(candidate, app_dir):
            dirs.append(str(candidate))
            break
    if dirs:
        return dirs
    # Fallback discovery only when no canonical layout matched, so a
    # normal app's lib/ helpers never leak onto PATH beside its bin/.
    try:
        subdirs = sorted(
            (entry for entry in app_dir.iterdir()
             if not entry.name.startswith(".")),
            key=lambda entry: entry.name)[:_MAX_APP_SUBDIRS_SCANNED]
    except OSError:
        return []
    for candidate in subdirs:
        if len(dirs) >= _MAX_APP_BIN_DIRS:
            break
        if candidate.is_symlink() or not candidate.is_dir():
            continue
        if _dir_has_executable(candidate, app_dir):
            dirs.append(str(candidate))
    return dirs


def local_app_bin_dirs(install_root) -> list[str]:
    """Bounded PATH dirs for every locally installed app, sorted by app."""
    try:
        root = _local_root(install_root)
    except OwnerLocalAppError:
        return []
    dirs: list[str] = []
    if not root.is_dir():
        return dirs
    try:
        entries = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError:
        return dirs
    for entry in entries:
        if len(dirs) >= MAX_LOCAL_BIN_DIRS:
            break
        if entry.name.startswith(".") or not APP_ID_RE.fullmatch(entry.name):
            continue
        dirs.extend(app_bin_dirs(entry))
    return dirs[:MAX_LOCAL_BIN_DIRS]


def owner_path_with_local_apps(base_path, install_root) -> str:
    """``base_path`` with local-app bin dirs first (owner's apps win)."""
    dirs = local_app_bin_dirs(install_root)
    if not dirs:
        # No local apps: PATH is exactly what it was (an injected empty
        # PATH must keep proving honest unavailability).
        return base_path if isinstance(base_path, str) else ""
    base = base_path if isinstance(base_path, str) and base_path else os.defpath
    existing = [part for part in base.split(os.pathsep) if part]
    merged = dirs + [part for part in existing if part not in dirs]
    return os.pathsep.join(merged)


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
        "binDirs": app_bin_dirs(app_dir),
        "receiptPresent": receipt is not None,
        "source": None,
        "installedAt": None,
        "format": None,
        "archiveSha256": None,
        "archiveBytes": None,
        "archiveEtag": None,
        "sourceHadQuery": False,
    }
    if receipt is not None:
        if isinstance(receipt.get("source"), str):
            view["source"] = receipt["source"]
        if isinstance(receipt.get("installedAt"), int):
            view["installedAt"] = receipt["installedAt"]
        if receipt.get("format") in {"zip", "tar.gz", "tar.xz", "tar.bz2"}:
            view["format"] = receipt["format"]
        digest = receipt.get("archiveSha256")
        if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest):
            view["archiveSha256"] = digest
        size = receipt.get("archiveBytes")
        if isinstance(size, int) and not isinstance(size, bool) and size > 0:
            view["archiveBytes"] = size
        etag = receipt.get("archiveEtag")
        if isinstance(etag, str) and 2 < len(etag) <= 256 \
                and not any(ord(c) <= 0x20 or ord(c) == 0x7F for c in etag):
            view["archiveEtag"] = etag
        view["sourceHadQuery"] = receipt.get("sourceHadQuery") is True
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
        try:
            entries = sorted(root.iterdir(), key=lambda item: item.name)
        except OSError:
            raise OwnerLocalAppError("local-install-root-unreadable", 503) from None
        for entry in entries:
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


_UNINSTALL_TRASH_RE = re.compile(
    r"^\.([a-z][a-z0-9-]{0,63})\.uninstalling\.(\d+)\.([0-9a-f]{8})$"
)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def reap_interrupted_uninstalls(install_root) -> dict:
    """Recover uninstalls interrupted between move-aside and deletion.

    :func:`uninstall_local_app` moves the app to
    ``.{appId}.uninstalling.{pid}.{token}``, persists the receipt (the
    commit point) and only then deletes the staged copy. A crash or power
    loss in between used to strand the full payload there forever:
    invisible to :func:`list_local_apps` (dot-directories are skipped)
    and never reclaimed by any later operation. For each staging
    directory whose owning pid is gone:

    * no persisted receipt for the app and no live install in its place
      -- the removal never committed, so the staged copy is moved back
      (``restored``) and the owner can retry;
    * a receipt exists, or a newer install already occupies the app id
      -- the removal committed or was superseded, so the staged copy is
      deleted (``removed``).

    A staging directory owned by a live pid (or by this process) is an
    uninstall still in flight and is never touched; pid reuse therefore
    fails safe toward keeping the copy, never toward losing data.
    """
    root = _local_root(install_root)
    recovered: list[dict] = []
    if not root.is_dir():
        return {
            "schema": "ordax.store-local-uninstall-recovery/1",
            "recovered": recovered,
        }
    receipt_apps: set[str] = set()
    receipts_dir = root / UNINSTALL_RECEIPT_DIRNAME
    if receipts_dir.is_dir() and not receipts_dir.is_symlink():
        try:
            receipt_names = [entry.name for entry in receipts_dir.iterdir()]
        except OSError:
            receipt_names = []
        for name in receipt_names:
            candidate = name.split(".", 1)[0]
            if APP_ID_RE.fullmatch(candidate):
                receipt_apps.add(candidate)
    try:
        entries = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError:
        entries = []
    for entry in entries:
        match = _UNINSTALL_TRASH_RE.match(entry.name)
        if match is None:
            continue
        app_id, pid = match.group(1), int(match.group(2))
        if pid == os.getpid() or _pid_alive(pid):
            continue
        destination = root / app_id
        if app_id in receipt_apps or destination.exists() \
                or entry.is_symlink() or not entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
            if not entry.exists():
                recovered.append({"appId": app_id, "action": "removed"})
            continue
        try:
            os.replace(entry, destination)
        except OSError:
            continue
        recovered.append({"appId": app_id, "action": "restored"})
    return {
        "schema": "ordax.store-local-uninstall-recovery/1",
        "recovered": recovered,
    }


# --------------------------------------------------------------------------
# Install crash recovery
# --------------------------------------------------------------------------

_INSTALL_PREVIOUS_RE = re.compile(
    r"^\.([a-z][a-z0-9-]{0,63})\.previous\.(\d+)\.([0-9a-f]{8})$"
)
_INSTALL_STAGING_RE = re.compile(
    r"^\.([a-z][a-z0-9-]{0,63})\.tmp\.(\d+)\.([A-Za-z0-9_]+)$"
)
_INSTALL_DOWNLOAD_RE = re.compile(
    r"^\.([a-z][a-z0-9-]{0,63})\.download\.(\d+)\.([0-9a-f]{8})$"
)


def _remove_transient(entry: Path) -> bool:
    if entry.is_symlink() or entry.is_file():
        entry.unlink(missing_ok=True)
    elif entry.is_dir():
        shutil.rmtree(entry, ignore_errors=True)
    return not entry.exists() and not entry.is_symlink()


def reap_interrupted_installs(install_root) -> dict:
    """Recover installs interrupted between download, staging and swap.

    :func:`install_local_app_from_url` downloads to
    ``.{appId}.download.{pid}.{token}``, extracts into
    ``.{appId}.tmp.{pid}.{random}`` and swaps atomically: the old install
    moves to ``.{appId}.previous.{pid}.{token}`` and only then does the
    staging directory land on the destination. The in-process ``finally``
    cleans up after ordinary failures, but a crash or power loss in
    between stranded everything: with the swap half-done the app vanished
    from :func:`list_local_apps` (dot-directories are skipped) while its
    previous install sat invisible on disk forever, and staging/download
    leftovers were never reclaimed by any later operation.

    The destination directory is the commit point. For each transient
    entry whose owning pid is gone:

    * ``.previous`` with no destination in place -- the swap never
      committed, so the previous copy is still the live install and is
      moved back (``restored``);
    * ``.previous`` with a destination in place, plus any staging or
      download leftover -- the swap committed (or never began), so the
      leftover is deleted (``removed``).

    An entry owned by a live pid (or by this process) belongs to an
    install still in flight and is never touched; pid reuse therefore
    fails safe toward keeping the copy, never toward losing data. A
    ``.previous`` that is a symlink or plain file is never restored,
    only removed.
    """
    root = _local_root(install_root)
    recovered: list[dict] = []
    if not root.is_dir():
        return {
            "schema": "ordax.store-local-install-recovery/1",
            "recovered": recovered,
        }
    try:
        entries = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError:
        entries = []
    for entry in entries:
        previous_match = _INSTALL_PREVIOUS_RE.match(entry.name)
        staging_match = _INSTALL_STAGING_RE.match(entry.name)
        download_match = _INSTALL_DOWNLOAD_RE.match(entry.name)
        match = previous_match or staging_match or download_match
        if match is None:
            continue
        app_id, pid = match.group(1), int(match.group(2))
        if pid == os.getpid() or _pid_alive(pid):
            continue
        destination = root / app_id
        if previous_match is not None and destination.is_symlink():
            # A symlinked destination is a refused state owned by the
            # install/uninstall paths; never decide the fate of the only
            # surviving copy of the app here.
            continue
        if (
            previous_match is not None
            and not destination.exists()
            and entry.is_dir()
            and not entry.is_symlink()
        ):
            try:
                os.replace(entry, destination)
            except OSError:
                continue
            recovered.append({"appId": app_id, "action": "restored"})
            continue
        if _remove_transient(entry):
            recovered.append({"appId": app_id, "action": "removed"})
    return {
        "schema": "ordax.store-local-install-recovery/1",
        "recovered": recovered,
    }


def uninstall_local_app(app_id, *, install_root, now=None) -> dict:
    with local_app_mutation_lock(install_root, app_id):
        return _uninstall_local_app(app_id, install_root=install_root, now=now)


def _uninstall_local_app(app_id, *, install_root, now=None) -> dict:
    """Remove ``<install_root>/local/<app_id>`` and return/persist a receipt.

    The receipt is written to
    ``<install_root>/local/.uninstall-receipts/<appId>.<removedAt>.json``
    (outside the app directory, so it survives the removal) and also returned.
    A symlinked app directory is refused rather than followed.
    """
    app_id = _validate_app_id(app_id)
    root = _local_root(install_root)
    reap_interrupted_installs(install_root)
    reap_interrupted_uninstalls(install_root)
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
        # Owner-local apps have no separate data partition: everything the
        # app wrote inside its own directory is removed with it. Record
        # that fate explicitly instead of implying data survives, which is
        # only true for verified installs (appDataTouched: False).
        "dataFate": "app-directory-removed",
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
    try:
        _remove_path(trash)
    except OSError:
        # Receipt is persisted and the app is already moved aside; name
        # the leftover instead of pretending a clean removal.
        raise OwnerLocalAppError("local-uninstall-cleanup-failed", 503) from None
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
    for suffix in (".tar.gz", ".tar.xz", ".tar.bz2", ".tgz", ".txz",
                   ".tbz2", ".zip"):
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


def _download_budget_seconds(expected_bytes: int, grace_seconds: float) -> float:
    return grace_seconds + expected_bytes / _DOWNLOAD_MIN_RATE_BYTES_PER_SECOND


def _download(url: str, target: Path, *, opener, timeout_seconds: int,
              max_download_bytes: int, clock=None) -> tuple[int, str, str, str | None]:
    """Stream ``url`` bounded; return (bytes, sha256, final_url, etag).

    ``timeout_seconds`` bounds each socket operation; a total budget
    (grace + expected size at the minimum sustained rate) bounds the whole
    transfer, so a dribbling peer fails named instead of pinning the
    install/update forever. ``clock`` is injectable only for tests.
    """
    now = clock if clock is not None else time.monotonic
    started = now()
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
        if parse.urlsplit(url).scheme == "https" \
                and parse.urlsplit(final_url).scheme != "https":
            # A redirect must not silently downgrade the archive source
            # to plaintext (update checks would inherit the downgrade).
            raise OwnerLocalAppError("local-install-download-failed", 502)
        headers = getattr(response, "headers", None)
        etag = headers.get("ETag") if headers is not None else None
        if not (isinstance(etag, str) and 2 < len(etag) <= 256
                and not any(ord(c) <= 0x20 or ord(c) == 0x7F for c in etag)):
            etag = None
        declared = headers.get("Content-Length") if headers is not None else None
        if declared is not None:
            try:
                declared_bytes = int(declared)
            except (TypeError, ValueError):
                declared_bytes = -1
            if declared_bytes > max_download_bytes:
                raise OwnerLocalAppError("local-install-download-too-large", 413)
        expected_bytes = (
            declared_bytes
            if declared is not None and 0 <= declared_bytes <= max_download_bytes
            else max_download_bytes
        )
        budget = _download_budget_seconds(expected_bytes, timeout_seconds)

        def check_deadline() -> None:
            elapsed = now() - started
            if elapsed > budget:
                raise OwnerLocalAppError(
                    "local-install-download-deadline-exceeded", 504
                )

        check_deadline()
        with open(target, "wb") as handle:
            while True:
                chunk = response.read(_CHUNK_BYTES)
                check_deadline()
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
    return total, digest.hexdigest(), final_url, etag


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
    _mkdir_private(destination.parent, staging)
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


def _mkdir_private(directory: Path, staging: Path) -> None:
    """Create ``directory`` under staging with owner-only modes.

    mkdir(mode=...) is filtered by umask and only applies to the leaf;
    archive directory names are owner data too, so every created level
    is chmodded explicitly instead of inheriting a permissive umask.
    """
    missing = []
    cursor = directory
    while cursor != staging and not cursor.exists():
        missing.append(cursor)
        cursor = cursor.parent
    directory.mkdir(parents=True, exist_ok=True)
    for level in reversed(missing):
        os.chmod(level, 0o700)


def _materialize_symlinks(staging: Path, links) -> int:
    """Create validated internal symlinks after every file exists.

    Creating links last is the safety property: no archive member is
    ever written through a link, and a member path colliding with a
    link (file under a symlinked dir) fails by name instead of escaping.
    """
    count = 0
    for parts, target in links:
        validate_internal_symlink_target(parts, target)
        destination = staging.joinpath(*parts)
        try:
            _mkdir_private(destination.parent, staging)
            ancestor = staging
            for component in parts[:-1]:
                ancestor = ancestor / component
                if ancestor.is_symlink():
                    raise OwnerLocalAppError(
                        "local-install-archive-unsafe-entry")
            os.symlink(target, destination)
        except OwnerLocalAppError:
            raise
        except OSError:
            raise OwnerLocalAppError(
                "local-install-archive-unsafe-entry") from None
        count += 1
    return count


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
            is_link = file_type == stat.S_IFLNK
            if file_type and file_type not in {
                    stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK}:
                # Fifo/device/socket entries are never materialized.
                raise OwnerLocalAppError("local-install-archive-unsafe-entry")
            if info.flag_bits & 0x1:
                raise OwnerLocalAppError("local-install-archive-encrypted")
            if parts in seen:
                raise OwnerLocalAppError("local-install-archive-duplicate-entry")
            seen.add(parts)
            if is_link and info.file_size > _MAX_SYMLINK_TARGET_CHARS:
                raise OwnerLocalAppError("local-install-archive-unsafe-entry")
            if not is_dir and not is_link:
                declared_total += info.file_size
                if declared_total > max_extracted_bytes:
                    raise OwnerLocalAppError(
                        "local-install-archive-too-large", 413
                    )
            members.append((parts, is_dir))
        prefix = _strip_wrapper_root(members)
        ensure_install_space(staging, declared_total)
        budget = [max_extracted_bytes]
        extracted = 0
        file_count = 0
        links = []
        for info, (parts, is_dir) in zip(infos, members):
            if prefix is not None:
                parts = parts[1:]
                if not parts:
                    continue
            if is_dir:
                _mkdir_private(staging.joinpath(*parts), staging)
                continue
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_IFMT(mode) == stat.S_IFLNK:
                try:
                    target = bundle.read(info).decode("utf-8")
                except (zipfile.BadZipFile, RuntimeError, OSError,
                        EOFError, UnicodeDecodeError):
                    raise OwnerLocalAppError(
                        "local-install-archive-invalid") from None
                links.append((parts, target))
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
        symlink_count = _materialize_symlinks(staging, links)
    return file_count, extracted, prefix, symlink_count


def _extract_tar(archive: Path, staging: Path, max_extracted_bytes: int,
                 mode: str):
    try:
        bundle = tarfile.open(archive, mode)
    except (tarfile.TarError, OSError, EOFError, ImportError):
        # ImportError: runtime python without lzma/bz2 -- named, not a crash.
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
                if member.linkname and not (member.issym() or member.islnk()):
                    raise OwnerLocalAppError("local-install-archive-unsafe-entry")
                if not (member.isfile() or member.isdir()
                        or member.issym() or member.islnk()):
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

        # Hardlinks (Steam/Wine payloads are full of them) never alias an
        # inode: each one is materialized as a copy of a regular file
        # inside the same archive, counted against the extracted budget.
        # A target outside the archive, a symlink/dir target, or a chain
        # of hardlinks is refused by name instead of killing the install
        # only when it is genuinely unresolvable.
        by_parts = {parts: member for member, parts in entries}
        hardlink_copies: dict[tuple[str, ...], object] = {}
        for member, parts in entries:
            if not member.islnk():
                continue
            target_parts = _validate_member_path(member.linkname)
            target = by_parts.get(target_parts)
            if target is None or not target.isfile():
                raise OwnerLocalAppError("local-install-archive-unsafe-entry")
            declared_total += target.size
            if declared_total > max_extracted_bytes:
                raise OwnerLocalAppError(
                    "local-install-archive-too-large", 413
                )
            hardlink_copies[parts] = target

        prefix = _strip_wrapper_root(
            [(parts, member.isdir()) for member, parts in entries]
        )
        ensure_install_space(staging, declared_total)
        budget = [max_extracted_bytes]
        extracted = 0
        file_count = 0
        links = []
        for member, parts in entries:
            original_parts = parts
            if prefix is not None:
                parts = parts[1:]
                if not parts:
                    continue
            if member.isdir():
                _mkdir_private(staging.joinpath(*parts), staging)
                continue
            if member.issym():
                links.append((parts, member.linkname))
                continue
            source_member = hardlink_copies.get(original_parts, member)
            source = bundle.extractfile(source_member)
            if source is None:
                raise OwnerLocalAppError("local-install-archive-invalid")
            try:
                with source:
                    extracted += _write_member(
                        staging, parts, source,
                        executable=bool(
                            (member.mode | source_member.mode) & 0o111),
                        budget=budget,
                    )
            except OwnerLocalAppError:
                raise
            except OSError:
                raise OwnerLocalAppError(
                    "local-install-archive-invalid") from None
            file_count += 1
        symlink_count = _materialize_symlinks(staging, links)
    return file_count, extracted, prefix, symlink_count


def _extract_archive(archive: Path, staging: Path, max_extracted_bytes: int):
    """Detect format by magic bytes only; extensions/Content-Type lie."""
    with open(archive, "rb") as handle:
        magic = handle.read(6)
    if magic[:2] == b"PK" and magic[2:4] in {b"\x03\x04", b"\x05\x06"}:
        return "zip", *_extract_zip(archive, staging, max_extracted_bytes)
    if magic[:2] == b"\x1f\x8b":
        return "tar.gz", *_extract_tar(
            archive, staging, max_extracted_bytes, "r:gz")
    if magic[:6] == b"\xfd7zXZ\x00":
        # Wine/Proton/Steam payloads ship as .tar.xz; refusing the format
        # made the documented owner-local path unusable for them.
        return "tar.xz", *_extract_tar(
            archive, staging, max_extracted_bytes, "r:xz")
    if magic[:3] == b"BZh":
        return "tar.bz2", *_extract_tar(
            archive, staging, max_extracted_bytes, "r:bz2")
    raise OwnerLocalAppError("local-install-archive-unsupported", 415)


def install_local_app_from_url(payload, *, install_root, opener=None,
                               **kwargs) -> dict:
    # Resolve the app id first so the lock key is the real destination;
    # validation errors keep their named reasons inside the impl too.
    if isinstance(payload, dict):
        url = _validate_url(payload.get("source", payload.get("url")))
        app_id = payload.get("appId")
        app_id = _validate_app_id(app_id) if app_id else _derive_app_id(url)
        with local_app_mutation_lock(install_root, app_id):
            return _install_local_app_from_url(
                payload, install_root=install_root, opener=opener, **kwargs)
    return _install_local_app_from_url(
        payload, install_root=install_root, opener=opener, **kwargs)


def _install_local_app_from_url(payload, *, install_root, opener=None,
                               timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
                               max_download_bytes=MAX_DOWNLOAD_BYTES,
                               max_extracted_bytes=MAX_EXTRACTED_BYTES,
                               now=None, clock=None) -> dict:
    """Install an owner-supplied http/https app archive (zip/tar.gz/xz/bz2).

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
    reap_interrupted_uninstalls(install_root)
    reap_interrupted_installs(install_root)
    destination = root / app_id
    if destination.is_symlink():
        raise OwnerLocalAppError("local-install-destination-is-symlink", 403)

    token = f"{os.getpid()}.{secrets.token_hex(4)}"
    archive_path = root / f".{app_id}.download.{token}"
    # The staging name carries the owning pid like the download/previous
    # names, so reap_interrupted_installs can tell a dead process's
    # leftover from an install still in flight in another process.
    staging = Path(tempfile.mkdtemp(
        prefix=f".{app_id}.tmp.{os.getpid()}.", dir=root))
    previous = root / f".{app_id}.previous.{token}"
    try:
        ensure_install_space(root, 0)
        archive_bytes, archive_sha256, final_url, archive_etag = _download(
            url, archive_path, opener=opener,
            timeout_seconds=timeout_seconds,
            max_download_bytes=max_download_bytes,
            clock=clock,
        )
        (archive_format, file_count, extracted_bytes, wrapper,
         symlink_count) = _extract_archive(
            archive_path, staging, max_extracted_bytes
        )
        if file_count == 0 and symlink_count == 0:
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
            "archiveEtag": archive_etag,
            "extractedBytes": extracted_bytes,
            "fileCount": file_count,
            "symlinkCount": symlink_count,
            "archiveRootStripped": wrapper,
            "verified": False,
            "warning": OWNER_LOCAL_INSTALL_WARNING,
            "installedAt": int(time.time() if now is None else now),
        }
        # Our receipt always wins over one shipped inside the archive,
        # and never inherits an executable/world-readable archive mode.
        _receipt = staging / RECEIPT_FILENAME
        _clear_shipped_receipt(staging)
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
        if previous.exists() or previous.is_symlink():
            _remove_path(previous)
    finally:
        archive_path.unlink(missing_ok=True)
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if (previous.exists() or previous.is_symlink()) and destination.exists():
            try:
                _remove_path(previous)
            except OSError:
                pass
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
        "symlinkCount": symlink_count,
        "installPath": str(destination),
        "binDirs": app_bin_dirs(destination),
    }
