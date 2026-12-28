#!/usr/bin/env python3
"""Which AI answers on the Owner USB, and one question to it.

A key pasted on this stick comes first (owner_brain). Without one, the AI the
owner turned on in the Forge app answers through the relay, with the
credential this computer already uses for the Forge link. Nothing the owner
said goes to the relay before it reports that an AI is on.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
import urllib.request
from urllib.parse import urlsplit

import owner_brain
from owner_brain import BrainError

DEVICE = "ordax/forge/device.json"
AGREED = "ordax/credentials/ask-voice.json"
ON_SECONDS = 600
OFF_SECONDS = 60
STATUS_TIMEOUT = 6


def _device(state_root: str | os.PathLike) -> dict | None:
    """The Forge pairing of this computer, written by "Acesso remoto"."""
    try:
        device = json.loads((Path(state_root) / DEVICE).read_text(encoding="utf-8"))
        relay, key = device["relayUrl"].rstrip("/"), device["key"]
        target = urlsplit(relay)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if target.scheme != "https" or not target.hostname or "@" in target.netloc or target.query or target.fragment \
            or not isinstance(key, str) or not key or not key.isascii() or not key.isprintable():
        return None
    return {"relay": relay, "key": key}


def _label(value: object, fallback: str) -> str:
    return value.strip()[:60] if isinstance(value, str) and value.strip() and value.isprintable() else fallback


class Forge:
    """What the relay last said about the owner's AI, kept for a short while."""

    def __init__(self, opener=None, clock=time.monotonic) -> None:
        self.opener = opener
        self.clock = clock
        self.lock = threading.Lock()
        self.known: tuple | None = None
        self.supported = True

    def forget(self) -> None:
        with self.lock:
            self.known = None

    def choice(self, state_root: str | os.PathLike) -> dict | None:
        device = _device(state_root)
        if device is None:
            return None
        with self.lock:
            if self.known and self.known[0] == device and self.clock() < self.known[1]:
                return self.known[2]
            found = self._ask(device)
            self.known = (device, self.clock() + (ON_SECONDS if found else OFF_SECONDS), found)
            return found

    def _ask(self, device: dict) -> dict | None:
        request = urllib.request.Request(f"{device['relay']}/v1/ia", headers={
            "Authorization": f"Bearer {device['key']}", "User-Agent": "ordax-ask/1"})
        try:
            status = owner_brain.exchange(request, lambda answer: answer, self.opener, STATUS_TIMEOUT)
            self.supported = True
        except BrainError as exc:
            if exc.status == 404:  # a relay from before this feature
                self.supported = False
                return None
            raise _from_forge(exc) from None
        if not isinstance(status, dict) or status.get("ligada") is not True:
            return None
        name = _label(status.get("nome"), "IA")
        return {"url": f"{device['relay']}/v1/chat/completions", "model": "forge", "key": device["key"], "forge": name,
                "shown": _label(status.get("modelo"), ""), "voice": status.get("voz") is True}


def _from_forge(exc: BrainError) -> BrainError:
    reason = {401: "forge-refused", 403: "forge-refused", 404: "forge-off"}.get(exc.status)
    return BrainError(reason) if reason else exc


class Assistant:
    """The owner's choice at this moment, for text and for voice."""

    def __init__(self, forge: Forge | None = None) -> None:
        self.forge = forge or Forge()

    def choose(self, state_root: str | os.PathLike) -> dict | None:
        config = owner_brain.load(state_root)
        if config is not None:
            return config
        try:
            return self.forge.choice(state_root)
        except BrainError as exc:
            if str(exc) == "forge-refused":
                raise
            return None  # out of reach and never seen on: the same as having none

    def use(self, state_root: str | os.PathLike, work) -> str | None:
        """work(choice) is one request to the chosen AI; None when there is none."""
        choice = self.choose(state_root)
        if choice is None:
            return None
        try:
            return work(choice)
        except BrainError as exc:
            if "forge" not in choice:
                raise
            if exc.status == 404:  # turned off on the PC since the last look
                self.forge.forget()
            raise _from_forge(exc) from None

    def answer(self, state_root: str | os.PathLike, payload: dict) -> str | None:
        return self.use(state_root, lambda choice: owner_brain.answer(choice, payload, self.forge.opener))

    def describe(self, state_root: str | os.PathLike) -> dict:
        """What the owner may see: never a key, nor the relay's address."""
        own = owner_brain.describe(state_root)
        if own["state"] != "off":
            return own
        try:
            choice = self.forge.choice(state_root)
        except BrainError:
            choice = None
        return {"state": "forge", "name": choice["forge"], "model": choice["shown"]} if choice else own

    def check_forge(self, state_root: str | os.PathLike) -> dict:
        """The owner says it is on in the PC: look again and ask one tiny question."""
        if _device(state_root) is None:
            raise BrainError("forge-unpaired")
        self.forge.forget()
        choice = self.forge.choice(state_root)
        if choice is None:
            raise BrainError("forge-off" if self.forge.supported else "forge-old")
        try:
            owner_brain.answer(choice, owner_brain.TEST, self.forge.opener)
        except BrainError as exc:
            raise _from_forge(exc) from None
        return {"state": "forge", "name": choice["forge"], "model": choice["shown"],
                "pasted": owner_brain.describe(state_root)["state"] != "off"}


def provider(choice: dict) -> str:
    """Who receives the voice; another one must be agreed to again."""
    return f"forge:{choice['forge']}" if "forge" in choice else choice["url"]


def agreed(state_root: str | os.PathLike, choice: dict) -> bool:
    try:
        return json.loads((Path(state_root) / AGREED).read_text(encoding="utf-8")) == {"provider": provider(choice)}
    except (OSError, ValueError):
        return False


def agree(state_root: str | os.PathLike, choice: dict) -> None:
    owner_brain.write_private(Path(state_root) / AGREED, {"provider": provider(choice)})
