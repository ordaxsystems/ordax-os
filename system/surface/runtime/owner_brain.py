#!/usr/bin/env python3
"""The AI the owner chose for "Peça ao OrdaX", on the Owner USB only.

One file on the stick names the service: {"url", "model", "key"}, 0600, where
url is any https chat completions address (the format OpenAI made common).
Without that file nothing is ever sent. The owner types the key once, in the
form of the home screen; after that it never leaves this process again, not
even back to the Surface.
"""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import secrets
import stat
import urllib.error
import urllib.request
from urllib.parse import urlsplit

PATH = "/__ordax/native/dev-ask"
SETUP_PATH = "/__ordax/native/dev-ask-setup"
CONFIG = "ordax/credentials/ask-brain.json"
MAX_BODY = 32 * 1024
MAX_HISTORY = 3
MAX_ANSWER = 256 * 1024
MAX_TOKENS = 1500  # thinking models spend part of it before the short answer
TIMEOUT_SECONDS = 20
MAX_LENGTH = {"url": 500, "model": 200, "key": 500}
TEST = {"system": "Responda só com a palavra ok.", "history": [], "user": "ok?"}
REASONS = {400: "misconfigured", 401: "refused", 402: "credit", 403: "refused", 404: "misconfigured",
           422: "misconfigured", 429: "limit"}


class BrainError(Exception):
    """str(error) is one word for the Surface to explain. Never the answer or the key."""

    def __init__(self, reason: str, retry_after: int | None = None, url: str | None = None) -> None:
        super().__init__(reason)
        self.retry_after = retry_after
        self.url = url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the key to another address."""

    def redirect_request(self, *_args):
        return None


_open = urllib.request.build_opener(_NoRedirect).open


def checked(config: object) -> dict:
    if not isinstance(config, dict) or set(config) != set(MAX_LENGTH) \
            or not all(isinstance(value, str) and value.strip() == value != "" and value.isprintable()
                       and len(value) <= MAX_LENGTH[name] for name, value in config.items()) \
            or not config["key"].isascii():
        raise ValueError("exactly url, model and key are needed")
    target = urlsplit(config["url"])
    if target.scheme != "https" or not target.hostname or target.username or target.password \
            or target.query or target.fragment:
        raise ValueError("url must be a plain https address")
    return config


def load(state_root: str | os.PathLike) -> dict | None:
    """The owner's choice, or None while there is none."""
    path = Path(state_root) / CONFIG
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, encoding="utf-8") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ValueError("ask-brain.json must be a private file (chmod 600)")
        config = json.loads(handle.read(8192))
    voice = config.pop("voice", False) if isinstance(config, dict) else False
    config = checked(config)
    return {**config, "voice": True} if voice is True else config


def describe(state_root: str | os.PathLike) -> dict:
    """What the owner may see: everything but the key."""
    try:
        config = load(state_root)
    except (OSError, ValueError):
        return {"state": "broken"}
    return {"state": "off"} if config is None else {"state": "on", "url": config["url"], "model": config["model"]}


def _sync(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def save(state_root: str | os.PathLike, config: object, opener=_open) -> None:
    """Keep the choice only after that AI has answered with it."""
    config = checked(config)
    answer(config, TEST, opener)
    _store(state_root, config)


def allow_voice(state_root: str | os.PathLike) -> None:
    """The owner agreed to send recordings to this AI; another one asks again."""
    config = load(state_root)
    if config is not None and not config.get("voice"):
        _store(state_root, {**config, "voice": True})


def _store(state_root: str | os.PathLike, config: dict) -> None:
    path = Path(state_root) / CONFIG
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    temporary = path.with_name(f".ask-brain-{secrets.token_hex(6)}.tmp")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(config, handle)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    _sync(path.parent)


def forget(state_root: str | os.PathLike) -> None:
    path = Path(state_root) / CONFIG
    if path.is_symlink() or path.exists():
        path.unlink()
        _sync(path.parent)


def _texts(value: object, names: set) -> bool:
    return isinstance(value, dict) and set(value) == names \
        and all(isinstance(text, str) and text.strip() for text in value.values())


def valid(payload: object) -> bool:
    if not isinstance(payload, dict):
        return False
    history = payload.get("history")
    return isinstance(history, list) and len(history) <= MAX_HISTORY \
        and all(_texts(turn, {"user", "assistant"}) for turn in history) \
        and _texts({name: value for name, value in payload.items() if name != "history"}, {"system", "user"})


def exchange(request: urllib.request.Request, read, opener=None) -> str:
    """Send the request and return the text that `read` finds in the JSON answer."""
    try:
        with (opener or _open)(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_ANSWER + 1)
        if len(raw) > MAX_ANSWER:
            raise ValueError("answer is too large")
        text = read(json.loads(raw))
        if not isinstance(text, str):
            raise ValueError("answer has no text")
        return text
    except urllib.error.HTTPError as exc:
        wait = (exc.headers.get("Retry-After") or "").strip()
        exc.close()
        raise BrainError(REASONS.get(exc.code, "unavailable"),
                         int(wait) if exc.code == 429 and wait.isascii() and wait.isdecimal() and len(wait) < 8 else None) from None
    except (OSError, ValueError, KeyError, IndexError, TypeError, http.client.HTTPException):
        raise BrainError("unavailable") from None


def answer(config: dict, payload: dict, opener=_open) -> str:
    messages = [("system", payload["system"])]
    for turn in payload["history"]:
        messages += [("user", turn["user"]), ("assistant", turn["assistant"])]
    messages.append(("user", payload["user"]))
    request = urllib.request.Request(
        config["url"], method="POST",
        data=json.dumps({
            "model": config["model"], "stream": False, "max_completion_tokens": MAX_TOKENS,
            "messages": [{"role": role, "content": text} for role, text in messages],
        }).encode("utf-8"),
        headers={"Authorization": f"Bearer {config['key']}", "Content-Type": "application/json",
                 "User-Agent": "ordax-ask/1"})
    text = exchange(request, lambda reply: reply["choices"][0]["message"]["content"], opener)
    if not text.strip():
        raise BrainError("unavailable")
    return text
