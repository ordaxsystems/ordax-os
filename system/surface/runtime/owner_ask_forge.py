#!/usr/bin/env python3
""""Peça ao OrdaX" answered by the owner's own AI (ChatGPT, Muse, Claude), through the Forge.

The owner may prefer it to the AI of the API key. The request goes to the
owner's Forge server with the credential this computer already uses for the
Forge link; the AI answers there, in minutes, and the answer comes back as
text. Text only: nothing here turns it into an action of this computer. The
key never leaves this process, and the requests are never logged.

An order may also name another device of the owner ("no notebook, abre…"): the
server hands it over and the answer says what that device did. The orders that
arrive here from the others come through owner_ask_remote.
"""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import threading
import time
import urllib.error
import urllib.request

import owner_ai
import owner_ask_remote
import owner_brain

PATH = "/__ordax/native/dev-ask-forge"
FILE = "ordax/credentials/ask-forge.json"
AGENT = "ordax-forge-link/1"  # the server's front door refuses Python's own name
TIMEOUT_SECONDS = 15
MAX_BODY = 64 * 1024
MAX_ANSWER = 4 * 1024 * 1024
MAX_TEXT = 6000
MAX_REPLY = 60_000
MAX_LISTED = 20
MAX_WAITING = 20
WAIT_SECONDS = 24 * 3600  # after this the answer is still in the list, just not announced
STATES = ("esperando", "trabalhando", "respondido", "falhou")
KINDS = ("computador", "notebook", "celular")
BY_DEVICE = "aparelho"  # the account of an order that a device carried out, without an AI
MAX_NICKNAMES = 8
JOB_STATES = ("andando", "pronta", "parada")
OFF = {"on": False, "name": None, "account": None, "waiting": {}}


class ForgeRefused(Exception):
    """reason is one word for the page; message, when there is one, is the server's sentence for the owner."""

    def __init__(self, reason: str, message: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.message = message


def _text(value: object, limit: int) -> str | None:
    """Words from outside: plain text, without control characters, never too long."""
    if not isinstance(value, str):
        return None
    clean = "".join(char for char in value if char in "\n\t" or char.isprintable() or char == "\u200d").strip()
    return (clean if len(clean) <= limit else f"{clean[:limit]}…") or None


def _count(value: object) -> int:
    return value if type(value) is int and 0 <= value <= 100_000 else 0


def job_of(value: object) -> dict | None:
    """A big request (an app, a video) becomes a job that several AIs share."""
    if not isinstance(value, dict) or value.get("estado") not in JOB_STATES:
        return None
    return {"title": _text(value.get("titulo"), 200), "state": value["estado"], "done": _count(value.get("feitas")),
            "total": _count(value.get("total")), "project": _text(value.get("projeto"), 200)}


def order_of(value: object) -> dict | None:
    if not isinstance(value, dict) or value.get("estado") not in STATES or type(value.get("id")) not in (str, int):
        return None
    return {"id": str(value["id"])[:100], "text": _text(value.get("texto"), 300) or "", "name": _text(value.get("nome"), 60) or "IA",
            "state": value["estado"], "reply": _text(value.get("resposta"), MAX_REPLY), "error": _text(value.get("erro"), 500),
            "job": job_of(value.get("tarefa")), "device": _text(value.get("aparelho"), 100), "direct": value.get("conta") == BY_DEVICE}


def devices_of(value: object) -> list[dict]:
    found = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not _text(item.get("nome"), 100) or item.get("tipo") not in KINDS:
            continue
        nicknames = item.get("apelidos") if isinstance(item.get("apelidos"), list) else []
        found.append({"id": item["id"][:100], "name": _text(item["nome"], 100), "kind": item["tipo"],
                      "nicknames": [name for name in (_text(name, 40) for name in nicknames[:MAX_NICKNAMES]) if name],
                      "on": item.get("ligado") is True, "here": item.get("este") is True})
    return found[:30]


def finished(order: dict) -> bool:
    if order["state"] == "falhou":
        return True
    return order["state"] == "respondido" and (order["job"] is None or order["job"]["state"] != "andando")


def accounts_of(value: object) -> list[dict]:
    found = []
    for item in value if isinstance(value, list) else []:
        account = item.get("conta") if isinstance(item, dict) else None
        if isinstance(account, str) and 0 < len(account) <= 200 and account.isprintable():
            found.append({"account": account, "name": _text(item.get("nome"), 60) or account, "on": item.get("ligada") is True})
    return found[:30]


class AskForge:
    def __init__(self, opener=None, clock=time.time, locked=lambda: False) -> None:
        self.locked = locked
        self.window = 0  # a reloaded page waits again: the wait it left behind must not take the order
        self.opener = opener or owner_brain._open  # follows no redirect: the key goes nowhere else
        self.clock = clock
        self.lock = threading.Lock()

    # -- what this computer remembers -------------------------------------------

    def _load(self, state_root: str | os.PathLike) -> dict:
        try:
            kept = json.loads((Path(state_root) / FILE).read_text(encoding="utf-8"))
            waiting = {key: at for key, at in kept["waiting"].items() if type(at) in (int, float)}
            return {"on": kept["on"] is True, "name": _text(kept["name"], 60), "account": _text(kept["account"], 200), "waiting": waiting}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {**OFF, "waiting": {}}

    def _change(self, state_root: str | os.PathLike, change) -> dict:
        with self.lock:
            kept = self._load(state_root)
            before = json.dumps(kept)
            change(kept)
            if json.dumps(kept) != before:
                owner_brain.write_private(Path(state_root) / FILE, kept)
            return kept

    # -- the server -------------------------------------------------------------

    def _call(self, state_root: str | os.PathLike, method: str, path: str, body: dict | None = None) -> dict:
        device = owner_ai._device(state_root)
        if device is None:
            raise ForgeRefused("forge-unpaired")
        headers = {"Authorization": f"Bearer {device['key']}", "User-Agent": AGENT}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(device["relay"] + path, method=method, headers=headers,
                                         data=None if body is None else json.dumps(body).encode("utf-8"))
        try:
            with self.opener(request, timeout=TIMEOUT_SECONDS) as response:
                raw = response.read(MAX_ANSWER + 1)
            answer = json.loads(raw) if len(raw) <= MAX_ANSWER else None
        except urllib.error.HTTPError as exc:
            raise self._refusal(exc, device["key"]) from None
        except (OSError, ValueError, http.client.HTTPException):
            raise ForgeRefused("forge-silent") from None
        if not isinstance(answer, dict):
            raise ForgeRefused("forge-silent")
        return answer

    @staticmethod
    def _refusal(exc: urllib.error.HTTPError, key: str) -> ForgeRefused:
        try:
            message = _text(json.loads(exc.read(64 * 1024))["error"]["message"], 400)
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            message = None
        finally:
            exc.close()
        if exc.code in (401, 403):
            return ForgeRefused("forge-refused")
        if exc.code == 404:  # a server from before this feature
            return ForgeRefused("forge-old-orders")
        if exc.code in (400, 409, 422, 429):
            return ForgeRefused("forge-says", message if message and key not in message else None)
        return ForgeRefused("forge-silent")

    # -- what the page may ask --------------------------------------------------

    def news(self, state_root: str | os.PathLike) -> dict:
        """Cheap while nothing is under way: then the network is not touched.
        A server out of reach is no news; the next look asks again."""
        paired = owner_ai._device(state_root) is not None
        kept = self._load(state_root)
        orders = []
        try:
            answer = self._call(state_root, "GET", "/v1/pedidos") if paired and kept["waiting"] else None
        except ForgeRefused:
            answer = None
        if answer is not None:
            everything = [order for order in map(order_of, answer.get("pedidos") or []) if order]
            orders = [order for order in everything if order["id"] in kept["waiting"]]
            still = {order["id"] for order in orders if not finished(order)}
            now = self.clock()

            def drop(state: dict) -> None:
                for key, at in list(state["waiting"].items()):
                    if key in kept["waiting"] and (key not in still or not -WAIT_SECONDS < now - at < WAIT_SECONDS):
                        del state["waiting"][key]
            kept = self._change(state_root, drop)
        return {"paired": paired, "on": paired and kept["on"], "name": kept["name"], "waiting": len(kept["waiting"]),
                "orders": [{**order, "finished": finished(order)} for order in orders]}

    def status(self, state_root: str | os.PathLike) -> dict:
        """The accounts to choose from, as the server sees them now."""
        kept = self._load(state_root)
        if owner_ai._device(state_root) is None:
            return {"paired": False, "on": False, "name": kept["name"], "main": None, "accounts": []}
        answer = self._call(state_root, "GET", "/v1/pedidos")
        accounts = accounts_of(answer.get("contas"))
        main = next((item for item in accounts if item["account"] == answer.get("principal")), None)
        if main:  # chosen again on another computer
            kept = self._change(state_root, lambda state: state.update(name=main["name"], account=main["account"]))
        return {"paired": True, "on": kept["on"], "name": kept["name"], "main": main and main["account"], "accounts": accounts}

    def choose(self, state_root: str | os.PathLike, account: str) -> dict:
        answer = self._call(state_root, "GET", "/v1/pedidos")
        chosen = next((item for item in accounts_of(answer.get("contas")) if item["account"] == account), None)
        if chosen is None:
            raise ForgeRefused("forge-says", "Essa IA não está mais na sua conta do Forge.")
        if answer.get("principal") != account:
            self._call(state_root, "PUT", "/v1/pedidos/principal", {"conta": account})
        self._change(state_root, lambda state: state.update(on=True, name=chosen["name"], account=account))
        return {"on": True, "name": chosen["name"]}

    def use_api(self, state_root: str | os.PathLike) -> dict:
        self._change(state_root, lambda state: state.update(on=False))
        return {"on": False}

    def send(self, state_root: str | os.PathLike, text: str, device: str | bool | None = None) -> dict | None:
        """None while the owner's choice is the API, unless it is for a device: that is
        True (the text names it), an id, or "este" (this one, by the owner's AI)."""
        kept = self._load(state_root)
        if owner_ai._device(state_root) is None:
            if device is None:
                return None
            raise ForgeRefused("forge-unpaired")
        if not kept["on"] and device is None:
            return None
        # "tentou": the rules of this computer already saw it, so it is not handed back.
        body = {"texto": text, "tentou": True, **({"aparelho": device} if isinstance(device, str) else {})}
        order = order_of(self._call(state_root, "POST", "/v1/pedidos", body))
        if order is None:
            raise ForgeRefused("forge-silent")

        def wait(state: dict) -> None:
            state["waiting"][order["id"]] = self.clock()
            for old in sorted(state["waiting"], key=state["waiting"].get)[:-MAX_WAITING]:
                del state["waiting"][old]
        try:
            if not finished(order):
                self._change(state_root, wait)
        except OSError:
            pass  # it was sent: a full stick only loses the notice
        return {**order, "finished": finished(order)}

    def orders(self, state_root: str | os.PathLike) -> dict:
        answer = self._call(state_root, "GET", "/v1/pedidos")
        found = [order for order in map(order_of, answer.get("pedidos") or []) if order]
        return {"orders": [{**order, "finished": finished(order)} for order in found[:MAX_LISTED]]}

    def _devices(self, answer: dict) -> dict:
        devices = devices_of(answer.get("aparelhos"))
        main = answer.get("padrao")
        return {"devices": devices, "main": main if any(item["id"] == main for item in devices) else None}

    def devices(self, state_root: str | os.PathLike) -> dict:
        if owner_ai._device(state_root) is None:
            return {"devices": [], "main": None}
        return self._devices(self._call(state_root, "GET", "/v1/aparelhos"))

    def save_devices(self, state_root: str | os.PathLike, main: str | None, names: list) -> dict:
        body = {"padrao": main, "aparelhos": [{"id": item["id"], "tipo": item["kind"], "apelidos": item["nicknames"]} for item in names]}
        return self._devices(self._call(state_root, "PUT", "/v1/aparelhos", body))

    def take(self, state_root: str | os.PathLike) -> dict:
        """Waits a while for an order from another device; empty when none came."""
        if owner_ai._device(state_root) is None:
            return {"paired": False, "request": None, "waited": False}
        with self.lock:
            self.window += 1
            mine = self.window
        return {"paired": True, "request": owner_ask_remote.take(stop=lambda: self.locked() or self.window != mine), "waited": True}

    def serve(self, state_root: str | os.PathLike, payload: dict) -> dict | None:
        action = payload.get("action")
        fields = set(payload) - {"action"}
        if action in ("news", "status", "orders", "use-api", "devices", "take") and not fields:
            return getattr(self, action.replace("-", "_"))(state_root)
        if action == "choose" and fields == {"account"} and isinstance(payload["account"], str):
            return self.choose(state_root, payload["account"])
        if action == "send" and {"text"} <= fields <= {"text", "device"} and isinstance(payload["text"], str) and 0 < len(payload["text"].strip()) <= MAX_TEXT:
            device = payload.get("device")
            if "device" not in fields or device is True or (isinstance(device, str) and 0 < len(device) <= 100):
                return self.send(state_root, payload["text"].strip(), device)
        if action == "answer" and fields == {"id", "understood", "done", "text"} and type(payload["understood"]) is type(payload["done"]) is bool \
                and isinstance(payload["text"], str):
            return {"kept": owner_ask_remote.answer(payload["id"], payload["understood"], payload["done"], payload["text"])}
        if action == "devices-save" and fields == {"main", "names"} and (payload["main"] is None or isinstance(payload["main"], str)) \
                and isinstance(payload["names"], list) and all(
                    isinstance(item, dict) and set(item) == {"id", "kind", "nicknames"} and isinstance(item["id"], str) and item["kind"] in KINDS
                    and isinstance(item["nicknames"], list) and all(isinstance(name, str) for name in item["nicknames"]) for item in payload["names"]):
            return self.save_devices(state_root, payload["main"], payload["names"])
        raise ValueError("unknown request")
