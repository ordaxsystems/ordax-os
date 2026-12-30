#!/usr/bin/env python3
"""Unprivileged web-content context, independent of the trusted Surface boot.

The OrdaX OS owns the engine/security boundary. This module does not install,
activate or own the removable Internet product. In particular, no WebContext
for external sites is created until a user-initiated browser or account action.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Callable

# Content-blocker syntax: no alternation, so one rule per prefix. The engine
# matches the address it is about to request, already normalized (127.1, hex
# and percent-encoded forms all arrive as 127.0.0.1), redirects included.
PRIVATE_HOST_PATTERNS = (
    r"[^/:.]*\.?[:/]", r"[^/:]*\.localhost\.?[:/]", r"[^/:]*\.local\.?[:/]",
    r"[^/:]*\.home\.arpa\.?[:/]",
    r"0\.", r"10\.", r"127\.", r"169\.254\.", r"192\.168\.",
    r"172\.1[6-9]\.", r"172\.2[0-9]\.", r"172\.3[01]\.",
    r"100\.6[4-9]\.", r"100\.[7-9][0-9]\.", r"100\.1[01][0-9]\.", r"100\.12[0-7]\.", r"\[",
)


def private_network_rules() -> bytes:
    return json.dumps([
        {"trigger": {"url-filter": f"^[a-z]+://{host}"}, "action": {"type": "block"}}
        for host in PRIVATE_HOST_PATTERNS
    ]).encode("ascii")


class ExternalWebContent:
    """Lazy WebKit context with independent, private data and cache roots."""

    def __init__(self, profile_root: str, cache_root: str, download_started: Callable) -> None:
        self.profile_root = os.path.abspath(profile_root)
        self.cache_root = os.path.abspath(cache_root)
        self.download_started = download_started
        self._context = None
        self._filter = None
        self._waiting: list = []

    def context(self):
        if self._context is not None:
            return self._context

        # The privileged Surface uses a completely separate context/profile.
        # Never attach the Surface's user-content manager or native bridge.
        from gi.repository import WebKit2

        profile_data = os.path.join(self.profile_root, "default", "data")
        profile_cache = os.path.join(self.cache_root, "default")
        os.makedirs(profile_data, mode=0o700, exist_ok=True)
        os.makedirs(profile_cache, mode=0o700, exist_ok=True)
        manager = WebKit2.WebsiteDataManager(
            base_data_directory=profile_data,
            base_cache_directory=profile_cache,
        )
        context = WebKit2.WebContext.new_with_website_data_manager(manager)
        # Without a file the engine keeps cookies in memory: every update of the
        # system signed the owner out of every site.
        context.get_cookie_manager().set_persistent_storage(
            os.path.join(profile_data, "cookies.sqlite"), WebKit2.CookiePersistentStorage.SQLITE)
        context.set_preferred_languages(["pt-BR", "en-US"])
        context.connect("download-started", self.download_started)
        self._context = context
        return context

    def guard(self, view, done: Callable[[bool], None]) -> None:
        """Keep a page away from the OS control server and the owner's LAN.

        The address policy covers navigations only: images, frames, fetch and
        sockets belong to the engine, and no WebView signal can stop them. The
        caller loads nothing until done(True); done(False) means load nothing.
        """
        if self._filter is not None:
            view.get_user_content_manager().add_filter(self._filter)
            done(True)
            return
        self._waiting.append((view, done))
        if len(self._waiting) > 1:
            return
        from gi.repository import GLib, WebKit2

        def saved(source, result) -> None:
            waiting, self._waiting = self._waiting, []
            try:
                self._filter = source.save_finish(result)
            except GLib.Error as exc:
                print(f"ordax-web: private network filter failed: {exc.message}",
                      file=sys.stderr, flush=True)
            for waiting_view, waiting_done in waiting:
                if self._filter is not None:
                    waiting_view.get_user_content_manager().add_filter(self._filter)
                waiting_done(self._filter is not None)

        store = WebKit2.UserContentFilterStore.new(os.path.join(self.cache_root, "web-filter"))
        store.save("private-network", GLib.Bytes.new(private_network_rules()), None, saved)
