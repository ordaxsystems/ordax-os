"""Behavioral source-isolated tests for the Native WebKit popup decision.

No GTK runtime is needed: the actual method AST is executed against fakes,
and the separate URI policy regression suite owns public-network filtering.
"""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

HOST = Path(__file__).resolve().parents[1] / "system/surface/runtime/native_internet_navigation.py"
MAX_TABS = 16


def load_native_popup_handler():
    tree = ast.parse(HOST.read_text(encoding="utf-8"))
    helpers = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in {"allocate_popup_tab_id", "page_made_uri", "is_attachment"}
    ]
    host = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "InternetNavigationHost"
    )
    methods = [
        node for node in host.body
        if isinstance(node, ast.FunctionDef)
        and node.name in {"on_decide_policy", "on_create_window", "on_close_window", "cycle_tab"}
    ]
    code = ast.Module(
        body=[
            *helpers,
            ast.ClassDef(
                name="IsolatedHost",
                bases=[],
                keywords=[],
                body=methods,
                decorator_list=[],
            ),
        ],
        type_ignores=[],
    )
    # The native module's GTK annotation types are intentionally unavailable.
    for node in ast.walk(code):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.returns = None
        if isinstance(node, ast.arg):
            node.annotation = None
    ast.fix_missing_locations(code)
    namespace = {
        "MAX_TABS": MAX_TABS,
        "WebKit2": SimpleNamespace(
            PolicyDecisionType=SimpleNamespace(
                NAVIGATION_ACTION=1,
                NEW_WINDOW_ACTION=2,
                RESPONSE=4,
            ),
        ),
        "allowed_external_uri": lambda uri: isinstance(uri, str)
        and uri.startswith("https://example.org/"),
    }
    namespace["BrowserTab"] = lambda **fields: SimpleNamespace(**fields)
    exec(compile(code, str(HOST), "exec"), namespace)
    return namespace["IsolatedHost"], namespace["allocate_popup_tab_id"]


class FakeDecision:
    def __init__(self, uri, gesture):
        self.uri = uri
        self.gesture = gesture
        self.ignored = 0

    def get_navigation_action(self):
        return SimpleNamespace(
            get_request=lambda: SimpleNamespace(get_uri=lambda: self.uri),
            is_user_gesture=lambda: self.gesture,
        )

    def ignore(self):
        self.ignored += 1


class InternetPopupPolicyTests(unittest.TestCase):
    def setUp(self):
        host_type, self.allocate_id = load_native_popup_handler()
        self.host = host_type()
        self.host.tabs = {"tab-1": object()}
        self.opened = []

        # The engine asks for the window only when the policy lets it through.
        def decided(uri, handled):
            if not handled:
                self.opened.append(uri)

        self.decided = decided

    def decide(self, uri, gesture, kind=2, source="tab-1"):
        decision = FakeDecision(uri, gesture)
        handled = self.host.on_decide_policy(None, decision, kind, source)
        if kind == 2:
            self.decided(uri, handled)
        return handled, decision

    def test_user_clicked_new_window_reaches_the_engine(self):
        # A login window may open empty and only then go to its address.
        for uri in ("https://example.org/guide", "", "about:blank"):
            handled, decision = self.decide(uri, True)
            self.assertFalse(handled, uri)
            self.assertEqual(decision.ignored, 0)

    def window_host(self):
        source = SimpleNamespace(guarded=True)
        views = {}

        def create(tab_id, opener=None):
            view = SimpleNamespace(opener=opener, signals={})
            view.connect = lambda name, *args: view.signals.update({name: args})
            views[tab_id] = view
            return view

        host = self.host
        host.tabs = {"tab-1": source}
        host.create_external_view = create
        host.tab_registry = SimpleNamespace(attach=host.tabs.__setitem__)
        host.active_tab_id = "tab-1"
        host.update_visibility = host.emit_snapshot = lambda: None
        host.close_tab = host.tabs.pop
        host.activate_tab = lambda tab_id: setattr(host, "active_tab_id", tab_id)
        return host, source

    @staticmethod
    def window(uri):
        return SimpleNamespace(get_request=lambda: SimpleNamespace(get_uri=lambda: uri))

    def test_login_window_is_a_tab_tied_to_its_opener(self):
        host, _source = self.window_host()
        opener = object()
        view = host.on_create_window(opener, self.window("https://example.org/login"), "tab-1")
        self.assertIs(view.opener, opener)
        self.assertTrue(host.tabs["popup-1"].guarded, "the shared content manager carries the filter")
        host.on_create_window(opener, self.window("about:blank"), "tab-1")
        self.assertEqual(host.tabs["popup-2"].url, "")
        handler, *extra = view.signals["close"]
        handler(view, *extra)
        self.assertNotIn("popup-1", host.tabs)
        self.assertEqual(host.active_tab_id, "tab-1")

    def test_window_without_filter_address_or_room_is_refused(self):
        host, source = self.window_host()
        self.assertIsNone(host.on_create_window(None, self.window("http://127.0.0.1/x"), "tab-1"))
        self.assertIsNone(host.on_create_window(None, self.window("https://example.org/"), "closed"))
        source.guarded = False
        self.assertIsNone(host.on_create_window(None, self.window("https://example.org/"), "tab-1"))
        source.guarded = True
        host.tabs.update({f"tab-{i}": object() for i in range(2, MAX_TABS + 1)})
        self.assertIsNone(host.on_create_window(None, self.window("https://example.org/"), "tab-1"))

    def test_next_and_previous_tab_wrap_around(self):
        host, _source = self.window_host()
        host.cycle_tab(1)
        self.assertEqual(host.active_tab_id, "tab-1")
        host.tabs.update({"tab-2": object(), "tab-3": object()})
        host.cycle_tab(-1)
        self.assertEqual(host.active_tab_id, "tab-3")
        host.cycle_tab(1)
        self.assertEqual(host.active_tab_id, "tab-1")

    def test_files_go_to_the_download_question(self):
        def respond(supported, disposition):
            calls = []
            headers = SimpleNamespace(get_one=lambda _name: disposition)
            handled = self.host.on_decide_policy(None, SimpleNamespace(
                is_mime_type_supported=lambda: supported,
                get_response=lambda: SimpleNamespace(get_http_headers=lambda: headers),
                download=lambda: calls.append("download")), 4, "tab-1")
            return handled, calls

        self.assertEqual(respond(True, None), (False, []))
        self.assertEqual(respond(True, "inline; filename=a.pdf"), (False, []))
        self.assertEqual(respond(True, " Attachment; filename=a.pdf"), (True, ["download"]))
        self.assertEqual(respond(False, None), (True, ["download"]))

    def test_scripted_or_disallowed_popup_cannot_open_tab(self):
        for url, gesture, source in [
            ("https://example.org/ad", False, "tab-1"),
            ("https://example.org/ad", True, "closed-tab"),
            ("http://127.0.0.1/private", True, "tab-1"),
            ("javascript:alert(1)", True, "tab-1"),
            ("blob:http://127.0.0.1/1234", True, "tab-1"),
        ]:
            with self.subTest(url=url, gesture=gesture, source=source):
                handled, decision = self.decide(url, gesture, source=source)
                self.assertTrue(handled)
                self.assertEqual(decision.ignored, 1)
                self.assertEqual(self.opened, [])

    def test_tab_limit_fails_closed(self):
        self.host.tabs.update({f"tab-{i}": object() for i in range(2, MAX_TABS + 1)})
        handled, decision = self.decide("https://example.org/docs", True)
        self.assertTrue(handled)
        self.assertEqual(decision.ignored, 1)
        self.assertEqual(self.opened, [])
        with self.assertRaisesRegex(ValueError, "tab limit"):
            self.allocate_id({f"popup-{i}" for i in range(1, MAX_TABS + 1)})

    def test_normal_navigation_uses_existing_browser_engine(self):
        handled, decision = self.decide("https://example.org/docs", False, kind=1)
        self.assertFalse(handled)
        self.assertEqual(decision.ignored, 0)
        self.assertEqual(self.opened, [])
        # Inline frames and files the page built itself.
        for uri in ("about:srcdoc", "about:blank", "blob:https://example.org/1234"):
            handled, decision = self.decide(uri, False, kind=1)
            self.assertFalse(handled, uri)
        handled, decision = self.decide("https://bad.example/", True, kind=1)
        self.assertTrue(handled)
        self.assertEqual(decision.ignored, 1)

    def test_unknown_policy_decisions_are_not_intercepted(self):
        handled, decision = self.decide("https://example.org/", True, kind=3)
        self.assertFalse(handled)
        self.assertEqual(decision.ignored, 0)


if __name__ == "__main__":
    unittest.main()
