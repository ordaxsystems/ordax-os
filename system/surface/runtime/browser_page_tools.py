#!/usr/bin/env python3
"""What an owner expects of any page: full screen, zoom, menu, PDF, microphone.

Used by every external view, whichever window shows it. Everything here runs
in the host; pages receive no new capability beyond what the owner accepts.
"""
from __future__ import annotations

import os
from urllib.parse import urlsplit

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # type: ignore  # noqa: E402

from browser_download_policy import safe_download_name

ZOOM_STEPS = (0.5, 0.67, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
MEDIA_FOLDER = "/var/tmp"

# The engine's own menu is in English and offers windows this desktop lacks.
Action = WebKit2.ContextMenuAction
MENU_LABELS = {
    Action.GO_BACK: "Voltar",
    Action.GO_FORWARD: "Avançar",
    Action.STOP: "Parar",
    Action.RELOAD: "Recarregar",
    Action.COPY_LINK_TO_CLIPBOARD: "Copiar endereço do link",
    Action.DOWNLOAD_LINK_TO_DISK: "Baixar link",
    Action.COPY_IMAGE_TO_CLIPBOARD: "Copiar imagem",
    Action.COPY_IMAGE_URL_TO_CLIPBOARD: "Copiar endereço da imagem",
    Action.DOWNLOAD_IMAGE_TO_DISK: "Baixar imagem",
    Action.COPY_VIDEO_LINK_TO_CLIPBOARD: "Copiar endereço do vídeo",
    Action.COPY_AUDIO_LINK_TO_CLIPBOARD: "Copiar endereço do áudio",
    Action.DOWNLOAD_VIDEO_TO_DISK: "Baixar vídeo",
    Action.DOWNLOAD_AUDIO_TO_DISK: "Baixar áudio",
    Action.MEDIA_PLAY: "Tocar",
    Action.MEDIA_PAUSE: "Pausar",
    Action.MEDIA_MUTE: "Tirar o som",
    Action.TOGGLE_MEDIA_CONTROLS: "Mostrar controles",
    Action.TOGGLE_MEDIA_LOOP: "Repetir",
    Action.ENTER_VIDEO_FULLSCREEN: "Tela cheia",
    Action.CUT: "Recortar",
    Action.COPY: "Copiar",
    Action.PASTE: "Colar",
    Action.PASTE_AS_PLAIN_TEXT: "Colar sem formatação",
    Action.DELETE: "Apagar",
    Action.SELECT_ALL: "Selecionar tudo",
}


def zoomed(level: float, direction: int) -> float:
    """The next step up or down; zero goes back to the page's own size."""
    if direction == 0:
        return 1.0
    steps = ([step for step in ZOOM_STEPS if step > level + 0.01] if direction > 0
             else [step for step in reversed(ZOOM_STEPS) if step < level - 0.01])
    return steps[0] if steps else level


def pdf_destination(user_root: str, title: str) -> str:
    """A free name in Downloads: an earlier PDF is never replaced."""
    folder = os.path.join(user_root, "Downloads")
    os.makedirs(folder, exist_ok=True)
    name = safe_download_name(title or "pagina")
    for number in range(1, 1000):
        path = os.path.join(folder, f"{name}.pdf" if number == 1 else f"{name} ({number}).pdf")
        if not os.path.lexists(path):
            return path
    raise OSError("no free name for the PDF")


def prepare_media_folder(user_root: str, folder: str = MEDIA_FOLDER) -> None:
    """The engine buffers plain video and audio files in /var/tmp.

    The runtime does not bring that folder, and without it a page's .mp4 or
    .mp3 fails at once. On the stick it cannot exhaust the 4 GB of memory.
    """
    if os.path.lexists(folder):
        return
    target = os.path.join(user_root, ".cache", "media")
    os.makedirs(target, mode=0o700, exist_ok=True)
    os.symlink(target, folder)


# The same shortcuts the window registers, straight from the key pressed.
TAB_SHORTCUTS = {
    "l": ("focus-address", True),
    "t": ("new-tab", True),
    "w": ("close-tab", False),
    "r": ("reload", False),
    "f": ("focus-page-find", True),
}


class PageTools:
    def __init__(self, host: object) -> None:
        self.host = host
        self.fullscreen_view: object | None = None
        self.media_sites: set[tuple[str, bool]] = set()
        self.page_asking = False

    def attach(self, view: object) -> None:
        view.connect("enter-fullscreen", self.on_enter_fullscreen)
        view.connect("leave-fullscreen", self.on_leave_fullscreen)
        view.connect("destroy", self.on_leave_fullscreen)
        view.connect("context-menu", self.on_context_menu)
        view.connect("print", self.on_print)
        view.connect("permission-request", self.on_permission_request)
        view.connect("scroll-event", self.on_scroll)

    # -- full screen ------------------------------------------------------
    def on_enter_fullscreen(self, view: object) -> bool:
        self.fullscreen_view = view
        self.host.apply_page_fullscreen()
        view.grab_focus()
        return False

    def on_leave_fullscreen(self, view: object) -> bool:
        if self.fullscreen_view is view:
            self.fullscreen_view = None
            self.host.apply_page_fullscreen()
        return False

    # -- keyboard and zoom ------------------------------------------------
    def on_key(self, _window: object, event: object) -> bool:
        if not event.state & Gdk.ModifierType.CONTROL_MASK or event.state & Gdk.ModifierType.MOD1_MASK:
            return False
        view = self.host.visible_page_view()
        if view is None:
            return False
        key = Gdk.keyval_name(event.keyval)
        if key in {"plus", "equal", "KP_Add"}:
            self.zoom(view, 1)
        elif key in {"minus", "KP_Subtract"}:
            self.zoom(view, -1)
        elif key in {"0", "KP_0"}:
            self.zoom(view, 0)
        elif key in {"Tab", "ISO_Left_Tab"}:
            self.host.cycle_tab(-1 if event.state & Gdk.ModifierType.SHIFT_MASK else 1)
        elif key in {"p", "P"}:
            self.ask_for_pdf(view)
        elif key.lower() in TAB_SHORTCUTS and any(tab.view is view for tab in self.host.tabs.values()):
            self.host.send_shortcut(*TAB_SHORTCUTS[key.lower()])
        else:
            return False
        return True

    def zoom(self, view: object, direction: int) -> None:
        view.set_zoom_level(zoomed(view.get_zoom_level(), direction))

    def on_scroll(self, view: object, event: object) -> bool:
        if not event.state & Gdk.ModifierType.CONTROL_MASK:
            return False
        vertical = {Gdk.ScrollDirection.UP: -1, Gdk.ScrollDirection.DOWN: 1}.get(event.direction, 0)
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            # A touchpad sends dozens of tiny steps: only a clear one counts.
            vertical = event.delta_y if abs(event.delta_y) >= 0.5 else 0
        if vertical:
            self.zoom(view, 1 if vertical < 0 else -1)
        return True

    # -- context menu -----------------------------------------------------
    def on_context_menu(self, view: object, menu: object, _event: object, hit: object) -> bool:
        kept = []
        for item in menu.get_items():
            if item.is_separator():
                kept.append(None)
                continue
            label = MENU_LABELS.get(item.get_stock_action())
            if label is not None:
                kept.append(WebKit2.ContextMenuItem.new_from_stock_action_with_label(
                    item.get_stock_action(), label))
        menu.remove_all()
        link = hit.get_link_uri() if hit.context_is_link() else None
        if link and self.host.allowed_untrusted_uri(link):
            self.append(menu, "Abrir em nova aba", lambda: self.host.open_link(link))
        for item in kept:
            last = menu.last()
            if item is not None:
                menu.append(item)
            elif last is not None and not last.is_separator():
                menu.append(WebKit2.ContextMenuItem.new_separator())
        if not (link or hit.context_is_editable() or hit.context_is_selection()):
            self.append(menu, "Salvar página como PDF", lambda: self.ask_for_pdf(view))
        return False

    @staticmethod
    def append(menu: object, label: str, run: object) -> None:
        action = Gio.SimpleAction.new("ordax-page", None)
        action.connect("activate", lambda *_args: run())
        menu.append(WebKit2.ContextMenuItem.new_from_gaction(action, label, None))

    # -- PDF --------------------------------------------------------------
    def on_print(self, view: object, _operation: object) -> bool:
        # A page may call print() in a loop: one question at a time.
        if not self.page_asking:
            self.ask_for_pdf(view)
        return True

    def ask_for_pdf(self, view: object) -> None:
        def answered(yes: bool) -> None:
            self.page_asking = False
            if yes:
                self.save_pdf(view)

        self.page_asking = True
        self.ask("Salvar esta página como PDF?", "O arquivo vai para Downloads.", "Salvar", answered)

    def save_pdf(self, view: object) -> None:
        try:
            path = pdf_destination(self.host.download_user_root, view.get_title())
        except (OSError, ValueError):
            self.tell("Não foi possível salvar o PDF em Downloads.")
            return
        settings = Gtk.PrintSettings()
        # "Print to File" is what GTK calls the printer that writes the PDF.
        settings.set_printer("Print to File")
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, GLib.filename_to_uri(path, None))
        page = Gtk.PageSetup()
        page.set_paper_size(Gtk.PaperSize.new("iso_a4"))
        operation = WebKit2.PrintOperation.new(view)
        operation.set_print_settings(settings)
        operation.set_page_setup(page)
        failed = []
        operation.connect("failed", lambda *_args: failed.append(True))
        operation.connect("finished", lambda *_args: self.tell(
            "Não foi possível salvar o PDF." if failed else f"PDF salvo em Downloads: {os.path.basename(path)}"))
        operation.print_()

    # -- downloads --------------------------------------------------------
    def download_state(self, item: dict) -> None:
        """The app's own question sits behind the page and expires unseen."""
        name, status = item["file_name"], item["status"]
        if status == "pending":
            self.ask(f"Baixar “{name}”?", "O arquivo vai para Downloads.", "Baixar",
                     lambda yes: self.answer_download(item["id"], yes))
        elif status == "saved":
            self.tell(f"Salvo em Downloads: {name}")
        elif status == "failed":
            self.tell(f"Não foi possível baixar: {name}")

    def answer_download(self, download_id: str, accepted: bool) -> None:
        try:
            self.host.handle_download_decision(
                "download.approve" if accepted else "download.cancel", download_id)
        except ValueError:
            # Already answered in the app, or the site's offer expired.
            pass

    # -- microphone and camera --------------------------------------------
    def on_permission_request(self, view: object, request: object) -> bool:
        if not isinstance(request, WebKit2.UserMediaPermissionRequest):
            request.deny()
            return True
        site = urlsplit(view.get_uri() or "").hostname or ""
        camera = bool(request.get_property("is-for-video-device"))
        if not site or (site, camera) in self.media_sites:
            request.allow() if site else request.deny()
            return True
        if self.page_asking:
            request.deny()
            return True

        def answered(yes: bool) -> None:
            self.page_asking = False
            # Until the next restart; a refusal may be asked again.
            if yes:
                self.media_sites.add((site, camera))
                request.allow()
            else:
                request.deny()

        what = "a câmera" if camera and not request.get_property("is-for-audio-device") else \
            "a câmera e o microfone" if camera else "o microfone"
        self.page_asking = True
        self.ask(f"Permitir que {site} use {what}?", "Vale até você reiniciar o sistema.", "Permitir", answered)
        return True

    # -- questions --------------------------------------------------------
    def ask(self, text: str, detail: str, accept: str, answered: object) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self.host.window, modal=True, message_type=Gtk.MessageType.QUESTION, text=text)
        dialog.format_secondary_text(detail)
        dialog.add_buttons("Cancelar", Gtk.ResponseType.NO, accept, Gtk.ResponseType.YES)
        self.show(dialog, answered)

    def tell(self, text: str) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self.host.window, modal=True, message_type=Gtk.MessageType.INFO, text=text)
        dialog.add_buttons("Fechar", Gtk.ResponseType.CLOSE)
        self.show(dialog, lambda _yes: None)

    @staticmethod
    def show(dialog: object, answered: object) -> None:
        dialog.get_style_context().add_class("ordax-owner-panel")

        def respond(_dialog: object, response: int) -> None:
            dialog.destroy()
            answered(response == Gtk.ResponseType.YES)

        dialog.connect("response", respond)
        dialog.show_all()
