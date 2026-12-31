#!/usr/bin/env python3
"""The owner's AIs keep being called with the PC off.

The Forge queues messages from one of the owner's AIs to another; whichever
computer has that AI signed in delivers them. The PC is the first choice. When
it is off the air this computer takes over with the login the owner made in
Internet, in a page of its own that never touches the owner's tabs.

It only writes and sends. What the AI answers is recorded by the AI itself, in
the Forge, and is never read here. Permission questions, logins and "are you
human" checks belong to the owner: finding one is a named failure, not a
click. A message is typed once; in doubt it fails with the reason.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from owner_ai import _device

HOME = "https://chatgpt.com/"
UNIT = {"service": "chatgpt", "account": "principal", "principal": True}
SESSION_COOKIE = "__Secure-next-auth.session-token"
MODE = Path("ordax/forge/chamadas.json")
FROZEN = Path("ordax/forge/frozen")
# Left behind when the screen went away while the page was opening. It says in
# which start of which version: an update or a restart also takes the screen
# away, and after one of those a new try is fair.
OPENING = Path("ordax/forge/chamada-abrindo")
VERSION = Path("ordax/current-commit")
BOOT = Path("/proc/sys/kernel/random/boot_id")
# A request made on this very computer: this computer delivers it, PC on or off.
OWN = Path("ordax/forge/pedido.json")
MAX_OWN = 20_000
# Its answer stays here too: text and pictures, never sent anywhere.
ANSWER = Path("ordax/forge/resposta")
POLL_SECONDS = 10
READY_SECONDS = 120
SEND_SECONDS = 60
TURN_SECONDS = 60 * 60
MAX_IMAGE_BASE64 = 28 * 1024 * 1024
CONVERSATION = re.compile(r"^/(?:g/[\w-]+/)?c/(?!local-|temp-|pending-)[\w-]{8,}/?$")
CATALOG = {
    "input": '#prompt-textarea, form div[contenteditable="true"]',
    "send": 'button[data-testid="send-button"], button[aria-label*="Send"], button[aria-label*="Enviar"]',
    "busy": 'button[data-testid="stop-button"], button[aria-label*="Interromper"], button[aria-label*="Stop streaming"]',
    "login": 'button[data-testid="login-button"], a[href*="/auth/login"]',
}
COMMON = """
const seen = (selector) => [...document.querySelectorAll(selector)].filter((e) => e.getClientRects().length);
const flat = (value) => String(value || '').replace(/\\s+/g, ' ').trim();
const field = () => seen(C.input).pop();
const written = (e) => flat(e.value ?? e.innerText);
"""
# Every script answers one JSON string and never carries conversation text out.
STATE = """
const e = field();
return JSON.stringify({ login: seen(C.login).length > 0, field: !!e, empty: !!e && !written(e), busy: seen(C.busy).length > 0,
  human: /just a moment|um momento|verify|verifica/i.test(document.title), path: location.host + location.pathname,
  loading: /loading chatgpt conversation|carregando (a )?conversa/i.test(document.body ? document.body.innerText.slice(-400) : ''),
  size: document.body ? document.body.innerText.length : 0 });
"""
WRITE = """
const e = field();
if (!e) return JSON.stringify({ ok: false, reason: 'field' });
const now = written(e);
if (now && now !== flat(message)) return JSON.stringify({ ok: false, reason: 'draft' });
e.focus();
if ('value' in e) {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), 'value').set.call(e, message);
  e.dispatchEvent(new Event('input', { bubbles: true }));
} else {
  const range = document.createRange(); range.selectNodeContents(e);
  const selection = getSelection(); selection.removeAllRanges(); selection.addRange(range);
  document.execCommand('insertText', false, message);
}
for (let i = 0; i < 20; i++) {
  await new Promise((done) => setTimeout(done, 300));
  const button = seen(C.send).filter((b) => !b.disabled && b.getAttribute('aria-disabled') !== 'true').pop();
  if (button && written(field() || e)) { button.click(); return JSON.stringify({ ok: true }); }
}
return JSON.stringify({ ok: false, reason: 'button' });
"""
IMAGES = """
const mine = (i) => i.closest('[data-message-author-role="user"]');
const found = [...document.images].filter((i) => i.complete && i.naturalWidth >= 400 && i.naturalHeight >= 250 && !mine(i))
  // The present page shows a made picture as a blob inside its own tile.
  .filter((i) => !(i.currentSrc || i.src).startsWith('blob:') || i.closest('[data-testid^="generated-image"]'))
  .map((i) => i.currentSrc || i.src).filter((s) => { try { if (s.startsWith('blob:https://chatgpt.com/')) return true;
    const u = new URL(s); return u.protocol === 'https:'
    && ['chatgpt.com', 'oaiusercontent.com'].some((h) => u.hostname === h || u.hostname.endsWith('.' + h)); } catch { return false; } });
return JSON.stringify([...new Set(found)]);
"""
# Only for a request made here, and only into this computer's own answer.
ANSWERED = """
const page = String((document.querySelector('main') || document.body).innerText);
const parts = page.split(/(?:^|\n)(?:O )?ChatGPT (?:said|disse):?[ \t]*\n/i);
let text = parts.length > 1 ? parts.pop() : '';
if (/(?:^|\n)(?:You said|Você disse):?[ \t]*\n/i.test(text)) text = '';
text = text.split(/\n(?:Latest response|Resposta mais recente|Última resposta)[ \t]*\n/i)[0].trim();
return JSON.stringify({ text: text.slice(0, 100000) });
"""
PAINTING = re.compile(r"(criando|gerando|creating|generating|getting started)[^\n]{0,40}(imagem|image)|quase pronto|almost", re.I)
FETCH = """
const answer = await fetch(address, { credentials: 'include' });
if (!answer.ok) return JSON.stringify({ error: answer.status });
const blob = await answer.blob();
if (!/^image\\//.test(blob.type) || blob.size > 20 * 1024 * 1024) return JSON.stringify({ error: 'not an image' });
return await new Promise((done) => { const r = new FileReader(); r.onload = () => done(JSON.stringify({ data: String(r.result).split(',')[1] })); r.readAsDataURL(blob); });
"""


class CourierError(Exception):
    """A delivery that did not happen, in words the owner can act on."""


def image_key(address: str) -> str:
    """The file behind the address: its signature changes, the file does not."""
    found = re.search(r"file[_-][A-Za-z0-9]{8,}", address)
    if address.startswith("blob:"):
        return address.rsplit("/", 1)[-1]
    parts = urlsplit(address)
    return found.group(0) if found else f"{parts.hostname}{parts.path}"


def conversation(address: object) -> str | None:
    """A finished ChatGPT conversation address, or nothing."""
    if not isinstance(address, str):
        return None
    parts = urlsplit(address)
    if parts.scheme != "https" or parts.hostname != "chatgpt.com" or not CONVERSATION.match(parts.path):
        return None
    return f"https://chatgpt.com{parts.path.rstrip('/')}"


class AiCourier:
    def __init__(self, state_root: str, page, opener=None, sleep=time.sleep, clock=time.monotonic) -> None:
        self.root = Path(state_root)
        self.page = page
        self.open = opener or urllib.request.urlopen
        self.sleep = sleep
        self.clock = clock
        self.threads: dict[str, str] = {}
        self.stopping = threading.Event()
        self.last = ""
        self.held: tuple | None = None

    # -- the relay ---------------------------------------------------------
    def ask(self, device: dict, method: str, path: str, body: dict | None = None, timeout: int = 30):
        request = urllib.request.Request(
            device["relay"] + path, method=method, data=None if body is None else json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {device['key']}", "Content-Type": "application/json", "User-Agent": "ordax-courier/1"})
        with self.open(request, timeout=timeout) as answer:
            return json.loads(answer.read() or b"{}")

    def told(self, device: dict | None, path: str, body: dict, timeout: int = 30) -> bool:
        """False: the relay gave the message to someone else, or is gone."""
        if device is None:
            return True
        try:
            self.ask(device, "POST", path, body, timeout)
            return True
        except (OSError, ValueError):
            return False

    def note(self, text: str) -> None:
        if text != self.last:
            self.last = text
            print(f"ordax-ai-courier: {text}", flush=True)

    def mode(self) -> str:
        try:
            value = json.loads((self.root / MODE).read_text(encoding="utf-8")).get("modo")
        except (OSError, ValueError, AttributeError):
            value = None
        return value if value in {"reserva", "sempre", "desligado"} else "reserva"

    def own_request(self) -> dict | None:
        """Taken once: a request that brought trouble is not found again."""
        path = self.root / OWN
        try:
            with open(path, "rb") as stream:
                raw = stream.read(MAX_OWN + 1)
            path.unlink()
            asked = json.loads(raw) if len(raw) <= MAX_OWN else None
            text, address = asked.get("mensagem"), asked.get("conversa")
        except (OSError, ValueError, AttributeError):
            return None
        text = text.strip() if isinstance(text, str) else ""
        # Without a text, it only goes back to read a conversation.
        if not text and not conversation(address):
            return None
        return {"id": "own", "kind": "own", "message": text, "conversation_url": address or "nova"}

    def running(self) -> str:
        """This start of this version."""
        def read(path: Path) -> str:
            try:
                return path.read_text(encoding="ascii").strip()
            except (OSError, ValueError):
                return "-"
        return f"{read(self.root / VERSION)} {read(BOOT)}"

    def fell(self) -> bool:
        marker = self.root / OPENING
        try:
            if marker.read_text(encoding="ascii") == self.running():
                return True
            marker.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            return True
        return False

    def on_duty(self, device: dict | None, own: bool = False) -> bool:
        mode = self.mode()
        if mode == "desligado" or (self.root / FROZEN).exists():
            return False
        if self.fell():
            self.note("off: the screen fell while opening ChatGPT; not trying again")
            return False
        if mode == "reserva" and not own:
            others = self.ask(device, "GET", "/v1/devices")
            if any(isinstance(d, dict) and d.get("primary") and d.get("online") for d in others):
                self.note("standing by: the main computer is on the air")
                return False
        if not self.page.signed_in():
            self.note("standing by: ChatGPT is not signed in on this computer")
            return False
        return True

    # -- one message -------------------------------------------------------
    def state(self) -> dict:
        try:
            value = json.loads(self.page.run(STATE, {}) or "{}")
        except (ValueError, CourierError):
            return {}
        return value if isinstance(value, dict) else {}

    def wait_ready(self) -> dict:
        """The field shows up before the conversation: wait until it stops growing."""
        limit = self.clock() + READY_SECONDS
        steady, size = 0, -1
        state: dict = {}
        while self.clock() < limit and not self.stopping.is_set():
            state = self.state()
            if state.get("login"):
                raise CourierError("O ChatGPT está pedindo login neste computador. Abra a Internet e entre na conta.")
            if state.get("field"):
                steady = steady + 1 if state.get("size") == size else 0
                size = state.get("size")
                if steady >= 3 and not state.get("busy") and not state.get("loading"):
                    return state
            self.sleep(1)
        if state.get("human"):
            raise CourierError("O ChatGPT está pedindo uma verificação humana. Abra a Internet e conclua.")
        raise CourierError("O ChatGPT abriu, mas o campo de mensagem não apareceu a tempo. Nada foi enviado.")

    def deliver(self, device: dict | None, message: dict, token: str) -> str | None:
        base = f"/v1/triggers/{message['id']}"
        asked = message.get("conversation_url")
        thread = str(message.get("fio") or "|".join(str(message.get(k) or "") for k in ("requested_by", "task_id", "step_id")))
        target = conversation(asked) or (None if asked == "nova" else self.threads.get(thread))
        if asked and asked != "nova" and not conversation(asked):
            raise CourierError("O endereço pedido não é uma conversa do ChatGPT.")
        # The page lives in the process that draws the whole screen. If it
        # takes the screen down (28/12: ten times in a row), once is enough.
        marker = self.root / OPENING
        with open(marker, "w", encoding="ascii") as stream:
            stream.write(self.running())
            stream.flush()
            os.fsync(stream.fileno())
        try:
            self.page.open(target or HOME)
            self.wait_ready()
        finally:
            marker.unlink(missing_ok=True)
        known = set(self.images()) if target else set()
        if not self.told(device, f"{base}/phase", {"phase": "typing", "claim_token": token}):
            return None
        if device is None and not message["message"]:
            self.follow(device, message, base, set(), thread)
            return base
        text = message.get("continua") if target and message.get("continua") else message["message"]
        wrote = json.loads(self.page.run(WRITE, {"message": text}, 60) or "{}")
        if not wrote.get("ok"):
            raise CourierError({
                "draft": "Há um texto seu, ainda não enviado, nessa conversa. Nada foi enviado.",
            }.get(wrote.get("reason"), "O campo ou o botão de enviar do ChatGPT não respondeu. Nada foi enviado."))
        limit = self.clock() + SEND_SECONDS
        empty = 0
        while True:
            self.sleep(1)
            state = self.state()
            empty = empty + 1 if state.get("empty") else 0
            if state.get("busy") or empty >= 3:
                break
            if self.clock() > limit:
                raise CourierError("A mensagem foi escrita no ChatGPT, mas o envio não se confirmou. Confira a conversa.")
        if not self.told(device, f"{base}/phase", {"phase": "typed", "claim_token": token}):
            return None
        self.follow(device, message, base, known, thread)
        return base

    def images(self) -> dict[str, str]:
        try:
            found = json.loads(self.page.run(IMAGES, {}) or "[]")
        except (ValueError, CourierError):
            return {}
        return {image_key(a): a for a in found if isinstance(a, str)}

    def follow(self, device: dict | None, message: dict, base: str, known: set, thread: str) -> None:
        """Until the AI stops writing: keep the address and the pictures it made."""
        step = message.get("kind") in {"etapa", "retomar", "conversa"}
        limit = self.clock() + TURN_SECONDS
        address, quiet, saw, painted = None, 0, False, False
        waiting: dict[str, int] = {}
        alive = self.clock()
        while self.clock() < limit and not self.stopping.is_set():
            self.sleep(4)
            if device is not None and self.clock() - alive > 60:
                alive = self.clock()
                self.still_here(device)
            state = self.state()
            here = conversation("https://" + str(state.get("path") or ""))
            if here and here != address:
                address = here
                self.threads.pop(thread, None)
                self.threads[thread] = here
                for old in list(self.threads)[:-100]:
                    del self.threads[old]
                if step:
                    self.told(device, f"{base}/conversa", {"url": here})
            busy = bool(state.get("busy"))
            saw = saw or busy
            pending = False
            for key, source in self.images().items():
                if key in known:
                    continue
                pending = True
                waiting[key] = waiting.get(key, 0) + 1
                # Only a picture that stopped changing; a blurred preview is not it.
                if busy or waiting[key] < 3:
                    continue
                if self.keep_image(device, base, key, source) or waiting[key] > 8:
                    known.add(key)
                    painted = True
            quiet = 0 if busy or pending or not state else quiet + 1
            if device is None:
                # A picture is painted after the "stop" button is gone.
                text = self.answered()
                self.write_answer(address, text, False)
                if (not (text or painted) or PAINTING.search(text[-400:])) and quiet < 90:
                    continue
            if quiet >= (4 if saw and device is not None else 20):
                break
        if device is None:
            self.write_answer(address, self.answered(), True)
        if step:
            self.told(device, f"{base}/turno", {})

    def answered(self) -> str:
        try:
            return str(json.loads(self.page.run(ANSWERED, {}) or "{}").get("text") or "")
        except (ValueError, AttributeError, CourierError):
            return ""

    def write_answer(self, address: str | None, text: str, done: bool, error: str | None = None) -> None:
        folder = self.root / ANSWER
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        value = {"conversa": address, "texto": text, "pronto": done, "erro": error,
                 "imagens": sorted(p.name for p in folder.glob("imagem-*"))}
        temporary = folder / ".resposta.tmp"
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, folder / "resposta.json")

    def keep_here(self, data: str) -> bool:
        folder = self.root / ANSWER
        try:
            picture = base64.b64decode(data, validate=True)
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            count = len(list(folder.glob("imagem-*")))
            if count < 20:
                (folder / f"imagem-{count + 1}").write_bytes(picture)
            return True
        except (OSError, ValueError):
            return False

    def keep_image(self, device: dict | None, base: str, key: str, source: str) -> bool:
        try:
            data = json.loads(self.page.run(FETCH, {"address": source}, 60) or "{}").get("data")
        except (ValueError, CourierError):
            return False
        if not isinstance(data, str) or not data or len(data) > MAX_IMAGE_BASE64:
            return False
        if device is None:
            return self.keep_here(data)
        return self.told(device, f"{base}/imagem", {"content_base64": data, "chave": key}, 120)

    def still_here(self, device: dict) -> None:
        """An AI may write for many minutes; silence would read as a dead computer."""
        if self.held is not None:
            return
        try:
            answer = self.ask(device, "POST", "/v1/triggers/claim", {"contas": [{**UNIT, "pronta": False}]})
        except (OSError, ValueError):
            return
        if isinstance(answer.get("claimed"), dict) and isinstance(answer.get("claim_token"), str):
            self.held = (answer["claimed"], answer["claim_token"])

    # -- the round ---------------------------------------------------------
    def round(self) -> bool:
        """One look at the queue. True when a message was handled."""
        own = (self.root / OWN).exists()
        device = None if own else _device(self.root)
        if not own and device is None or not self.on_duty(device, own):
            return False
        self.note("on duty: a request made here" if own
                  else "on duty: the main computer is off the air" if self.mode() == "reserva" else "on duty")
        if own:
            message, token = self.own_request(), "own"
            for old in (self.root / ANSWER).glob("*"):
                old.unlink(missing_ok=True)
        elif self.held is not None:
            (message, token), self.held = self.held, None
        else:
            answer = self.ask(device, "POST", "/v1/triggers/claim", {"contas": [UNIT], "fazendo": []})
            message, token = answer.get("claimed"), answer.get("claim_token")
        if not isinstance(message, dict) or not isinstance(token, str):
            return False
        self.note(f"delivering {message.get('id')}")
        try:
            self.deliver(device, message, token)
        except (CourierError, KeyError, ValueError) as exc:
            reason = str(exc) if isinstance(exc, CourierError) else "O pedido chegou incompleto. Nada foi enviado."
            self.note(f"not delivered: {reason}")
            if own:
                self.write_answer(None, "", True, reason)
            self.told(device, f"/v1/triggers/{message.get('id')}", {"state": "failed", "error": reason, "claim_token": token})
        finally:
            self.page.close()
        return True

    def serve(self) -> None:
        while not self.stopping.wait(POLL_SECONDS):
            try:
                while self.round():
                    pass
            except (OSError, ValueError, CourierError) as exc:
                self.note(f"waiting: {type(exc).__name__}")

    def start(self) -> None:
        threading.Thread(target=self.serve, name="ordax-ai-courier", daemon=True).start()


class CourierPage:
    """A page with the owner's login, drawn by the same path as the tabs but
    placed past the edge of the screen. An offscreen window has no OpenGL
    here, and WebKit ends the whole process when it asks for it."""

    AREA = {"x": 6000, "y": 0, "width": 1100, "height": 800}

    def __init__(self, context, placement, guard) -> None:
        self.context = context
        self.placement = placement
        self.guard = guard
        self.view = None

    def on_main(self, work, timeout: float = 30):
        """Run ``work(done)`` in the GTK loop and wait for ``done(value, error)``."""
        from gi.repository import GLib  # type: ignore
        ready, box = threading.Event(), {}

        def done(value=None, error=None) -> None:
            box.update(value=value, error=error)
            ready.set()

        def run() -> bool:
            try:
                work(done)
            except Exception as exc:  # the wait below must always end
                done(error=exc)
            return False

        GLib.idle_add(run)
        if not ready.wait(timeout):
            raise CourierError("A página do ChatGPT não respondeu.")
        if box["error"] is not None:
            raise CourierError("A página do ChatGPT não respondeu.") from box["error"]
        return box["value"]

    def signed_in(self) -> bool:
        def work(done) -> None:
            def received(manager, result) -> None:
                try:
                    done(any(c.get_name().startswith(SESSION_COOKIE) for c in manager.get_cookies_finish(result)))
                except Exception as exc:
                    done(error=exc)
            self.context().get_cookie_manager().get_cookies(HOME, None, received)
        try:
            return bool(self.on_main(work))
        except CourierError:
            return False

    def open(self, address: str) -> None:
        def work(done) -> None:
            import gi
            gi.require_version("WebKit2", "4.1")
            from gi.repository import WebKit2  # type: ignore
            if self.view is not None:
                self.view.load_uri(address)
                done()
                return
            view = self.view = WebKit2.WebView.new_with_context(self.context())
            view.set_is_muted(True)
            view.set_can_focus(False)
            view.connect("permission-request", lambda _view, request: (request.deny(), True)[1])
            self.placement().add(view)
            self.placement().put(view, self.AREA)
            view.show()

            def guarded(safe: bool) -> None:
                if safe and self.view is view:
                    view.load_uri(address)
                    done()
                else:
                    done(error=RuntimeError("no network guard"))
            self.guard(view, guarded)
        self.on_main(work)

    def run(self, script: str, values: dict, timeout: float = 20) -> str:
        def work(done) -> None:
            from gi.repository import GLib  # type: ignore
            if self.view is None:
                raise RuntimeError("closed")

            def received(view, result) -> None:
                try:
                    done(view.call_async_javascript_function_finish(result).to_string())
                except Exception as exc:
                    done(error=exc)
            arguments = GLib.Variant("a{sv}", {name: GLib.Variant("s", value) for name, value in values.items()})
            body = f"const C = {json.dumps(CATALOG)};{COMMON}{script}"
            self.view.call_async_javascript_function(body, -1, arguments, "ordax-courier", None, None, received)
        return self.on_main(work, timeout)

    def close(self) -> None:
        def work(done) -> None:
            if self.view is not None:
                self.view.destroy()
            self.view = None
            done()
        try:
            self.on_main(work)
        except CourierError:
            pass
