#!/usr/bin/env python3
"""Owner state backup / restore: one ``.tar.gz``, no password gate.

The owner asked for a backup of *their own* state with no barriers: no
mandatory password (bad keyboard), no signature ceremony, no account.  This
module therefore exports a configurable state root to a plain ``tar.gz``
that **includes** the owner's key / Wi-Fi / personal data -- it is the
owner's backup of the owner's machine -- while keeping the manifest free of
any file content.

Security posture (essential only, no product bureaucracy):

* The archive file is created ``0600`` and atomically renamed into place.
  There is deliberately **no passphrase option**: the Python standard
  library has no simple authenticated-encryption primitive, and inventing
  home-grown crypto (scrypt + XOR stream + HMAC) would be weaker than it
  looks.  Protect the file like a key: ``0600``, on media the owner
  controls.  If encryption is ever wanted, wrap the finished archive with a
  real tool (age / gpg) outside this module.
* The manifest (``manifest.json`` inside the archive) lists each file's
  relative path, size, mode, mtime and SHA-256 -- never file contents, so
  inspecting / logging a manifest cannot leak a secret.
* Restore validates the *whole* archive before touching the destination:
  manifest schema, every listed file present exactly once, no extra
  members, sizes and SHA-256 hashes match, no absolute / ``..`` /
  backslash paths, no symlink or hardlink members, sane count/size caps.
* Restore then stages each file to a temp file in its destination
  directory, fsyncs it, moves any previous destination file into a
  rollback directory, and atomically renames the staged file into place.
  If anything fails mid-commit, already-committed files are rolled back
  from that directory (and newly created files removed).  Before the
  first commit rename, a journal (``restore-journal.json`` in the
  rollback directory, fsynced) records every target and whether it had
  a previous file, so a power loss mid-commit is not a mixed state
  forever: the next export/restore first rolls the interrupted commit
  back deterministically (prior present -> put it back; no prior and
  target present -> it is the committed new file, remove it).
* Export excludes caches / tmp / lock-and-partial files and *large*
  quarantine files by default (small quarantine files are kept: they may
  be the only copy of something).  ``include_caches=True`` overrides.
  Symlinks pointing inside the state root are stored as the regular file
  they point to; symlinks pointing outside are skipped, never followed.

Fail-soft contract: operational problems (missing root, corrupt archive,
hash mismatch, ...) never raise and never corrupt the destination; the
functions return a result dict with ``ok=False`` and named errors
``{"code", "message", "messagePt", "messageEn", "path"?}``.  ``message``
follows the ``lang`` argument (``"pt"`` default, ``"en"`` optional).
Only programming errors in argument *types* are reported the same way
(``invalid_argument``), so a host handler can forward the dict as-is.

Archive layout::

    manifest.json          schema ordax.owner-state-backup/1
    state/<relative path>  one member per file; directories as state/<dir>/

Ownership (uid/gid) is not stored or restored; modes are (masked to
``0o777``, so setuid/setgid bits from an archive are never applied).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import errno
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import stat
import sys
import tarfile

__all__ = [
    "SCHEMA",
    "MANIFEST_NAME",
    "OwnerStateBackupError",
    "export_owner_state",
    "restore_owner_state",
    "recover_interrupted_restore",
    "inspect_owner_state_backup",
    "list_owner_backups",
    "suggested_backup_name",
    "prune_owner_backups",
]

SCHEMA = "ordax.owner-state-backup/1"
MANIFEST_NAME = "manifest.json"
_MEMBER_PREFIX = "state/"
_ROLLBACK_PREFIX = ".ordax-backup-rollback-"
_STAGED_PREFIX = ".ordax-restore-"
_JOURNAL_NAME = "restore-journal.json"

DEFAULT_EXCLUDED_DIR_NAMES = frozenset(
    {"cache", "caches", ".cache", "tmp", "temp", ".tmp", "__pycache__", ".pytest_cache"}
)
_EXCLUDED_FILE_SUFFIXES = (".tmp", ".temp", ".part", ".partial", ".swp", ".lock")
#: Quarantine files larger than this are excluded by default (see docstring).
DEFAULT_MAX_QUARANTINE_FILE_BYTES = 16 * 1024 * 1024
DEFAULT_MAX_FILES = 200_000
DEFAULT_MAX_TOTAL_BYTES = 16 * 1024 * 1024 * 1024
_MAX_MANIFEST_BYTES = 64 * 1024 * 1024
_MAX_PATH_CHARS = 4096
_CHUNK = 1024 * 1024

_MESSAGES = {
    "invalid_argument": ("Argumento inválido.", "Invalid argument."),
    "state_root_not_found": ("Pasta de estado não encontrada.", "State root not found."),
    "state_root_not_directory": (
        "O caminho de estado não é uma pasta.",
        "State root is not a directory.",
    ),
    "destination_exists": (
        "O arquivo de backup já existe; use overwrite para substituir.",
        "Backup file already exists; use overwrite to replace it.",
    ),
    "destination_unwritable": (
        "Não foi possível escrever o arquivo de backup.",
        "Could not write the backup file.",
    ),
    "insufficient_space": (
        "Sem espaço livre para gravar o backup; libere espaço e tente de novo.",
        "Not enough free space to write the backup; free space and try again.",
    ),
    "archive_verification_failed": (
        "O backup gravado não passou na verificação e foi descartado; "
        "o backup anterior foi mantido.",
        "The written backup failed verification and was discarded; "
        "the previous backup was kept.",
    ),
    "source_unreadable": (
        "Arquivo do estado não pôde ser lido e ficou fora do backup.",
        "A state file could not be read and was left out of the backup.",
    ),
    "source_changed": (
        "Um arquivo mudou durante a exportação; tente de novo.",
        "A file changed during export; try again.",
    ),
    "empty_state": ("A pasta de estado está vazia.", "The state root is empty."),
    "archive_not_found": ("Arquivo de backup não encontrado.", "Backup file not found."),
    "archive_invalid": (
        "O arquivo não é um backup válido (tar.gz ilegível).",
        "The file is not a valid backup (unreadable tar.gz).",
    ),
    "manifest_missing": (
        "Backup sem manifesto; restauração recusada.",
        "Backup has no manifest; restore refused.",
    ),
    "manifest_invalid": ("Manifesto do backup inválido.", "Backup manifest is invalid."),
    "manifest_mismatch": (
        "O conteúdo do backup não confere com o manifesto.",
        "Backup contents do not match the manifest.",
    ),
    "hash_mismatch": (
        "Um arquivo do backup está corrompido (hash não confere).",
        "A file in the backup is corrupt (hash mismatch).",
    ),
    "unsafe_path": (
        "Backup contém caminho inseguro; restauração recusada.",
        "Backup contains an unsafe path; restore refused.",
    ),
    "symlink_member": (
        "Backup contém link simbólico ou rígido; restauração recusada.",
        "Backup contains a symlink or hardlink; restore refused.",
    ),
    "duplicate_member": (
        "Backup contém arquivo duplicado; restauração recusada.",
        "Backup contains a duplicate file; restore refused.",
    ),
    "extra_member": (
        "Backup contém arquivo fora do manifesto; restauração recusada.",
        "Backup contains a file not in the manifest; restore refused.",
    ),
    "limit_exceeded": (
        "Backup excede o limite de arquivos/tamanho configurado.",
        "Backup exceeds the configured file/size limit.",
    ),
    "dest_conflict": (
        "No destino já existe uma pasta onde o backup tem um arquivo (ou o contrário).",
        "Destination already has a directory where the backup has a file (or vice versa).",
    ),
    "dest_symlink": (
        "O destino contém link simbólico no caminho; restauração recusada.",
        "Destination contains a symlink in the path; restore refused.",
    ),
    "dest_unwritable": (
        "Não foi possível escrever no destino da restauração.",
        "Could not write to the restore destination.",
    ),
    "restore_failed_rolled_back": (
        "A restauração falhou no meio e o estado anterior foi recuperado.",
        "Restore failed partway and the previous state was recovered.",
    ),
    "rollback_failed": (
        "A restauração falhou e a recuperação do estado anterior também falhou; "
        "a cópia anterior ficou na pasta de rollback indicada.",
        "Restore failed and recovering the previous state also failed; "
        "the previous copy remains in the indicated rollback directory.",
    ),
}


class OwnerStateBackupError(Exception):
    """Named backup error; ``code`` is stable, messages exist in pt and en."""

    def __init__(self, code: str, path: str | None = None):
        self.code = code
        self.path = path
        pt, en = _MESSAGES.get(code, (code, code))
        self.message_pt = pt
        self.message_en = en
        super().__init__(f"{code}: {en}" + (f" ({path})" if path else ""))

    def as_dict(self, lang: str = "pt") -> dict:
        entry = {
            "code": self.code,
            "message": self.message_en if lang == "en" else self.message_pt,
            "messagePt": self.message_pt,
            "messageEn": self.message_en,
        }
        if self.path is not None:
            entry["path"] = self.path
        return entry


def _err(errors: list, code: str, lang: str, path: str | None = None) -> None:
    errors.append(OwnerStateBackupError(code, path).as_dict(lang))


def _check_lang(lang: object) -> str:
    return lang if lang in ("pt", "en") else "pt"


def _as_path(value: object) -> Path | None:
    if isinstance(value, (str, os.PathLike)) and str(value) and "\x00" not in str(value):
        return Path(value)
    return None


def suggested_backup_name(now: datetime | None = None) -> str:
    # Microseconds: two exports in the same second must not collide and
    # overwrite the previous backup (the host exports with overwrite=False).
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%S-%f")
    return f"ordax-owner-state-{stamp}.tar.gz"


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _is_quarantine(rel: PurePosixPath) -> bool:
    return any(
        "quarantin" in part.lower() or "quarenten" in part.lower()
        for part in rel.parts[:-1]
    )


def _scan_state_root(
    root: Path,
    *,
    destination: Path | None,
    include_caches: bool,
    max_quarantine_file_bytes: int | None,
    extra_exclude_patterns: tuple[str, ...],
    lang: str,
    warnings: list,
) -> tuple[list[dict], list[str], list[dict], bool]:
    """Walk the root; return (files, dirs, excluded, complete).

    ``files`` entries carry the absolute source path plus manifest fields.
    Unreadable files are skipped with a warning and ``complete=False`` --
    the backup still happens, but the caller can see it is partial.
    """
    files: list[dict] = []
    dirs: list[str] = []
    excluded: list[dict] = []
    complete = True
    root_resolved = root.resolve()
    dest_resolved = destination.resolve() if destination is not None else None

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        rel_dir = PurePosixPath(current.relative_to(root).as_posix())
        kept_dirs = []
        for name in sorted(dirnames):
            child = current / name
            rel = (rel_dir / name) if str(rel_dir) != "." else PurePosixPath(name)
            if child.is_symlink():
                excluded.append({"path": rel.as_posix(), "reason": "symlink_dir"})
                try:
                    child.resolve(strict=True).relative_to(root_resolved)
                except (OSError, ValueError):
                    pass  # points outside: never followed, by policy
                else:
                    # Owner data/structure behind an in-root dir link is
                    # not in the archive; say so instead of complete=True.
                    _err(warnings, "source_unreadable", lang, rel.as_posix())
                    complete = False
                continue
            if rel.as_posix() == "ordax/backups":
                # Never nest prior backups (each carries the owner's keys).
                excluded.append({"path": rel.as_posix(), "reason": "prior_backups"})
                continue
            if name.startswith(_ROLLBACK_PREFIX) or name.startswith(_STAGED_PREFIX):
                excluded.append({"path": rel.as_posix(), "reason": "rollback_dir"})
                continue
            if not include_caches and name.lower() in DEFAULT_EXCLUDED_DIR_NAMES:
                excluded.append({"path": rel.as_posix(), "reason": "cache_or_tmp_dir"})
                continue
            kept_dirs.append(name)
            dirs.append(rel.as_posix())
        dirnames[:] = kept_dirs

        for name in sorted(filenames):
            child = current / name
            rel = (rel_dir / name) if str(rel_dir) != "." else PurePosixPath(name)
            rel_posix = rel.as_posix()
            try:
                rel_posix.encode("utf-8")
            except UnicodeEncodeError:
                excluded.append({"path": repr(rel_posix), "reason": "non_utf8_name"})
                _err(warnings, "source_unreadable", lang, repr(rel_posix))
                complete = False
                continue
            if len(rel_posix) > _MAX_PATH_CHARS:
                excluded.append({"path": rel_posix, "reason": "path_too_long"})
                _err(warnings, "source_unreadable", lang, rel_posix)
                complete = False
                continue
            if any(
                fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat)
                for pat in extra_exclude_patterns
            ):
                excluded.append({"path": rel_posix, "reason": "excluded_pattern"})
                continue
            if not include_caches and name.lower().endswith(_EXCLUDED_FILE_SUFFIXES):
                excluded.append({"path": rel_posix, "reason": "tmp_or_partial_file"})
                continue
            if name.startswith(_STAGED_PREFIX):
                excluded.append({"path": rel_posix, "reason": "staged_restore_file"})
                continue
            try:
                info = os.lstat(child)
            except OSError:
                excluded.append({"path": rel_posix, "reason": "unreadable"})
                _err(warnings, "source_unreadable", lang, rel_posix)
                complete = False
                continue
            source = child
            if stat.S_ISLNK(info.st_mode):
                # Owner data behind a link inside the root is still owner
                # data; a link escaping the root is never followed.
                try:
                    target = child.resolve(strict=True)
                    target.relative_to(root_resolved)
                    info = os.stat(target)
                except (OSError, ValueError):
                    excluded.append({"path": rel_posix, "reason": "symlink_outside_root"})
                    continue
                if not stat.S_ISREG(info.st_mode):
                    excluded.append({"path": rel_posix, "reason": "symlink_not_file"})
                    continue
                source = target
            elif not stat.S_ISREG(info.st_mode):
                excluded.append({"path": rel_posix, "reason": "special_file"})
                _err(warnings, "source_unreadable", lang, rel_posix)
                complete = False
                continue
            if dest_resolved is not None and source.resolve() == dest_resolved:
                excluded.append({"path": rel_posix, "reason": "destination_itself"})
                continue
            if (
                not include_caches
                and max_quarantine_file_bytes is not None
                and _is_quarantine(rel)
                and info.st_size > max_quarantine_file_bytes
            ):
                excluded.append({"path": rel_posix, "reason": "quarantine_large"})
                continue
            try:
                digest, size = _sha256_file(source)
            except OSError:
                excluded.append({"path": rel_posix, "reason": "unreadable"})
                _err(warnings, "source_unreadable", lang, rel_posix)
                complete = False
                continue
            if size != info.st_size:
                excluded.append({"path": rel_posix, "reason": "changed_during_scan"})
                _err(warnings, "source_changed", lang, rel_posix)
                complete = False
                continue
            files.append(
                {
                    "path": rel_posix,
                    "source": source,
                    "size": size,
                    "sha256": digest,
                    "mode": stat.S_IMODE(info.st_mode) & 0o700,
                    "mtime": int(info.st_mtime),
                }
            )
    files.sort(key=lambda item: item["path"])
    dirs.sort()
    excluded.sort(key=lambda item: item["path"])
    return files, dirs, excluded, complete


def list_owner_backups(directory) -> list[dict]:
    """The owner backups kept in ``directory``, newest first."""
    folder = _as_path(directory)
    if folder is None or not folder.is_dir():
        return []
    found = []
    for child in folder.iterdir():
        if (
            child.name.startswith("ordax-owner-state-")
            and child.name.endswith(".tar.gz")
            and child.is_file()
            and not child.is_symlink()
        ):
            try:
                info = child.stat()
            except OSError:
                continue
            found.append({"archive": str(child), "at": int(info.st_mtime), "bytes": info.st_size})
    return sorted(found, key=lambda entry: (entry["at"], entry["archive"]), reverse=True)


def prune_owner_backups(directory, *, keep: int = 5) -> list[str]:
    """Delete all but the newest ``keep`` owner backups in ``directory``.

    Only regular, non-symlink ``ordax-owner-state-*.tar.gz`` files are
    candidates; anything else in the directory is left alone.  Returns the
    pruned file names.  Without this, every export adds a full copy of the
    state (keys included) forever on a small stick.
    """
    folder = _as_path(directory)
    if folder is None or keep < 1 or not folder.is_dir():
        return []
    candidates = []
    for child in folder.iterdir():
        if (
            child.name.startswith("ordax-owner-state-")
            and child.name.endswith(".tar.gz")
            and child.is_file()
            and not child.is_symlink()
        ):
            try:
                candidates.append((child.stat().st_mtime, child.name, child))
            except OSError:
                continue
    candidates.sort(reverse=True)
    pruned = []
    for _mtime, name, child in candidates[keep:]:
        try:
            os.unlink(child)
            pruned.append(name)
        except OSError:
            pass
    if pruned:
        _fsync_dir(folder)
    return pruned


def export_owner_state(
    state_root,
    destination,
    *,
    overwrite: bool = False,
    include_caches: bool = False,
    max_quarantine_file_bytes: int | None = DEFAULT_MAX_QUARANTINE_FILE_BYTES,
    extra_exclude_patterns: tuple[str, ...] = (),
    lang: str = "pt",
) -> dict:
    """Export ``state_root`` to ``destination`` (.tar.gz, mode 0600).

    Includes key/Wi-Fi/owner data; excludes caches/tmp and large
    quarantine files unless ``include_caches``.  Written to a temp sibling
    and atomically renamed; a file changing mid-export aborts with
    ``source_changed`` and leaves any previous backup untouched.
    """
    lang = _check_lang(lang)
    errors: list = []
    warnings: list = []
    result = {
        "ok": False,
        "complete": False,
        "archive": None,
        "manifest": None,
        "files": [],
        "excluded": [],
        "recoveredInterrupted": [],
        "errors": errors,
        "warnings": warnings,
    }
    root = _as_path(state_root)
    dest = _as_path(destination)
    if root is None or dest is None or not isinstance(extra_exclude_patterns, (tuple, list)):
        _err(errors, "invalid_argument", lang)
        return result
    if not root.exists():
        _err(errors, "state_root_not_found", lang, str(root))
        return result
    if not root.is_dir():
        _err(errors, "state_root_not_directory", lang, str(root))
        return result
    if os.path.lexists(dest) and not overwrite:
        _err(errors, "destination_exists", lang, str(dest))
        return result
    if dest.is_dir():
        _err(errors, "destination_unwritable", lang, str(dest))
        return result

    recovery = recover_interrupted_restore(root, lang=lang)
    result["recoveredInterrupted"] = recovery["recovered"]
    if not recovery["ok"]:
        errors.extend(recovery["errors"])
        return result
    files, dirs, excluded, complete = _scan_state_root(
        root,
        destination=dest,
        include_caches=bool(include_caches),
        max_quarantine_file_bytes=max_quarantine_file_bytes,
        extra_exclude_patterns=tuple(extra_exclude_patterns),
        lang=lang,
        warnings=warnings,
    )
    result["excluded"] = excluded
    if not files and not dirs:
        _err(warnings, "empty_state", lang, str(root))

    manifest = {
        "schema": SCHEMA,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "sourceRootName": root.resolve().name,
        "fileCount": len(files),
        "totalBytes": sum(item["size"] for item in files),
        "complete": complete,
        "dirs": dirs,
        "files": [
            {key: item[key] for key in ("path", "size", "sha256", "mode", "mtime")}
            for item in files
        ],
        "excluded": excluded,
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        _err(errors, "destination_unwritable", lang, str(dest))
        return result
    tmp = dest.parent / f".{dest.name}.tmp-{secrets.token_hex(6)}"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as raw:
            with tarfile.open(fileobj=raw, mode="w:gz", format=tarfile.PAX_FORMAT) as tar:
                info = tarfile.TarInfo(MANIFEST_NAME)
                info.size = len(manifest_bytes)
                info.mode = 0o600
                info.mtime = int(datetime.now(timezone.utc).timestamp())
                tar.addfile(info, io.BytesIO(manifest_bytes))
                for rel_dir in dirs:
                    info = tarfile.TarInfo(_MEMBER_PREFIX + rel_dir + "/")
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o700
                    tar.addfile(info)
                for item in files:
                    info = tarfile.TarInfo(_MEMBER_PREFIX + item["path"])
                    info.size = item["size"]
                    info.mode = item["mode"] or 0o600
                    info.mtime = item["mtime"]
                    digest = hashlib.sha256()
                    copied = 0
                    with open(item["source"], "rb") as handle:
                        def _tee(handle=handle, digest=digest):
                            nonlocal copied
                            while True:
                                chunk = handle.read(_CHUNK)
                                if not chunk:
                                    return
                                digest.update(chunk)
                                copied += len(chunk)
                                yield chunk

                        # tarfile needs a fileobj; stream through a reader
                        # that hashes exactly the bytes archived.
                        tar.addfile(info, _HashingReader(_tee()))
                    if copied != item["size"] or digest.hexdigest() != item["sha256"]:
                        raise OwnerStateBackupError("source_changed", item["path"])
            raw.flush()
            os.fsync(raw.fileno())
        os.chmod(tmp, 0o600)
        # Verify before publishing: a scheduled backup that only fails at
        # restore time is worse than no backup -- the routine marks the day
        # done and the owner believes the state is protected.  Re-open the
        # temp archive and check manifest + every hash; on failure discard
        # it and keep any previous backup untouched.
        _manifest, verify_errors = _validate_archive(
            tmp,
            max_files=None,
            max_total_bytes=None,
            verify_hashes=True,
            lang=lang,
        )
        if verify_errors:
            raise OwnerStateBackupError("archive_verification_failed", str(dest))
        os.replace(tmp, dest)
        _fsync_dir(dest.parent)
    except OwnerStateBackupError as exc:
        errors.append(exc.as_dict(lang))
        _silent_unlink(tmp)
        return result
    except OSError as exc:
        # Disk-full on the stick is the common scheduled-backup failure and
        # needs a different owner action than a permission error; name it.
        code = (
            "insufficient_space"
            if exc.errno in (errno.ENOSPC, errno.EDQUOT)
            else "destination_unwritable"
        )
        _err(errors, code, lang, str(dest))
        _silent_unlink(tmp)
        return result
    except tarfile.TarError:
        _err(errors, "destination_unwritable", lang, str(dest))
        _silent_unlink(tmp)
        return result

    result.update(
        ok=True,
        verified=True,
        complete=complete,
        archive=str(dest),
        manifest={
            key: manifest[key]
            for key in ("schema", "createdAt", "sourceRootName", "fileCount", "totalBytes", "complete")
        },
        files=[item["path"] for item in files],
    )
    return result


class _HashingReader(io.RawIOBase):
    """Adapt a chunk generator to the read() interface tarfile expects."""

    def __init__(self, chunks):
        self._chunks = iter(chunks)
        self._buffer = b""

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        while not self._buffer:
            try:
                self._buffer = next(self._chunks)
            except StopIteration:
                return 0
        count = min(len(buffer), len(self._buffer))
        buffer[:count] = self._buffer[:count]
        self._buffer = self._buffer[count:]
        return count


def _silent_unlink(path: Path) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def _safe_rel_path(value: object) -> str | None:
    """Return the normalized relative posix path, or None if unsafe."""
    if not isinstance(value, str) or not value or len(value) > _MAX_PATH_CHARS:
        return None
    if "\x00" in value or "\\" in value or value.startswith("/"):
        return None
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    return "/".join(parts)


def _validate_archive(
    archive: Path,
    *,
    max_files: int | None,
    max_total_bytes: int | None,
    verify_hashes: bool,
    lang: str,
) -> tuple[dict | None, list]:
    """Validate manifest + members (+ hashes).  Returns (manifest, errors).

    Streaming, with the limits enforced *before* member data is read:
    ``getmembers()`` decompressed the whole archive first, so a crafted
    backup (hundreds of thousands of directory members, or one multi-GB
    extra member in a few-MB gzip) burned minutes of CPU/RAM on the stick
    before any limit or extra-member check ran -- the caps existed but
    only applied to the manifest's file list, after materializing
    everything.  Now member count and declared sizes are checked at each
    header, and hashes are verified in a second streaming pass.
    """
    errors: list = []
    if not archive.is_file():
        _err(errors, "archive_not_found", lang, str(archive))
        return None, errors
    # Files + dirs are each capped at max_files (see shape validation),
    # plus the manifest itself.
    max_members = 2 * max_files + 1 if max_files is not None else None
    try:
        manifest = None
        seen: dict[str, tuple[bool, int]] = {}
        member_count = 0
        declared_bytes = 0
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar:
                member_count += 1
                if max_members is not None and member_count > max_members:
                    _err(errors, "limit_exceeded", lang, member.name)
                    return None, errors
                name = member.name
                if member.issym() or member.islnk():
                    _err(errors, "symlink_member", lang, name)
                    return None, errors
                if not (member.isfile() or member.isdir()):
                    _err(errors, "archive_invalid", lang, name)
                    return None, errors
                if name != MANIFEST_NAME and max_total_bytes is not None:
                    declared_bytes += max(member.size, 0)
                    if declared_bytes > max_total_bytes:
                        _err(errors, "limit_exceeded", lang, name)
                        return None, errors
                key = name.rstrip("/")
                if key in seen:
                    _err(errors, "duplicate_member", lang, name)
                    return None, errors
                seen[key] = (member.isfile(), member.size)
                if name == MANIFEST_NAME:
                    if not member.isfile() or member.size > _MAX_MANIFEST_BYTES:
                        _err(errors, "manifest_invalid", lang, name)
                        return None, errors
                    handle = tar.extractfile(member)
                    try:
                        manifest = json.loads(handle.read().decode("utf-8"))
                    except (ValueError, UnicodeDecodeError, AttributeError):
                        _err(errors, "manifest_invalid", lang, name)
                        return None, errors
            if manifest is None:
                _err(errors, "manifest_missing", lang, str(archive))
                return None, errors
            problem = _validate_manifest_shape(manifest, max_files, max_total_bytes)
            if problem is not None:
                _err(errors, problem, lang, str(archive))
                return None, errors

            expected = {MANIFEST_NAME}
            for rel_dir in manifest["dirs"]:
                expected.add(_MEMBER_PREFIX + rel_dir)
            for item in manifest["files"]:
                expected.add(_MEMBER_PREFIX + item["path"])
            for key in seen:
                if key not in expected:
                    # A member outside state/ (e.g. ../evil) is traversal,
                    # not merely "extra".
                    code = "extra_member" if key.startswith(_MEMBER_PREFIX) else "unsafe_path"
                    _err(errors, code, lang, key)
                    return None, errors
            for key in expected:
                if key not in seen:
                    _err(errors, "manifest_mismatch", lang, key)
                    return None, errors
            for rel_dir in manifest["dirs"]:
                if seen[_MEMBER_PREFIX + rel_dir][0]:
                    _err(errors, "manifest_mismatch", lang, rel_dir)
                    return None, errors
            for item in manifest["files"]:
                is_file, size = seen[_MEMBER_PREFIX + item["path"]]
                if not is_file or size != item["size"]:
                    _err(errors, "manifest_mismatch", lang, item["path"])
                    return None, errors
        if verify_hashes:
            # Second streaming pass: hashes need the member objects, and
            # the manifest (which names the expected files) is only known
            # once the first pass has read the whole archive.
            wanted = {_MEMBER_PREFIX + item["path"]: item
                      for item in manifest["files"]}
            verified = 0
            with tarfile.open(archive, "r:gz") as tar:
                for member in tar:
                    item = wanted.get(member.name)
                    if item is None:
                        continue
                    handle = tar.extractfile(member)
                    if handle is None:
                        _err(errors, "archive_invalid", lang, item["path"])
                        return None, errors
                    digest = hashlib.sha256()
                    total = 0
                    while True:
                        chunk = handle.read(_CHUNK)
                        if not chunk:
                            break
                        digest.update(chunk)
                        total += len(chunk)
                    if total != item["size"] or digest.hexdigest() != item["sha256"]:
                        _err(errors, "hash_mismatch", lang, item["path"])
                        return None, errors
                    verified += 1
            if verified != len(manifest["files"]):
                _err(errors, "manifest_mismatch", lang, str(archive))
                return None, errors
        return manifest, errors
    except (tarfile.TarError, OSError, EOFError):
        _err(errors, "archive_invalid", lang, str(archive))
        return None, errors


def _validate_manifest_shape(manifest, max_files, max_total_bytes) -> str | None:
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        return "manifest_invalid"
    files, dirs = manifest.get("files"), manifest.get("dirs")
    if not isinstance(files, list) or not isinstance(dirs, list):
        return "manifest_invalid"
    if max_files is not None and (len(files) > max_files or len(dirs) > max_files):
        return "limit_exceeded"
    seen_paths: set[str] = set()
    total = 0
    for item in files:
        if not isinstance(item, dict):
            return "manifest_invalid"
        rel = _safe_rel_path(item.get("path"))
        if rel is None:
            return "unsafe_path"
        if rel in seen_paths:
            return "duplicate_member"
        seen_paths.add(rel)
        size, digest, mode = item.get("size"), item.get("sha256"), item.get("mode", 0o600)
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            return "manifest_invalid"
        if not isinstance(digest, str) or len(digest) != 64 or any(
            char not in "0123456789abcdef" for char in digest
        ):
            return "manifest_invalid"
        if isinstance(mode, bool) or not isinstance(mode, int) or mode < 0:
            return "manifest_invalid"
        mtime = item.get("mtime", 0)
        if (
            isinstance(mtime, bool)
            or not isinstance(mtime, (int, float))
            or mtime < 0
            or mtime > 253402300799
        ):
            return "manifest_invalid"
        total += size
    if max_total_bytes is not None and total > max_total_bytes:
        return "limit_exceeded"
    seen_dirs: set[str] = set()
    for rel_dir in dirs:
        rel = _safe_rel_path(rel_dir)
        if rel is None:
            return "unsafe_path"
        if rel in seen_dirs or rel in seen_paths:
            return "duplicate_member"
        seen_dirs.add(rel)
    # Topology: a file can never be the ancestor of another file or
    # directory (``a`` plus ``a/b``).  Such a manifest passed every
    # per-path check, then restore staged ``a/b`` inside a directory it
    # created at ``a``, moved that directory (staged file included) into
    # rollback mid-commit, and failed leaving residue behind while
    # claiming a clean rollback.  Refuse the archive up front instead.
    for rel in seen_paths | seen_dirs:
        parts = rel.split("/")
        for index in range(1, len(parts)):
            if "/".join(parts[:index]) in seen_paths:
                return "manifest_invalid"
    return None


def _manifest_summary(manifest: dict) -> dict:
    return {
        "schema": manifest["schema"],
        "createdAt": manifest.get("createdAt"),
        "sourceRootName": manifest.get("sourceRootName"),
        "fileCount": len(manifest["files"]),
        "totalBytes": sum(item["size"] for item in manifest["files"]),
        "complete": manifest.get("complete"),
    }


def inspect_owner_state_backup(
    archive,
    *,
    verify_hashes: bool = True,
    max_files: int | None = DEFAULT_MAX_FILES,
    max_total_bytes: int | None = DEFAULT_MAX_TOTAL_BYTES,
    lang: str = "pt",
) -> dict:
    """Validate an archive and describe it; never returns file contents."""
    lang = _check_lang(lang)
    result = {"ok": False, "archive": None, "manifest": None, "files": [], "dirs": [], "errors": []}
    path = _as_path(archive)
    if path is None:
        _err(result["errors"], "invalid_argument", lang)
        return result
    manifest, errors = _validate_archive(
        path,
        max_files=max_files,
        max_total_bytes=max_total_bytes,
        verify_hashes=bool(verify_hashes),
        lang=lang,
    )
    result["errors"] = errors
    if manifest is None:
        return result
    result.update(
        ok=True,
        archive=str(path),
        manifest=_manifest_summary(manifest),
        files=[
            {key: item[key] for key in ("path", "size", "sha256") if key in item}
            | {"mode": item.get("mode", 0o600) & 0o777}
            for item in manifest["files"]
        ],
        dirs=list(manifest["dirs"]),
    )
    return result


def restore_owner_state(
    archive,
    state_root,
    *,
    rollback_dir=None,
    keep_rollback: bool = True,
    max_files: int | None = DEFAULT_MAX_FILES,
    max_total_bytes: int | None = DEFAULT_MAX_TOTAL_BYTES,
    lang: str = "pt",
) -> dict:
    """Restore ``archive`` into ``state_root`` (created if missing).

    The archive is fully validated before the destination is touched.
    Each file is staged in its destination directory, fsynced, then
    atomically renamed over the previous file, which is first moved to
    ``rollback_dir`` (default: ``<state_root>/.ordax-backup-rollback-*``,
    excluded from future exports).  A mid-commit failure rolls every
    committed file back.  Files present in the destination but absent
    from the backup are left alone (restore is not a wipe).
    """
    lang = _check_lang(lang)
    errors: list = []
    warnings: list = []
    result = {
        "ok": False,
        "restoredFiles": 0,
        "restoredBytes": 0,
        "rollbackDir": None,
        "rolledBack": False,
        "recoveredInterrupted": [],
        "manifest": None,
        "errors": errors,
        "warnings": warnings,
    }
    archive_path = _as_path(archive)
    root = _as_path(state_root)
    if archive_path is None or root is None:
        _err(errors, "invalid_argument", lang)
        return result
    if root.is_dir():
        recovery = recover_interrupted_restore(root, lang=lang)
        result["recoveredInterrupted"] = recovery["recovered"]
        if not recovery["ok"]:
            # Never pile a new restore onto a mixed, unrecovered state.
            errors.extend(recovery["errors"])
            return result
    manifest, validation_errors = _validate_archive(
        archive_path,
        max_files=max_files,
        max_total_bytes=max_total_bytes,
        verify_hashes=True,
        lang=lang,
    )
    if manifest is None:
        errors.extend(validation_errors)
        return result
    result["manifest"] = _manifest_summary(manifest)

    # Preflight the destination before creating or changing anything:
    # no symlink components, no file/dir conflicts.
    if root.exists() and not root.is_dir():
        _err(errors, "dest_conflict", lang, str(root))
        return result
    for rel_dir in manifest["dirs"]:
        problem = _dest_problem(root, rel_dir, want_dir=True)
        if problem:
            _err(errors, problem, lang, rel_dir)
            return result
    for item in manifest["files"]:
        problem = _dest_problem(root, item["path"], want_dir=False)
        if problem:
            _err(errors, problem, lang, item["path"])
            return result

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    rollback = _as_path(rollback_dir) if rollback_dir is not None else (
        root / f"{_ROLLBACK_PREFIX}{stamp}-{secrets.token_hex(4)}"
    )
    if rollback is None:
        _err(errors, "invalid_argument", lang)
        return result
    result["rollbackDir"] = str(rollback)
    if os.path.lexists(rollback) and (not rollback.is_dir() or any(rollback.iterdir())):
        _err(errors, "dest_conflict", lang, str(rollback))
        return result

    created_dirs: list[Path] = []
    staged: list[dict] = []  # {item, tmp, dest}
    committed: list[dict] = []  # {dest, prior: Path|None}
    try:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        for rel_dir in sorted(manifest["dirs"], key=lambda p: p.count("/")):
            target = root.joinpath(*rel_dir.split("/"))
            if not target.exists():
                target.mkdir(parents=True, exist_ok=True, mode=0o700)
                created_dirs.append(target)
            # Tighten restored dirs: state tree holds keys/PSKs.
            try:
                os.chmod(target, 0o700)
            except OSError:
                pass
        for item in manifest["files"]:
            parent = root.joinpath(*item["path"].split("/")[:-1]) if "/" in item["path"] else root
            if not parent.exists():
                parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                created_dirs.append(parent)

        # Stage + re-verify hashes (archive could have been swapped
        # between validation and now).
        by_member = {_MEMBER_PREFIX + item["path"]: item for item in manifest["files"]}
        with tarfile.open(archive_path, "r:gz") as tar:
            for member in tar:
                item = by_member.get(member.name)
                if item is None:
                    continue
                dest = root.joinpath(*item["path"].split("/"))
                fd, tmp_name = _mkstemp_in(dest.parent)
                tmp = Path(tmp_name)
                digest = hashlib.sha256()
                total = 0
                try:
                    with os.fdopen(fd, "wb") as out:
                        source = tar.extractfile(member)
                        if source is None:
                            raise OwnerStateBackupError("archive_invalid", item["path"])
                        while True:
                            chunk = source.read(_CHUNK)
                            if not chunk:
                                break
                            digest.update(chunk)
                            total += len(chunk)
                            out.write(chunk)
                        out.flush()
                        os.fsync(out.fileno())
                except BaseException:
                    _silent_unlink(tmp)
                    raise
                if total != item["size"] or digest.hexdigest() != item["sha256"]:
                    _silent_unlink(tmp)
                    raise OwnerStateBackupError("hash_mismatch", item["path"])
                staged.append({"item": item, "tmp": tmp, "dest": dest})
                # Owner state is owner-only: a loose/crafted archive mode
                # must never restore the MCP key/token/PSK world-readable.
                # Executable bit for the owner is preserved.
                os.chmod(tmp, (item.get("mode", 0o600) & 0o700) or 0o600)
                if item.get("mtime"):
                    os.utime(tmp, (item["mtime"], item["mtime"]))
        if len(staged) != len(manifest["files"]):
            raise OwnerStateBackupError("manifest_mismatch", str(archive_path))

        # Commit: previous file -> rollback, staged -> dest, both atomic
        # renames on the same filesystem.
        rollback.mkdir(parents=True, exist_ok=True)
        os.chmod(rollback, 0o700)
        # Journal BEFORE the first commit rename, fsynced: this is the
        # only record that survives a power loss mid-commit.
        journal_entries = [
            {"path": e["item"]["path"], "hadPrior": os.path.lexists(e["dest"])}
            for e in staged
        ]
        _write_journal(rollback, journal_entries, "committing")
        for entry in staged:
            dest, tmp = entry["dest"], entry["tmp"]
            prior = None
            if os.path.lexists(dest):
                prior = rollback.joinpath(*entry["item"]["path"].split("/"))
                prior.parent.mkdir(parents=True, exist_ok=True)
                os.replace(dest, prior)
            try:
                os.replace(tmp, dest)
            except BaseException:
                if prior is not None and not os.path.lexists(dest):
                    os.replace(prior, dest)  # put this one back immediately
                raise
            committed.append({"dest": dest, "prior": prior})
            _fsync_dir(dest.parent)
        staged.clear()
        _write_journal(rollback, journal_entries, "complete")
    except OwnerStateBackupError as exc:
        errors.append(exc.as_dict(lang))
        _cleanup_staged(staged)
        result["rolledBack"] = _rollback_committed(committed, created_dirs, errors, lang)
        if result["rolledBack"]:
            _mark_journal_recovered(rollback)
        return result
    except (OSError, tarfile.TarError, EOFError):
        _cleanup_staged(staged)
        if committed:
            result["rolledBack"] = _rollback_committed(committed, created_dirs, errors, lang)
            if result["rolledBack"]:
                _mark_journal_recovered(rollback)
                _err(errors, "restore_failed_rolled_back", lang, str(root))
        else:
            _err(errors, "dest_unwritable", lang, str(root))
            _remove_created_dirs(created_dirs)
        return result

    if not keep_rollback:
        _remove_tree(rollback)
        result["rollbackDir"] = None
    elif rollback.parent == root:
        # Keep the undo copy, but not every undo copy forever: newest two
        # rollback dirs (this restore + the one before) survive.
        try:
            siblings = [
                child for child in root.iterdir()
                if child.name.startswith(_ROLLBACK_PREFIX)
                and child.is_dir() and not child.is_symlink()
            ]
            siblings.sort(key=lambda c: (c.stat().st_mtime, c.name), reverse=True)
            for stale in siblings[2:]:
                if stale != rollback:
                    _remove_tree(stale)
        except OSError:
            pass
    result.update(
        ok=True,
        restoredFiles=len(manifest["files"]),
        restoredBytes=sum(item["size"] for item in manifest["files"]),
    )
    return result



def _write_journal(rollback: Path, entries: list[dict], state: str) -> None:
    payload = json.dumps(
        {"schema": "ordax.owner-state-restore-journal/1", "state": state, "entries": entries},
        ensure_ascii=False,
    ).encode("utf-8")
    tmp = rollback / f".{_JOURNAL_NAME}.tmp-{secrets.token_hex(6)}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, rollback / _JOURNAL_NAME)
    _fsync_dir(rollback)


def _mark_journal_recovered(rollback: Path) -> None:
    try:
        journal = json.loads((rollback / _JOURNAL_NAME).read_text("utf-8"))
        if journal.get("state") == "committing":
            _write_journal(rollback, journal.get("entries", []), "recovered")
    except (OSError, ValueError, AttributeError):
        pass  # no journal (failed before commit) or unreadable: nothing to mark


def recover_interrupted_restore(state_root, *, lang: str = "pt") -> dict:
    """Roll back a restore commit interrupted by crash/power loss.

    Deterministic from the journal + what is on disk: an entry whose
    prior file sits in the rollback dir is put back (covers both
    "crashed between the two renames" and "new file already committed");
    an entry with no prior whose target exists is a committed new file
    and is removed; anything else was never touched.  Staged temp files
    in the touched directories are cleaned.  A journal that cannot be
    honoured fails named and is left in place for the next attempt --
    the state is never silently declared recovered.
    """
    lang = _check_lang(lang)
    result = {"ok": True, "recovered": [], "errors": []}
    root = _as_path(state_root)
    if root is None or not root.is_dir():
        return result
    try:
        children = sorted(root.iterdir(), key=lambda c: c.name)
    except OSError:
        return result
    for child in children:
        if not child.name.startswith(_ROLLBACK_PREFIX) or child.is_symlink() or not child.is_dir():
            continue
        journal_path = child / _JOURNAL_NAME
        if not journal_path.is_file() or journal_path.is_symlink():
            continue
        try:
            journal = json.loads(journal_path.read_text("utf-8"))
        except (OSError, ValueError):
            _err(result["errors"], "rollback_failed", lang, str(child))
            result["ok"] = False
            continue
        if not isinstance(journal, dict) or journal.get("state") != "committing":
            continue
        entries = journal.get("entries")
        valid = isinstance(entries, list) and all(
            isinstance(e, dict)
            and _safe_rel_path(e.get("path")) == e.get("path")
            and isinstance(e.get("hadPrior"), bool)
            for e in entries
        ) and len({e["path"] for e in entries}) == len(entries or [])
        if not valid:
            _err(result["errors"], "rollback_failed", lang, str(child))
            result["ok"] = False
            continue
        ok = True
        parents = {root}
        for entry in reversed(entries):
            dest = root.joinpath(*entry["path"].split("/"))
            prior = child.joinpath(*entry["path"].split("/"))
            parents.add(dest.parent)
            try:
                if os.path.lexists(prior) and not prior.is_dir():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(prior, dest)
                    _fsync_dir(dest.parent)
                elif entry["hadPrior"] and not os.path.lexists(dest):
                    ok = False  # prior and target both gone: cannot invent it
                elif not entry["hadPrior"] and os.path.lexists(dest):
                    if dest.is_dir() and not dest.is_symlink():
                        ok = False
                    else:
                        os.unlink(dest)
                        _fsync_dir(dest.parent)
            except OSError:
                ok = False
        for parent in parents:
            try:
                for leftover in parent.iterdir():
                    if leftover.name.startswith(_STAGED_PREFIX) and leftover.name.endswith(".tmp") \
                            and not leftover.is_symlink() and leftover.is_file():
                        _silent_unlink(leftover)
            except OSError:
                pass
        if ok:
            try:
                _write_journal(child, entries, "recovered")
            except OSError:
                ok = False
        if ok:
            result["recovered"].append(str(child))
        else:
            _err(result["errors"], "rollback_failed", lang, str(child))
            result["ok"] = False
    return result


def _dest_problem(root: Path, rel: str, *, want_dir: bool) -> str | None:
    parts = rel.split("/")
    current = root
    for index, part in enumerate(parts):
        current = current / part
        if not os.path.lexists(current):
            return None  # nothing deeper can exist
        if current.is_symlink():
            # A symlink as the final file component is replaced itself
            # (moved to rollback), never followed; anywhere else, refuse.
            if index == len(parts) - 1 and not want_dir:
                return None
            return "dest_symlink"
        is_last = index == len(parts) - 1
        if is_last:
            if want_dir and not current.is_dir():
                return "dest_conflict"
            if not want_dir and current.is_dir():
                return "dest_conflict"
        elif not current.is_dir():
            return "dest_conflict"
    return None


def _mkstemp_in(directory: Path) -> tuple[int, str]:
    for _ in range(100):
        candidate = directory / f"{_STAGED_PREFIX}{secrets.token_hex(8)}.tmp"
        try:
            fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            return fd, str(candidate)
        except FileExistsError:
            continue
    raise OSError(f"could not create staged file in {directory}")


def _cleanup_staged(staged: list[dict]) -> None:
    for entry in staged:
        _silent_unlink(entry["tmp"])
    staged.clear()


def _rollback_committed(committed, created_dirs, errors, lang) -> bool:
    ok = True
    for entry in reversed(committed):
        try:
            _silent_unlink(entry["dest"])
            if entry["prior"] is not None:
                entry["dest"].parent.mkdir(parents=True, exist_ok=True)
                os.replace(entry["prior"], entry["dest"])
        except OSError:
            ok = False
    committed.clear()
    _remove_created_dirs(created_dirs)
    if not ok:
        _err(errors, "rollback_failed", lang)
    return ok


def _remove_created_dirs(created_dirs: list[Path]) -> None:
    for directory in sorted(created_dirs, key=lambda p: len(p.parts), reverse=True):
        try:
            directory.rmdir()  # only if still empty
        except OSError:
            pass


def _remove_tree(path: Path) -> None:
    if not path.exists():
        return
    for dirpath, dirnames, filenames in os.walk(path, topdown=False):
        for name in filenames:
            _silent_unlink(Path(dirpath) / name)
        for name in dirnames:
            try:
                (Path(dirpath) / name).rmdir()
            except OSError:
                pass
    try:
        path.rmdir()
    except OSError:
        pass


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="owner_state_backup",
        description="Backup/restauração do estado do dono (tar.gz 0600, sem senha).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export")
    export.add_argument("state_root")
    export.add_argument("destination")
    export.add_argument("--overwrite", action="store_true")
    export.add_argument("--include-caches", action="store_true")
    restore = sub.add_parser("restore")
    restore.add_argument("archive")
    restore.add_argument("state_root")
    inspect = sub.add_parser("inspect")
    inspect.add_argument("archive")
    args = parser.parse_args(argv)
    if args.command == "export":
        result = export_owner_state(
            args.state_root, args.destination,
            overwrite=args.overwrite, include_caches=args.include_caches,
        )
    elif args.command == "restore":
        result = restore_owner_state(args.archive, args.state_root)
    else:
        result = inspect_owner_state_backup(args.archive)
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(_main())
