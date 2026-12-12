"""Fail-closed Native Store catalog verification and anti-replay state.

This module owns only the persistent acceptance watermark for an already
cryptographically verified Store catalog. Cryptographic verification remains in
ordax-runtime-component-channel; Store UI/lifecycle authority remain elsewhere.
"""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
from typing import Callable

VERIFIED_SCHEMA = "ordax.verified-app-store-catalog/1"
WATERMARK_SCHEMA = "ordax.store-catalog-watermark/1"
SOURCE_REPOSITORY = "ordaxsystems/ordax-apps"
TRUST_DOMAIN = "runtime-components"
KEY_ID = "ordax-runtime-components-v1"
MAX_VERIFIED_BYTES = 2 * 1024 * 1024
MAX_ENVELOPE_BYTES = 4 * 1024 * 1024
MAX_WATERMARK_BYTES = 16 * 1024
# A live envelope temp (persist staging or remote candidate) exists only for
# one bounded write/verify/promote pass over at most MAX_ENVELOPE_BYTES, so a
# temp older than this is necessarily from an interrupted pass.
ENVELOPE_TEMP_MAX_AGE_SECONDS = 120
MAX_ENTRIES = 128
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
APP_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
PERMISSION_RE = re.compile(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*")


class StoreCatalogError(RuntimeError):
    pass


class StoreCatalogReplayError(StoreCatalogError):
    pass


def _canonical_json(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _real_regular_file(path: Path, label: str, max_bytes: int | None = None) -> os.stat_result:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise StoreCatalogError(f"{label} is unavailable") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise StoreCatalogError(f"{label} must be a regular non-symlink file")
    if max_bytes is not None and (metadata.st_size <= 0 or metadata.st_size > max_bytes):
        raise StoreCatalogError(f"{label} size is outside allowed bounds")
    return metadata


def _real_directory(path: Path, label: str) -> Path:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise StoreCatalogError(f"{label} is unavailable") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise StoreCatalogError(f"{label} must be a real directory")
    resolved = path.resolve(strict=True)
    if resolved != path.absolute():
        raise StoreCatalogError(f"{label} may not traverse symlinks")
    return resolved


def _read_json(path: Path, label: str, max_bytes: int) -> dict:
    _real_regular_file(path, label, max_bytes)
    try:
        payload = path.read_bytes()
        value = json.loads(payload.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise StoreCatalogError(f"{label} must be valid UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise StoreCatalogError(f"{label} must contain a JSON object")
    return value


def _validate_artifact(value: object, label: str) -> None:
    if not isinstance(value, dict) or set(value) != {"name", "sha256", "size"}:
        raise StoreCatalogError(f"{label} fields are not canonical")
    name = value.get("name")
    digest = value.get("sha256")
    size = value.get("size")
    if (
        not isinstance(name, str)
        or not name
        or "/" in name
        or "\\" in name
        or not isinstance(digest, str)
        or not SHA256_RE.fullmatch(digest)
        or not isinstance(size, int)
        or isinstance(size, bool)
        or size <= 0
    ):
        raise StoreCatalogError(f"{label} identity is invalid")



def _validate_presentation(entry: dict) -> None:
    description = entry.get("description")
    if description is not None and (
        not isinstance(description, str) or not description
        or description != description.strip() or len(description) > 1000
        or any(ord(c) < 32 and c not in "\n\t" or ord(c) == 127 for c in description)
    ):
        raise StoreCatalogError("verified Store catalog description is invalid")
    screenshots = entry.get("screenshots")
    if screenshots is not None:
        if not isinstance(screenshots, list) or len(screenshots) > 8:
            raise StoreCatalogError("verified Store catalog screenshots are invalid")
        for shot in screenshots:
            if not isinstance(shot, dict) or set(shot) != {"url", "alt"}:
                raise StoreCatalogError("verified Store catalog screenshot is invalid")
            url, alt = shot.get("url"), shot.get("alt")
            if (
                not isinstance(url, str) or len(url) > 2048
                or not url.startswith("https://") or "@" in url.split("/", 3)[2]
                or not isinstance(alt, str) or not alt or alt != alt.strip()
                or len(alt) > 160
                or any(ord(c) < 32 or ord(c) == 127 for c in alt)
            ):
                raise StoreCatalogError("verified Store catalog screenshot is invalid")
    permissions = entry.get("permissions")
    if permissions is not None:
        if not isinstance(permissions, list) or len(permissions) > 32:
            raise StoreCatalogError("verified Store catalog permissions are invalid")
        for permission in permissions:
            if not isinstance(permission, str) or len(permission) > 64 \
                    or not PERMISSION_RE.fullmatch(permission):
                raise StoreCatalogError("verified Store catalog permission is invalid")
        if len(set(permissions)) != len(permissions):
            raise StoreCatalogError("verified Store catalog permissions must be unique")


def validate_verified_catalog(value: object) -> dict:
    if not isinstance(value, dict):
        raise StoreCatalogError("verified Store catalog must be an object")
    if set(value) != {
        "schema", "state", "sequence", "catalogSha256", "source",
        "trust", "entries", "reason", "authority",
    }:
        raise StoreCatalogError("verified Store catalog fields are not canonical")
    if value.get("schema") != VERIFIED_SCHEMA or value.get("state") != "ready":
        raise StoreCatalogError("verified Store catalog identity is invalid")
    if value.get("authority") != "none" or value.get("reason") is not None:
        raise StoreCatalogError("verified Store catalog must remain ready and authority:none")

    sequence = value.get("sequence")
    digest = value.get("catalogSha256")
    if (
        not isinstance(sequence, int)
        or isinstance(sequence, bool)
        or sequence <= 0
        or not isinstance(digest, str)
        or not SHA256_RE.fullmatch(digest)
    ):
        raise StoreCatalogError("verified Store catalog publication identity is invalid")

    source = value.get("source")
    if (
        not isinstance(source, dict)
        or set(source) != {"repository", "commit"}
        or source.get("repository") != SOURCE_REPOSITORY
        or not isinstance(source.get("commit"), str)
        or not COMMIT_RE.fullmatch(source["commit"])
    ):
        raise StoreCatalogError("verified Store catalog source is not canonical")

    trust = value.get("trust")
    if trust != {"domain": TRUST_DOMAIN, "keyId": KEY_ID}:
        raise StoreCatalogError("verified Store catalog trust identity is not canonical")

    entries = value.get("entries")
    if not isinstance(entries, list) or not entries or len(entries) > MAX_ENTRIES:
        raise StoreCatalogError("verified Store catalog entries must be bounded and non-empty")
    ids: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict) or not {
            "appId", "title", "version", "releaseMode", "sourceCommit", "artifacts"
        } <= set(entry) <= {
            "appId", "title", "version", "releaseMode", "sourceCommit", "artifacts",
            "description", "screenshots", "permissions",
        }:
            raise StoreCatalogError("verified Store catalog entry fields are not canonical")
        app_id = entry.get("appId")
        title = entry.get("title")
        version = entry.get("version")
        source_commit = entry.get("sourceCommit")
        if (
            not isinstance(app_id, str)
            or not APP_ID_RE.fullmatch(app_id)
            or not isinstance(title, str)
            or not title
            or title != title.strip()
            or len(title) > 160
            or not isinstance(version, str)
            or not version
            or entry.get("releaseMode") != "component-slot"
            or source_commit != source["commit"]
        ):
            raise StoreCatalogError("verified Store catalog entry identity is invalid")
        _validate_presentation(entry)
        artifacts = entry.get("artifacts")
        if not isinstance(artifacts, dict) or set(artifacts) != {"package", "release", "compatibility", "componentEnvelope"}:
            raise StoreCatalogError("verified Store catalog artifacts are not canonical")
        _validate_artifact(artifacts["package"], f"{app_id} package")
        _validate_artifact(artifacts["release"], f"{app_id} release")
        _validate_artifact(artifacts["compatibility"], f"{app_id} compatibility")
        _validate_artifact(artifacts["componentEnvelope"], f"{app_id} component envelope")
        if artifacts["componentEnvelope"]["name"] != f"{app_id}.runtime-component-envelope.json":
            raise StoreCatalogError("verified Store catalog component envelope name is not canonical")
        ids.append(app_id)
    if ids != sorted(ids) or len(ids) != len(set(ids)):
        raise StoreCatalogError("verified Store catalog app ids must be sorted and unique")
    return value


def validate_watermark(value: object) -> dict:
    # lastVerifiedAtEpoch is optional so watermarks written before catalog-age
    # tracking remain readable; absence means the age is honestly unknown.
    if not isinstance(value, dict) or not (
        {"schema", "sequence", "catalogSha256"} <= set(value)
        <= {"schema", "sequence", "catalogSha256", "lastVerifiedAtEpoch"}
    ):
        raise StoreCatalogError("Store catalog watermark fields are not canonical")
    sequence = value.get("sequence")
    digest = value.get("catalogSha256")
    verified_at = value.get("lastVerifiedAtEpoch")
    if (
        value.get("schema") != WATERMARK_SCHEMA
        or not isinstance(sequence, int)
        or isinstance(sequence, bool)
        or sequence <= 0
        or not isinstance(digest, str)
        or not SHA256_RE.fullmatch(digest)
        or (
            verified_at is not None
            and (
                not isinstance(verified_at, int)
                or isinstance(verified_at, bool)
                or verified_at <= 0
            )
        )
    ):
        raise StoreCatalogError("Store catalog watermark identity is invalid")
    return value


# A stamp slightly ahead of the wall clock is ordinary clock jitter; a stamp
# far ahead means the RTC was reset (known on the owner notebook), so the age
# is unknown rather than a fabricated "fresh".
CATALOG_AGE_CLOCK_SKEW_TOLERANCE_SECONDS = 300


def catalog_age_seconds(watermark: dict | None, *, now_epoch: int | None = None) -> int | None:
    """Seconds since the last successful remote catalog verification.

    None when never verified remotely or when the wall clock cannot be
    trusted against the stamp. Local re-verification never refreshes this:
    only a successful remote acquire/promote proves freshness.
    """
    if not watermark:
        return None
    verified_at = watermark.get("lastVerifiedAtEpoch")
    if not isinstance(verified_at, int) or isinstance(verified_at, bool) or verified_at <= 0:
        return None
    now = int(time.time()) if now_epoch is None else now_epoch
    age = now - verified_at
    if age < -CATALOG_AGE_CLOCK_SKEW_TOLERANCE_SECONDS:
        return None
    return max(0, age)


@contextmanager
def _watermark_lock(path: Path):
    parent = _real_directory(path.parent, "Store catalog watermark parent")
    lock_path = parent / f".{path.name}.lock"
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        raise StoreCatalogError("Store catalog watermark lock is unavailable") from exc
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise StoreCatalogError("Store catalog watermark lock must be a regular file")
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    except OSError as exc:
        raise StoreCatalogError("Store catalog watermark lock failed") from exc
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def _load_watermark(path: Path) -> dict | None:
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise StoreCatalogError("Store catalog watermark is unavailable") from exc
    return validate_watermark(_read_json(path, "Store catalog watermark", MAX_WATERMARK_BYTES))


def _reap_interrupted_watermark_temps(parent: Path, watermark_name: str) -> None:
    # _persist_watermark is only ever called under the watermark lock, so any
    # temp sibling present now belongs to an interrupted attempt (crash or
    # power loss between create and replace): no live writer can own one.
    # Left in place it leaks forever and, under the old pid-fixed name, could
    # collide with a later process reusing that pid and fail its advance.
    prefix = f".{watermark_name}.tmp."
    try:
        entries = list(parent.iterdir())
    except OSError:
        return
    for entry in entries:
        if not entry.name.startswith(prefix):
            continue
        try:
            metadata = entry.lstat()
        except OSError:
            continue
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            continue
        try:
            entry.unlink()
        except OSError:
            pass


def _persist_watermark(path: Path, value: dict) -> None:
    parent = _real_directory(path.parent, "Store catalog watermark parent")
    if path.exists() or path.is_symlink():
        _real_regular_file(path, "Store catalog watermark", MAX_WATERMARK_BYTES)
    payload = _canonical_json(value)
    _reap_interrupted_watermark_temps(parent, path.name)
    temporary: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.tmp.", dir=parent
        )
        temporary = Path(temporary_name)
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        if os.name != "nt":
            directory_fd = os.open(parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except OSError as exc:
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass
        raise StoreCatalogError("Store catalog watermark persistence failed") from exc


@contextmanager
def guard_store_catalog_watermark(path: Path):
    """Hold the catalog watermark lock while privileged work uses its identity."""
    with _watermark_lock(path):
        current = _load_watermark(path)
        if current is None:
            raise StoreCatalogError("Store catalog watermark is unavailable")
        yield dict(current)


def read_store_catalog_watermark(path: Path) -> dict:
    with _watermark_lock(path):
        current = _load_watermark(path)
        if current is None:
            raise StoreCatalogError("Store catalog watermark is unavailable")
        return dict(current)


def accept_verified_catalog(value: object, watermark_path: Path) -> tuple[dict, bool]:
    catalog = validate_verified_catalog(value)
    with _watermark_lock(watermark_path):
        current = _load_watermark(watermark_path)
        if current is not None:
            if catalog["sequence"] < current["sequence"]:
                raise StoreCatalogReplayError("Store catalog sequence rollback detected")
            if catalog["sequence"] == current["sequence"]:
                if catalog["catalogSha256"] != current["catalogSha256"]:
                    raise StoreCatalogReplayError("Store catalog sequence equivocation detected")
                return catalog, False

        next_watermark = {
            "schema": WATERMARK_SCHEMA,
            "sequence": catalog["sequence"],
            "catalogSha256": catalog["catalogSha256"],
        }
        # Local acceptance (including crash recovery after a remote promote
        # wrote the envelope first) must not fabricate freshness: carry the
        # last remote-verification stamp forward unchanged.
        if current is not None and current.get("lastVerifiedAtEpoch") is not None:
            next_watermark["lastVerifiedAtEpoch"] = current["lastVerifiedAtEpoch"]
        _persist_watermark(watermark_path, next_watermark)
        persisted = _load_watermark(watermark_path)
        if persisted != next_watermark:
            raise StoreCatalogError("Store catalog watermark persistence verification failed")
        return catalog, True


def verify_store_catalog_envelope(
    *,
    helper_path: Path,
    trust_path: Path,
    envelope_path: Path,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict:
    """Cryptographically verify an envelope without mutating accepted state."""
    helper = _real_regular_file(helper_path, "runtime component channel")
    if os.name != "nt" and helper.st_mode & 0o111 == 0:
        raise StoreCatalogError("runtime component channel is not executable")
    _real_regular_file(trust_path, "runtime component trust", 16 * 1024)
    _real_regular_file(envelope_path, "Store catalog envelope", MAX_ENVELOPE_BYTES)

    with tempfile.TemporaryDirectory(prefix="ordax-store-catalog-") as directory:
        verified_path = Path(directory) / "verified-store-catalog.json"
        try:
            completed = runner(
                [
                    str(helper_path),
                    "verify-store-catalog",
                    "--envelope",
                    str(envelope_path),
                    "--trust",
                    str(trust_path),
                    "--out",
                    str(verified_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise StoreCatalogError("Store catalog verifier is unavailable") from exc
        if completed.returncode != 0:
            raise StoreCatalogError("Store catalog cryptographic verification failed")
        return validate_verified_catalog(
            _read_json(verified_path, "verified Store catalog", MAX_VERIFIED_BYTES)
        )


def _assert_catalog_against_watermark(catalog: dict, current: dict | None) -> bool:
    """Return whether the accepted watermark must advance."""
    if current is None:
        return True
    if catalog["sequence"] < current["sequence"]:
        raise StoreCatalogReplayError("Store catalog sequence rollback detected")
    if catalog["sequence"] == current["sequence"]:
        if catalog["catalogSha256"] != current["catalogSha256"]:
            raise StoreCatalogReplayError("Store catalog sequence equivocation detected")
        return False
    return True


def reap_interrupted_envelope_temps(directory: Path, prefix: str) -> None:
    """Remove envelope temps left behind by an interrupted pass.

    Temps are cleaned up in-process by the pass that creates them, so a crash
    or power cut would otherwise leak them forever: they are never a valid
    envelope, no listing shows them, and each one holds up to
    MAX_ENVELOPE_BYTES of the owner's disk. Only a regular non-symlink file
    with the exact prefix and older than ENVELOPE_TEMP_MAX_AGE_SECONDS is
    removed; a younger temp may belong to a live pass in another process and
    is never touched. Fail-soft per entry: reaping never blocks the pass.
    """
    try:
        entries = list(directory.iterdir())
    except OSError:
        return
    now = time.time()
    for entry in entries:
        if not entry.name.startswith(prefix):
            continue
        try:
            info = entry.lstat()
        except OSError:
            continue
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            continue
        if now - info.st_mtime <= ENVELOPE_TEMP_MAX_AGE_SECONDS:
            continue
        try:
            entry.unlink()
        except OSError:
            pass


def _persist_catalog_envelope(path: Path, payload: bytes) -> None:
    if not isinstance(payload, bytes) or not payload or len(payload) > MAX_ENVELOPE_BYTES:
        raise StoreCatalogError("Store catalog envelope payload size is outside allowed bounds")
    parent = _real_directory(path.parent, "Store catalog envelope parent")
    reap_interrupted_envelope_temps(parent, f".{path.name}.stage-")
    if path.exists() or path.is_symlink():
        _real_regular_file(path, "Store catalog envelope", MAX_ENVELOPE_BYTES)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.stage-", dir=parent)
    temporary = Path(temporary_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        if os.name != "nt":
            directory_fd = os.open(parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except OSError as exc:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            temporary.unlink()
        except OSError:
            pass
        raise StoreCatalogError("Store catalog envelope persistence failed") from exc


def _read_candidate_envelope(path: Path) -> bytes:
    """Read the candidate as one stable snapshot through a single descriptor.

    The pre-fix promotion compared only the byte length of a path read taken
    outside the watermark lock, so a same-length change between verification
    and promotion (or during the read itself) installed bytes nobody had
    verified under the verified catalog's watermark. The descriptor identity
    must match the path identity and stay unchanged across the read.
    """
    meta = _real_regular_file(path, "candidate Store catalog envelope", MAX_ENVELOPE_BYTES)
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise StoreCatalogError("candidate Store catalog envelope is unavailable") from exc
    try:
        before = os.fstat(descriptor)
        if (
            not stat.S_ISREG(before.st_mode)
            or (before.st_dev, before.st_ino) != (meta.st_dev, meta.st_ino)
        ):
            raise StoreCatalogError("candidate Store catalog envelope changed while reading")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(descriptor, 64 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > MAX_ENVELOPE_BYTES:
                raise StoreCatalogError("candidate Store catalog envelope changed while reading")
        after = os.fstat(descriptor)
    except OSError as exc:
        raise StoreCatalogError("candidate Store catalog envelope is unavailable") from exc
    finally:
        os.close(descriptor)
    if (
        (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
        != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        or total != before.st_size
    ):
        raise StoreCatalogError("candidate Store catalog envelope changed while reading")
    return b"".join(chunks)


def promote_verified_store_catalog_envelope(
    *,
    verified_catalog: object,
    candidate_envelope_path: Path,
    envelope_path: Path,
    watermark_path: Path,
    candidate_sha256: str | None = None,
    now_epoch: int | None = None,
) -> tuple[dict, bool]:
    """Promote a verified remote envelope without allowing replay to clobber LKG.

    The candidate is verified before this function is called. Under the
    watermark lock, replay/equivocation is checked before the active envelope
    changes. The envelope is persisted before the watermark: if the process
    crashes between those two writes, the next local read can safely verify the
    newer envelope and advance the watermark, while the inverse ordering could
    leave a newer watermark pointing at an older envelope.

    When the caller supplies ``candidate_sha256`` (the digest of the exact
    bytes it fetched and had verified), the candidate is re-read as one stable
    snapshot under the watermark lock and must still match that digest: bytes
    that differ from the verified bytes are never promoted under the verified
    catalog's watermark, and the last-known-good envelope stays in place.
    """
    catalog = validate_verified_catalog(verified_catalog)
    if candidate_sha256 is not None and (
        not isinstance(candidate_sha256, str)
        or not SHA256_RE.fullmatch(candidate_sha256)
    ):
        raise StoreCatalogError("candidate Store catalog envelope digest is invalid")
    _real_directory(watermark_path.parent, "Store catalog watermark parent")

    with _watermark_lock(watermark_path):
        candidate_payload = _read_candidate_envelope(candidate_envelope_path)
        if (
            candidate_sha256 is not None
            and hashlib.sha256(candidate_payload).hexdigest() != candidate_sha256
        ):
            raise StoreCatalogError(
                "candidate Store catalog envelope does not match the verified candidate"
            )
        current = _load_watermark(watermark_path)
        changed = _assert_catalog_against_watermark(catalog, current)
        _persist_catalog_envelope(envelope_path, candidate_payload)
        # A successful remote verification stamps freshness even when the
        # sequence did not advance: the catalog is confirmed current, which
        # is exactly what catalog age measures.
        next_watermark = {
            "schema": WATERMARK_SCHEMA,
            "sequence": catalog["sequence"],
            "catalogSha256": catalog["catalogSha256"],
            "lastVerifiedAtEpoch": int(time.time()) if now_epoch is None else now_epoch,
        }
        _persist_watermark(watermark_path, next_watermark)
        persisted = _load_watermark(watermark_path)
        if persisted != next_watermark:
            raise StoreCatalogError("Store catalog watermark persistence verification failed")
        return catalog, changed


def verify_and_accept_store_catalog(
    *,
    helper_path: Path,
    trust_path: Path,
    envelope_path: Path,
    watermark_path: Path,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> tuple[dict, bool]:
    verified = verify_store_catalog_envelope(
        helper_path=helper_path,
        trust_path=trust_path,
        envelope_path=envelope_path,
        runner=runner,
    )
    _real_directory(watermark_path.parent, "Store catalog watermark parent")
    return accept_verified_catalog(verified, watermark_path)



def unavailable_verified_catalog(reason: str) -> dict:
    if (
        not isinstance(reason, str)
        or not reason
        or reason != reason.strip()
        or len(reason) > 256
    ):
        raise StoreCatalogError("verified Store catalog unavailable reason is invalid")
    return {
        "schema": VERIFIED_SCHEMA,
        "state": "unavailable",
        "sequence": None,
        "catalogSha256": None,
        "source": None,
        "trust": None,
        "entries": [],
        "reason": reason,
        "authority": "none",
        "catalogAgeSeconds": None,
    }


def read_native_store_catalog_snapshot(
    *,
    helper_path: Path,
    trust_path: Path,
    envelope_path: Path,
    watermark_path: Path,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict:
    try:
        envelope_path.lstat()
    except FileNotFoundError:
        return unavailable_verified_catalog("catalog-envelope-unavailable")
    except OSError:
        return unavailable_verified_catalog("catalog-envelope-unavailable")

    try:
        accepted, _changed = verify_and_accept_store_catalog(
            helper_path=helper_path,
            trust_path=trust_path,
            envelope_path=envelope_path,
            watermark_path=watermark_path,
            runner=runner,
        )
        # Host observation, not signed catalog content: how long ago the
        # remote catalog was last successfully verified (None = unknown).
        try:
            watermark = read_store_catalog_watermark(watermark_path)
        except StoreCatalogError:
            watermark = None
        return {**accepted, "catalogAgeSeconds": catalog_age_seconds(watermark)}
    except StoreCatalogReplayError:
        return unavailable_verified_catalog("catalog-replay-rejected")
    except StoreCatalogError:
        return unavailable_verified_catalog("catalog-verification-unavailable")
