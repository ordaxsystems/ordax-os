"""Owner-direct local apps: mail, chat, media, photos, documents.

Sem barreiras: no account, entitlement or catalog gate. Everything lives
under ``<state>/ordax/apps-data`` on the owner's stick and works offline.
Honesty rules: mail "send" without an SMTP config queues locally and says
so (never fakes delivery); chat messages are stored locally (no network
protocol is claimed); media/photos scan only directories the owner points
at (defaults inside the state root). A video item also carries the WebVTT
sidecar files paired with it on disk (``aula.vtt`` / ``aula.pt-BR.vtt``
next to ``aula.mp4``) under ``captions`` — only WebVTT, the one timed-text
format a browser track element can load; other sidecar formats are not
advertised as playable text. Writes are atomic (tmp+rename, 0600).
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
import unicodedata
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
MAX_CSV_BYTES = 2 * 1024 * 1024
# A numeric cell shares the text cell's size bound, counted in decimal
# digits: an integer past it is rejected by _validate_rows like any other
# over-limit cell. The bound also keeps every stored integer safely under
# CPython's int<->str conversion cap (4300 digits), past which int() and
# json.dumps raise a bare ValueError instead of the named store error.
MAX_CELL_DIGITS = 4096
_MAX_CELL_INT = 10 ** MAX_CELL_DIGITS
AUDIO_EXTS = {".mp3", ".ogg", ".opus", ".wav", ".flac", ".m4a", ".aac"}
VIDEO_EXTS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg",
              ".avif", ".heic", ".heif", ".tif", ".tiff"}
MAX_SCAN_ENTRIES = 20000
THUMB_MAX_EDGE = 320
THUMB_TIMEOUT_SECONDS = 20
MAX_THUMB_CACHE = 1024
CAPTION_EXTS = {".vtt"}
_CAPTION_LANG_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
_ID_RE = re.compile(r"^[a-f0-9]{32}$")
# A plain signed decimal, in either decimal separator the sheet editor
# accepts ("." canonical, "," pt-BR), including the pt-BR thousands-grouped
# form ("-1.234,56") the import grammar below already reads as a number.
# Text cells that match stay unprefixed in CSV export; anything else
# starting with "-" is treated as a formula.
_CSV_NUMBER_RE = re.compile(r"^-(?:\d+(?:[.,]\d+)?|\d{1,3}(?:\.\d{3})+,\d+)$")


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
# Import-side number grammar: integers and plain decimals only. Leading
# zeros stay text ("007" is a code, not seven), and no exponent form, so a
# CSV cell can never smuggle in inf/NaN through float().
_CSV_INT_RE = re.compile(r"^-?(0|[1-9]\d*)$")
_CSV_DEC_DOT_RE = re.compile(r"^-?(0|[1-9]\d*)\.\d+$")
_CSV_DEC_COMMA_RE = re.compile(r"^-?(0|[1-9]\d*),\d+$")
_CSV_DEC_COMMA_GROUPED_RE = re.compile(r"^-?\d{1,3}(\.\d{3})+,\d+$")


class OwnerAppsError(ValueError):
    def __init__(self, reason, status=400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _now():
    return int(time.time())


def _new_id():
    return uuid.uuid4().hex


MAX_FILENAME_BYTES = 255
_WINDOWS_DEVICE_STEMS = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)})


def _export_filename(title, fmt):
    """Derive an export filename the owner's filesystems can really store.

    A document title may run to 512 characters, but a single filename
    component is capped at 255 bytes on NTFS, exFAT (the stick) and ext4:
    an uncapped derivation hands the browser a name the download cannot be
    saved under. The stem is truncated in UTF-8 bytes, on a character
    boundary, keeping the extension. Windows also reserves the device
    stems CON/PRN/AUX/NUL/COM1-9/LPT1-9 with any extension, so a document
    titled "CON" gets an underscore prefix instead of an uncreatable file.
    """
    base = re.sub(r"[^\w.-]+", "-", title).strip("-.") or "documento"
    if not base.lower().endswith(f".{fmt}"):
        base = f"{base}.{fmt}"
    stem, _, ext = base.rpartition(".")
    if stem.split(".")[0].upper() in _WINDOWS_DEVICE_STEMS:
        stem = f"_{stem}"
    budget = MAX_FILENAME_BYTES - len(ext.encode("utf-8")) - 1
    if len(stem.encode("utf-8")) > budget:
        stem = (stem.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
                .strip("-.") or "documento")
    return f"{stem}.{ext}"


_BIDI_CONTROLS = frozenset(
    chr(c) for c in (*range(0x202A, 0x202F), *range(0x2066, 0x206A)))


def _has_visible_char(value):
    """Visible = a letter, number, punctuation or symbol character.

    Zero-width spaces, combining marks on their own, BOMs and soft hyphens
    render as nothing: a required single-line field (a chat or document
    title, a playlist or photo name, a mail recipient) holding only those
    is an entry the owner can neither read, tell apart nor search for.
    Format characters inside a visible value (ZWJ in emoji, ZWNJ) are
    legitimate and stay untouched.
    """
    return any(unicodedata.category(ch).startswith(("L", "N", "P", "S"))
               for ch in value)


# Letters Unicode does not decompose: the typed form (what the owner can
# produce on the on-screen keyboard) must find the stored form. Same table
# as the Surface search rule (search-match.mjs) and the notes/tasks fold.
_SEARCH_FOLD_EXPANSIONS = {
    "ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "đ": "d",
    "ð": "d", "þ": "th", "ŋ": "n", "ħ": "h", "ŧ": "t", "ı": "i",
}


def _fold_search(text):
    """Case/accent-insensitive fold: 'Reunião' and 'reuniao' fold equal."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return "".join(_SEARCH_FOLD_EXPANSIONS.get(ch, ch) for ch in stripped)


def _clean_text(value, *, limit=MAX_TEXT, required=False, field="text"):
    if value is None:
        value = ""
    if not isinstance(value, str) or len(value) > limit:
        raise OwnerAppsError(f"{field}-invalid")
    value = value.strip() if limit <= 4096 else value
    if required and not value.strip():
        raise OwnerAppsError(f"{field}-required")
    if required and limit <= 4096:
        # Single-line identity fields only (multi-line bodies keep the
        # plain required rule above): a bidi override/isolate in the value
        # the UI uses as the entry's identity is display spoofing, and a
        # value with no visible character is a blank entry in practice.
        if any(ch in _BIDI_CONTROLS for ch in value):
            raise OwnerAppsError(f"{field}-invalid")
        if not _has_visible_char(value):
            raise OwnerAppsError(f"{field}-required")
    return value


def _mutating(fn):
    """Serialize one load-modify-save cycle per state root."""
    def wrapper(self, *args, **kwargs):
        with self._locked():
            return fn(self, *args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


def _single_line(value):
    """Collapse every whitespace run (incl. newlines) into one space.

    A document title is a single-line value: wherever an export renders it
    as a heading/title line (Markdown ``# ...``, the txt first line), an
    embedded newline would otherwise break out of that line — in Markdown
    it even injects a fake extra heading into the exported file. Only the
    rendering flattens; the stored title is never rewritten.
    """
    return " ".join(str(value).split())


def _playlist_title_displayable(name):
    """A stored playlist title the owner can actually read on screen.

    The write side (``_clean_text``) only guards new saves; a playlist
    written by an older writer, a partial write or a manual edit can carry
    a title that is not a string, holds no visible character (zero-width
    spaces, lone combining marks, a BOM, a soft hyphen — it renders blank,
    indistinguishable from its siblings and unsearchable) or carries a
    bidi override/isolate, which inverts or hides the rest of the title
    the UI uses as the entry's identity. Format characters inside a
    visible title (ZWJ in emoji, ZWNJ) are legitimate and stay untouched.
    """
    import unicodedata
    if not isinstance(name, str):
        return False
    if any(0x202A <= ord(ch) <= 0x202E or 0x2066 <= ord(ch) <= 0x2069
           for ch in name):
        return False
    return any(unicodedata.category(ch).startswith(("L", "N", "P", "S"))
               for ch in name)


class OwnerApps:
    """Local-first store + operations for the five owner apps."""

    def __init__(self, state_root, *, media_roots=None, thumb_runner=None):
        self.root = Path(state_root) / "ordax" / "apps-data"
        self.media_roots = [Path(p) for p in (media_roots or [])] or [
            Path(state_root) / "ordax" / "media",
            Path(state_root) / "media",
        ]
        self._thumb_runner = thumb_runner or _default_thumb_runner
        self._thumb_runner_custom = thumb_runner is not None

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
        query = _clean_text(query, limit=512, field="query")
        items = [m for m in self._load("mail", []) if m.get("folder") == folder]
        total = len(items)
        tokens = _fold_search(query).split()
        if tokens:
            def matches(m):
                # Only the fields the owner reads (sender, recipient,
                # subject, body) — never the raw record: field names,
                # folder and boolean flags are not message content.
                haystack = _fold_search("\n".join(
                    m.get(k) if isinstance(m.get(k), str) else ""
                    for k in ("from", "to", "subject", "body")))
                return all(token in haystack for token in tokens)
            items = [m for m in items if matches(m)]
        items.sort(key=lambda m: m.get("createdAt", 0), reverse=True)
        return {"schema": SCHEMA, "folder": folder, "total": total,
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

    @staticmethod
    def _caption_sidecars(caption_paths):
        """Index WebVTT sidecars by (directory, video stem).

        ``aula.vtt`` pairs with ``aula.mp4`` with language ``und`` (the
        file names no language); ``aula.pt-BR.vtt`` pairs with language
        ``pt-BR``. A dotted suffix that is not a plausible language tag
        (``aula.final.vtt``) pairs with nothing instead of inventing one.
        """
        index = {}
        for path in caption_paths:
            stem = path.name[: -len(path.suffix)]
            base, dot, lang = stem.partition(".")
            if dot:
                if not _CAPTION_LANG_RE.match(lang):
                    continue
            else:
                base, lang = stem, "und"
            entry = {"name": path.name, "path": str(path),
                     "language": lang, "label": lang}
            index.setdefault((str(path.parent), base), []).append(entry)
        for entries in index.values():
            entries.sort(key=lambda e: e["language"])
        return index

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
        caption_paths = []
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
                    if path.is_symlink():
                        continue
                    if path.suffix.lower() in CAPTION_EXTS:
                        if path.is_file():
                            caption_paths.append(path)
                        continue
                    if path.suffix.lower() not in exts:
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
                    folder = path.parent.relative_to(resolved_root).as_posix()
                    found.append({"id": self._scan_item_id(stat),
                                  "name": path.name, "path": str(path),
                                  "folder": "" if folder == "." else folder,
                                  "size": stat.st_size, "modifiedAt": int(stat.st_mtime),
                                  "kind": ("audio" if path.suffix.lower() in AUDIO_EXTS else
                                           "video" if path.suffix.lower() in VIDEO_EXTS else "image")})
                except OSError:
                    continue
        if caption_paths:
            sidecars = self._caption_sidecars(caption_paths)
            for item in found:
                if item["kind"] != "video":
                    continue
                video = Path(item["path"])
                paired = sidecars.get((str(video.parent), video.stem))
                if paired:
                    item["captions"] = paired
        found.sort(key=lambda i: (-i["modifiedAt"], i["name"].lower(), i["path"]))
        return found[:limit], len(found), capped or len(found) > limit

    @staticmethod
    def _scan_search_text(item):
        """Name + folder under the media root, folded for search.

        Media files and camera photos often carry meaningless names
        (track01, IMG_0001); the folder is where the meaning lives, so
        it is searchable too — never the absolute path, whose root
        components ('ordax', 'media', the state dir) would match every
        item. One helper serves both media and photos.
        """
        return _fold_search(f"{item.get('folder') or ''} {item.get('name') or ''}")

    def _load_playlists(self):
        """Load the stored playlists, sanitized at the store boundary.

        ``_load`` only checks the top-level type, so a partial write, a
        manual edit or an older writer could leave entries that are not
        dicts, have no usable ``id`` or carry a non-list/mixed
        ``itemIds``. Every consumer assumes dict entries with a string
        ``id`` and a list-of-strings ``itemIds`` — one bad entry used to
        crash ``playlist_save``/``playlist_delete`` and leak raw garbage
        into the media view. Only well-formed entries survive here
        (first occurrence wins on a duplicated id; ``itemIds`` keeps
        only string ids, deduplicated, order preserved); the drop is
        counted and reported by ``media_list`` instead of vanishing
        silently, and the next save persists only the sanitized list.
        The title is part of being well-formed: an entry whose ``name``
        is not a string, holds no visible character or carries a bidi
        control is dropped and counted too — coercing it to ``""`` would
        leak a blank playlist the owner can neither read, tell apart
        nor search for.
        """
        # Read the raw store directly: _load quarantines a list whose
        # entries are not all dicts, which is exactly the malformed shape
        # this loader exists to sanitize entry by entry (same pattern as
        # _load_chat).
        try:
            raw_entries = json.loads(self._path("playlists").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw_entries = []
        if not isinstance(raw_entries, list):
            raw_entries = []
        if raw_entries and not any(isinstance(e, dict) for e in raw_entries):
            # Nothing salvageable: same contract as _load — quarantine
            # the original bytes for recovery instead of silently resetting.
            try:
                path = self._path("playlists")
                os.replace(path, path.with_name(
                    f"playlists.corrupt-{_now()}-{uuid.uuid4().hex[:8]}.json"))
            except OSError:
                pass
            return [], len(raw_entries)
        playlists, dropped, seen = [], 0, set()
        for entry in raw_entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) \
                    or not entry["id"] or entry["id"] in seen:
                dropped += 1
                continue
            seen.add(entry["id"])
            clean = dict(entry)
            if not _playlist_title_displayable(clean.get("name")):
                dropped += 1
                continue
            raw_items = clean.get("itemIds")
            if not isinstance(raw_items, list):
                raw_items = []
            clean["itemIds"] = list(dict.fromkeys(
                i for i in raw_items if isinstance(i, str)))
            playlists.append(clean)
        return playlists, dropped

    def media_list(self, kind="all", query=""):
        if kind not in {"all", "audio", "video"}:
            raise OwnerAppsError("media-kind-invalid")
        exts = AUDIO_EXTS | VIDEO_EXTS if kind == "all" else AUDIO_EXTS if kind == "audio" else VIDEO_EXTS
        query = _clean_text(query, limit=512, field="query")
        items, total, truncated = self._scan(exts)
        scanned = items
        tokens = _fold_search(query).split()
        if tokens:
            items = [i for i in items
                     if all(token in self._scan_search_text(i) for token in tokens)]
        playlists, dropped = self._load_playlists()
        playlists_total = len(playlists)
        if tokens:
            names_by_id = {i["id"]: i["name"] for i in scanned}

            def playlist_matches(playlist):
                parts = [playlist.get("name") if isinstance(playlist.get("name"), str) else ""]
                item_ids = playlist.get("itemIds")
                if isinstance(item_ids, list):
                    parts.extend(names_by_id.get(i, "") for i in item_ids
                                 if isinstance(i, str))
                haystack = _fold_search(" ".join(parts))
                return all(token in haystack for token in tokens)

            playlists = [pl for pl in playlists if playlist_matches(pl)]
        result = {"schema": SCHEMA, "items": items, "total": total, "truncated": truncated,
                  "playlists": playlists, "playlistsTotal": playlists_total,
                  "roots": [str(r) for r in self.media_roots]}
        if dropped:
            result["playlistsInvalid"] = dropped
        return result

    @_mutating
    def playlist_save(self, name, item_ids, *, playlist_id=None):
        if (not isinstance(item_ids, list) or len(item_ids) > 5000
                or not all(isinstance(i, str) and _ID_RE.match(i) for i in item_ids)):
            raise OwnerAppsError("playlist-items-invalid")
        item_ids = list(dict.fromkeys(item_ids))
        playlists, _dropped = self._load_playlists()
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
        playlists, _dropped = self._load_playlists()
        kept = [p for p in playlists if p.get("id") != playlist_id]
        if len(kept) == len(playlists):
            raise OwnerAppsError("playlist-not-found", 404)
        self._save("playlists", kept)
        return {"schema": SCHEMA, "deleted": playlist_id}

    def photos_list(self, query=""):
        query = _clean_text(query, limit=512, field="query")
        items, total, truncated = self._scan(IMAGE_EXTS)
        tokens = _fold_search(query).split()
        if tokens:
            items = [i for i in items
                     if all(token in self._scan_search_text(i) for token in tokens)]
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
        # An injected runner owns the binary choice (tests, alternate
        # hosts); only the default runner needs ffmpeg on PATH.
        ffmpeg = _ffmpeg_bin() or ("ffmpeg" if self._thumb_runner_custom else None)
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
                    if (isinstance(cell, int) and not isinstance(cell, bool)
                            and abs(cell) >= _MAX_CELL_INT):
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
            title = _clean_text(slide.get("title", ""), limit=512, field="slide-title")
            body = _clean_text(slide.get("body", ""), limit=16384, field="slide-body")
            # The editor grammar is one title line per slide and a blank
            # line as the slide separator, and every other consumer agrees
            # (Markdown "## title", HTML <h2>): a title containing a line
            # break, or a body containing a blank line or starting with
            # one, cannot be represented — opening the deck in the editor
            # and saving it untouched would silently split the slide and
            # truncate the title. Reject those shapes here, at the write
            # SSOT, instead of storing data the system itself corrupts.
            if "\n" in title or "\r" in title:
                raise OwnerAppsError("slide-title-invalid")
            if body.startswith(("\n", "\r")) or re.search(r"\n[ \t\r]*\n", body):
                raise OwnerAppsError("slide-body-invalid")
            clean.append({"title": title, "body": body})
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

    @staticmethod
    def _slide_body_html(body, escape):
        """Render one slide body as HTML paragraphs. The slides grammar
        has no blank-line paragraph separator on the write path (the
        write SSOT rejects bodies containing one), so the old
        split("\\n\\n") could never split a valid body: every line
        landed in a single <p> with raw newlines, which HTML rendering
        collapses to spaces — the slide's lines merged into one run of
        text — and an empty body still produced a phantom <p></p>.
        Lines are the unit here: consecutive non-blank lines form one
        paragraph joined by <br>, blank lines (only reachable from
        stored malformed bodies) separate paragraphs, and an empty
        body renders no paragraph at all."""
        paragraphs = []
        current = []
        for raw in body.split("\n"):
            line = raw.rstrip("\r")
            if line.strip():
                current.append(line)
            elif current:
                paragraphs.append(current)
                current = []
        if current:
            paragraphs.append(current)
        return "".join(
            "<p>" + "<br>".join(escape(line) for line in paragraph) + "</p>"
            for paragraph in paragraphs)

    def docs_list(self, query=""):
        query = _clean_text(query, limit=512, field="query")
        docs = self._load("documents", [])
        total = len(docs)
        tokens = _fold_search(query).split()
        if tokens:
            docs = [d for d in docs if all(
                token in _fold_search(json.dumps(d, ensure_ascii=False))
                for token in tokens)]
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
        return {"schema": SCHEMA, "total": total, "documents": out}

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

    @staticmethod
    def _text_body_html(body, escape):
        # Paragraphs are separated by blank lines; a single line break inside
        # a paragraph is a real line of the document, so it must survive as
        # <br> (a raw "\n" inside <p> is collapsed to a space by HTML
        # rendering and the lines run together). Blank runs at the edges or
        # between paragraphs never become empty <p></p> phantoms, and an
        # empty body yields no paragraph at all. splitlines() also makes
        # CRLF bodies split on their paragraph breaks, which a plain
        # split("\n\n") misses.
        paragraphs, current = [], []
        for line in (body or "").splitlines():
            if line.strip():
                current.append(line)
            elif current:
                paragraphs.append(current)
                current = []
        if current:
            paragraphs.append(current)
        return "".join(
            "<p>" + "<br>".join(escape(line) for line in paragraph) + "</p>"
            for paragraph in paragraphs)

    @staticmethod
    def _csv_safe_cell(cell):
        """One CSV cell: None -> "", numbers pass through, text is checked
        for spreadsheet formula injection.

        The old inline check had three defects in one expression: an empty
        string cell matched ``c[:1] in "=+@\\t\\r"`` (the empty string is a
        substring of everything) and was exported as a lone apostrophe;
        a formula hidden behind leading spaces/tabs (" =2+2") was not
        neutralized even though spreadsheet imports trim that whitespace
        and evaluate the formula; and the "is a number" guard for "-"
        accepted only "." decimals, so a pt-BR text cell like "-3,5" was
        corrupted into "'-3,5".
        """
        if cell is None:
            return ""
        if not isinstance(cell, str):
            return cell
        stripped = cell.lstrip(" \t")
        if not stripped:
            return cell
        first = stripped[0]
        if first in "=+@\r\n" or (first == "-" and not _CSV_NUMBER_RE.match(stripped)):
            return "'" + cell
        return cell

    @staticmethod
    def _csv_import_cell(text, *, decimal_comma):
        """One imported CSV cell, the exact inverse of _csv_safe_cell.

        Export is the only CSV producer the owner was given, but there was
        no way back in: the sheet editor's textarea grammar (";" per line)
        cannot read the system's own export ("," delimiter, quoted cells,
        "'" formula neutralization), so re-importing an exported sheet
        collapsed rows into single cells and kept the quotes and the
        neutralization apostrophes as data. Import therefore undoes the
        neutralization (one leading "'" whose remainder reads as a formula
        is the exporter's mark, never data) and restores number types:
        integers and plain decimals become numbers again, with the pt-BR
        decimal comma (and "." thousands grouping) accepted whenever the
        delimiter is not "," itself. Anything else stays text, untouched,
        including an integer longer than MAX_CELL_DIGITS digits: int()
        itself refuses digit strings past CPython's conversion cap with a
        bare ValueError, so the store's named limit must be what rejects
        it, not the conversion.
        """
        if text == "":
            return ""
        if text.startswith("'"):
            body = text[1:]
            stripped = body.lstrip(" \t")
            if stripped and (stripped[0] in "=+@\r\n" or
                             (stripped[0] == "-" and not _CSV_NUMBER_RE.match(stripped))):
                text = body
        if _CSV_INT_RE.match(text):
            if len(text) - (1 if text.startswith("-") else 0) > MAX_CELL_DIGITS:
                return text
            return int(text)
        if _CSV_DEC_DOT_RE.match(text):
            value = float(text)
            return value if math.isfinite(value) else text
        if decimal_comma:
            if _CSV_DEC_COMMA_GROUPED_RE.match(text):
                value = float(text.replace(".", "").replace(",", "."))
                return value if math.isfinite(value) else text
            if _CSV_DEC_COMMA_RE.match(text):
                value = float(text.replace(",", "."))
                return value if math.isfinite(value) else text
        return text

    @staticmethod
    def _csv_delimiter(text):
        """Pick the delimiter by counting candidates outside quotes on the
        first non-empty line; "," (the exporter's own) is the fallback."""
        line = next((l for l in text.splitlines() if l.strip()), "")
        counts = {",": 0, ";": 0, "\t": 0}
        quoted = False
        for ch in line:
            if ch == '"':
                quoted = not quoted
            elif not quoted and ch in counts:
                counts[ch] += 1
        best = max(counts, key=lambda d: counts[d])
        return best if counts[best] else ","

    def doc_import_csv(self, title, data_base64):
        """Create a sheet from CSV bytes (base64, like mail.import).

        Bytes, not pre-decoded text, so the encoding call lives here:
        UTF-8 (BOM stripped) first, Windows-1252 second — that is what
        Excel on a pt-BR Windows writes, and decoding it as UTF-8 in the
        UI would mangle every accented cell before the host ever saw it.
        """
        title = _clean_text(title, limit=512, required=True, field="title")
        try:
            raw = base64.b64decode(data_base64 or "", validate=True)
        except (ValueError, TypeError):
            raise OwnerAppsError("sheet-import-invalid")
        if not raw or len(raw) > MAX_CSV_BYTES:
            raise OwnerAppsError("sheet-import-invalid")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = raw.decode("cp1252")
            except UnicodeDecodeError:
                raise OwnerAppsError("sheet-import-invalid")
        delimiter = self._csv_delimiter(text)
        try:
            parsed = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
        except csv.Error:
            raise OwnerAppsError("sheet-import-invalid")
        rows = [row for row in parsed if row]
        if not rows:
            raise OwnerAppsError("sheet-import-empty")
        decimal_comma = delimiter != ","
        rows = [[self._csv_import_cell(c, decimal_comma=decimal_comma) for c in row]
                for row in rows]
        saved = self.doc_save(title, kind="sheet", rows=rows)
        return saved | {"importedRows": len(rows),
                        "importedColumns": max(len(r) for r in rows)}

    def doc_export(self, doc_id, fmt="md"):
        if fmt not in {"txt", "md", "html", "csv"}:
            raise OwnerAppsError("document-format-invalid")
        doc = self.doc_get(doc_id)["document"]
        title = _single_line(doc["title"])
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
                    writer.writerow([self._csv_safe_cell(c) for c in row])
                content = buf.getvalue()
            elif fmt == "html":
                content = ("<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\">"
                           f"<title>{_html.escape(title)}</title><table>"
                           + "".join("<tr>" + "".join(f"<td>{_html.escape('' if c is None else str(c))}</td>" for c in r) + "</tr>" for r in rows)
                           + "</table></html>")
            elif fmt == "md":
                esc = lambda c: ("" if c is None else str(c)).replace("|", "\\|").replace("\n", " ")
                width = max((len(r) for r in rows), default=0)
                lines = [f"# {title}", ""]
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
                           f"<title>{_html.escape(title)}</title>"
                           + "".join(f"<section><h2>{_html.escape(s['title'])}</h2>"
                                     + self._slide_body_html(s["body"], _html.escape)
                                     + "</section>" for s in slides)
                           + "</html>")
            elif fmt == "md":
                content = f"# {title}\n" + "".join(
                    f"\n## {s['title']}\n\n{s['body']}\n" for s in slides)
            else:
                content = title + "\n" + "".join(
                    f"\n{s['title']}\n{s['body']}\n" for s in slides)
        else:
            body = doc.get("body") or ""
            if fmt == "html":
                content = (f"<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\">"
                           f"<title>{_html.escape(title)}</title>"
                           f"<h1>{_html.escape(title)}</h1>"
                           + self._text_body_html(body, _html.escape)
                           + "</html>")
            elif fmt == "md":
                content = f"# {title}\n\n{body}\n"
            else:
                content = f"{title}\n\n{body}\n"
        return {"schema": SCHEMA, "format": fmt,
                "filename": _export_filename(doc["title"], fmt),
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
            "docs.importCsv": lambda: self.doc_import_csv(payload.get("title", ""), payload.get("dataBase64", "")),
        }
        if action not in routes:
            raise OwnerAppsError("owner-apps-action-invalid")
        return routes[action]()
