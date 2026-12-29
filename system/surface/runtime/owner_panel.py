#!/usr/bin/env python3
"""Room for the Owner Development windows inside the desktop.

The kiosk compositor gives every top-level window the whole screen, so the
browser, the files and the remote access page used to hide the taskbar and the
clock. They are now children of the Surface window, placed over the area the
Surface reports as free.
"""
from __future__ import annotations

# The ring ground, ink and amber of the Surface around it (tokens.css, --ordax-concept-*).
STYLE = b"""
.ordax-owner-panel, .ordax-owner-panel list, .ordax-owner-panel textview text { background: #051d23; color: #f6f3e7; font-size: 15px; }
dialog.ordax-owner-panel, window.dialog.ordax-owner-panel { border: 1px solid #37494e; }
.ordax-owner-panel row { border-bottom: 1px solid #1e3339; padding: 6px 4px; }
.ordax-owner-panel row:hover { background: #0f272d; }
.ordax-owner-panel row:selected { background: #3f3a2b; color: #f6f3e7; box-shadow: inset 3px 0 #f4b26a; }
.ordax-owner-panel button { background: #19302f; color: #f6f3e7; border: 1px solid #37494e; border-radius: 22px;
  box-shadow: none; text-shadow: none; padding: 8px 18px; }
.ordax-owner-panel button:hover, .ordax-owner-panel button:focus { border-color: #f4b26a; background: #243b3b; }
.ordax-owner-panel button:disabled { color: #8fa3a2; background: transparent; border-style: dashed; }
.ordax-owner-panel button.ordax-primary { background: #f4b26a; color: #04161f; border-color: #f4b26a; font-weight: 600; }
.ordax-owner-panel button.ordax-primary:hover, .ordax-owner-panel button.ordax-primary:focus { background: #f6f3e7; }
.ordax-owner-panel button.ordax-primary:disabled { color: #8fa3a2; background: transparent; }
.ordax-owner-panel entry { background: #f7f5ef; color: #1c2422; caret-color: #1c2422; border: 1px solid #8a7a62; border-radius: 24px; padding: 10px 18px; box-shadow: none; }
.ordax-owner-panel entry:focus { border-color: #f4b26a; box-shadow: 0 0 0 2px #f4b26a; }
.ordax-owner-panel.ordax-page {
  background-color: #04161f;
  background-image: radial-gradient(circle at 50% 34%, rgba(214,140,62,0.26), rgba(214,140,62,0) 34%),
    radial-gradient(circle at 92% 82%, rgba(20,92,52,0.72), rgba(20,92,52,0) 56%),
    radial-gradient(circle at 8% 20%, rgba(8,58,104,0.78), rgba(8,58,104,0) 60%); }
.ordax-ring { min-width: 72px; min-height: 72px; border: 3px solid #f4b26a; border-radius: 50%;
  box-shadow: 0 0 30px rgba(244,160,80,0.55), inset 0 0 22px rgba(244,160,80,0.34); }
.ordax-ring.off { border-color: #6d7a78; box-shadow: none; }
.ordax-title { font-size: 32px; font-weight: 600; }
.ordax-lead { color: #e3ecec; font-size: 17px; }
.ordax-muted { color: #c3d0cf; font-size: 14px; }
.ordax-code { font-size: 24px; }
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

    def add(self, name: str, panel: object) -> None:
        """A panel that places itself: its window is not a child of this one."""
        self.panels[name] = panel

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
        place = whole if self.full else self.area
        if hasattr(panel, "put"):
            panel.put(place)
        else:
            self.placement.put(panel, place)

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
