#!/usr/bin/env python3
"""Pair this Owner Development USB with the owner's Forge account.

The owner types a single-use code made in the Forge app. The relay answers
with this computer's own key, written to one 0600 file on the stick; the
background link (system/services/mcp-agent/forge_link.py) uses it from there.
Nothing is seeded in an image and nothing is shown on screen.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import urllib.error
import urllib.request

RELAY_URL = "https://forge-relay-ensaio.ordaxsystems.workers.dev"
DEVICE_NAME = "OrdaX USB"
STATE = Path("/ordax/state/ordax/forge")
STATUS_FILE = Path("/run/ordax-forge-status.json")


def redeem(code: str, relay_url: str = RELAY_URL, opener=urllib.request.urlopen) -> dict:
    """Exchange the code for this computer's key, or raise ValueError(reason)."""
    code = "".join(char for char in code.upper() if char.isalnum())
    if len(code) != 8:
        raise ValueError("O código tem 8 letras e números, como ABCD-1234.")
    request = urllib.request.Request(
        f"{relay_url}/v1/pairing/redeem", method="POST",
        data=json.dumps({"code": f"{code[:4]}-{code[4:]}", "deviceName": DEVICE_NAME}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "ordax-forge-link/1"})
    try:
        with opener(request, timeout=20) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            reason = json.load(exc)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            reason = f"O Forge respondeu HTTP {exc.code}."
        raise ValueError(reason) from None
    except OSError as exc:
        raise ValueError(f"Sem contato com o Forge: {getattr(exc, 'reason', exc)}") from None
    if answer.get("kind") != "device":
        # An AI access code redeemed here would hand this computer a client
        # key: useless for the link, and the code is spent either way.
        raise ValueError("Esse código é de IA. No Forge, use Segurança → Adicionar outro computador.")
    return {"relayUrl": relay_url, "name": answer["device"]["name"],
            "id": answer["device"]["id"], "key": answer["key"]["secret"]}


def store(device: dict, state: Path = STATE) -> None:
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    state.chmod(0o700)
    temporary = state / ".device.json.tmp"
    temporary.unlink(missing_ok=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(device, handle)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(state / "device.json")


def forget(state: Path = STATE) -> None:
    (state / "device.json").unlink(missing_ok=True)


def describe(state: Path = STATE, status_file: Path = STATUS_FILE) -> tuple[bool, bool, str]:
    """(paired, frozen, sentence for the owner)."""
    if not (state / "device.json").is_file():
        return False, False, "Este computador ainda não está ligado ao Forge."
    if (state / "frozen").exists():
        return True, True, "PARAR ligado: as IAs não executam nada aqui até você liberar."
    try:
        status = json.loads(status_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        status = {}
    if status.get("status") == "connected":
        return True, False, f"Conectado ao Forge como “{DEVICE_NAME}”. Suas IAs já alcançam este computador."
    detail = status.get("detail") or "iniciando"
    return True, False, f"Ligado, mas sem conexão agora: {detail}."


class OwnerRemoteAccessWindow:
    def __init__(self) -> None:
        self.window = None

    def open(self) -> None:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk  # type: ignore

        if self.window is not None:
            self.window.present()
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_border_width(32)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        title = Gtk.Label()
        title.set_markup("<span size='x-large' weight='bold'>Acesso remoto pelo Forge</span>")
        help_text = Gtk.Label(label=(
            "Permite que as suas IAs abram arquivos e rodem comandos neste computador, pela sua conta.\n"
            "No Forge do seu PC, abra Segurança → Adicionar outro computador, gere o código e digite aqui."))
        help_text.set_line_wrap(True)
        help_text.set_max_width_chars(70)
        status = Gtk.Label()
        status.set_line_wrap(True)
        status.set_max_width_chars(70)
        entry = Gtk.Entry()
        entry.set_placeholder_text("ABCD-1234")
        entry.set_max_length(12)
        connect = Gtk.Button(label="Conectar")
        release = Gtk.Button(label="Liberar de novo")
        disconnect = Gtk.Button(label="Desligar o acesso")
        close = Gtk.Button(label="Fechar")
        for widget in (title, help_text, status, entry, connect, release, disconnect, close):
            box.pack_start(widget, False, False, 0)

        # No transient parent: the kiosk compositor shows it full screen.
        self.window = Gtk.Window(title="Acesso remoto")
        self.window.set_default_size(1366, 768)
        self.window.add(box)
        self.window.connect("destroy", lambda _window: setattr(self, "window", None))
        busy = {"value": False}

        def refresh() -> bool:
            if self.window is None:
                return False
            if not busy["value"]:
                paired, frozen, sentence = describe()
                status.set_text(message["value"] or sentence)
                entry.set_visible(not paired)
                connect.set_visible(not paired)
                release.set_visible(frozen)
                disconnect.set_visible(paired)
            return True

        message = {"value": ""}

        def finish(error: str) -> bool:
            busy["value"] = False
            message["value"] = error
            connect.set_sensitive(True)
            if not error:
                entry.set_text("")
            refresh()
            return False

        def on_connect(_widget: object) -> None:
            if busy["value"]:
                return
            busy["value"] = True
            message["value"] = ""
            connect.set_sensitive(False)
            status.set_text("Conferindo o código…")
            code = entry.get_text()

            def work() -> None:
                try:
                    store(redeem(code))
                    error = ""
                except (ValueError, OSError) as exc:
                    error = str(exc)
                except Exception as exc:
                    error = f"Resposta inesperada do Forge ({type(exc).__name__})."
                GLib.idle_add(finish, error)

            threading.Thread(target=work, daemon=True).start()

        def act(action) -> None:
            message["value"] = ""
            action()
            refresh()

        connect.connect("clicked", on_connect)
        entry.connect("activate", on_connect)
        release.connect("clicked", lambda _button: act(lambda: (STATE / "frozen").unlink(missing_ok=True)))
        disconnect.connect("clicked", lambda _button: act(forget))
        close.connect("clicked", lambda _button: self.window.destroy())
        self.window.show_all()
        refresh()
        GLib.timeout_add_seconds(2, refresh)
        self.window.present()
