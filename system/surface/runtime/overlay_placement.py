#!/usr/bin/env python3
"""Exact places for native views drawn over the Surface.

A Gtk.Overlay gives an aligned child its natural size, and WebKit reports the
height of the whole document as natural: long pages grew over the taskbar. The
area the Surface measured is the only answer here.
"""
from __future__ import annotations


class ExactPlacement:
    def __init__(self, overlay: object) -> None:
        self.overlay = overlay
        self.areas: dict = {}
        overlay.connect("get-child-position", self.on_child_position)

    def add(self, child: object) -> None:
        self.areas[child] = (0, 0, 1, 1)
        child.connect("destroy", lambda widget: self.areas.pop(widget, None))
        self.overlay.add_overlay(child)

    def put(self, child: object, area: dict) -> None:
        place = (area["x"], area["y"], area["width"], area["height"])
        if self.areas.get(child) == place:
            return
        self.areas[child] = place
        self.overlay.queue_resize()

    def on_child_position(self, _overlay: object, child: object, allocation: object) -> bool:
        place = self.areas.get(child)
        if place is None:
            return False
        allocation.x, allocation.y, allocation.width, allocation.height = place
        return True
