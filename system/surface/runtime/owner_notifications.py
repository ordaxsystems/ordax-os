#!/usr/bin/env python3
"""Owner system notifications: bounded, persistent, host-side store.

The Surface notification center (``notification-center-controls.mjs``)
consumes the ``ordax.notifications/3`` port, today fed only by the
in-browser runtime (``system/services/notifications/runtime.mjs``) with
a ``localStorage`` store.  System producers on the host (update checks,
backup jobs, hardware events) have no way to post a notification that
survives a Surface restart.  This module is that host-side half:

* :meth:`OwnerNotificationStore.post` -- add one notification;
* :meth:`OwnerNotificationStore.list` -- newest first, optionally
  unread-only / limited;
* :meth:`OwnerNotificationStore.dismiss` -- remove one by id;
* :meth:`OwnerNotificationStore.clear` -- remove all;
* ``mark_read`` / ``mark_all_read`` / ``clear_read`` -- the remaining
  port operations, so a host adapter can serve the whole port.

Entries deliberately mirror ``system/contracts/notifications.mjs``
field for field (``id``, ``sourceId``, ``level``, ``title``,
``message``, ``destination``, ``createdAt`` epoch-ms, ``read``), with
the same bounds (64 entries, title 96, message 360, source-id and
level rules), so :meth:`OwnerNotificationStore.snapshot` can be handed
to ``validateNotificationsSnapshot`` unchanged apart from the policy
fields the host does not own (do-not-disturb stays a Surface policy).

Persistence is one JSON file, written atomically (temp file in the
same directory, ``fsync``, ``os.replace``, directory ``fsync``) and
always mode ``0600`` -- notification text can name files, devices and
people.  A sidecar ``.lock`` file (also ``0600``) serializes
read-modify-write across processes with ``flock`` where available, and
every operation reloads from disk, so concurrent producers do not lose
each other's posts.  A corrupt or oversized store fails honestly with
``notifications-store-corrupt`` and is never silently wiped or
overwritten; a symlinked store path is refused outright.

Nothing here talks HTTP: exposing this over the native host (like
``system_clipboard`` at ``/__ordax/native/clipboard``) is the host's
job, and endpoint authorization stays with the host.  A small CLI is
included so system jobs can post without the host::

    python3 owner_notifications.py post "Backup concluído" "…" --level success
    python3 owner_notifications.py post "…" "…" --destination-app system --destination-target updates
    python3 owner_notifications.py list
    python3 owner_notifications.py dismiss <id>
    python3 owner_notifications.py clear
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX host; thread lock only
    fcntl = None  # type: ignore[assignment]

__all__ = [
    "LEVELS",
    "MAX_MESSAGE_CHARS",
    "MAX_NOTIFICATIONS",
    "MAX_STORE_BYTES",
    "MAX_TITLE_CHARS",
    "OWNER_NOTIFICATIONS_SCHEMA",
    "OwnerNotificationError",
    "OwnerNotificationStore",
    "default_notifications_path",
    "main",
]

OWNER_NOTIFICATIONS_SCHEMA = "ordax.owner-notifications/1"
# Same bounds as system/contracts/notifications.mjs.
MAX_NOTIFICATIONS = 64
MAX_TITLE_CHARS = 96
MAX_MESSAGE_CHARS = 360
MAX_ID_CHARS = 128
# 64 maximal entries serialize well under this; anything larger is not
# a store this module wrote.
MAX_STORE_BYTES = 256 * 1024
LEVELS = ("info", "success", "warning", "error")
DEFAULT_SOURCE_ID = "system"

_SOURCE_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
_APP_ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_CONTROL_RE = re.compile(r"[\u0000-\u001f\u007f]")
_MAX_TARGET_CHARS = 4096


class OwnerNotificationError(ValueError):
    """Named, HTTP-mappable failure (same shape as OwnerLocalAppError)."""

    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def default_notifications_path(environ: dict[str, str] | None = None) -> Path:
    """Store path under the owner state root (host ``OWNER_STATE_ROOTS``)."""
    env = os.environ if environ is None else environ
    explicit = env.get("ORDAX_OWNER_NOTIFICATIONS_PATH", "").strip()
    if explicit:
        return Path(explicit)
    state_root = env.get("ORDAX_PORTABLE_STATE_ROOT", "").strip() or "/state"
    return Path(state_root) / "ordax" / "notifications.json"


# --------------------------------------------------------------------------
# Validation (mirrors system/contracts/notifications.mjs)
# --------------------------------------------------------------------------


def _bounded_text(value: object, reason: str, maximum: int) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > maximum
        or _CONTROL_RE.search(value)
    ):
        raise OwnerNotificationError(reason)
    return value


def _validate_source_id(value: object) -> str:
    if not isinstance(value, str) or not _SOURCE_ID_RE.fullmatch(value):
        raise OwnerNotificationError("notification-source-invalid")
    return value


def _validate_level(value: object) -> str:
    if value not in LEVELS:
        raise OwnerNotificationError("notification-level-invalid")
    return str(value)


def _validate_destination(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise OwnerNotificationError("notification-destination-invalid")
    app_id = value.get("appId")
    if not isinstance(app_id, str) or not _APP_ID_RE.fullmatch(app_id):
        raise OwnerNotificationError("notification-destination-invalid")
    target = value.get("target")
    if target is not None and (
        not isinstance(target, str)
        or not target
        or len(target) > _MAX_TARGET_CHARS
        or _CONTROL_RE.search(target)
    ):
        raise OwnerNotificationError("notification-destination-invalid")
    return {"appId": app_id, "target": target}


def _validate_entry(value: object) -> dict[str, Any]:
    """One stored entry, exactly the contract shape; corrupt otherwise."""
    if not isinstance(value, dict):
        raise OwnerNotificationError("notifications-store-corrupt", 503)
    try:
        entry = {
            "id": _bounded_text(value.get("id"), "notification-id-invalid", MAX_ID_CHARS),
            "sourceId": _validate_source_id(value.get("sourceId")),
            "level": _validate_level(value.get("level")),
            "title": _bounded_text(
                value.get("title"), "notification-title-invalid", MAX_TITLE_CHARS
            ),
            "message": _bounded_text(
                value.get("message"), "notification-message-invalid", MAX_MESSAGE_CHARS
            ),
            "destination": _validate_destination(value.get("destination")),
        }
    except OwnerNotificationError as exc:
        raise OwnerNotificationError("notifications-store-corrupt", 503) from exc
    created_at = value.get("createdAt")
    if (
        not isinstance(created_at, int)
        or isinstance(created_at, bool)
        or created_at < 0
    ):
        raise OwnerNotificationError("notifications-store-corrupt", 503)
    if not isinstance(value.get("read"), bool):
        raise OwnerNotificationError("notifications-store-corrupt", 503)
    entry["createdAt"] = created_at
    entry["read"] = value["read"]
    return entry


def _copy_entry(entry: dict[str, Any]) -> dict[str, Any]:
    copied = dict(entry)
    if copied["destination"] is not None:
        copied["destination"] = dict(copied["destination"])
    return copied


def _base36(value: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    if value == 0:
        return "0"
    out = ""
    while value:
        value, remainder = divmod(value, 36)
        out = digits[remainder] + out
    return out


# --------------------------------------------------------------------------
# Store
# --------------------------------------------------------------------------


class OwnerNotificationStore:
    """Bounded persistent notifications in one ``0600`` JSON file."""

    def __init__(
        self,
        path: str | os.PathLike[str] | None = None,
        *,
        clock: Callable[[], int] | None = None,
        environ: dict[str, str] | None = None,
    ):
        self.path = (
            Path(path) if path is not None else default_notifications_path(environ)
        )
        if not str(self.path):
            raise OwnerNotificationError("notifications-store-path-invalid", 503)
        self._clock = clock or (lambda: int(time.time() * 1000))
        self._lock = threading.RLock()

    # -- disk -----------------------------------------------------------

    def _check_store_path(self) -> None:
        if self.path.is_symlink():
            # Never read/write notification text through a redirect.
            raise OwnerNotificationError("notifications-store-path-invalid", 503)

    def _load(self) -> list[dict[str, Any]]:
        self._check_store_path()
        try:
            fd = os.open(self.path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise OwnerNotificationError("notifications-store-unavailable", 503) from exc
        try:
            if os.fstat(fd).st_size > MAX_STORE_BYTES:
                raise OwnerNotificationError("notifications-store-corrupt", 503)
            chunks = []
            remaining = MAX_STORE_BYTES + 1
            while remaining > 0:
                chunk = os.read(fd, min(65536, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            raw = b"".join(chunks)
        finally:
            os.close(fd)
        if len(raw) > MAX_STORE_BYTES:
            raise OwnerNotificationError("notifications-store-corrupt", 503)
        try:
            record = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise OwnerNotificationError("notifications-store-corrupt", 503) from exc
        if (
            not isinstance(record, dict)
            or record.get("schema") != OWNER_NOTIFICATIONS_SCHEMA
            or not isinstance(record.get("entries"), list)
            or len(record["entries"]) > MAX_NOTIFICATIONS
        ):
            raise OwnerNotificationError("notifications-store-corrupt", 503)
        entries = [_validate_entry(item) for item in record["entries"]]
        ids = [entry["id"] for entry in entries]
        if len(set(ids)) != len(ids):
            raise OwnerNotificationError("notifications-store-corrupt", 503)
        for previous, current in zip(entries, entries[1:]):
            if previous["createdAt"] < current["createdAt"]:
                raise OwnerNotificationError("notifications-store-corrupt", 503)
        return entries

    def _save(self, entries: list[dict[str, Any]]) -> None:
        self._check_store_path()
        parent = self.path.parent
        try:
            parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError as exc:
            raise OwnerNotificationError("notifications-store-unavailable", 503) from exc
        payload = json.dumps(
            {"schema": OWNER_NOTIFICATIONS_SCHEMA, "entries": entries},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        tmp: Path | None = None
        fd: int | None = None
        for _ in range(16):
            candidate = parent / f".{self.path.name}.{secrets.token_hex(8)}.tmp"
            try:
                fd = os.open(
                    candidate,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                    0o600,
                )
                tmp = candidate
                break
            except FileExistsError:
                continue
            except OSError as exc:
                raise OwnerNotificationError(
                    "notifications-store-unavailable", 503
                ) from exc
        if fd is None or tmp is None:  # pragma: no cover - 16 collisions
            raise OwnerNotificationError("notifications-store-unavailable", 503)
        try:
            os.fchmod(fd, 0o600)
            view = memoryview(payload)
            while view:
                view = view[os.write(fd, view) :]
            os.fsync(fd)
            os.close(fd)
            fd = None
            os.replace(tmp, self.path)
            tmp = None
            dir_fd = os.open(parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError as exc:
            raise OwnerNotificationError("notifications-store-unavailable", 503) from exc
        finally:
            if fd is not None:
                os.close(fd)
            if tmp is not None:
                with contextlib.suppress(OSError):
                    tmp.unlink()

    @contextlib.contextmanager
    def _exclusive(self) -> Iterator[None]:
        """Serialize read-modify-write across threads and processes."""
        with self._lock:
            if fcntl is None:
                yield
                return
            parent = self.path.parent
            try:
                parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                lock_path = parent / f".{self.path.name}.lock"
                if lock_path.is_symlink():
                    raise OwnerNotificationError(
                        "notifications-store-path-invalid", 503
                    )
                fd = os.open(
                    lock_path,
                    os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
                    0o600,
                )
            except OwnerNotificationError:
                raise
            except OSError as exc:
                raise OwnerNotificationError(
                    "notifications-store-unavailable", 503
                ) from exc
            try:
                os.fchmod(fd, 0o600)
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                os.close(fd)  # closing releases the flock

    # -- operations -----------------------------------------------------

    def post(
        self,
        title: str,
        message: str,
        *,
        source_id: str = DEFAULT_SOURCE_ID,
        level: str = "info",
        destination: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Post one notification; oldest entries fall off past the bound.

        Repeating a still-unread notification coalesces into it
        (refreshed in place, same id) instead of adding a duplicate.
        """
        draft = {
            "sourceId": _validate_source_id(source_id),
            "level": _validate_level(level),
            "title": _bounded_text(title, "notification-title-invalid", MAX_TITLE_CHARS),
            "message": _bounded_text(
                message, "notification-message-invalid", MAX_MESSAGE_CHARS
            ),
            "destination": _validate_destination(destination),
        }
        with self._exclusive():
            entries = self._load()
            now = self._clock()
            if not isinstance(now, int) or isinstance(now, bool) or now < 0:
                raise OwnerNotificationError("notification-clock-invalid", 503)
            # Monotonic past every stored entry, like the JS runtime, so
            # newest-first order holds within one millisecond or under
            # clock skew.
            created_at = max([now] + [entry["createdAt"] + 1 for entry in entries])
            # Coalesce a repeat of a notification the owner has not seen
            # yet, mirroring the JS runtime: periodic producers (update
            # retries, failing backup jobs) used to republish the
            # identical entry on every attempt, flooding the bounded
            # history and evicting real notifications. A repeat of an
            # unread entry only refreshes it (newest first, same id);
            # once read, a repeat is a new occurrence and posts fresh.
            for index, existing_entry in enumerate(entries):
                if (
                    not existing_entry["read"]
                    and existing_entry["sourceId"] == draft["sourceId"]
                    and existing_entry["level"] == draft["level"]
                    and existing_entry["title"] == draft["title"]
                    and existing_entry["message"] == draft["message"]
                    and existing_entry["destination"] == draft["destination"]
                ):
                    refreshed = dict(existing_entry)
                    refreshed["createdAt"] = created_at
                    self._save(
                        [refreshed, *entries[:index], *entries[index + 1 :]]
                    )
                    return _copy_entry(refreshed)
            existing = {entry["id"] for entry in entries}
            while True:
                entry_id = (
                    f"notification-{_base36(created_at)}-{secrets.token_hex(6)}"
                )
                if entry_id not in existing:
                    break
            entry = {
                "id": entry_id,
                **draft,
                "createdAt": created_at,
                "read": False,
            }
            self._save([entry, *entries][:MAX_NOTIFICATIONS])
            return _copy_entry(entry)

    def list(
        self, *, limit: int | None = None, unread_only: bool = False
    ) -> list[dict[str, Any]]:
        """Entries newest first; ``limit`` is clamped to the bound."""
        if limit is not None and (
            not isinstance(limit, int) or isinstance(limit, bool) or limit < 0
        ):
            raise OwnerNotificationError("notification-limit-invalid")
        with self._lock:
            entries = self._load()
        if unread_only:
            entries = [entry for entry in entries if not entry["read"]]
        if limit is not None:
            entries = entries[: min(limit, MAX_NOTIFICATIONS)]
        return [_copy_entry(entry) for entry in entries]

    def snapshot(self) -> dict[str, Any]:
        """Contract-shaped snapshot for a host adapter to serve as-is."""
        entries = self.list()
        return {
            "schema": OWNER_NOTIFICATIONS_SCHEMA,
            "persistence": "device",
            "unreadCount": sum(1 for entry in entries if not entry["read"]),
            "entries": entries,
        }

    def dismiss(self, notification_id: str) -> bool:
        """Remove one entry; ``False`` when it was already gone."""
        target = _bounded_text(
            notification_id, "notification-id-invalid", MAX_ID_CHARS
        )
        with self._exclusive():
            entries = self._load()
            kept = [entry for entry in entries if entry["id"] != target]
            if len(kept) == len(entries):
                return False
            self._save(kept)
            return True

    def clear(self) -> int:
        """Remove every entry; returns how many were removed."""
        with self._exclusive():
            entries = self._load()
            if entries:
                self._save([])
            return len(entries)

    def mark_read(self, notification_id: str) -> bool:
        """Mark one entry read; ``False`` when absent or already read."""
        target = _bounded_text(
            notification_id, "notification-id-invalid", MAX_ID_CHARS
        )
        with self._exclusive():
            entries = self._load()
            changed = False
            for entry in entries:
                if entry["id"] == target and not entry["read"]:
                    entry["read"] = True
                    changed = True
            if changed:
                self._save(entries)
            return changed

    def mark_all_read(self) -> int:
        """Mark every entry read; returns how many changed."""
        with self._exclusive():
            entries = self._load()
            changed = sum(1 for entry in entries if not entry["read"])
            if changed:
                for entry in entries:
                    entry["read"] = True
                self._save(entries)
            return changed

    def clear_read(self) -> int:
        """Remove read entries only; returns how many were removed."""
        with self._exclusive():
            entries = self._load()
            kept = [entry for entry in entries if not entry["read"]]
            removed = len(entries) - len(kept)
            if removed:
                self._save(kept)
            return removed


# --------------------------------------------------------------------------
# CLI for system producers (JSON on stdout, named reason on stderr)
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Notificações do sistema do dono (store persistente 0600)."
    )
    parser.add_argument("--store", help="caminho do arquivo do store")
    sub = parser.add_subparsers(dest="command", required=True)
    post = sub.add_parser("post", help="postar uma notificação")
    post.add_argument("title")
    post.add_argument("message")
    post.add_argument("--source", default=DEFAULT_SOURCE_ID)
    post.add_argument("--level", default="info", choices=LEVELS)
    post.add_argument("--destination-app", help="appId do destino ao abrir")
    post.add_argument("--destination-target", help="target dentro do app de destino")
    listing = sub.add_parser("list", help="listar, mais recentes primeiro")
    listing.add_argument("--limit", type=int)
    listing.add_argument("--unread-only", action="store_true")
    dismiss = sub.add_parser("dismiss", help="remover uma notificação pelo id")
    dismiss.add_argument("id")
    sub.add_parser("clear", help="remover todas as notificações")
    args = parser.parse_args(argv)

    store = OwnerNotificationStore(args.store)
    try:
        if args.command == "post":
            destination: dict[str, Any] | None = None
            if args.destination_app is not None:
                destination = {
                    "appId": args.destination_app,
                    "target": args.destination_target,
                }
            elif args.destination_target is not None:
                # A target without its app can never resolve; refuse by
                # name instead of posting a dead destination.
                raise OwnerNotificationError("notification-destination-invalid")
            result: Any = store.post(
                args.title,
                args.message,
                source_id=args.source,
                level=args.level,
                destination=destination,
            )
        elif args.command == "list":
            result = store.list(limit=args.limit, unread_only=args.unread_only)
        elif args.command == "dismiss":
            result = {"dismissed": store.dismiss(args.id)}
        else:
            result = {"cleared": store.clear()}
    except OwnerNotificationError as exc:
        print(exc.reason, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
