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
import os
import re
import smtplib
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
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"}
_ID_RE = re.compile(r"^[a-f0-9]{32}$")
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

    def __init__(self, state_root, *, media_roots=None):
        self.root = Path(state_root) / "ordax" / "apps-data"
        self.media_roots = [Path(p) for p in (media_roots or [])] or [
            Path(state_root) / "ordax" / "media",
            Path(state_root) / "media",
        ]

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
        messages = self._load("mail", [])
        kept = [m for m in messages if m.get("id") != message_id]
        if len(kept) == len(messages):
            raise OwnerAppsError("mail-not-found", 404)
        self._save("mail", kept)
        return {"schema": SCHEMA, "deleted": message_id}

    # -- chat ------------------------------------------------------------
    def chat_list(self):
        convs = self._load("chat", [])
        return {"schema": SCHEMA, "conversations": [
            {k: v for k, v in c.items() if k != "messages"} | {
                "messageCount": len(c.get("messages", [])),
                "lastMessage": (c.get("messages") or [{}])[-1].get("text", "")[:160]}
            for c in sorted(convs, key=lambda c: c.get("updatedAt", 0), reverse=True)]}

    @_mutating
    def chat_create(self, title):
        conv = {"id": _new_id(), "title": _clean_text(title, limit=512, required=True, field="title"),
                "createdAt": _now(), "updatedAt": _now(), "messages": []}
        convs = self._load("chat", [])
        convs.append(conv)
        self._save("chat", convs)
        return {"schema": SCHEMA, "conversation": conv}

    def chat_get(self, conversation_id):
        for c in self._load("chat", []):
            if c.get("id") == conversation_id:
                return {"schema": SCHEMA, "conversation": c}
        raise OwnerAppsError("chat-not-found", 404)

    @_mutating
    def chat_send(self, conversation_id, text, *, author="owner"):
        text = _clean_text(text, required=True, field="text")
        convs = self._load("chat", [])
        for c in convs:
            if c.get("id") == conversation_id:
                message = {"id": _new_id(), "author": _clean_text(author, limit=128, field="author") or "owner",
                           "text": text, "createdAt": _now(), "delivered": "local"}
                c.setdefault("messages", []).append(message)
                c["updatedAt"] = _now()
                self._save("chat", convs)
                return {"schema": SCHEMA, "message": message,
                        "note": "stored-locally-no-network-protocol"}
        raise OwnerAppsError("chat-not-found", 404)

    @_mutating
    def chat_delete(self, conversation_id):
        convs = self._load("chat", [])
        kept = [c for c in convs if c.get("id") != conversation_id]
        if len(kept) == len(convs):
            raise OwnerAppsError("chat-not-found", 404)
        self._save("chat", kept)
        return {"schema": SCHEMA, "deleted": conversation_id}

    # -- media / photos scanning ----------------------------------------
    def _scan(self, exts, *, limit=2000):
        found, seen_paths, seen_roots = [], set(), set()
        for root in self.media_roots:
            if len(found) >= limit:
                break
            try:
                resolved_root = root.resolve()
            except OSError:
                continue
            if resolved_root in seen_roots or not resolved_root.is_dir():
                continue
            seen_roots.add(resolved_root)
            for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames
                                     if not Path(dirpath, d).is_symlink())
                for filename in sorted(filenames):
                    if len(found) >= limit:
                        break
                    path = Path(dirpath, filename)
                    # Symlinked files resolve outside the media roots and
                    # the file endpoint would 404 them: never list what
                    # cannot be played/shown.
                    if path.is_symlink() or path.suffix.lower() not in exts:
                        continue
                    try:
                        resolved = path.resolve()
                        if resolved in seen_paths:
                            continue
                        seen_paths.add(resolved)
                        stat = path.stat()
                    except OSError:
                        continue
                    found.append({"id": hashlib.sha256(str(resolved).encode()).hexdigest()[:32],
                                  "name": path.name, "path": str(resolved),
                                  "size": stat.st_size, "modifiedAt": int(stat.st_mtime),
                                  "kind": ("audio" if path.suffix.lower() in AUDIO_EXTS else
                                           "video" if path.suffix.lower() in VIDEO_EXTS else "image")})
                if len(found) >= limit:
                    break
        return found

    def media_list(self, kind="all", query=""):
        if kind not in {"all", "audio", "video"}:
            raise OwnerAppsError("media-kind-invalid")
        exts = AUDIO_EXTS | VIDEO_EXTS if kind == "all" else AUDIO_EXTS if kind == "audio" else VIDEO_EXTS
        items = self._scan(exts)
        query = _clean_text(query, limit=512, field="query").lower()
        if query:
            items = [i for i in items if query in i["name"].lower()]
        playlists = self._load("playlists", [])
        return {"schema": SCHEMA, "items": items, "playlists": playlists,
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
        items = self._scan(IMAGE_EXTS)
        query = _clean_text(query, limit=512, field="query").lower()
        if query:
            items = [i for i in items if query in i["name"].lower()]
        return {"schema": SCHEMA, "items": items, "roots": [str(r) for r in self.media_roots]}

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
                    if isinstance(cell, float) and cell != cell:  # NaN is not JSON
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
                slides = d.get("slides") or []
                words = sum(len((s.get("title", "") + " " + s.get("body", "")).split()) for s in slides)
                preview = (slides[0].get("title", "") if slides else "")[:160]
            else:
                words = len((d.get("body") or "").split())
                preview = (d.get("body") or "")[:160]
            out.append({k: v for k, v in d.items() if k not in {"body", "rows", "slides"}}
                       | {"kind": kind, "words": words, "preview": preview})
        return {"schema": SCHEMA, "documents": out}

    def doc_get(self, doc_id):
        for d in self._load("documents", []):
            if d.get("id") == doc_id:
                return {"schema": SCHEMA, "document": d | {"kind": self._doc_kind(d)}}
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
            slides = doc.get("slides") or []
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
