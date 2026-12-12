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
from datetime import datetime, timezone
from urllib.parse import urlsplit

__all__ = [
    "SCHEMA",
    "VaultError",
    "BrowserPasswordVault",
    "canonical_origin",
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


def canonical_origin(value: object) -> str:
    """Canonical ``scheme://host[:port]`` for http/https, or VaultError.

    Paths, queries, fragments and userinfo are not part of an origin; a
    bare ``/`` path is tolerated and dropped, anything else is rejected so
    an entry can never be scoped wider or narrower than the owner typed.
    """
    if not isinstance(value, str) or not value or len(value) > 2048:
        raise VaultError("invalid-origin")
    if "\\" in value or any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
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
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise VaultError("invalid-origin")
    if "%" in parsed.netloc:
        raise VaultError("invalid-origin")
    try:
        host = parsed.hostname.encode("idna").decode("ascii").rstrip(".").lower()
    except (UnicodeError, ValueError):
        raise VaultError("invalid-origin") from None
    if not host:
        raise VaultError("invalid-origin")
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    default_port = 443 if scheme == "https" else 80
    if port is None or port == default_port:
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure_private_dir(path: str) -> None:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        os.makedirs(path, mode=0o700)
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


class BrowserPasswordVault:
    """CRUD by origin over one encrypted file + owner key file."""

    def __init__(self, root: str) -> None:
        self.root = os.path.abspath(root)
        self.vault_path = os.path.join(self.root, "vault.json")
        self.key_path = os.path.join(self.root, "owner.key")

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
            return self._owner_key(create=False)
        try:
            os.fchmod(descriptor, 0o600)
            os.write(descriptor, key)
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
        for entry in entries:
            if not self._valid_stored_entry(entry):
                raise VaultError("vault-corrupt")
        return entries

    @staticmethod
    def _valid_stored_entry(entry: object) -> bool:
        if not isinstance(entry, dict):
            return False
        if not isinstance(entry.get("id"), str) or not _ENTRY_ID_RE.fullmatch(entry["id"]):
            return False
        try:
            if canonical_origin(entry.get("origin")) != entry["origin"]:
                return False
        except VaultError:
            return False
        return (
            isinstance(entry.get("username"), str)
            and isinstance(entry.get("password"), str)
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
        if len(plaintext) > MAX_VAULT_BYTES:
            raise VaultError("vault-full")
        payload = _encrypt(key, plaintext)
        _atomic_write_private(
            self.vault_path,
            (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode(),
        )

    # -- CRUD ------------------------------------------------------------
    def status(self) -> dict:
        return {
            "schema": SCHEMA,
            "exists": os.path.lexists(self.vault_path),
            "keyExists": os.path.lexists(self.key_path),
            "masterPasswordRequired": False,
        }

    def list_entries(self, origin: object = None) -> list[dict]:
        wanted = canonical_origin(origin) if origin is not None else None
        return [
            _metadata(entry)
            for entry in self._load_entries()
            if wanted is None or entry["origin"] == wanted
        ]

    def save(
        self,
        origin: object,
        username: object,
        password: object,
        label: object = "",
    ) -> dict:
        """Upsert by (origin, username); returns metadata only."""
        canonical = canonical_origin(origin)
        if not isinstance(username, str) or not username or len(username) > MAX_USERNAME_CHARS:
            raise VaultError("invalid-username")
        if not isinstance(password, str) or not password or len(password) > MAX_PASSWORD_CHARS:
            raise VaultError("invalid-password")
        if label is None:
            label = ""
        if not isinstance(label, str) or len(label) > MAX_LABEL_CHARS:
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
        entry = self._find(entry_id)
        result = _metadata(entry)
        result["password"] = entry["password"]
        return result

    def delete(self, entry_id: object) -> dict:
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
        entry = self._find(entry_id)
        if canonical_origin(tab_origin) != entry["origin"]:
            raise VaultError("autofill-origin-mismatch")
        return entry["username"], entry["password"]


def build_autofill_script(username: str, password: str) -> str:
    """JS that fills (never submits) the visible login form.

    Credentials are JSON-encoded literals, so quotes/backslashes in a
    password cannot break out of the string.  Returns ``"filled"`` or
    ``"no-form"``; the caller must have verified the tab origin first and
    must not log the script (it contains the secret by construction).
    """
    encoded_user = json.dumps(username, ensure_ascii=False)
    encoded_pass = json.dumps(password, ensure_ascii=False)
    return (
        "(()=>{"
        f"const u={encoded_user},p={encoded_pass};"
        "const vis=el=>!!el&&el.getClientRects().length>0&&!el.disabled&&!el.readOnly;"
        "const pw=[...document.querySelectorAll('input[type=\"password\"]')].filter(vis)[0];"
        "if(!pw)return 'no-form';"
        "const scope=pw.form||document;"
        "const user=[...scope.querySelectorAll('input')].filter(el=>vis(el)&&"
        "(el.autocomplete==='username'||el.type==='email'||el.type==='text'))[0];"
        "const set=(el,val)=>{const d=Object.getOwnPropertyDescriptor("
        "Object.getPrototypeOf(el),'value');"
        "if(d&&d.set)d.set.call(el,val);else el.value=val;"
        "el.dispatchEvent(new Event('input',{bubbles:true}));"
        "el.dispatchEvent(new Event('change',{bubbles:true}));};"
        "if(user)set(user,u);"
        "set(pw,p);pw.focus();"
        "return 'filled';})()"
    )
