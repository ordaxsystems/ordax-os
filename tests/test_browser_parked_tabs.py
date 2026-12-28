"""Tabs of the last session load only when they are looked at."""
import ast
from pathlib import Path
from types import SimpleNamespace
import tempfile
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from browser_session_store import load_browser_session, save_browser_session  # noqa: E402

SOURCE = ROOT / "system/surface/runtime/native_internet_navigation.py"
EVENTS = SimpleNamespace(STARTED=0, COMMITTED=2, FINISHED=3)


def isolated_host():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    tree.body = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            node.returns = None
        if isinstance(node, ast.arg):
            node.annotation = None
        if isinstance(node, ast.AnnAssign):
            node.annotation = ast.copy_location(ast.Name("object", ast.Load()), node)
    names = {"WebKit2": SimpleNamespace(LoadEvent=EVENTS), "MAX_TABS": 16, "allowed_external_uri": lambda uri: uri.startswith("https://")}
    exec(compile("from dataclasses import dataclass\n", "x", "exec"), names)
    exec(compile(tree, str(SOURCE), "exec"), names)
    return names["InternetNavigationHost"]


class View:
    def __init__(self):
        self.log = []

    def __getattr__(self, name):
        return lambda *values: self.log.append((name, *values)) or ""


class ParkedTabTests(unittest.TestCase):
    def setUp(self):
        host = self.host = isolated_host()()
        host.tabs, host.active_tab_id, host.find_active_tab_id = {}, None, None
        host.viewport = {"visible": True, "x": 0, "y": 0, "width": 800, "height": 600}
        host.page_tools = SimpleNamespace(fullscreen_view=None)
        host.placement = SimpleNamespace(put=lambda *_: None)
        host.external_content = SimpleNamespace(guard=lambda _view, ready: ready(True))
        host.valid_tab_id = lambda value: value
        host.create_external_view = lambda _tab: View()
        host.activate_browser_session = host.emit_snapshot = host.persist_session = lambda: None

        def attach(tab_id, tab):
            host.tabs[tab_id] = tab
            host.active_tab_id = tab_id
        host.tab_registry = SimpleNamespace(attach=attach, select=lambda tab_id: setattr(host, "active_tab_id", tab_id))

    def loads(self, tab_id):
        return [entry for entry in self.host.tabs[tab_id].view.log if entry[0] == "load_uri"]

    def test_only_the_tab_on_screen_loads(self):
        self.host.viewport["visible"] = False
        for number in (1, 2, 3):
            self.host.open_tab(f"tab-{number}", f"https://example.org/{number}", parked_title=f"Página {number}")
        self.host.viewport["visible"] = True
        self.host.activate_tab("tab-2")
        self.assertEqual([self.loads(f"tab-{number}") for number in (1, 2, 3)], [[], [("load_uri", "https://example.org/2")], []])
        self.assertEqual((self.host.tabs["tab-1"].url, self.host.tabs["tab-1"].title), ("https://example.org/1", "Página 1"))
        self.host.activate_tab("tab-1")
        self.host.activate_tab("tab-1")
        self.assertEqual(self.loads("tab-1"), [("load_uri", "https://example.org/1")])

    def test_a_restored_page_gives_way_to_the_one_just_asked_for(self):
        self.host.open_tab("tab-1", "https://example.org/old", parked_title="")
        self.host.open_tab("tab-2", "https://example.org/new")
        self.assertIn(("stop_loading",), self.host.tabs["tab-1"].view.log)
        self.assertTrue(self.host.tabs["tab-1"].parked)
        self.assertEqual(self.loads("tab-2"), [("load_uri", "https://example.org/new")])

    def test_a_page_that_arrived_or_was_asked_for_keeps_going_in_the_background(self):
        self.host.open_tab("tab-1", "https://example.org/old", parked_title="")
        self.host.on_load_changed(self.host.tabs["tab-1"].view, EVENTS.COMMITTED, "tab-1")
        self.host.open_tab("tab-2", "https://example.org/new")
        self.host.open_tab("tab-3", "https://example.org/newer")
        for tab_id in ("tab-1", "tab-2"):
            self.assertNotIn(("stop_loading",), self.host.tabs[tab_id].view.log)

    def test_names_survive_a_restart_and_older_files_still_open(self):
        with tempfile.TemporaryDirectory() as folder:
            path = f"{folder}/session.json"
            save_browser_session(path, ["https://a.example/"], 0, allow_url=lambda _url: True,
                                 titles={"https://a.example/": "x" * 500, "https://gone.example/": "não"})
            self.assertEqual(dict(load_browser_session(path, allow_url=lambda _url: True).titles), {"https://a.example/": "x" * 200})
            Path(path).write_text('{"version":1,"urls":["https://a.example/"],"activeIndex":0}', encoding="utf-8")
            self.assertEqual(dict(load_browser_session(path, allow_url=lambda _url: True).titles), {})


if __name__ == "__main__":
    unittest.main()
