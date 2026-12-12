#!/usr/bin/env python3
"""Owner-local browser password vault: no typed master password.

The owner asked for saved passwords with no barriers: no master password to
type (bad keyboard, single-owner machine), no account, no sync ceremony.
This vault therefore encrypts entries at rest with a random 256-bit *owner
key* generated on first use and stored next to the vault, both ``0600``
inside a ``0700`` directory under the browser profile root.

Honest security posture (essential only):

* The encryption is encrypt-then-MAC built from HMAC-SHA256 (the standard
  library has no AEAD primitive): independent encryption/MAC subkeys are
  derived from the owner key, a fresh random nonce keys an HMAC counter-mode
  keystream, and the tag covers schema + nonce + ciphertext.  Tampering or
  a wrong key is detected, never silently decrypted.
* This protects the vault file if it leaks *alone* (a stray copy, a synced
  folder).  It does not protect against someone who can read the whole
  profile directory -- key and vault live together, exactly like the
  cookies WebKit already stores in the same profile.  Root/disk access is
  access; that is the single-owner trade-off, stated plainly.
* Losing the key file loses the vault.  A missing key beside an existing
  vault is an honest error, never an excuse to overwrite the vault.
* Secrets never appear in errors, logs, list/metadata output or ``repr``.
  Only an explicit reveal/autofill call returns a password, and autofill
  is bound to the exact origin of the entry.

Engine-independent: no GTK/WebKit imports, so it is unit-testable anywhere.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import tempfile
import threading
import time
from functools import wraps

try:
    import fcntl
except ImportError:  # non-POSIX host: the thread lock still applies
    fcntl = None  # type: ignore[assignment]
from datetime import datetime, timezone
from urllib.parse import urlsplit

__all__ = [
    "SCHEMA",
    "VaultError",
    "BrowserPasswordVault",
    "canonical_origin",
    "origin_of_url",
    "build_autofill_script",
]

SCHEMA = "ordax.browser-password-vault/1"
KEY_BYTES = 32
NONCE_BYTES = 16
MAX_VAULT_BYTES = 16 * 1024 * 1024
MAX_ENTRIES = 10000
MAX_USERNAME_CHARS = 512
MAX_PASSWORD_CHARS = 4096
MAX_LABEL_CHARS = 256
_ENTRY_ID_RE = re.compile(r"^cred-[0-9a-f]{16}$")


class VaultError(ValueError):
    """Bounded failure; ``code`` is a fixed token, never secret-bearing."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _normalize_ipv4(host: str) -> str | None:
    """WHATWG IPv4 forms (``0x7f.1``, ``0177.0.0.1``, ``2130706433``).

    Browsers normalize these to dotted decimal in the tab URI, so an
    entry saved under the un-normalized spelling could never match the
    tab origin at autofill time.  Returns the dotted form, ``None`` when
    the host is not an IPv4 attempt, and raises for numeric hosts that
    overflow (the browser rejects those URLs outright).
    """
    parts = host.split(".")
    if not all(re.fullmatch(r"0[xX][0-9a-fA-F]*|[0-9]+", part) for part in parts):
        return None
    if len(parts) > 4:
        raise VaultError("invalid-origin")
    numbers = []
    for part in parts:
        if part[:2].lower() == "0x":
            numbers.append(int(part[2:] or "0", 16))
        elif len(part) > 1 and part.startswith("0"):
            if any(char not in "01234567" for char in part):
                raise VaultError("invalid-origin")
            numbers.append(int(part, 8))
        else:
            numbers.append(int(part, 10))
    if any(number > 255 for number in numbers[:-1]):
        raise VaultError("invalid-origin")
    if numbers[-1] >= 256 ** (5 - len(numbers)):
        raise VaultError("invalid-origin")
    value = numbers[-1]
    for index, number in enumerate(numbers[:-1]):
        value += number << (8 * (3 - index))
    return ".".join(str((value >> shift) & 0xFF) for shift in (24, 16, 8, 0))


def _has_control(value: str) -> bool:
    return any(ord(char) < 0x20 or ord(char) == 0x7F for char in value)


def canonical_origin(value: object) -> str:
    """Canonical ``scheme://host[:port]`` for http/https, or VaultError.

    Paths, queries, fragments and userinfo are not part of an origin; a
    bare ``/`` path is tolerated and dropped, anything else is rejected so
    an entry can never be scoped wider or narrower than the owner typed.
    """
    return _parse_origin(value, allow_path=False)


def origin_of_url(value: object) -> str:
    """Canonical origin of a full tab URL (path/query/fragment dropped).

    Autofill compares the *tab's* origin with the entry's: a login page
    lives at ``/login``, so feeding the raw URI to :func:`canonical_origin`
    rejected every real login page.  Userinfo, backslashes and control
    characters stay rejected -- they are how a URL lies about its host.
    """
    return _parse_origin(value, allow_path=True)


def _parse_origin(value: object, *, allow_path: bool) -> str:
    if not isinstance(value, str) or not value or len(value) > (8192 if allow_path else 2048):
        raise VaultError("invalid-origin")
    if "\\" in value or _has_control(value):
        raise VaultError("invalid-origin")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise VaultError("invalid-origin") from None
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        raise VaultError("invalid-origin")
    if parsed.username is not None or parsed.password is not None:
        raise VaultError("invalid-origin")
    if not allow_path and (parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
        raise VaultError("invalid-origin")
    if "%" in parsed.netloc:
        raise VaultError("invalid-origin")
    try:
        host = parsed.hostname.encode("idna").decode("ascii").rstrip(".").lower()
    except (UnicodeError, ValueError):
        raise VaultError("invalid-origin") from None
    if not host:
        raise VaultError("invalid-origin")
    if port == 0:
        raise VaultError("invalid-origin")
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    else:
        host = _normalize_ipv4(host) or host
    default_port = 443 if scheme == "https" else 80
    if port is None or port == default_port:
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


# The host builds a fresh vault object per request; without a lock shared
# per root, concurrent save/delete load-modify-store cycles silently lose
# each other's entries (proven: 20 concurrent saves kept only 10).
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(root: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(root, threading.RLock())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure_private_dir(path: str) -> None:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        # exist_ok: two first-writers racing must not fail each other;
        # the lstat checks below still refuse symlink/non-directory.
        os.makedirs(path, mode=0o700, exist_ok=True)
        info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise VaultError("vault-storage-unsafe")
    if stat.S_IMODE(info.st_mode) & 0o077:
        os.chmod(path, 0o700)


def _atomic_write_private(path: str, data: bytes) -> None:
    directory = os.path.dirname(path) or "."
    descriptor, temporary = tempfile.mkstemp(prefix=".vault-", dir=directory)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb", closefd=False) as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, path)
        dir_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _read_private_file(path: str, max_bytes: int) -> bytes | None:
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0),
        )
    except FileNotFoundError:
        return None
    except OSError:
        raise VaultError("vault-storage-unsafe") from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_size > max_bytes:
            raise VaultError("vault-storage-unsafe")
        chunks = []
        remaining = max_bytes + 1
        while remaining > 0:
            chunk = os.read(descriptor, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > max_bytes:
            raise VaultError("vault-storage-unsafe")
        return data
    finally:
        os.close(descriptor)


def _subkey(owner_key: bytes, label: bytes) -> bytes:
    return hmac.new(owner_key, b"ordax-browser-vault/" + label, hashlib.sha256).digest()


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = []
    produced = 0
    counter = 0
    while produced < length:
        block = hmac.new(
            enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256
        ).digest()
        blocks.append(block)
        produced += len(block)
        counter += 1
    return b"".join(blocks)[:length]


def _encrypt(owner_key: bytes, plaintext: bytes) -> dict:
    nonce = secrets.token_bytes(NONCE_BYTES)
    stream = _keystream(_subkey(owner_key, b"enc"), nonce, len(plaintext))
    ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream))
    tag = hmac.new(
        _subkey(owner_key, b"mac"),
        SCHEMA.encode("ascii") + b"\x00" + nonce + ciphertext,
        hashlib.sha256,
    ).digest()
    encode = lambda raw: base64.b64encode(raw).decode("ascii")  # noqa: E731
    return {
        "schema": SCHEMA,
        "nonce": encode(nonce),
        "ciphertext": encode(ciphertext),
        "tag": encode(tag),
    }


def _decrypt(owner_key: bytes, payload: object) -> bytes:
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        raise VaultError("vault-corrupt")
    try:
        nonce = base64.b64decode(payload["nonce"], validate=True)
        ciphertext = base64.b64decode(payload["ciphertext"], validate=True)
        tag = base64.b64decode(payload["tag"], validate=True)
    except (KeyError, TypeError, ValueError):
        raise VaultError("vault-corrupt") from None
    if len(nonce) != NONCE_BYTES or len(tag) != hashlib.sha256().digest_size:
        raise VaultError("vault-corrupt")
    expected = hmac.new(
        _subkey(owner_key, b"mac"),
        SCHEMA.encode("ascii") + b"\x00" + nonce + ciphertext,
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(expected, tag):
        # Wrong key or tampered file: same honest answer, no oracle detail.
        raise VaultError("vault-unreadable")
    stream = _keystream(_subkey(owner_key, b"enc"), nonce, len(ciphertext))
    return bytes(a ^ b for a, b in zip(ciphertext, stream))


def _metadata(entry: dict) -> dict:
    """Everything except the password; safe to list/log/show."""
    return {
        "id": entry["id"],
        "origin": entry["origin"],
        "username": entry["username"],
        "label": entry.get("label", ""),
        "createdAt": entry["createdAt"],
        "updatedAt": entry["updatedAt"],
        "hasPassword": True,
    }


def _mutation_locked(method):
    """Serialize load-modify-store: threads *and* processes.

    Without this, concurrent saves each load the same entries and the
    last writer silently drops the others' credentials (proved: 9 of 20
    concurrent saves survived).  The flock also covers a second host
    process and makes first-key creation atomic for readers.
    """

    @wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            _ensure_private_dir(self.root)
            descriptor = None
            try:
                if fcntl is not None:
                    descriptor = os.open(
                        self.lock_path,
                        os.O_RDWR | os.O_CREAT
                        | getattr(os, "O_CLOEXEC", 0)
                        | getattr(os, "O_NOFOLLOW", 0),
                        0o600,
                    )
                    os.fchmod(descriptor, 0o600)
                    fcntl.flock(descriptor, fcntl.LOCK_EX)
                return method(self, *args, **kwargs)
            except OSError:
                raise VaultError("vault-storage-unsafe") from None
            finally:
                if descriptor is not None:
                    try:
                        fcntl.flock(descriptor, fcntl.LOCK_UN)
                    finally:
                        os.close(descriptor)

    return wrapper


class BrowserPasswordVault:
    """CRUD by origin over one encrypted file + owner key file."""

    def __init__(self, root: str) -> None:
        self.root = os.path.abspath(root)
        self.vault_path = os.path.join(self.root, "vault.json")
        self.key_path = os.path.join(self.root, "owner.key")
        self.lock_path = os.path.join(self.root, ".vault.lock")
        self._lock = _lock_for(self.root)

    def __repr__(self) -> str:  # never carry entries/secrets
        return f"BrowserPasswordVault(root={self.root!r})"

    # -- storage ---------------------------------------------------------
    def _owner_key(self, *, create: bool) -> bytes | None:
        raw = _read_private_file(self.key_path, KEY_BYTES)
        if raw is not None:
            if len(raw) != KEY_BYTES:
                raise VaultError("vault-key-invalid")
            return raw
        if not create:
            return None
        _ensure_private_dir(self.root)
        key = secrets.token_bytes(KEY_BYTES)
        # O_EXCL: two racing first-writes must not mint different keys.
        try:
            descriptor = os.open(
                self.key_path,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL
                | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
        except FileExistsError:
            # Another first-write won the O_EXCL race and may not have
            # written the key bytes yet; an empty/short read here is
            # "not ready", not "invalid key". Wait briefly, then let
            # create=False give the final verdict.
            for _ in range(100):
                try:
                    existing = self._owner_key(create=False)
                except VaultError:
                    existing = None
                if existing is not None:
                    return existing
                time.sleep(0.01)
            existing = self._owner_key(create=False)
            if existing is None:
                raise VaultError("vault-key-invalid") from None
            return existing
        try:
            os.fchmod(descriptor, 0o600)
            view = memoryview(key)
            while view:
                view = view[os.write(descriptor, view):]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        return key

    def _load_entries(self) -> list[dict]:
        raw = _read_private_file(self.vault_path, MAX_VAULT_BYTES)
        if raw is None:
            return []
        key = self._owner_key(create=False)
        if key is None:
            # Vault without its key: refuse, and never overwrite it.
            raise VaultError("vault-key-missing")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            raise VaultError("vault-corrupt") from None
        plaintext = _decrypt(key, payload)
        try:
            document = json.loads(plaintext.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            raise VaultError("vault-corrupt") from None
        entries = document.get("entries") if isinstance(document, dict) else None
        if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
            raise VaultError("vault-corrupt")
        seen_ids: set[str] = set()
        seen_credentials: set[tuple[str, str]] = set()
        for entry in entries:
            if not self._valid_stored_entry(entry):
                raise VaultError("vault-corrupt")
            credential = (entry["origin"], entry["username"])
            if entry["id"] in seen_ids or credential in seen_credentials:
                # Duplicates make reveal/delete/autofill pick an arbitrary
                # twin; a vault this code wrote can never contain them.
                raise VaultError("vault-corrupt")
            seen_ids.add(entry["id"])
            seen_credentials.add(credential)
        return entries

    @staticmethod
    def _valid_stored_entry(entry: object) -> bool:
        if not isinstance(entry, dict):
            return False
        if set(entry) not in (
            {"id", "origin", "username", "password", "createdAt", "updatedAt"},
            {"id", "origin", "username", "password", "label", "createdAt", "updatedAt"},
        ):
            return False
        if not isinstance(entry.get("id"), str) or not _ENTRY_ID_RE.fullmatch(entry["id"]):
            return False
        try:
            if canonical_origin(entry.get("origin")) != entry["origin"]:
                return False
        except VaultError:
            return False
        username = entry.get("username")
        password = entry.get("password")
        label = entry.get("label", "")
        return (
            isinstance(username, str)
            and 0 < len(username) <= MAX_USERNAME_CHARS
            and not _has_control(username)
            and isinstance(password, str)
            and 0 < len(password) <= MAX_PASSWORD_CHARS
            and isinstance(label, str)
            and len(label) <= MAX_LABEL_CHARS
            and not _has_control(label)
            and isinstance(entry.get("createdAt"), str)
            and isinstance(entry.get("updatedAt"), str)
        )

    def _store_entries(self, entries: list[dict]) -> None:
        _ensure_private_dir(self.root)
        key = self._owner_key(create=True)
        assert key is not None
        plaintext = json.dumps(
            {"entries": entries}, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        payload = _encrypt(key, plaintext)
        data = (
            json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n"
        ).encode()
        # The cap is on the file _load_entries will read back.  Checking
        # the plaintext instead let a save succeed with a base64 file
        # ~4/3 larger than the read cap -- a vault that could never be
        # opened again.  Refuse before replacing the readable old file.
        if len(data) > MAX_VAULT_BYTES:
            raise VaultError("vault-full")
        _atomic_write_private(self.vault_path, data)

    # -- CRUD ------------------------------------------------------------
    def status(self) -> dict:
        return {
            "schema": SCHEMA,
            "exists": os.path.lexists(self.vault_path),
            "keyExists": os.path.lexists(self.key_path),
            "masterPasswordRequired": False,
        }

    def list_entries(self, origin: object = None) -> list[dict]:
        with self._lock:
            return self._list_entries(origin)

    def _list_entries(self, origin: object = None) -> list[dict]:
        wanted = canonical_origin(origin) if origin is not None else None
        return [
            _metadata(entry)
            for entry in self._load_entries()
            if wanted is None or entry["origin"] == wanted
        ]

    @_mutation_locked
    def save(
        self,
        origin: object,
        username: object,
        password: object,
        label: object = "",
    ) -> dict:
        """Upsert by (origin, username); returns metadata only."""
        canonical = canonical_origin(origin)
        if (
            not isinstance(username, str) or not username.strip()
            or len(username) > MAX_USERNAME_CHARS or _has_control(username)
        ):
            raise VaultError("invalid-username")
        if not isinstance(password, str) or not password or len(password) > MAX_PASSWORD_CHARS:
            raise VaultError("invalid-password")
        if label is None:
            label = ""
        if not isinstance(label, str) or len(label) > MAX_LABEL_CHARS or _has_control(label):
            raise VaultError("invalid-label")
        entries = self._load_entries()
        now = _now()
        for entry in entries:
            if entry["origin"] == canonical and entry["username"] == username:
                entry["password"] = password
                entry["label"] = label
                entry["updatedAt"] = now
                self._store_entries(entries)
                return _metadata(entry)
        if len(entries) >= MAX_ENTRIES:
            raise VaultError("vault-full")
        entry = {
            "id": "cred-" + secrets.token_hex(8),
            "origin": canonical,
            "username": username,
            "password": password,
            "label": label,
            "createdAt": now,
            "updatedAt": now,
        }
        entries.append(entry)
        self._store_entries(entries)
        return _metadata(entry)

    def _find(self, entry_id: object) -> dict:
        if not isinstance(entry_id, str) or not _ENTRY_ID_RE.fullmatch(entry_id):
            raise VaultError("invalid-entry-id")
        for entry in self._load_entries():
            if entry["id"] == entry_id:
                return entry
        raise VaultError("entry-not-found")

    def reveal(self, entry_id: object) -> dict:
        """Explicit owner action: metadata + password for display/copy."""
        with self._lock:
            return self._reveal(entry_id)

    def _reveal(self, entry_id: object) -> dict:
        entry = self._find(entry_id)
        result = _metadata(entry)
        result["password"] = entry["password"]
        return result

    @_mutation_locked
    def delete(self, entry_id: object) -> dict:
        with self._lock:
            return self._delete(entry_id)

    def _delete(self, entry_id: object) -> dict:
        if not isinstance(entry_id, str) or not _ENTRY_ID_RE.fullmatch(entry_id):
            raise VaultError("invalid-entry-id")
        entries = self._load_entries()
        kept = [entry for entry in entries if entry["id"] != entry_id]
        if len(kept) == len(entries):
            raise VaultError("entry-not-found")
        self._store_entries(kept)
        return {"id": entry_id, "deleted": True}

    def credential_for_autofill(self, entry_id: object, tab_origin: object) -> tuple[str, str]:
        """(username, password) only when the tab origin matches exactly."""
        with self._lock:
            return self._credential_for_autofill(entry_id, tab_origin)

    def _credential_for_autofill(self, entry_id: object, tab_origin: object) -> tuple[str, str]:
        entry = self._find(entry_id)
        if origin_of_url(tab_origin) != entry["origin"]:
            raise VaultError("autofill-origin-mismatch")
        return entry["username"], entry["password"]


def build_autofill_script(username: str, password: str) -> str:
    """JS that fills (never submits) the visible login form.

    Credentials are JSON-encoded literals, so quotes/backslashes in a
    password cannot break out of the string.  Returns ``"filled"`` or
    ``"no-form"``; the caller must have verified the tab origin first and
    must not log the script (it contains the secret by construction).

    A form on the right origin can still *submit* elsewhere (or via an
    explicit GET, leaking the password into the URL), so the form's
    action origin and explicit method are checked before filling.
    """
    encoded_user = json.dumps(username, ensure_ascii=False)
    encoded_pass = json.dumps(password, ensure_ascii=False)
    # el.type is normalized by the DOM (attribute case cannot hide the
    # field), autocomplete=current-password wins over a signup
    # new-password field, and the username field is matched by
    # autocomplete first so a search box in the same form is not filled.
    return (
        "(()=>{"
        f"const u={encoded_user},p={encoded_pass};"
        "const vis=el=>!!el&&el.getClientRects().length>0&&!el.disabled&&!el.readOnly;"
        "const ac=el=>(el.autocomplete||'').toLowerCase().split(/\\s+/);"
        "const inputs=[...document.querySelectorAll('input')].filter(vis);"
        "const pws=inputs.filter(el=>el.type==='password');"
        "const pw=pws.find(el=>ac(el).includes('current-password'))"
        "||pws.find(el=>!ac(el).includes('new-password'))||pws[0];"
        "if(!pw)return 'no-form';"
        "if(pw.form){const m=(pw.form.getAttribute('method')||'').toLowerCase();"
        "if(m==='get')return 'no-form';"
        "try{if(new URL(pw.form.action||location.href,location.href).origin"
        "!==location.origin)return 'no-form';}catch(e){return 'no-form';}}"
        "const scope=pw.form||document;"
        "const fields=[...scope.querySelectorAll('input')].filter(vis);"
        "const user=fields.find(el=>ac(el).includes('username'))"
        "||fields.find(el=>['email','text','tel'].includes(el.type)"
        "&&!ac(el).includes('one-time-code'));"
        "const set=(el,val)=>{const d=Object.getOwnPropertyDescriptor("
        "Object.getPrototypeOf(el),'value');"
        "if(d&&d.set)d.set.call(el,val);else el.value=val;"
        "el.dispatchEvent(new Event('input',{bubbles:true}));"
        "el.dispatchEvent(new Event('change',{bubbles:true}));};"
        "if(user)set(user,u);"
        "set(pw,p);pw.focus();"
        "return 'filled';})()"
    )
