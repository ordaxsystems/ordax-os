#!/usr/bin/env python3
"""Pair this Owner Development USB with the owner's Forge account.

The owner types a single-use code made in the Forge app. The relay answers
with this computer's own key, written to one 0600 file on the stick; the
background link (system/services/mcp-agent/forge_link.py) uses it from there.
Nothing is seeded in an image and nothing is shown on screen.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import threading
import urllib.error
import urllib.request

RELAY_URL = "https://forge-relay-ensaio.ordaxsystems.workers.dev"
MACHINE = Path("/sys/class/dmi/id")
PORTABLE = {"8", "9", "10", "11", "14", "30", "31", "32"}


def device_name(machine: Path = MACHINE) -> str:
    """A name of this computer, not of the stick.

    The account keeps one key per name: two computers with the same name would
    take the connection, or the key itself, from one another.
    """
    def read(item: str) -> str:
        try:
            text = (machine / item).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        text = " ".join("".join(c if c.isalnum() or c in "-_. " else " " for c in text).split())[:24]
        return "" if text.lower() in GENERIC else text

    kind = "Notebook" if portable(machine) else "PC"
    model = read("product_name") or read("board_name")
    return f"OrdaX {kind} {model}".strip()


def portable(machine: Path = MACHINE) -> bool:
    try:
        return (machine / "chassis_type").read_text(encoding="utf-8").strip() in PORTABLE
    except OSError:
        return False


def machine_mark(machine: Path = MACHINE, net: Path = Path("/sys/class/net")) -> str:
    """One-way mark of this hardware, "" when it has nothing of its own.

    Formatting or moving the stick does not change it, so the account knows a
    computer that comes back from another one with the same model. Cheap boards
    share one factory UUID: the address of the built-in wired card tells them apart.
    """
    def read(path: Path) -> str:
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip().lower()
        except OSError:
            return ""
        return "" if text in GENERIC or not text.strip("0-.: ") else text

    wired = sorted(filter(None, (
        read(card / "address") for card in (net.iterdir() if net.is_dir() else ())
        if not (card / "wireless").exists() and (card / "device").exists()
        and "/usb" not in os.path.realpath(card / "device"))))
    own = [read(machine / "product_uuid"), read(machine / "board_serial"), *wired[:1]]
    if not any(own):
        return ""
    return hashlib.sha256(("ordax-aparelho:" + "|".join(own)).encode("utf-8")).hexdigest()[:32]


GENERIC = {"default string", "system product name", "to be filled by o.e.m.", "to be filled by o.e.m", "none",
           "not specified", "all series"}
STATE = Path("/ordax/state/ordax/forge")
STATUS_FILE = Path("/run/ordax-forge-status.json")


def redeem(code: str, relay_url: str = RELAY_URL, opener=urllib.request.urlopen, name: str = "") -> dict:
    """Exchange the code for this computer's key, or raise ValueError(reason)."""
    code = "".join(char for char in code.upper() if char.isalnum())
    if len(code) != 8:
        raise ValueError("O código tem 8 letras e números, como ABCD-1234.")
    request = urllib.request.Request(
        f"{relay_url}/v1/pairing/redeem", method="POST",
        data=json.dumps({"code": f"{code[:4]}-{code[4:]}", "deviceName": name.strip() or device_name(),
                         "nomeado": bool(name.strip()), "tipo": "notebook" if portable() else "computador",
                         "marca": machine_mark()}).encode("utf-8"),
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


def allow_screen(yes: bool, state: Path = STATE) -> None:
    """Seeing and moving this screen from the owner's phone: only allowed here."""
    if yes:
        (state / "screen").touch(mode=0o600)
    else:
        (state / "screen").unlink(missing_ok=True)


def forget(state: Path = STATE) -> None:
    (state / "device.json").unlink(missing_ok=True)
    (state / "screen").unlink(missing_ok=True)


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
        try:
            name = json.loads((state / "device.json").read_text(encoding="utf-8"))["name"]
        except (OSError, ValueError, KeyError, TypeError):
            name = device_name()
        return True, False, f"Conectado ao Forge como “{name}”. Suas IAs já alcançam este computador."
    detail = status.get("detail") or "iniciando"
    return True, False, f"Ligado, mas sem conexão agora: {detail}."


class OwnerRemoteAccessWindow:
    def __init__(self, host: object) -> None:
        self.host = host
        self.window = None

    def open(self) -> None:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk  # type: ignore

        if self.window is not None:
            self.window.present()
            return
        def styled(widget: object, *names: str) -> object:
            for name in names:
                widget.get_style_context().add_class(name)
            return widget

        def line(text: str, name: str) -> object:
            label = styled(Gtk.Label(label=text), name)
            label.set_line_wrap(True)
            label.set_max_width_chars(56)
            label.set_justify(Gtk.Justification.CENTER)
            return label

        # The ring, what is going on, and the one thing to do about it.
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_border_width(32)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        ring = styled(Gtk.Box(), "ordax-ring")
        ring.set_halign(Gtk.Align.CENTER)
        title = line("Acesso remoto", "ordax-title")
        status = line("", "ordax-lead")
        help_text = line(
            "No Forge do outro computador, abra Segurança → Adicionar outro computador, "
            "gere o código e digite aqui.", "ordax-muted")
        entry = styled(Gtk.Entry(), "ordax-code")
        entry.set_placeholder_text("ABCD-1234")
        entry.set_max_length(12)
        entry.set_alignment(0.5)
        called = Gtk.Entry()
        called.set_placeholder_text("Nome deste computador, como Computador Casa")
        called.set_max_length(60)
        called.set_alignment(0.5)
        connect = styled(Gtk.Button(label="Conectar"), "ordax-primary")
        release = styled(Gtk.Button(label="Liberar de novo"), "ordax-primary")
        # The key in use stays until the new code is accepted.
        change = Gtk.Button(label="Usar outro código")
        disconnect = Gtk.Button(label="Desligar o acesso")
        close = Gtk.Button(label="Fechar")
        screen = Gtk.CheckButton(label="Ver e mexer nesta tela pelo celular")
        screen.set_halign(Gtk.Align.CENTER)
        screen.set_active((STATE / "screen").exists())
        screen.set_tooltip_text("Só você, pelo Forge do seu celular. As IAs não veem nem mexem.")
        screen.connect("toggled", lambda button: allow_screen(button.get_active()))
        actions = Gtk.Box(spacing=10)
        actions.set_halign(Gtk.Align.CENTER)
        for widget in (close, disconnect, change, release, connect):
            actions.pack_start(widget, False, False, 0)
        note = line("Suas IAs podem abrir arquivos e rodar comandos neste computador, pela sua conta. "
                    "Você desliga quando quiser.", "ordax-muted")
        for widget in (ring, title, status, help_text, entry, called, screen, actions, note):
            box.pack_start(widget, False, False, 0)

        self.window = styled(self.host.owner_panels.create("remote-access"), "ordax-page")
        self.window.add(box)
        self.window.connect("destroy", lambda _window: setattr(self, "window", None))
        busy = {"value": False}
        changing = {"value": False}

        def refresh() -> bool:
            if self.window is None:
                return False
            if not busy["value"]:
                paired, frozen, sentence = describe()
                status.set_text(message["value"] or sentence)
                asking = not paired or changing["value"]
                entry.set_visible(asking)
                called.set_visible(asking)
                help_text.set_visible(asking)
                (ring.get_style_context().remove_class if paired and not frozen
                 else ring.get_style_context().add_class)("off")
                connect.set_visible(asking)
                change.set_visible(paired and not asking)
                release.set_visible(frozen)
                disconnect.set_visible(paired)
                screen.set_visible(paired and not asking)
            return True

        message = {"value": ""}

        def finish(error: str) -> bool:
            busy["value"] = False
            message["value"] = error
            connect.set_sensitive(True)
            if not error:
                entry.set_text("")
                changing["value"] = False
            refresh()
            return False

        def on_connect(_widget: object) -> None:
            if busy["value"]:
                return
            busy["value"] = True
            message["value"] = ""
            connect.set_sensitive(False)
            status.set_text("Conferindo o código…")
            code, name = entry.get_text(), called.get_text()

            def work() -> None:
                try:
                    store(redeem(code, name=name))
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
        change.connect("clicked", lambda _button: act(lambda: changing.update(value=True)))
        entry.connect("activate", on_connect)
        called.connect("activate", on_connect)
        release.connect("clicked", lambda _button: act(lambda: (STATE / "frozen").unlink(missing_ok=True)))
        disconnect.connect("clicked", lambda _button: act(forget))
        close.connect("clicked", lambda _button: self.window.destroy())
        self.window.show_all()
        refresh()
        GLib.timeout_add_seconds(2, refresh)
        self.window.present()
