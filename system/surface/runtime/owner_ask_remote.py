#!/usr/bin/env python3
"""Orders the owner gives on another device of theirs, carried out on this one.

The contract with the Forge server is one call on the link this computer
already keeps (system/services/mcp-agent/forge_link.py):

  this computer says it can:  state.pedido = 1
  call    tool "pedido.local", args {id, texto, de, aqui}, timeoutMs
          texto: the order without the address; de: who asks ("Celular");
          aqui: this device in a sentence ("no Notebook")
  result  {entendeu, feito, texto}
          entendeu false: the local rules do not know it, and the server hands
          it to the owner's main AI. feito false: nothing was done, or it waits
          for a click on this screen; texto says which, in one sentence.

Only the server's own request on behalf of the owner is accepted, never an AI.
The link and the desktop are two processes: between them there is one small
folder in memory. An order is taken once, by a rename; one that nobody takes in
a few seconds is withdrawn and never runs later. Nothing here runs a command:
the text only reaches the closed list of system/services/ask/actions.mjs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time

TOOL = "pedido.local"
ROOM = Path(os.environ.get("ORDAX_ASK_REMOTE_DIR", "/run/ordax-ask-remote"))
TAKE_SECONDS = 5  # the desktop is always waiting; longer than this it is locked or closed
TOTAL_SECONDS = 10
WAIT_SECONDS = 20
POLL_SECONDS = 0.2
MAX_TEXT = 6000
_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


class RemoteRefused(ValueError):
    pass


def _short(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return "".join(char for char in value if char in "\n\t" or char.isprintable()).strip()[:limit]


def _write(path: Path, value: dict) -> None:
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(value, handle)
    os.replace(temporary, path)


def _read(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _drop(*paths: Path) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


def deliver(args: dict, *, room: Path = ROOM, take_seconds: float = TAKE_SECONDS, total_seconds: float = TOTAL_SECONDS,
            clock=time.monotonic, sleep=time.sleep) -> dict:
    """The link's side: puts the order in the folder and waits for the sentence."""
    order_id, text = args.get("id"), _short(args.get("texto"), MAX_TEXT)
    if not isinstance(order_id, str) or not _ID.fullmatch(order_id) or not text:
        raise RemoteRefused("Pedido inválido.")
    here = _short(args.get("aqui"), 100)
    where = f" ({here})" if here else ""
    room.mkdir(mode=0o700, parents=True, exist_ok=True)
    asked, taken, done = (room / f"{order_id}.{kind}" for kind in ("ask", "taken", "done"))
    try:
        # The name stays while this process lives: the same order never runs twice.
        os.close(os.open(room / f"{order_id}.seen", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        raise RemoteRefused("Este pedido já chegou uma vez e não é repetido.") from None
    started = clock()  # one clock for every process of this computer
    _write(asked, {"id": order_id, "text": text, "from": _short(args.get("de"), 100), "at": here, "until": started + take_seconds})
    try:
        while clock() - started < total_seconds:
            answer = _read(done)
            if answer is not None:
                return {"entendeu": answer.get("understood") is True, "feito": answer.get("done") is True, "texto": _short(answer.get("text"), 600)}
            if clock() - started >= take_seconds and not taken.exists():
                try:
                    asked.unlink()
                except FileNotFoundError:
                    pass  # taken in this very moment: its answer is on the way
                else:
                    return {"entendeu": True, "feito": False,
                            "texto": f"A tela está bloqueada ou ainda abrindo{where}. Nada foi feito."}
            sleep(POLL_SECONDS)
        return {"entendeu": True, "feito": False, "texto": f"Comecei, mas não sei se terminou{where}. Veja na tela antes de pedir de novo."}
    finally:
        _drop(asked, taken, done)
        _forget_old(room)


def _forget_old(room: Path, keep: int = 200) -> None:
    seen = sorted(room.glob("*.seen"), key=lambda path: path.stat().st_mtime)
    _drop(*seen[:-keep])


def take(*, room: Path = ROOM, wait_seconds: float = WAIT_SECONDS, stop=lambda: False, clock=time.monotonic, sleep=time.sleep) -> dict | None:
    """The desktop's side: the next order, or None when the wait ends. A locked screen takes nothing."""
    started = clock()
    while not stop():
        for asked in sorted(room.glob("*.ask")):
            if stop():
                return None
            order = _read(asked)
            try:
                os.rename(asked, asked.with_suffix(".taken"))
            except OSError:
                continue  # withdrawn, or another window was faster
            if order and type(order.get("until")) in (int, float) and clock() < order["until"]:
                return {name: order[name] for name in ("id", "text", "from", "at")}
            answer(asked.stem, True, False, "O pedido chegou tarde demais. Nada foi feito.", room=room)
        if clock() - started >= wait_seconds:
            return None
        sleep(POLL_SECONDS)
    return None


def answer(order_id: object, understood: bool, done: bool, text: str, *, room: Path = ROOM) -> bool:
    if not isinstance(order_id, str) or not _ID.fullmatch(order_id) or not (room / f"{order_id}.taken").exists():
        return False
    _write(room / f"{order_id}.done", {"understood": understood, "done": done, "text": _short(text, 600)})
    return True
