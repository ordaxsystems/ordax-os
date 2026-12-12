"""Owner-direct local apps: mail, chat, media, photos, documents.

Sem barreiras: no account, entitlement or catalog gate. Everything lives
under ``<state>/ordax/apps-data`` on the owner's stick and works offline.
Honesty rules: mail "send" without an SMTP config queues locally and says
so (never fakes delivery); chat messages are stored locally (no network
protocol is claimed); media/photos scan only directories the owner points
at (defaults inside the state root). Writes are atomic (tmp+rename, 0600).
"""
from __future__ import annotations

import base64
import csv
import io
import hashlib
import json
import math
import os
import re
import shutil
import smtplib
import subprocess
import threading
import time
import uuid
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

SCHEMA = "ordax.owner-apps/1"
MAX_TEXT = 262144
MAX_IMAGE_BYTES = 16 * 1024 * 1024
AUDIO_EXTS = {".mp3", ".ogg", ".opus", ".wav", ".flac", ".m4a", ".aac"}
VIDEO_EXTS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg",
              ".avif", ".heic", ".heif", ".tif", ".tiff"}
MAX_SCAN_ENTRIES = 20000
THUMB_MAX_EDGE = 320
THUMB_TIMEOUT_SECONDS = 20
MAX_THUMB_CACHE = 1024
_ID_RE = re.compile(r"^[a-f0-9]{32}$")


def _ffmpeg_bin():
    return os.environ.get("ORDAX_FFMPEG_BIN") or shutil.which("ffmpeg")


def _is_within(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _default_thumb_runner(argv, timeout):
    return subprocess.run(argv, capture_output=True, timeout=timeout, check=False)
# The host constructs a fresh OwnerApps per request on a threading server,
# so the store lock must be shared per state root, not per instance:
# otherwise concurrent saves share one tmp name and lose each other's
# load-modify-save updates (proven: FileNotFoundError + dropped docs).
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _store_lock(root):
    key = str(root)
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


class _HtmlText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        if data.strip():
            self.parts.append(data.strip())


def _html_to_text(raw):
    parser = _HtmlText()
    try:
        parser.feed(raw)
    except Exception:
        return raw
    return "\n".join(parser.parts)


class OwnerAppsError(ValueError):
    def __init__(self, reason, status=400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _now():
    return int(time.time())


def _new_id():
    return uuid.uuid4().hex


def _clean_text(value, *, limit=MAX_TEXT, required=False, field="text"):
    if value is None:
        value = ""
    if not isinstance(value, str) or len(value) > limit:
        raise OwnerAppsError(f"{field}-invalid")
    value = value.strip() if limit <= 4096 else value
    if required and not value.strip():
        raise OwnerAppsError(f"{field}-required")
    return value


def _mutating(fn):
    """Serialize one load-modify-save cycle per state root."""
    def wrapper(self, *args, **kwargs):
        with self._locked():
            return fn(self, *args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


class OwnerApps:
    """Local-first store + operations for the five owner apps."""

    def __init__(self, state_root, *, media_roots=None, thumb_runner=None):
        self.root = Path(state_root) / "ordax" / "apps-data"
        self.media_roots = [Path(p) for p in (media_roots or [])] or [
            Path(state_root) / "ordax" / "media",
            Path(state_root) / "media",
        ]
        self._thumb_runner = thumb_runner or _default_thumb_runner

    # -- storage ---------------------------------------------------------
    def _path(self, name):
        return self.root / f"{name}.json"

    def _load(self, name, default):
        path = self._path(name)
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return default
        except OSError:
            return default
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        valid = isinstance(data, type(default)) and (
            not isinstance(data, list)
            or all(isinstance(entry, dict) for entry in data))
        if not valid:
            # Never silently reset + overwrite a corrupt store: quarantine
            # the original bytes for recovery, then start from empty.
            try:
                os.replace(path, path.with_name(
                    f"{name}.corrupt-{_now()}-{uuid.uuid4().hex[:8]}.json"))
            except OSError:
                pass
            return default
        return data

    def _save(self, name, data):
        self.root.mkdir(parents=True, exist_ok=True)
        target = self._path(name)
        tmp = target.with_name(f".{name}.{uuid.uuid4().hex}.tmp")
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(data, ensure_ascii=False))
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, target)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
        try:
            dir_fd = os.open(self.root, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass

    def _locked(self):
        return _store_lock(self.root)

    # -- mail ------------------------------------------------------------
    def mail_list(self, folder="inbox", query=""):
        if folder not in {"inbox", "drafts", "sent", "outbox", "trash"}:
            raise OwnerAppsError("mail-folder-invalid")
        query = _clean_text(query, limit=512, field="query").lower()
        items = [m for m in self._load("mail", []) if m.get("folder") == folder]
        if query:
            items = [m for m in items if query in json.dumps(m, ensure_ascii=False).lower()]
        items.sort(key=lambda m: m.get("createdAt", 0), reverse=True)
        return {"schema": SCHEMA, "folder": folder,
                "messages": [{k: v for k, v in m.items() if k != "body"} | {"preview": (m.get("body") or "")[:160]} for m in items]}

    def mail_get(self, message_id):
        for m in self._load("mail", []):
            if m.get("id") == message_id:
                return {"schema": SCHEMA, "message": m}
        raise OwnerAppsError("mail-not-found", 404)

    @_mutating
    def mail_save_draft(self, *, to="", subject="", body="", draft_id=None):
        messages = self._load("mail", [])
        draft = next((m for m in messages if m.get("id") == draft_id and m.get("folder") == "drafts"), None)
        if draft is None:
            draft = {"id": _new_id(), "folder": "drafts", "createdAt": _now()}
            messages.append(draft)
        draft.update(to=_clean_text(to, limit=1024, field="to"),
                     subject=_clean_text(subject, limit=1024, field="subject"),
                     body=_clean_text(body, field="body"), updatedAt=_now(),
                     read=True, starred=bool(draft.get("starred")))
        self._save("mail", messages)
        return {"schema": SCHEMA, "message": draft}

    def mail_send(self, *, to, subject="", body="", draft_id=None):
        to = _clean_text(to, limit=1024, required=True, field="to")
        subject = _clean_text(subject, limit=1024, field="subject")
        if "\r" in to or "\n" in to:
            raise OwnerAppsError("to-invalid")
        if "\r" in subject or "\n" in subject:
            raise OwnerAppsError("subject-invalid")
        body = _clean_text(body, field="body")
        config = self._load("mail-config", {})
        delivered, reason = False, "smtp-not-configured-queued-locally"
        if isinstance(config, dict) and config.get("smtpHost") and config.get("from"):
            try:
                msg = EmailMessage()
                msg["From"], msg["To"], msg["Subject"] = config["from"], to, subject
                msg.set_content(body)
                cls = smtplib.SMTP_SSL if config.get("smtpSsl", True) else smtplib.SMTP
                with cls(config["smtpHost"], int(config.get("smtpPort", 465)), timeout=20) as smtp:
                    if config.get("smtpUser"):
                        smtp.login(config["smtpUser"], config.get("smtpPassword", ""))
                    smtp.send_message(msg)
                delivered, reason = True, None
            except (OSError, smtplib.SMTPException, ValueError) as exc:
                reason = f"smtp-failed-queued-locally:{type(exc).__name__}"
        message = {"id": _new_id(), "folder": "sent" if delivered else "outbox",
                   "to": to, "subject": subject, "body": body, "createdAt": _now(),
                   "read": True, "starred": False, "delivered": delivered, "reason": reason}
        with self._locked():
            messages = [m for m in self._load("mail", []) if m.get("id") != draft_id]
            messages.append(message)
            self._save("mail", messages)
        return {"schema": SCHEMA, "message": message, "delivered": delivered, "reason": reason}

    @_mutating
    def mail_import_eml(self, raw_base64):
        try:
            raw = base64.b64decode(raw_base64 or "", validate=True)
        except (ValueError, TypeError):
            raise OwnerAppsError("mail-import-invalid")
        if not raw or len(raw) > MAX_IMAGE_BYTES:
            raise OwnerAppsError("mail-import-invalid")
        parsed = BytesParser(policy=policy.default).parsebytes(raw)
        body_part = parsed.get_body(preferencelist=("plain", "html"))
        body = body_part.get_content() if body_part else ""
        if body_part is not None and body_part.get_content_type() == "text/html":
            body = _html_to_text(str(body))
        created = _now()
        try:
            parsed_date = parsedate_to_datetime(str(parsed.get("Date", "")))
            if parsed_date is not None:
                created = int(parsed_date.timestamp())
        except (TypeError, ValueError, OverflowError):
            pass
        message_id = str(parsed.get("Message-ID", "")).strip()[:512]
        attachments = []
        for part in parsed.iter_attachments():
            try:
                size = len(part.get_payload(decode=True) or b"")
            except Exception:
                size = 0
            attachments.append({"name": str(part.get_filename() or "")[:256],
                                "contentType": part.get_content_type(), "size": size})
        messages = self._load("mail", [])
        if message_id:
            existing = next((m for m in messages
                             if m.get("messageId") == message_id), None)
            if existing is not None:
                return {"schema": SCHEMA, "message": existing, "duplicate": True}
        message = {"id": _new_id(), "folder": "inbox",
                   "from": str(parsed.get("From", "")), "to": str(parsed.get("To", "")),
                   "subject": str(parsed.get("Subject", "")), "body": str(body)[:MAX_TEXT],
                   "messageId": message_id, "attachments": attachments,
                   "createdAt": created, "read": False, "starred": False}
        messages.append(message)
        self._save("mail", messages)
        return {"schema": SCHEMA, "message": message, "duplicate": False}

    @_mutating
    def mail_update(self, message_id, *, read=None, starred=None, folder=None):
        messages = self._load("mail", [])
        for m in messages:
            if m.get("id") == message_id:
                if read is not None:
                    m["read"] = bool(read)
                if starred is not None:
                    m["starred"] = bool(starred)
                if folder is not None:
                    if folder not in {"inbox", "drafts", "sent", "outbox", "trash"}:
                        raise OwnerAppsError("mail-folder-invalid")
                    m["folder"] = folder
                self._save("mail", messages)
                return {"schema": SCHEMA, "message": m}
        raise OwnerAppsError("mail-not-found", 404)

    @_mutating
    def mail_delete(self, message_id):
        # Two-step delete: the trash folder is part of the mail model, so a
        # delete from any other folder only moves the message there (it can
        # be restored with mail_update); deleting a message already in the
        # trash is the permanent removal. One click must never destroy mail.
        messages = self._load("mail", [])
        for m in messages:
            if m.get("id") == message_id:
                if m.get("folder") != "trash":
                    m["folder"] = "trash"
                    self._save("mail", messages)
                    return {"schema": SCHEMA, "deleted": message_id, "trashed": True}
                self._save("mail", [x for x in messages if x.get("id") != message_id])
                return {"schema": SCHEMA, "deleted": message_id, "trashed": False}
        raise OwnerAppsError("mail-not-found", 404)

    # -- chat ------------------------------------------------------------
    def _chat_stamp(self, convs, conv=None):
        """Monotonic chat stamp.

        chat_list orders conversations by updatedAt and message history
        is read in stored order with createdAt as its timeline; both
        assume time never runs backwards. On the owner's notebook it
        does: the RTC resets at boot and NTP steps the clock afterwards.
        A raw _now() after a step-back made the conversation just
        written sink below older ones and stamped the new message older
        than the previous one. The stamp is therefore the clock when it
        is genuinely ahead of every stamp already stored, otherwise one
        past the newest stored stamp — the same clamp the project
        catalog and the recent-files runtime apply to activity stamps.
        Non-numeric legacy stamps are ignored, never compared.
        """
        floor = 0

        def consider(value):
            nonlocal floor
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                floor = max(floor, int(value))

        for entry in convs:
            if isinstance(entry, dict):
                consider(entry.get("createdAt"))
                consider(entry.get("updatedAt"))
        if conv is not None:
            messages = conv.get("messages")
            if isinstance(messages, list):
                for message in messages:
                    if isinstance(message, dict):
                        consider(message.get("createdAt"))
        now = _now()
        return now if now > floor else floor + 1

    def _load_chat(self):
        """Sanitized chat store: one malformed entry never kills the chat.

        Every chat consumer assumes dict conversations with a list of dict
        messages and numeric timestamps; a hand edit, partial write or an
        older writer could store anything else, and the raw shapes crashed
        list/send/get with unnamed AttributeError/TypeError (host 500) —
        the whole local chat died over a single bad entry. Entries that
        cannot be trusted are dropped here, at the store boundary, and
        counted so the drop is named instead of silent; a save through any
        chat operation persists only the sanitized entries.
        """
        # Read the raw store directly: _load quarantines a list whose
        # entries are not all dicts, which is exactly the malformed shape
        # this loader exists to sanitize entry by entry.
        try:
            raw_entries = json.loads(self._path("chat").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw_entries = []
        if not isinstance(raw_entries, list):
            raw_entries = []
        if raw_entries and not any(isinstance(e, dict) for e in raw_entries):
            # Nothing salvageable: same contract as _load — quarantine the
            # original bytes for recovery instead of silently resetting.
            try:
                path = self._path("chat")
                os.replace(path, path.with_name(
                    f"chat.corrupt-{_now()}-{uuid.uuid4().hex[:8]}.json"))
            except OSError:
                pass
            return [], len(raw_entries)
        convs, dropped, seen = [], 0, set()
        for entry in raw_entries:
            if not isinstance(entry, dict):
                dropped += 1
                continue
            cid = entry.get("id")
            if not isinstance(cid, str) or not cid or cid in seen:
                dropped += 1
                continue
            seen.add(cid)
            conv = dict(entry)
            for stamp in ("createdAt", "updatedAt"):
                if not isinstance(conv.get(stamp), (int, float)) or isinstance(conv.get(stamp), bool):
                    conv[stamp] = 0
            messages = conv.get("messages")
            if messages is None:
                messages = []
            if not isinstance(messages, list):
                dropped += 1
                messages = []
            clean = []
            for m in messages:
                if isinstance(m, dict):
                    clean.append(m)
                else:
                    dropped += 1
            conv["messages"] = clean
            convs.append(conv)
        return convs, dropped

    def chat_list(self):
        convs, dropped = self._load_chat()
        result = {"schema": SCHEMA, "conversations": [
            {k: v for k, v in c.items() if k != "messages"} | {
                "messageCount": len(c["messages"]),
                "lastMessage": (c["messages"][-1].get("text")
                                if c["messages"] and isinstance(c["messages"][-1].get("text"), str)
                                else "")[:160]}
            for c in sorted(convs, key=lambda c: c["updatedAt"], reverse=True)]}
        if dropped:
            result["droppedEntries"] = dropped
        return result

    @_mutating
    def chat_create(self, title):
        conv = {"id": _new_id(), "title": _clean_text(title, limit=512, required=True, field="title"),
                "createdAt": _now(), "updatedAt": _now(), "messages": []}
        convs, _ = self._load_chat()
        convs.append(conv)
        self._save("chat", convs)
        return {"schema": SCHEMA, "conversation": conv}

    def chat_get(self, conversation_id):
        for c in self._load_chat()[0]:
            if c.get("id") == conversation_id:
                return {"schema": SCHEMA, "conversation": c}
        raise OwnerAppsError("chat-not-found", 404)

    @_mutating
    def chat_send(self, conversation_id, text, *, author="owner"):
        text = _clean_text(text, required=True, field="text")
        convs, _ = self._load_chat()
        for c in convs:
            if c.get("id") == conversation_id:
                stamp = self._chat_stamp(convs, c)
                message = {"id": _new_id(), "author": _clean_text(author, limit=128, field="author") or "owner",
                           "text": text, "createdAt": stamp, "delivered": "local"}
                c["messages"].append(message)
                c["updatedAt"] = stamp
                self._save("chat", convs)
                return {"schema": SCHEMA, "message": message,
                        "note": "stored-locally-no-network-protocol"}
        raise OwnerAppsError("chat-not-found", 404)

    @_mutating
    def chat_delete(self, conversation_id):
        convs, _ = self._load_chat()
        kept = [c for c in convs if c.get("id") != conversation_id]
        if len(kept) == len(convs):
            raise OwnerAppsError("chat-not-found", 404)
        self._save("chat", kept)
        return {"schema": SCHEMA, "deleted": conversation_id}

    # -- media / photos scanning ----------------------------------------
    @staticmethod
    def _scan_item_id(stat):
        """Stable identity of a scanned file: the file, not its path.

        Playlists (and any saved reference) store these ids, so the id
        must survive the owner renaming or moving the photo inside the
        stick — a path hash breaks every reference on a rename, silently
        emptying playlists. Device+inode is exactly that identity: it is
        unchanged by rename/move within the filesystem, while a copy is
        a new file and rightly gets a new id.
        """
        return hashlib.sha256(f"{stat.st_dev}:{stat.st_ino}".encode()).hexdigest()[:32]

    def _scan(self, exts, *, limit=2000, query=""):
        """Scan media roots newest-first.

        Symlinks are never listed (a link inside a root could point
        anywhere on the stick), hidden entries (thumbnail caches,
        trash) are skipped, overlapping/duplicate roots dedupe by
        device+inode, and the query filters during the scan so a
        search is not blind past the display limit. Returns
        (items, total, truncated): truncation is reported, never
        silent, and the newest items win the limit.
        """
        found = []
        seen = set()
        seen_roots = set()
        scanned = 0
        capped = False
        for root in self.media_roots:
            try:
                resolved_root = root.resolve()
            except OSError:
                continue
            if resolved_root in seen_roots or not resolved_root.is_dir() or root.is_symlink():
                continue
            seen_roots.add(resolved_root)
            for path in resolved_root.rglob("*"):
                scanned += 1
                if scanned > MAX_SCAN_ENTRIES:
                    capped = True
                    break
                try:
                    rel = path.relative_to(resolved_root)
                    if any(part.startswith(".") for part in rel.parts):
                        continue
                    if path.is_symlink() or path.suffix.lower() not in exts:
                        continue
                    if query and query not in path.name.lower():
                        continue
                    stat = path.stat()
                    if not path.is_file():
                        continue
                    key = (stat.st_dev, stat.st_ino)
                    if key in seen:
                        continue
                    seen.add(key)
                    found.append({"id": self._scan_item_id(stat),
                                  "name": path.name, "path": str(path),
                                  "size": stat.st_size, "modifiedAt": int(stat.st_mtime),
                                  "kind": ("audio" if path.suffix.lower() in AUDIO_EXTS else
                                           "video" if path.suffix.lower() in VIDEO_EXTS else "image")})
                except OSError:
                    continue
            if capped:
                break
        found.sort(key=lambda i: (-i["modifiedAt"], i["name"].lower(), i["path"]))
        return found[:limit], len(found), capped or len(found) > limit

    def media_list(self, kind="all", query=""):
        if kind not in {"all", "audio", "video"}:
            raise OwnerAppsError("media-kind-invalid")
        exts = AUDIO_EXTS | VIDEO_EXTS if kind == "all" else AUDIO_EXTS if kind == "audio" else VIDEO_EXTS
        query = _clean_text(query, limit=512, field="query").lower()
        items, total, truncated = self._scan(exts, query=query)
        playlists = self._load("playlists", [])
        return {"schema": SCHEMA, "items": items, "total": total, "truncated": truncated,
                "playlists": playlists,
                "roots": [str(r) for r in self.media_roots]}

    @_mutating
    def playlist_save(self, name, item_ids, *, playlist_id=None):
        if (not isinstance(item_ids, list) or len(item_ids) > 5000
                or not all(isinstance(i, str) and _ID_RE.match(i) for i in item_ids)):
            raise OwnerAppsError("playlist-items-invalid")
        item_ids = list(dict.fromkeys(item_ids))
        playlists = self._load("playlists", [])
        playlist = next((p for p in playlists if p.get("id") == playlist_id), None)
        if playlist is None:
            playlist = {"id": _new_id(), "createdAt": _now()}
            playlists.append(playlist)
        playlist.update(name=_clean_text(name, limit=512, required=True, field="name"),
                        itemIds=item_ids, updatedAt=_now())
        self._save("playlists", playlists)
        return {"schema": SCHEMA, "playlist": playlist}

    @_mutating
    def playlist_delete(self, playlist_id):
        playlists = self._load("playlists", [])
        kept = [p for p in playlists if p.get("id") != playlist_id]
        if len(kept) == len(playlists):
            raise OwnerAppsError("playlist-not-found", 404)
        self._save("playlists", kept)
        return {"schema": SCHEMA, "deleted": playlist_id}

    def photos_list(self, query=""):
        query = _clean_text(query, limit=512, field="query").lower()
        items, total, truncated = self._scan(IMAGE_EXTS, query=query)
        return {"schema": SCHEMA, "items": items, "total": total, "truncated": truncated,
                "roots": [str(r) for r in self.media_roots]}

    # -- photo thumbnails (host-generated) --------------------------------
    def photo_thumbnail(self, raw_path):
        """Return a cached downscaled JPEG thumbnail for a photo.

        The gallery used to load every original at full resolution just
        to render a small preview (the file endpoint serves whole
        files), which decodes multi-megabyte camera photos on the
        owner's notebook for each thumbnail. Thumbnails are generated
        once by the host with ffmpeg (already a runtime dependency of
        the voice pipeline) and cached under apps-data, keyed by the
        resolved path + size + mtime so an edited or replaced photo
        invalidates its thumbnail. Failures are named, never faked.
        """
        target = Path(str(raw_path or "")).resolve()
        if not any(_is_within(target, Path(root).resolve()) for root in self.media_roots) \
                or not target.is_file():
            raise OwnerAppsError("photo-thumbnail-not-found", 404)
        if target.suffix.lower() == ".svg":
            raise OwnerAppsError("photo-thumbnail-unsupported", 422)
        if target.suffix.lower() not in IMAGE_EXTS:
            raise OwnerAppsError("photo-thumbnail-not-found", 404)
        stat = target.stat()
        key = hashlib.sha256(
            f"{target}|{stat.st_size}|{stat.st_mtime_ns}".encode()).hexdigest()[:32]
        cache_dir = self.root / "thumbs"
        cached = cache_dir / f"{key}.jpg"
        if cached.is_file() and cached.stat().st_size > 0:
            return cached
        ffmpeg = _ffmpeg_bin()
        if not ffmpeg:
            raise OwnerAppsError("photo-thumbnail-unavailable", 503)
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cache_dir / f"{key}.tmp-{os.getpid()}.jpg"
        scale = (f"scale='min({THUMB_MAX_EDGE},iw)':'min({THUMB_MAX_EDGE},ih)'"
                 ":force_original_aspect_ratio=decrease")
        argv = [ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(target),
                "-vf", scale, "-frames:v", "1", str(tmp)]
        try:
            result = self._thumb_runner(argv, THUMB_TIMEOUT_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            tmp.unlink(missing_ok=True)
            raise OwnerAppsError("photo-thumbnail-unavailable", 503)
        if getattr(result, "returncode", 1) != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            tmp.unlink(missing_ok=True)
            raise OwnerAppsError("photo-thumbnail-failed", 422)
        os.chmod(tmp, 0o600)
        os.replace(tmp, cached)
        self._prune_thumbs(cache_dir)
        return cached

    def _prune_thumbs(self, cache_dir):
        try:
            entries = sorted((p for p in cache_dir.glob("*.jpg") if p.is_file()),
                             key=lambda p: p.stat().st_mtime)
        except OSError:
            return
        for stale in entries[:max(0, len(entries) - MAX_THUMB_CACHE)]:
            stale.unlink(missing_ok=True)

    @_mutating
    def photo_save_edited(self, name, data_base64):
        """Save a canvas-edited photo (PNG/JPEG/WebP) into the media root."""
        name = Path(_clean_text(name, limit=256, required=True, field="name")).name
        if Path(name).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise OwnerAppsError("photo-name-invalid")
        try:
            raw = base64.b64decode(data_base64 or "", validate=True)
        except (ValueError, TypeError):
            raise OwnerAppsError("photo-data-invalid")
        if not raw or len(raw) > MAX_IMAGE_BYTES:
            raise OwnerAppsError("photo-data-invalid")
        suffix = Path(name).suffix.lower()
        magic_ok = (
            (suffix == ".png" and raw.startswith(b"\x89PNG\r\n\x1a\n"))
            or (suffix in {".jpg", ".jpeg"} and raw.startswith(b"\xff\xd8\xff"))
            or (suffix == ".webp" and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"))
        if not magic_ok:
            raise OwnerAppsError("photo-data-invalid")
        dest_dir = self.media_roots[0] / "editadas"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / name
        if dest.exists():
            dest = dest_dir / f"{dest.stem}-{_now()}-{uuid.uuid4().hex[:8]}{dest.suffix}"
        tmp = dest_dir / f".{uuid.uuid4().hex}.tmp"
        try:
            with open(tmp, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, dest)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
        return {"schema": SCHEMA, "path": str(dest), "size": len(raw)}

    # -- documents (text / spreadsheet / presentation) -------------------
    @staticmethod
    def _doc_kind(doc):
        return doc.get("kind") if doc.get("kind") in {"text", "sheet", "slides"} else "text"

    @staticmethod
    def _validate_rows(rows):
        if rows is None:
            return []
        if not isinstance(rows, list) or len(rows) > 1000:
            raise OwnerAppsError("document-rows-invalid")
        cells = 0
        clean = []
        for row in rows:
            if not isinstance(row, list) or len(row) > 64:
                raise OwnerAppsError("document-rows-invalid")
            cells += len(row)
            if cells > 20000:
                raise OwnerAppsError("document-rows-invalid")
            out = []
            for cell in row:
                if cell is None or isinstance(cell, bool) or isinstance(cell, (int, float)):
                    if isinstance(cell, float) and not math.isfinite(cell):
                        # NaN and +/-inf are not JSON: json.dumps would write
                        # the bare tokens NaN/Infinity, which strict parsers
                        # (the browser's JSON.parse included) reject, taking
                        # the whole documents store/response down with them.
                        raise OwnerAppsError("document-rows-invalid")
                    out.append(cell)
                elif isinstance(cell, str) and len(cell) <= 4096:
                    out.append(cell)
                else:
                    raise OwnerAppsError("document-rows-invalid")
            clean.append(out)
        return clean

    @staticmethod
    def _validate_slides(slides):
        if slides is None:
            return []
        if not isinstance(slides, list) or len(slides) > 200:
            raise OwnerAppsError("document-slides-invalid")
        clean = []
        for slide in slides:
            if not isinstance(slide, dict):
                raise OwnerAppsError("document-slides-invalid")
            clean.append({
                "title": _clean_text(slide.get("title", ""), limit=512, field="slide-title"),
                "body": _clean_text(slide.get("body", ""), limit=16384, field="slide-body"),
            })
        return clean

    @staticmethod
    def _slides_of(doc):
        """Slides as stored, sanitized for reading. _validate_slides only
        guards the write path (doc_save); the store on disk can still hold
        entries written by an older writer, a hand edit or a partial write.
        Read paths must never trust that shape: a non-list payload reads as
        no slides, non-dict entries are dropped, and a dict entry's
        title/body read as "" unless they are strings — one malformed
        slide must not take down listing, opening or exporting every
        document."""
        slides = doc.get("slides")
        if not isinstance(slides, list):
            return []
        clean = []
        for slide in slides:
            if not isinstance(slide, dict):
                continue
            title = slide.get("title")
            body = slide.get("body")
            clean.append({"title": title if isinstance(title, str) else "",
                          "body": body if isinstance(body, str) else ""})
        return clean

    def docs_list(self, query=""):
        query = _clean_text(query, limit=512, field="query").lower()
        docs = self._load("documents", [])
        if query:
            docs = [d for d in docs if query in json.dumps(d, ensure_ascii=False).lower()]
        out = []
        for d in sorted(docs, key=lambda d: d.get("updatedAt", 0), reverse=True):
            kind = self._doc_kind(d)
            if kind == "sheet":
                rows = d.get("rows") or []
                words = sum(len(str(c).split()) for r in rows for c in r if c is not None)
                preview = " · ".join(str(c) for c in (rows[0] if rows else []) if c is not None)[:160]
            elif kind == "slides":
                slides = self._slides_of(d)
                words = sum(len((s["title"] + " " + s["body"]).split()) for s in slides)
                preview = (slides[0]["title"] if slides else "")[:160]
            else:
                words = len((d.get("body") or "").split())
                preview = (d.get("body") or "")[:160]
            out.append({k: v for k, v in d.items() if k not in {"body", "rows", "slides"}}
                       | {"kind": kind, "words": words, "preview": preview})
        return {"schema": SCHEMA, "documents": out}

    def doc_get(self, doc_id):
        for d in self._load("documents", []):
            if d.get("id") == doc_id:
                kind = self._doc_kind(d)
                document = d | {"kind": kind}
                if kind == "slides":
                    document = document | {"slides": self._slides_of(d)}
                return {"schema": SCHEMA, "document": document}
        raise OwnerAppsError("document-not-found", 404)

    @_mutating
    def doc_save(self, title, body="", *, doc_id=None, kind="text", rows=None, slides=None):
        if kind not in {"text", "sheet", "slides"}:
            raise OwnerAppsError("document-kind-invalid")
        docs = self._load("documents", [])
        doc = next((d for d in docs if d.get("id") == doc_id), None)
        if doc is None:
            doc = {"id": _new_id(), "createdAt": _now()}
            docs.append(doc)
        doc.update(title=_clean_text(title, limit=512, required=True, field="title"),
                   kind=kind, updatedAt=_now())
        # Only the active kind's payload survives: switching kind never
        # leaves stale rows/slides/body behind to resurrect later.
        doc.pop("body", None); doc.pop("rows", None); doc.pop("slides", None)
        if kind == "sheet":
            doc["rows"] = self._validate_rows(rows)
        elif kind == "slides":
            doc["slides"] = self._validate_slides(slides)
        else:
            doc["body"] = _clean_text(body, field="body")
        self._save("documents", docs)
        return {"schema": SCHEMA, "document": doc}

    @_mutating
    def doc_delete(self, doc_id):
        docs = self._load("documents", [])
        kept = [d for d in docs if d.get("id") != doc_id]
        if len(kept) == len(docs):
            raise OwnerAppsError("document-not-found", 404)
        self._save("documents", kept)
        return {"schema": SCHEMA, "deleted": doc_id}

    def doc_export(self, doc_id, fmt="md"):
        if fmt not in {"txt", "md", "html", "csv"}:
            raise OwnerAppsError("document-format-invalid")
        doc = self.doc_get(doc_id)["document"]
        kind = doc["kind"]
        if fmt == "csv" and kind != "sheet":
            raise OwnerAppsError("document-format-invalid")
        import html as _html
        if kind == "sheet":
            rows = doc.get("rows") or []
            if fmt == "csv":
                buf = io.StringIO()
                writer = csv.writer(buf)
                for row in rows:
                    # Neutralize spreadsheet formula injection from text cells.
                    writer.writerow([
                        ("'" + c) if isinstance(c, str) and c[:1] in "=+@\t\r" or
                        (isinstance(c, str) and c.startswith("-") and not c[1:].replace(".", "", 1).isdigit())
                        else "" if c is None else c for c in row])
                content = buf.getvalue()
            elif fmt == "html":
                content = ("<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\">"
                           f"<title>{_html.escape(doc['title'])}</title><table>"
                           + "".join("<tr>" + "".join(f"<td>{_html.escape('' if c is None else str(c))}</td>" for c in r) + "</tr>" for r in rows)
                           + "</table></html>")
            elif fmt == "md":
                esc = lambda c: ("" if c is None else str(c)).replace("|", "\\|").replace("\n", " ")
                width = max((len(r) for r in rows), default=0)
                lines = [f"# {doc['title']}", ""]
                if width:
                    lines.append("| " + " | ".join(esc(c) for c in rows[0] + [None] * (width - len(rows[0]))) + " |")
                    lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
                    for r in rows[1:]:
                        lines.append("| " + " | ".join(esc(c) for c in r + [None] * (width - len(r))) + " |")
                content = "\n".join(lines) + "\n"
            else:
                content = "\n".join("\t".join("" if c is None else str(c) for c in r) for r in rows) + "\n"
        elif kind == "slides":
            slides = self._slides_of(doc)
            if fmt == "html":
                content = ("<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\">"
                           f"<title>{_html.escape(doc['title'])}</title>"
                           + "".join(f"<section><h2>{_html.escape(s['title'])}</h2>"
                                     + "".join(f"<p>{_html.escape(p)}</p>" for p in s["body"].split("\n\n"))
                                     + "</section>" for s in slides)
                           + "</html>")
            elif fmt == "md":
                content = f"# {doc['title']}\n" + "".join(
                    f"\n## {s['title']}\n\n{s['body']}\n" for s in slides)
            else:
                content = doc["title"] + "\n" + "".join(
                    f"\n{s['title']}\n{s['body']}\n" for s in slides)
        else:
            body = doc.get("body") or ""
            if fmt == "html":
                content = (f"<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\">"
                           f"<title>{_html.escape(doc['title'])}</title>"
                           f"<h1>{_html.escape(doc['title'])}</h1>"
                           + "".join(f"<p>{_html.escape(p)}</p>" for p in body.split("\n\n"))
                           + "</html>")
            elif fmt == "md":
                content = f"# {doc['title']}\n\n{body}\n"
            else:
                content = f"{doc['title']}\n\n{body}\n"
        return {"schema": SCHEMA, "format": fmt,
                "filename": (re.sub(r"[^\w.-]+", "-", doc["title"]).strip("-")
                             or "documento") + f".{fmt}",
                "content": content}

    # -- dispatch --------------------------------------------------------
    def dispatch(self, payload):
        if not isinstance(payload, dict):
            raise OwnerAppsError("owner-apps-payload-invalid")
        action = payload.get("action")
        routes = {
            "mail.list": lambda: self.mail_list(payload.get("folder", "inbox"), payload.get("query", "")),
            "mail.get": lambda: self.mail_get(payload.get("id")),
            "mail.draft": lambda: self.mail_save_draft(to=payload.get("to", ""), subject=payload.get("subject", ""), body=payload.get("body", ""), draft_id=payload.get("id")),
            "mail.send": lambda: self.mail_send(to=payload.get("to", ""), subject=payload.get("subject", ""), body=payload.get("body", ""), draft_id=payload.get("id")),
            "mail.import": lambda: self.mail_import_eml(payload.get("dataBase64", "")),
            "mail.update": lambda: self.mail_update(payload.get("id"), read=payload.get("read"), starred=payload.get("starred"), folder=payload.get("folder")),
            "mail.delete": lambda: self.mail_delete(payload.get("id")),
            "chat.list": lambda: self.chat_list(),
            "chat.create": lambda: self.chat_create(payload.get("title", "")),
            "chat.get": lambda: self.chat_get(payload.get("id")),
            "chat.send": lambda: self.chat_send(payload.get("id"), payload.get("text", ""), author=payload.get("author", "owner")),
            "chat.delete": lambda: self.chat_delete(payload.get("id")),
            "media.list": lambda: self.media_list(payload.get("kind", "all"), payload.get("query", "")),
            "playlist.save": lambda: self.playlist_save(payload.get("name", ""), payload.get("itemIds", []), playlist_id=payload.get("id")),
            "playlist.delete": lambda: self.playlist_delete(payload.get("id")),
            "photos.list": lambda: self.photos_list(payload.get("query", "")),
            "photos.saveEdited": lambda: self.photo_save_edited(payload.get("name", ""), payload.get("dataBase64", "")),
            "docs.list": lambda: self.docs_list(payload.get("query", "")),
            "docs.get": lambda: self.doc_get(payload.get("id")),
            "docs.save": lambda: self.doc_save(payload.get("title", ""), payload.get("body", ""), doc_id=payload.get("id"), kind=payload.get("kind", "text"), rows=payload.get("rows"), slides=payload.get("slides")),
            "docs.delete": lambda: self.doc_delete(payload.get("id")),
            "docs.export": lambda: self.doc_export(payload.get("id"), payload.get("format", "md")),
        }
        if action not in routes:
            raise OwnerAppsError("owner-apps-action-invalid")
        return routes[action]()
