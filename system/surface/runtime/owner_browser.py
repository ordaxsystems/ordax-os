#!/usr/bin/env python3
"""Plain browser window for the Owner Development USB.

The Internet product lives in ordax-apps and reaches Native only through its
own component slot. Until then the owner still needs a way to open a page or
download a file on the machine being repaired, even when updates are broken.
The page runs in the host's untrusted external context, with the same address,
resource, permission and download policy as every other external view, and
never receives the Surface bridge.
"""
from __future__ import annotations

from urllib.parse import quote_plus

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2  # type: ignore  # noqa: E402

from native_internet_navigation import BrowserTab, allowed_external_uri, is_attachment, page_made_uri

OWNER_BROWSER_TAB_ID = "owner-browser"
HOME_URL = "https://duckduckgo.com/"
MAX_ADDRESS_CHARS = 2048


def address_to_url(text: str) -> str | None:
    """Turn typed text into a public address, or a search when it is not one."""
    text = text.strip()
    if not text or len(text) > MAX_ADDRESS_CHARS:
        return None
    if "://" in text:
        return text if allowed_external_uri(text) else None
    if " " not in text and "." in text and allowed_external_uri(f"https://{text}"):
        return f"https://{text}"
    return f"{HOME_URL}?q={quote_plus(text)}"


class OwnerBrowserWindow:
    def __init__(self, host: object) -> None:
        self.host = host
        self.window: Gtk.Window | None = None
        self.tab: BrowserTab | None = None
        self.first = HOME_URL  # the page to begin with, once the network filter is there

    def open(self, url: str | None = None) -> None:
        if self.window is not None:
            if url is not None and self.tab.guarded:
                self.tab.view.load_uri(url)
            elif url is not None:
                self.first = url
            self.window.present()
            return
        self.first = url or HOME_URL
        view = WebKit2.WebView.new_with_context(self.host.external_context)
        view.connect("decide-policy", self.on_decide_policy)
        view.connect("load-changed", self.on_load_changed)
        view.connect("notify::uri", self.on_load_changed)
        view.connect("web-process-terminated", self.on_page_crashed)
        self.host.page_tools.attach(view)
        self.tab = BrowserTab(tab_id=OWNER_BROWSER_TAB_ID, view=view)

        self.back = Gtk.Button(label="◀ Voltar")
        self.back.connect("clicked", lambda _button: view.go_back())
        self.forward = Gtk.Button(label="Avançar ▶")
        self.forward.connect("clicked", lambda _button: view.go_forward())
        reload_button = Gtk.Button(label="Recarregar")
        reload_button.connect("clicked", lambda _button: view.reload())
        self.address = Gtk.Entry()
        self.address.set_placeholder_text("Endereço ou busca")
        self.address.connect("activate", self.on_address)
        close = Gtk.Button(label="✕ Fechar")
        close.connect("clicked", lambda _button: self.window.destroy())
        self.status = Gtk.Label(label="")

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toolbar.set_border_width(6)
        for button in (self.back, self.forward, reload_button):
            toolbar.pack_start(button, False, False, 0)
        toolbar.pack_start(self.address, True, True, 0)
        toolbar.pack_start(self.status, False, False, 0)
        toolbar.pack_start(close, False, False, 0)
        self.toolbar = toolbar
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        layout.pack_start(toolbar, False, False, 0)
        layout.pack_start(view, True, True, 0)

        self.window = self.host.owner_panels.create("browser")
        self.window.add(layout)
        self.window.connect("destroy", self.on_destroy)
        self.window.show_all()
        self.window.present()
        self.host.external_content.guard(view, lambda ok: self.on_guarded(view, ok))

    def fill_screen(self, fullscreen_view: object | None) -> None:
        full = self.tab is not None and fullscreen_view is self.tab.view
        if self.tab is not None:
            self.toolbar.set_visible(not full)
        self.host.owner_panels.fill_screen(full)

    def on_guarded(self, view: object, ok: bool) -> None:
        if self.tab is None or self.tab.view is not view:
            return
        if not ok:
            self.status.set_text("Navegação bloqueada: filtro de rede indisponível")
            return
        self.tab.guarded = True
        view.load_uri(self.first)

    def on_destroy(self, _window: object) -> None:
        for item in list(self.host.downloads.values()):
            if item["tab_id"] == OWNER_BROWSER_TAB_ID and item["status"] != "downloading":
                self.host.cancel_download_item(item)
        self.window = None
        self.tab = None

    def on_address(self, entry: Gtk.Entry) -> None:
        if not self.tab.guarded:
            return
        url = address_to_url(entry.get_text())
        if url is None:
            self.status.set_text("Endereço não permitido")
            return
        self.status.set_text("")
        self.tab.view.load_uri(url)

    def on_load_changed(self, view: object, *_args: object) -> None:
        if self.tab is None:
            return
        uri = view.get_uri() or ""
        if uri and uri != "about:blank":
            self.tab.url = uri
            if not self.address.has_focus():
                self.address.set_text(uri)
        self.back.set_sensitive(view.can_go_back())
        self.forward.set_sensitive(view.can_go_forward())

    def on_page_crashed(self, _view: object, _reason: object) -> None:
        if self.window is not None:
            self.status.set_text("A página parou; use Recarregar")

    def on_decide_policy(self, view: object, decision: object, decision_type: object) -> bool:
        if decision_type == WebKit2.PolicyDecisionType.RESPONSE:
            if decision.is_mime_type_supported() and not is_attachment(decision.get_response()):
                return False
            decision.download()
            return True
        new_window = decision_type == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION
        try:
            action = decision.get_navigation_action()
            uri = action.get_request().get_uri()
            gesture = bool(action.is_user_gesture())
        except Exception:
            decision.ignore()
            return True
        if not (allowed_external_uri(uri) or page_made_uri(uri)):
            decision.ignore()
            return True
        if new_window:
            decision.ignore()
            if gesture:
                view.load_uri(uri)
            return True
        return False

    def download_state(self, item: dict) -> None:
        """Ask before saving: the page chooses neither the file nor its place."""
        if self.window is None:
            return
        name, status = item["file_name"], item["status"]
        if status != "pending":
            self.status.set_text({
                "downloading": f"Baixando {name}…",
                "saved": f"Salvo em Downloads: {name}",
                "failed": f"Falhou: {name}",
            }.get(status, ""))
            return
        dialog = Gtk.MessageDialog(
            transient_for=self.host.window, modal=True, message_type=Gtk.MessageType.QUESTION,
            text=f"Salvar “{name}” neste computador?")
        dialog.add_buttons("Cancelar", Gtk.ResponseType.NO, "Salvar", Gtk.ResponseType.YES)
        dialog.connect("response", self.on_download_answer, item["id"])
        dialog.show_all()

    def on_download_answer(self, dialog: Gtk.Dialog, response: int, download_id: str) -> None:
        dialog.destroy()
        command = "download.approve" if response == Gtk.ResponseType.YES else "download.cancel"
        try:
            self.host.handle_download_decision(command, download_id)
        except ValueError:
            self.status.set_text("O download expirou")
