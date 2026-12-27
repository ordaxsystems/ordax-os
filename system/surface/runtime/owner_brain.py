#!/usr/bin/env python3
"""The AI the owner chose for "Peça ao OrdaX", on the Owner USB only.

One file on the stick names the service: {"url", "model", "key"}, 0600, where
url is any https chat completions address (the format OpenAI made common).
Without that file nothing is ever sent. The key stays in this process: the
Surface only hands over texts and gets one text back.
"""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import stat
import urllib.error
import urllib.request
from urllib.parse import urlsplit

PATH = "/__ordax/native/dev-ask"
CONFIG = "ordax/credentials/ask-brain.json"
MAX_BODY = 32 * 1024
MAX_HISTORY = 3
MAX_ANSWER = 256 * 1024
MAX_TOKENS = 1500  # thinking models spend part of it before the short answer
TIMEOUT_SECONDS = 20


class BrainError(Exception):
    """str(error) is one of: refused, limit, unavailable. Never the answer or the key."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the key to another address."""

    def redirect_request(self, *_args):
        return None


_open = urllib.request.build_opener(_NoRedirect).open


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
    if not isinstance(config, dict) or set(config) != {"url", "model", "key"} \
            or not all(isinstance(value, str) and value.strip() == value != "" for value in config.values()) \
            or not (config["key"].isascii() and config["key"].isprintable()):
        raise ValueError("ask-brain.json needs exactly url, model and key")
    target = urlsplit(config["url"])
    if target.scheme != "https" or not target.hostname or target.username or target.password:
        raise ValueError("ask-brain.json url must be https")
    return config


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
    try:
        with opener(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_ANSWER + 1)
        if len(raw) > MAX_ANSWER:
            raise ValueError("answer is too large")
        text = json.loads(raw)["choices"][0]["message"]["content"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("answer is empty")
        return text
    except urllib.error.HTTPError as exc:
        exc.close()
        raise BrainError({401: "refused", 403: "refused", 402: "limit", 429: "limit"}.get(exc.code, "unavailable")) from None
    except (OSError, ValueError, KeyError, IndexError, TypeError, http.client.HTTPException):
        raise BrainError("unavailable") from None
