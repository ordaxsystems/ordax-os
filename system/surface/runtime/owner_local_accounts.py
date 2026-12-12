#!/usr/bin/env python3
"""Owner-direct local multi-user accounts: no cloud account, ever.

Several people can share one OrdaX machine, each with a local account
(display name + PIN) kept in a single JSON state file on the machine
itself.  Nothing here talks to a network, an account service or a
catalog: creating, listing, switching and removing accounts are purely
local operations the host can wire to endpoints later.

Rules (essential only, no product bureaucracy):

* The **first** account created is the principal owner (``role:
  "principal"``) and becomes the active account.  The principal owner is
  protected: it can never be removed through this module, not even with
  its own PIN, so the machine can never be left ownerless by accident.
* Creating further accounts requires the principal owner's PIN;
  removing an account requires that account's PIN or the principal
  owner's PIN; switching the active account requires the target
  account's PIN.  Removing the active account falls back to the
  principal owner as active.
* PINs are never stored.  Each account stores only a scrypt verifier
  (random 32-byte salt, same parameters as the host's local-session
  credential: n=2**15, r=8, p=1, dklen=32) and verification uses
  ``hmac.compare_digest``.  A PIN is a local switch gate, not
  encryption: it does not protect data at rest from someone who can
  already read the state file, which is why the file is ``0600``.
* The state file is written atomically (temp file in the same
  directory created ``O_EXCL`` with mode ``0600``, fsync, ``os.replace``,
  directory fsync) under an advisory ``flock`` on a sibling lock file,
  so concurrent host calls cannot lose each other's updates.  A corrupt
  or schema-invalid state file is reported (``state_corrupt``) and
  **never** silently overwritten -- wiping it would wipe the principal
  owner.

Failures raise :class:`OwnerLocalAccountError` with a named ``reason``
and an HTTP-mappable ``status``, mirroring ``owner_local_apps``.  Public
account dicts never contain the salt or verifier.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import time
import unicodedata

__all__ = [
    "MAX_ACCOUNTS",
    "PIN_MAX_CHARS",
    "PIN_MIN_CHARS",
    "SCHEMA",
    "OwnerLocalAccountError",
    "create_account",
    "list_accounts",
    "remove_account",
    "switch_account",
    "verify_account_pin",
]

SCHEMA = "ordax.owner-local-accounts/1"

PIN_MIN_CHARS = 4
PIN_MAX_CHARS = 128
DISPLAY_NAME_MAX_CHARS = 64
MAX_ACCOUNTS = 64
MAX_STATE_BYTES = 1024 * 1024

# Same scrypt parameters as native_host_server's local-session credential.
_SCRYPT_N = 1 << 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_MAXMEM = 64 * 1024 * 1024
_SALT_BYTES = 32

_ROLE_PRINCIPAL = "principal"
_ROLE_MEMBER = "member"
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class OwnerLocalAccountError(ValueError):
    """Named, HTTP-mappable failure (same shape as owner_local_apps)."""

    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------


def _validate_display_name(value: object) -> str:
    if not isinstance(value, str):
        raise OwnerLocalAccountError("invalid_display_name")
    name = " ".join(value.split())
    if not name or len(name) > DISPLAY_NAME_MAX_CHARS or "\x00" in name:
        raise OwnerLocalAccountError("invalid_display_name")
    return name


def _validate_pin(value: object) -> str:
    if (
        not isinstance(value, str)
        or not PIN_MIN_CHARS <= len(value) <= PIN_MAX_CHARS
        or "\x00" in value
        or not value.strip()
    ):
        raise OwnerLocalAccountError("invalid_pin_format")
    return value


def _slugify(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")[:48].strip("-")
    return slug or "conta"


def _unique_account_id(name: str, taken: set[str]) -> str:
    base = _slugify(name)
    candidate = base
    suffix = 2
    while candidate in taken:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


# --------------------------------------------------------------------------
# PIN verifier (scrypt)
# --------------------------------------------------------------------------


def _derive(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        pin.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
        dklen=_SCRYPT_DKLEN,
    )


def _new_pin_record(pin: str) -> dict:
    salt = secrets.token_bytes(_SALT_BYTES)
    return {
        "kdf": "scrypt",
        "n": _SCRYPT_N,
        "r": _SCRYPT_R,
        "p": _SCRYPT_P,
        "saltHex": salt.hex(),
        "verifierHex": _derive(pin, salt).hex(),
    }


def _pin_matches(account: dict, pin: object) -> bool:
    if not isinstance(pin, str) or not pin or "\x00" in pin:
        return False
    record = account["pin"]
    actual = _derive(pin, bytes.fromhex(record["saltHex"]))
    return hmac.compare_digest(actual, bytes.fromhex(record["verifierHex"]))

# PIN guessing backoff: 5 failures -> 30s, doubling to 5min. In-memory
# only; correct PIN always works after the wait, owner is never locked out
# permanently.
_PIN_FAILURES: dict = {}
_PIN_LOCK = threading.Lock()


def _pin_gate(key) -> None:
    with _PIN_LOCK:
        entry = _PIN_FAILURES.get(key)
        if entry and entry[1] > time.monotonic():
            raise OwnerLocalAccountError("pin_rate_limited", 429)


def _pin_failed(key) -> None:
    with _PIN_LOCK:
        count, _until = _PIN_FAILURES.get(key, (0, 0.0))
        count += 1
        wait = 0.0 if count < 5 else min(30 * 2 ** (count - 5), 300)
        _PIN_FAILURES[key] = (count, time.monotonic() + wait)


def _pin_ok(key) -> None:
    with _PIN_LOCK:
        _PIN_FAILURES.pop(key, None)


def _check_pin(path, account, pin) -> bool:
    key = (str(path), account.get("id"))
    _pin_gate(key)
    if _pin_matches(account, pin):
        _pin_ok(key)
        return True
    _pin_failed(key)
    return False


def _check_pin_any(path, accounts, pin) -> bool:
    """Match ``pin`` against any of ``accounts`` counting failures once.

    Checking accounts sequentially with :func:`_check_pin` records a
    failure against every account checked before the matching one, so
    removing a member with the principal's PIN (the documented path)
    rate-limited the member.  Here a match clears only its own key and
    a miss counts against each distinct account exactly once.
    """
    keys = []
    for account in accounts:
        if account is None:
            continue
        key = (str(path), account.get("id"))
        if key not in keys:
            keys.append(key)
    for key in keys:
        _pin_gate(key)
    for account in accounts:
        if account is not None and _pin_matches(account, pin):
            _pin_ok((str(path), account.get("id")))
            return True
    for key in keys:
        _pin_failed(key)
    return False


# --------------------------------------------------------------------------
# State load / store (0600, atomic, locked)
# --------------------------------------------------------------------------


def _empty_state() -> dict:
    return {"schema": SCHEMA, "activeAccountId": None, "accounts": []}


def _valid_pin_record(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"kdf", "n", "r", "p", "saltHex", "verifierHex"}
        and value.get("kdf") == "scrypt"
        and value.get("n") == _SCRYPT_N
        and value.get("r") == _SCRYPT_R
        and value.get("p") == _SCRYPT_P
        and isinstance(value.get("saltHex"), str)
        and _HEX64_RE.fullmatch(value["saltHex"]) is not None
        and isinstance(value.get("verifierHex"), str)
        and _HEX64_RE.fullmatch(value["verifierHex"]) is not None
    )


def _validate_state(value: object) -> dict:
    def corrupt() -> OwnerLocalAccountError:
        return OwnerLocalAccountError("state_corrupt", 500)

    if not isinstance(value, dict) or set(value) != {
        "schema",
        "activeAccountId",
        "accounts",
    }:
        raise corrupt()
    if value.get("schema") != SCHEMA or not isinstance(value.get("accounts"), list):
        raise corrupt()
    accounts = value["accounts"]
    if len(accounts) > MAX_ACCOUNTS:
        raise corrupt()
    seen: set[str] = set()
    principals = 0
    for account in accounts:
        if not isinstance(account, dict) or set(account) != {
            "id",
            "displayName",
            "role",
            "createdAt",
            "pin",
        }:
            raise corrupt()
        if (
            not isinstance(account["id"], str)
            or _ID_RE.fullmatch(account["id"]) is None
            or account["id"] in seen
            or not isinstance(account["displayName"], str)
            or not account["displayName"]
            or len(account["displayName"]) > DISPLAY_NAME_MAX_CHARS
            or account["role"] not in (_ROLE_PRINCIPAL, _ROLE_MEMBER)
            or not isinstance(account["createdAt"], str)
            or not account["createdAt"]
            or not _valid_pin_record(account["pin"])
        ):
            raise corrupt()
        seen.add(account["id"])
        principals += account["role"] == _ROLE_PRINCIPAL
    active = value["activeAccountId"]
    if accounts:
        if principals != 1 or active not in seen:
            raise corrupt()
    elif active is not None:
        raise corrupt()
    return value


def _load_state(path: Path) -> dict:
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_CLOEXEC", 0),
        )
    except FileNotFoundError:
        return _empty_state()
    except OSError as exc:
        raise OwnerLocalAccountError("state_unreadable", 500) from exc
    try:
        with os.fdopen(descriptor, "rb") as handle:
            metadata = os.fstat(handle.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_STATE_BYTES:
                raise OwnerLocalAccountError("state_corrupt", 500)
            raw = handle.read(MAX_STATE_BYTES + 1)
    except OwnerLocalAccountError:
        raise
    except OSError as exc:
        raise OwnerLocalAccountError("state_unreadable", 500) from exc
    if len(raw) > MAX_STATE_BYTES:
        raise OwnerLocalAccountError("state_corrupt", 500)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise OwnerLocalAccountError("state_corrupt", 500) from exc
    return _validate_state(payload)


def _store_state(path: Path, state: dict) -> None:
    _validate_state(state)
    directory = path.parent
    try:
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    except OSError as exc:
        raise OwnerLocalAccountError("state_unwritable", 500) from exc
    raw = (
        json.dumps(state, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        + "\n"
    ).encode("utf-8")
    temporary = directory / f".{path.name}.tmp.{os.getpid()}.{secrets.token_hex(6)}"
    try:
        descriptor = os.open(
            temporary,
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
            0o600,
        )
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
    except OSError as exc:
        raise OwnerLocalAccountError("state_unwritable", 500) from exc
    try:
        directory_fd = os.open(
            directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        )
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


@contextmanager
def _locked(path: Path):
    """Serialize read-modify-write cycles across host processes."""
    try:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        descriptor = os.open(
            path.with_name(path.name + ".lock"),
            os.O_WRONLY | os.O_CREAT | getattr(os, "O_CLOEXEC", 0),
            0o600,
        )
    except OSError as exc:
        raise OwnerLocalAccountError("state_unwritable", 500) from exc
    try:
        os.fchmod(descriptor, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)  # closing releases the flock


def _state_path(value: object) -> Path:
    if isinstance(value, (str, os.PathLike)) and str(value):
        return Path(value)
    raise OwnerLocalAccountError("invalid_state_path")


# --------------------------------------------------------------------------
# Public views / lookups
# --------------------------------------------------------------------------


def _public(account: dict, active_id: str | None) -> dict:
    return {
        "id": account["id"],
        "displayName": account["displayName"],
        "role": account["role"],
        "isPrincipal": account["role"] == _ROLE_PRINCIPAL,
        "isActive": account["id"] == active_id,
        "createdAt": account["createdAt"],
    }


def _principal(state: dict) -> dict | None:
    for account in state["accounts"]:
        if account["role"] == _ROLE_PRINCIPAL:
            return account
    return None


def _find(state: dict, account_id: object) -> dict:
    if isinstance(account_id, str):
        for account in state["accounts"]:
            if account["id"] == account_id:
                return account
    raise OwnerLocalAccountError("account_not_found", 404)


# --------------------------------------------------------------------------
# Operations: criar / listar / trocar / remover
# --------------------------------------------------------------------------


def create_account(
    state_path,
    display_name,
    pin,
    *,
    principal_pin=None,
) -> dict:
    """Create a local account; the first one is the protected principal.

    Creating any account after the first requires ``principal_pin`` to
    match the principal owner's PIN.  Returns the public account dict.
    """
    path = _state_path(state_path)
    name = _validate_display_name(display_name)
    pin = _validate_pin(pin)
    with _locked(path):
        state = _load_state(path)
        if len(state["accounts"]) >= MAX_ACCOUNTS:
            raise OwnerLocalAccountError("too_many_accounts", 409)
        principal = _principal(state)
        if principal is not None and not _check_pin(path, principal, principal_pin):
            raise OwnerLocalAccountError("principal_pin_required", 403)
        account = {
            "id": _unique_account_id(
                name, {entry["id"] for entry in state["accounts"]}
            ),
            "displayName": name,
            "role": _ROLE_PRINCIPAL if principal is None else _ROLE_MEMBER,
            "createdAt": datetime.now(timezone.utc).isoformat(),
            "pin": _new_pin_record(pin),
        }
        state["accounts"].append(account)
        if principal is None:
            state["activeAccountId"] = account["id"]
        _store_state(path, state)
        return _public(account, state["activeAccountId"])


def list_accounts(state_path) -> dict:
    """List local accounts (public view only, no PIN material)."""
    path = _state_path(state_path)
    state = _load_state(path)
    return {
        "accounts": [
            _public(account, state["activeAccountId"])
            for account in state["accounts"]
        ],
        "activeAccountId": state["activeAccountId"],
    }


def switch_account(state_path, account_id, pin) -> dict:
    """Make ``account_id`` the active account; requires its PIN."""
    path = _state_path(state_path)
    with _locked(path):
        state = _load_state(path)
        account = _find(state, account_id)
        if not _check_pin(path, account, pin):
            raise OwnerLocalAccountError("invalid_pin", 401)
        state["activeAccountId"] = account["id"]
        _store_state(path, state)
        return _public(account, state["activeAccountId"])


def remove_account(state_path, account_id, pin) -> dict:
    """Remove a member account; the principal owner can never be removed.

    ``pin`` must match the removed account's PIN or the principal
    owner's PIN.  Removing the active account makes the principal owner
    active again.  Returns the removed account's public dict.
    """
    path = _state_path(state_path)
    with _locked(path):
        state = _load_state(path)
        account = _find(state, account_id)
        if account["role"] == _ROLE_PRINCIPAL:
            raise OwnerLocalAccountError("principal_protected", 403)
        principal = _principal(state)
        if not _check_pin_any(path, [account, principal], pin):
            raise OwnerLocalAccountError("invalid_pin", 401)
        removed = _public(account, state["activeAccountId"])
        state["accounts"] = [
            entry for entry in state["accounts"] if entry["id"] != account["id"]
        ]
        if state["activeAccountId"] == account["id"]:
            state["activeAccountId"] = principal["id"] if principal else None
        _store_state(path, state)
        return removed


def verify_account_pin(state_path, account_id, pin) -> bool:
    """Return True when ``pin`` matches the account's stored verifier."""
    path = _state_path(state_path)
    state = _load_state(path)
    try:
        account = _find(state, account_id)
    except OwnerLocalAccountError:
        return False
    return _check_pin(path, account, pin)
