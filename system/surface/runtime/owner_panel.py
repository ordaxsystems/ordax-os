#!/usr/bin/env python3
"""Room for the Owner Development windows inside the desktop.

The kiosk compositor gives every top-level window the whole screen, so the
browser, the files and the remote access page used to hide the taskbar and the
clock. They are now children of the Surface window, placed over the area the
Surface reports as free.
"""
from __future__ import annotations

# Same dark ground, light ink and warm accent as the Surface around it.
STYLE = b"""
.ordax-owner-panel, .ordax-owner-panel list, .ordax-owner-panel textview text { background: #121a18; color: #f6f1e6; font-size: 14px; }
dialog.ordax-owner-panel, window.dialog.ordax-owner-panel { border: 1px solid #4a5752; }
.ordax-owner-panel row { border-bottom: 1px solid #26302d; }
.ordax-owner-panel row:hover { background: #1c2624; }
.ordax-owner-panel row:selected { background: #a84425; color: #ffffff; }
.ordax-owner-panel button { background: #222d2a; color: #f6f1e6; border: 1px solid #4a5752; border-radius: 10px;
  box-shadow: none; text-shadow: none; padding: 6px 14px; }
.ordax-owner-panel button:hover, .ordax-owner-panel button:focus { border-color: #d9764f; background: #2b3834; }
.ordax-owner-panel button:disabled { color: #7f8a85; background: transparent; border-style: dashed; }
.ordax-owner-panel entry { background: #1c2624; color: #f6f1e6; border: 1px solid #4a5752; border-radius: 10px; padding: 8px; }
"""
SIDE_MAX = 16384


def checked_area(payload: dict) -> dict:
    if set(payload) != {"type", "x", "y", "width", "height"}:
        raise ValueError("owner panel area fields are invalid")
    area = {key: payload[key] for key in ("x", "y", "width", "height")}
    if any(type(value) is not int or not 0 <= value <= SIDE_MAX for value in area.values()) \
            or area["width"] < 200 or area["height"] < 150:
        raise ValueError("owner panel area is invalid")
    return area


class OwnerPanels:
    """At most one panel is on screen; the others keep running, hidden."""

    def __init__(self, placement: object, window: object, announce: object) -> None:
        self.placement = placement
        self.window = window
        self.announce = announce
        self.area: dict | None = None
        self.panels: dict[str, object] = {}
        self.current: str | None = None
        self.suspended = False
        self.full = False
        self.provider = None

    def create(self, name: str) -> object:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk, Gtk  # type: ignore

        panels = self

        class Panel(Gtk.EventBox):
            """The part of Gtk.Window the owner tools use."""

            def present(self) -> None:
                panels.show(name)

        panel = Panel()
        if self.provider is None:
            self.provider = Gtk.CssProvider()
            self.provider.load_from_data(STYLE)
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        panel.get_style_context().add_class("ordax-owner-panel")
        panel.connect("destroy", lambda _panel: self.forget(name))
        self.panels[name] = panel
        self.placement.add(panel)
        return panel

    def forget(self, name: str) -> None:
        self.panels.pop(name, None)
        if self.current == name:
            self.current = None
            self.announce(None)

    def place(self, area: dict) -> None:
        self.area = area
        for panel in self.panels.values():
            self.fit(panel)

    def fill_screen(self, full: bool) -> None:
        """A page in full screen covers the taskbar too, until it leaves."""
        if self.full != full:
            self.full = full
            for panel in self.panels.values():
                self.fit(panel)

    def fit(self, panel: object) -> None:
        if self.full or self.area is None:
            width, height = self.window.get_size()
            whole = {"x": 0, "y": 0, "width": width, "height": height}
            self.area = self.area or whole
        self.placement.put(panel, whole if self.full else self.area)

    def show(self, name: str) -> None:
        self.current = name
        self.suspended = False
        self.sync()
        self.announce(name)

    def hide(self) -> None:
        if self.current is None:
            return
        self.current = None
        self.sync()
        self.announce(None)

    def suspend(self, suspended: bool) -> None:
        """Step aside while a Surface popover needs the same place."""
        self.suspended = suspended
        self.sync()

    def sync(self) -> None:
        for name, panel in self.panels.items():
            visible = name == self.current and not self.suspended
            if visible:
                self.fit(panel)
            panel.set_visible(visible)
            if visible and panel.get_child() is not None:
                panel.get_child().child_focus(0)
