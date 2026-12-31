"""One file between the owner's Forge gallery and this computer.

The relay makes a single-use address and hands it to this computer only; the AI
that asked never sees it. An address anywhere else is refused, and so is a
redirect: this must not become a way to reach the internet. Large files go in
the parts the relay asks for, and a repeated call sends only what is missing.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import secrets
import time
from urllib.parse import unquote, urlsplit
import urllib.error
import urllib.request

CHUNK = 1 << 20
ONE_PIECE = 50 * CHUNK
MAX_FILE = 2 << 30
TRIES = 4


class FileRefused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_arguments: object) -> None:
        return None


_open = urllib.request.build_opener(_NoRedirect).open


def relay_address(url: object, relay: str, use: str) -> str:
    try:
        asked, home = urlsplit(str(url)), urlsplit(relay)
        same = (asked.scheme, asked.netloc) == (home.scheme, home.netloc) and home.scheme == "https"
    except ValueError:
        same = False
    if not same or asked.query or asked.fragment or not re.fullmatch(rf"/v1/{use}/[\w-]+", asked.path):
        raise FileRefused("invalid_argument", "O endereço precisa ser do próprio Forge.")
    return str(url)


def _go_on(stopped) -> None:
    if stopped():
        raise FileRefused("agent_frozen", "Interrompido pelo PARAR.")


def _ask(method: str, url: str, body: bytes | None, deadline: float, *, fetch, sleep, stopped) -> object:
    headers = {"User-Agent": "ordax-forge/1", "Content-Type": "application/octet-stream"}
    for turn in range(1, TRIES + 1):
        _go_on(stopped)
        left = deadline - time.monotonic()
        if left <= 0:
            break
        try:
            with fetch(urllib.request.Request(url, body, headers, method=method), timeout=max(1, min(left, 300))) as answer:
                text = answer.read(CHUNK).decode("utf-8", "replace")
            return json.loads(text) if text else None
        except urllib.error.HTTPError as error:
            said = error.read(300).decode("utf-8", "replace")
            if error.code < 500 or turn == TRIES:
                raise FileRefused("execution_failed", f"O Forge recusou o envio (HTTP {error.code}): {said}") from None
        except (OSError, ValueError):
            pass  # the line dropped: the same piece can go again
        sleep(2 * turn)
    raise FileRefused("execution_failed", "A internet caiu ou o tempo acabou. Repita a mesma chamada: o envio continua de onde parou.")


def push(url: object, relay: str, source: Path, seconds: float, *, stopped=lambda: False, fetch=_open, sleep=time.sleep) -> dict:
    address = relay_address(url, relay, "enviar")
    if not source.is_file():
        raise FileRefused("not_found", "Esse arquivo não existe neste computador.")
    size = source.stat().st_size
    if not 0 < size <= MAX_FILE:
        raise FileRefused("invalid_argument", "O arquivo está vazio ou passa de 2 GB.")
    deadline = time.monotonic() + seconds
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
        sha256 = digest.hexdigest()

        def send(method: str, rest: str, body: bytes | None) -> object:
            return _ask(method, address + rest, body, deadline, fetch=fetch, sleep=sleep, stopped=stopped)

        if size <= ONE_PIECE:
            handle.seek(0)
            artifact = send("PUT", "", handle.read())
        else:
            plan = send("POST", "/partes", json.dumps({"tamanho": size, "sha256": sha256}).encode("ascii"))
            for number in range(1, plan["partes"] + 1):
                if number in plan["recebidas"]:
                    continue
                handle.seek((number - 1) * plan["parte_bytes"])
                send("PUT", f"/partes/{plan['envio']}/{number}", handle.read(plan["parte_bytes"]))
            artifact = send("POST", f"/partes/{plan['envio']}/fim", b"")
    return {"bytes": size, "sha256": sha256, "artifact": artifact}


def _name(given: object, header: str) -> str:
    found = re.search(r"filename\*?=(?:UTF-8''|\")?([^\";]+)", header or "", re.IGNORECASE)
    name = str(given or (unquote(found.group(1)) if found else "")).strip()
    name = re.sub(r"[\\/\x00-\x1f\x7f]", "_", name)
    if name in ("", ".", "..") or len(name.encode("utf-8")) > 200:
        raise FileRefused("invalid_argument", "Diga o nome do arquivo (name): o destino é uma pasta.")
    return name


def pull(url: object, relay: str, target: Path, seconds: float, *, name: object = None, overwrite: bool = False,
         into_folder: bool = False, allowed=lambda _path: None, stopped=lambda: False, fetch=_open) -> dict:
    """`allowed` raises when the final place, known only now, may not be written."""
    address = relay_address(url, relay, "baixar")
    deadline = time.monotonic() + seconds
    part = None
    try:
        with fetch(urllib.request.Request(address, headers={"User-Agent": "ordax-forge/1"}), timeout=min(seconds, 60)) as answer:
            if into_folder or target.is_dir():
                target = target / _name(name, answer.headers.get("Content-Disposition", ""))
            allowed(target)
            if target.is_dir() or (target.exists() and not overwrite):
                raise FileRefused("conflict", f"Já existe: {target.name}. Repita com confirm: true para trocar.")
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(f".forge-{secrets.token_hex(6)}.parcial")
            digest, size = hashlib.sha256(), 0
            with part.open("xb") as handle:
                while chunk := answer.read(CHUNK):
                    _go_on(stopped)
                    size += len(chunk)
                    if size > MAX_FILE or time.monotonic() > deadline:
                        raise FileRefused("execution_failed", "O arquivo passa de 2 GB ou o tempo acabou.")
                    digest.update(chunk)
                    handle.write(chunk)
            expected = answer.headers.get("Content-Length")
            if not size or (expected and expected.isdigit() and int(expected) != size):
                raise FileRefused("execution_failed", "O arquivo não chegou inteiro. Peça de novo.")
        part.replace(target)
        return {"target": target, "bytes": size, "sha256": digest.hexdigest()}
    except urllib.error.HTTPError as error:
        raise FileRefused("execution_failed", f"O Forge recusou o download (HTTP {error.code}).") from None
    except OSError as error:
        raise FileRefused("execution_failed", f"O download não terminou: {error}") from None
    finally:
        if part is not None:
            part.unlink(missing_ok=True)
