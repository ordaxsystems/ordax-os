"""Real lazy untrusted WebKit context behavior without GTK on the CI host."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "system/surface/runtime/external_web_content.py"


class ExternalWebContentTests(unittest.TestCase):
    def test_context_is_lazy_isolated_and_singleton(self):
        created = {"managers": [], "contexts": [], "signals": []}

        class DataManager:
            def __init__(self, **kwargs):
                created["managers"].append(kwargs)

        class WebContext:
            @staticmethod
            def new_with_website_data_manager(manager):
                instance = types.SimpleNamespace()
                instance.manager = manager
                instance.set_preferred_languages = lambda languages: setattr(instance, "languages", languages)
                instance.stored = []
                instance.get_cookie_manager = lambda: types.SimpleNamespace(
                    set_persistent_storage=lambda *args: instance.stored.append(args))
                instance.connect = lambda name, callback: created["signals"].append((name, callback))
                created["contexts"].append(instance)
                return instance

        module = importlib.util.module_from_spec(
            importlib.util.spec_from_file_location("external_web_content", MODULE)
        )
        module.__spec__.loader.exec_module(module)
        webkit = types.SimpleNamespace(
            WebsiteDataManager=DataManager, WebContext=WebContext,
            CookiePersistentStorage=types.SimpleNamespace(SQLITE="sqlite"))
        gi = types.ModuleType("gi")
        repository = types.ModuleType("gi.repository")
        repository.WebKit2 = webkit
        gi.repository = repository
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(
            sys.modules, {"gi": gi, "gi.repository": repository}
        ):
            profile = os.path.join(folder, "browser")
            cache = os.path.join(folder, "cache")
            callback = lambda *_args: None
            external = module.ExternalWebContent(profile, cache, callback)
            self.assertEqual(created["contexts"], [])
            self.assertFalse(os.path.exists(os.path.join(profile, "default")))
            first = external.context()
            self.assertIs(first, external.context())
            self.assertEqual(len(created["contexts"]), 1)
            self.assertEqual(
                created["managers"],
                [{
                    "base_data_directory": os.path.join(profile, "default", "data"),
                    "base_cache_directory": os.path.join(cache, "default"),
                }],
            )
            self.assertEqual(created["signals"], [("download-started", callback)])
            self.assertEqual(first.languages, ["pt-BR", "en-US"])
            # Logins survive a restart, in the private profile of external pages.
            self.assertEqual(first.stored, [(os.path.join(profile, "default", "data", "cookies.sqlite"), "sqlite")])
            self.assertFalse(os.path.exists(os.path.join(profile, "surface", "data")))

    def test_external_module_does_not_import_surface_or_browser_product(self):
        text = MODULE.read_text(encoding="utf-8")
        self.assertNotIn("from ordax_browser_host import", text)
        self.assertNotIn("from browser_session_store import", text)
        self.assertNotIn("WebView.new_with", text)
        self.assertNotIn("register_script_message_handler", text)
        self.assertIn("from gi.repository import WebKit2", text)

    def guard_with(self, save_finish):
        module = importlib.util.module_from_spec(
            importlib.util.spec_from_file_location("external_web_content", MODULE)
        )
        module.__spec__.loader.exec_module(module)
        saves = []

        class Store:
            @staticmethod
            def new(_path):
                return types.SimpleNamespace(
                    save=lambda _id, _rules, _cancel, done: saves.append(done),
                    save_finish=save_finish)

        class Error(Exception):
            message = "disk full"

        repository = types.ModuleType("gi.repository")
        repository.WebKit2 = types.SimpleNamespace(UserContentFilterStore=Store)
        repository.GLib = types.SimpleNamespace(
            Error=Error, Bytes=types.SimpleNamespace(new=lambda data: data))
        gi = types.ModuleType("gi")
        gi.repository = repository
        return module.ExternalWebContent("/p", "/c", None), saves, Store, Error, {
            "gi": gi, "gi.repository": repository}

    def view(self, log):
        manager = types.SimpleNamespace(add_filter=lambda item: log.append(item))
        return types.SimpleNamespace(get_user_content_manager=lambda: manager)

    def test_every_view_gets_the_filter_before_it_may_load(self):
        external, saves, store, _error, modules = self.guard_with(lambda _result: "filter")
        log = []
        with mock.patch.dict(sys.modules, modules):
            external.guard(self.view(log), log.append)
            external.guard(self.view(log), log.append)
            self.assertEqual((len(saves), log), (1, []))
            saves[0](store.new(""), None)
            self.assertEqual(log, ["filter", True, "filter", True])
            external.guard(self.view(log), log.append)
        self.assertEqual((len(saves), log[4:]), (1, ["filter", True]))

    def test_without_the_filter_nothing_loads_and_the_next_view_retries(self):
        def fail(_result):
            raise error()
        external, saves, store, error, modules = self.guard_with(fail)
        log = []
        with mock.patch.dict(sys.modules, modules):
            external.guard(self.view(log), log.append)
            saves[0](store.new(""), None)
            self.assertEqual(log, [False])
            external.guard(self.view(log), log.append)
        self.assertEqual(len(saves), 2)


if __name__ == "__main__":
    unittest.main()
