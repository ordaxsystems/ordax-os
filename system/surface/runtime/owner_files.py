#!/usr/bin/env python3
"""Plain Files window for the Owner Development USB.

The Files product lives in ordax-apps and needs its own signed component slot.
Until one is installed, Documentos, Imagens and Downloads opened nothing. This
window shows only the owner's own folders; it never leaves them, follows no
links, and "apagar" moves to a trash folder instead of deleting.
"""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
from zoneinfo import ZoneInfo

TRASH = ".Lixeira"
FOLDERS = ("Documentos", "Imagens", "Downloads")
TEXT_LIMIT = 512 * 1024
# Same dark ground, light ink and warm accent as the Surface around it.
STYLE = b"""
.ordax-files, .ordax-files list, .ordax-files textview text { background: #121a18; color: #f6f1e6; font-size: 14px; }
dialog.ordax-files, window.dialog.ordax-files { border: 1px solid #4a5752; }
.ordax-files row { border-bottom: 1px solid #26302d; }
.ordax-files row:hover { background: #1c2624; }
.ordax-files row:selected { background: #a84425; color: #ffffff; }
.ordax-files button { background: #222d2a; color: #f6f1e6; border: 1px solid #4a5752; border-radius: 10px;
  box-shadow: none; text-shadow: none; padding: 6px 14px; }
.ordax-files button:hover, .ordax-files button:focus { border-color: #d9764f; background: #2b3834; }
.ordax-files button:disabled { color: #7f8a85; background: transparent; border-style: dashed; }
.ordax-files entry { background: #1c2624; color: #f6f1e6; border: 1px solid #4a5752; border-radius: 10px; padding: 8px; }
"""
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"}


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}".replace(".", ",")
        value /= 1024
    return f"{value:.1f} GB".replace(".", ",")


def local_time(seconds: float, zone: str) -> str:
    """The stick's clock runs in UTC; the owner's zone is a Surface preference."""
    try:
        moment = datetime.fromtimestamp(seconds, ZoneInfo(zone))
    except (KeyError, OSError, ValueError):
        moment = datetime.fromtimestamp(seconds)
    return moment.strftime("%d/%m/%Y %H:%M")


class Shelf:
    """The owner's folders, addressed by a path relative to their home."""

    def __init__(self, root: str | os.PathLike) -> None:
        self.root = Path(root).resolve()

    def path(self, relative: str) -> Path:
        target = self.root / str(relative).strip("/")
        resolved = target.resolve()
        top = resolved.relative_to(self.root).parts[:1] if resolved.is_relative_to(self.root) else ()
        if resolved != target or (top and top[0] not in (*FOLDERS, TRASH)):
            raise PermissionError("Esta pasta não faz parte dos seus arquivos.")
        return target

    def list(self, relative: str = "") -> list[dict]:
        folder = self.path(relative)
        if folder == self.root:
            for name in FOLDERS:
                (self.root / name).mkdir(mode=0o700, exist_ok=True)
        rows = []
        for entry in os.scandir(folder):
            if entry.is_symlink() or (folder == self.root and entry.name not in FOLDERS) \
                    or (folder != self.root and entry.name.startswith(".")):
                continue
            info = entry.stat(follow_symlinks=False)
            rows.append({"name": entry.name, "folder": entry.is_dir(follow_symlinks=False),
                         "size": info.st_size, "changed": info.st_mtime})
        return sorted(rows, key=lambda row: (not row["folder"], row["name"].casefold()))

    @staticmethod
    def checked_name(name: str) -> str:
        name = name.strip()
        if not name or name in (".", "..") or "/" in name or "\0" in name or name.startswith(".") \
                or len(name.encode("utf-8")) > 200:
            raise ValueError("Escolha um nome simples, sem barra e sem começar com ponto.")
        return name

    def inside(self, relative: str) -> Path:
        target = self.path(relative)
        if target.parent == self.root or target == self.root:
            raise PermissionError("As pastas principais não podem ser alteradas.")
        return target

    def new_folder(self, relative: str, name: str) -> None:
        folder = self.path(relative)
        if folder == self.root:
            raise PermissionError("Entre em uma das pastas para criar outra.")
        (folder / self.checked_name(name)).mkdir(mode=0o700)

    def rename(self, relative: str, name: str) -> None:
        source = self.inside(relative)
        target = source.with_name(self.checked_name(name))
        if target.exists():
            raise FileExistsError("Já existe um item com esse nome.")
        source.rename(target)

    def trash(self, relative: str) -> str:
        source = self.inside(relative)
        folder = self.root / TRASH
        folder.mkdir(mode=0o700, exist_ok=True)
        target, number = folder / source.name, 1
        while target.exists():
            number += 1
            target = folder / f"{source.stem} ({number}){source.suffix}"
        source.rename(target)
        return target.name


class OwnerFilesWindow:
    def __init__(self, root: str) -> None:
        self.shelf = Shelf(root)
        self.window = None
        self.here = ""
        self.zone = "UTC"

    def open(self, relative: str = "", zone: str = "UTC") -> None:
        global Gdk, Gtk, GdkPixbuf
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, GdkPixbuf, Gtk  # type: ignore
        if self.window is None:
            self.build()
        self.zone = zone
        self.window.present()
        self.show(relative)

    def build(self) -> None:
        def button(label, action):
            item = Gtk.Button(label=label)
            item.connect("clicked", lambda _button: action())
            item.set_size_request(-1, 44)
            return item

        self.up = button("◀ Voltar", self.go_up)
        self.title = Gtk.Label(xalign=0)
        self.new = button("Nova pasta", self.ask_new_folder)
        self.rename = button("Renomear", self.ask_rename)
        self.remove = button("Mover para a lixeira", self.ask_trash)
        close = button("✕ Fechar", lambda: self.window.destroy())
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bar.set_border_width(6)
        bar.pack_start(self.up, False, False, 0)
        bar.pack_start(self.title, True, True, 8)
        for item in (self.new, self.rename, self.remove, close):
            bar.pack_start(item, False, False, 0)
        self.rows = Gtk.ListBox()
        self.rows.set_activate_on_single_click(False)
        self.rows.connect("row-activated", lambda _list, row: self.activate(row.item))
        self.rows.connect("row-selected", lambda _list, _row: self.sync_actions())
        self.message = Gtk.Label(xalign=0)
        self.message.set_line_wrap(True)
        self.message.set_margin_start(16)
        self.message.set_margin_top(8)
        self.message.set_margin_bottom(8)
        scroll = Gtk.ScrolledWindow()
        scroll.add(self.rows)
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        layout.pack_start(bar, False, False, 0)
        layout.pack_start(scroll, True, True, 0)
        layout.pack_start(self.message, False, False, 0)
        provider = Gtk.CssProvider()
        provider.load_from_data(STYLE)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window = Gtk.Window(title="Arquivos")
        self.window.get_style_context().add_class("ordax-files")
        self.window.set_default_size(1366, 768)
        self.window.set_decorated(False)
        self.window.add(layout)
        self.window.connect("destroy", self.on_destroy)
        self.window.show_all()

    def on_destroy(self, _window) -> None:
        self.window = None

    def attempt(self, action) -> bool:
        try:
            action()
            return True
        except (OSError, ValueError) as error:
            text = str(error) if not getattr(error, "errno", None) else (error.strerror or "erro")
            self.message.set_text(f"Não foi possível: {text}")
            return False

    def show(self, relative: str) -> None:
        relative = str(relative or "").strip("/")
        try:
            rows = self.shelf.list(relative)
        except (OSError, ValueError) as error:
            self.message.set_text(f"Não foi possível abrir: {error}")
            return
        self.here = relative
        for child in self.rows.get_children():
            self.rows.remove(child)
        for item in rows:
            row = Gtk.ListBoxRow()
            row.item = item
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            line.set_border_width(12)
            icon = Gtk.Image.new_from_icon_name(
                "folder" if item["folder"] else "text-x-generic", Gtk.IconSize.LARGE_TOOLBAR)
            line.pack_start(icon, False, False, 0)
            line.pack_start(Gtk.Label(label=item["name"], xalign=0), True, True, 0)
            line.pack_start(Gtk.Label(label="Pasta" if item["folder"] else human_size(item["size"])),
                            False, False, 0)
            line.pack_start(Gtk.Label(
                label=local_time(item["changed"], self.zone)), False, False, 0)
            row.add(line)
            self.rows.add(row)
        self.rows.show_all()
        self.title.set_text(" › ".join(["Seus arquivos", *filter(None, relative.split("/"))]))
        self.message.set_text("" if rows else "Esta pasta está vazia.")
        self.sync_actions()

    def selected(self):
        row = self.rows.get_selected_row()
        return row.item if row is not None else None

    def sync_actions(self) -> None:
        self.up.set_sensitive(bool(self.here))
        self.new.set_sensitive(bool(self.here))
        changeable = bool(self.here) and self.selected() is not None
        self.rename.set_sensitive(changeable)
        self.remove.set_sensitive(changeable)

    def child(self, item: dict) -> str:
        return f"{self.here}/{item['name']}".strip("/")

    def go_up(self) -> None:
        self.show(self.here.rpartition("/")[0])

    def activate(self, item: dict) -> None:
        if item["folder"]:
            self.show(self.child(item))
        else:
            self.attempt(lambda: self.preview(item))

    def preview(self, item: dict) -> None:
        path = self.shelf.path(self.child(item))
        if path.suffix.lower() in IMAGE_TYPES:
            try:
                picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 1100, 480, True)
            except Exception:
                raise ValueError("esta imagem não pôde ser aberta.") from None
            body = Gtk.Image.new_from_pixbuf(picture)
        else:
            if item["size"] > TEXT_LIMIT:
                raise ValueError("ainda não há aplicativo para abrir este arquivo.")
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise ValueError("ainda não há aplicativo para abrir este arquivo.") from None
            view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
            view.get_buffer().set_text(text)
            body = Gtk.ScrolledWindow()
            body.set_size_request(1000, 440)
            body.add(view)
        dialog = self.dialog(item["name"], (("Fechar", Gtk.ResponseType.CLOSE),))
        dialog.get_content_area().pack_start(body, True, True, 0)
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def dialog(self, title: str, buttons: tuple):
        dialog = Gtk.Dialog(title=title, transient_for=self.window, modal=True, decorated=False)
        dialog.get_style_context().add_class("ordax-files")
        dialog.get_content_area().set_border_width(16)
        dialog.get_content_area().set_spacing(12)
        dialog.get_content_area().pack_start(Gtk.Label(label=title, xalign=0), False, False, 0)
        for label, response in buttons:
            dialog.add_button(label, response).set_size_request(-1, 44)
        return dialog

    def ask_name(self, title: str, accept: str, value: str = "") -> str | None:
        dialog = self.dialog(title, (("Cancelar", Gtk.ResponseType.CANCEL), (accept, Gtk.ResponseType.OK)))
        entry = Gtk.Entry(text=value, activates_default=True)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.get_content_area().pack_start(entry, False, False, 0)
        dialog.show_all()
        answer = entry.get_text() if dialog.run() == Gtk.ResponseType.OK else None
        dialog.destroy()
        return answer

    def ask_new_folder(self) -> None:
        name = self.ask_name("Nome da nova pasta", "Criar")
        if name is not None and self.attempt(lambda: self.shelf.new_folder(self.here, name)):
            self.show(self.here)

    def ask_rename(self) -> None:
        item = self.selected()
        name = self.ask_name("Novo nome", "Renomear", item["name"]) if item else None
        if name is not None and self.attempt(lambda: self.shelf.rename(self.child(item), name)):
            self.show(self.here)

    def ask_trash(self) -> None:
        item = self.selected()
        if item is None:
            return
        dialog = self.dialog(f"Mover “{item['name']}” para a lixeira?",
                             (("Cancelar", Gtk.ResponseType.CANCEL), ("Mover", Gtk.ResponseType.OK)))
        dialog.show_all()
        answer = dialog.run()
        dialog.destroy()
        if answer == Gtk.ResponseType.OK and self.attempt(lambda: self.shelf.trash(self.child(item))):
            self.show(self.here)
            self.message.set_text("Movido para a lixeira.")
