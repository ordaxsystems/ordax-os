import http.client
import importlib.util
import io
import json
import tempfile
import threading
import unittest
import urllib.error
from functools import partial
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ordax_owner_brain_host", ROOT / "system/surface/runtime/native_host_server.py")
host = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(host)
import owner_brain  # noqa: E402

CONFIG = {"url": "https://ia.example/v1/chat/completions", "model": "m", "key": "chave-de-teste"}
QUESTION = {"system": "regras", "history": [{"user": "volume 30", "assistant": "feito"}], "user": "oi"}


class Answer(io.BytesIO):
    def __init__(self, content):
        super().__init__(json.dumps({"choices": [{"message": {"content": content}}]}).encode())


class OwnerBrainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)

    def configure(self, value=CONFIG, mode=0o600):
        path = self.state / owner_brain.CONFIG
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
        path.chmod(mode)

    def test_only_a_private_complete_https_choice_counts(self):
        self.assertIsNone(owner_brain.load(self.state))
        self.configure()
        self.assertEqual(owner_brain.load(self.state), CONFIG)
        self.configure(mode=0o644)
        with self.assertRaises(ValueError):
            owner_brain.load(self.state)
        for broken in ("{", [], {**CONFIG, "extra": "x"}, {**CONFIG, "key": ""}, {**CONFIG, "key": "a\nb"},
                       {**CONFIG, "url": "http://ia.example/"}, {**CONFIG, "url": "https://u:p@ia.example/"}):
            self.configure(broken)
            with self.assertRaises(ValueError):
                owner_brain.load(self.state)

    def test_sends_the_conversation_and_returns_one_text(self):
        sent = []

        def opener(request, timeout):
            sent.append((request, timeout))
            return Answer("pronto")

        self.assertEqual(owner_brain.answer(CONFIG, QUESTION, opener), "pronto")
        request, timeout = sent[0]
        self.assertEqual((request.full_url, request.get_method(), timeout), (CONFIG["url"], "POST", 20))
        self.assertEqual(request.get_header("Authorization"), "Bearer chave-de-teste")
        body = json.loads(request.data)
        self.assertEqual(set(body), {"model", "stream", "max_completion_tokens", "messages"})
        self.assertEqual(body["messages"], [{"role": role, "content": text} for role, text in (
            ("system", "regras"), ("user", "volume 30"), ("assistant", "feito"), ("user", "oi"))])

    def test_failures_become_one_plain_reason(self):
        def failing(error):
            def opener(_request, timeout):
                raise error
            return opener

        for code, reason in ((401, "refused"), (402, "limit"), (429, "limit"), (500, "unavailable"), (404, "unavailable")):
            error = urllib.error.HTTPError(CONFIG["url"], code, "x", {}, io.BytesIO(b"segredo"))
            with self.assertRaises(owner_brain.BrainError) as caught:
                owner_brain.answer(CONFIG, QUESTION, failing(error))
            self.assertEqual(str(caught.exception), reason)
        for opener in (failing(TimeoutError()), lambda _r, timeout: Answer(""), lambda _r, timeout: io.BytesIO(b"[]"),
                       lambda _r, timeout: io.BytesIO(b"x" * (owner_brain.MAX_ANSWER + 2))):
            with self.assertRaises(owner_brain.BrainError) as caught:
                owner_brain.answer(CONFIG, QUESTION, opener)
            self.assertEqual(str(caught.exception), "unavailable")

    def test_a_redirect_never_receives_the_key(self):
        seen = []

        class Redirect(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/outro")
                self.end_headers()

            def do_GET(self):
                seen.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Redirect)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/primeiro"
        with self.assertRaises(owner_brain.BrainError):
            owner_brain.answer({**CONFIG, "url": url}, QUESTION)
        self.assertEqual(seen, ["/primeiro"])

    def test_the_host_answers_only_the_unlocked_owner_profile(self):
        (self.state / "index.html").write_text("x", encoding="utf-8")
        server = host.NativeHostServer(
            ("127.0.0.1", 0), partial(host.NativeHostHandler, directory=str(self.state)), user_root=str(self.state),
            power_request_path=str(self.state / "power-request"), network_session_dir=str(self.state))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        server.owner_state_roots = (str(self.state),)
        server.local_session_locked = False
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def post(body=QUESTION, headers=None):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            connection.request("POST", owner_brain.PATH, json.dumps(body), {"Content-Type": "application/json", **(headers or {})})
            response = connection.getresponse()
            data = response.read()
            connection.close()
            return response.status, json.loads(data) if data else None

        self.assertEqual(post()[0], 404)  # any other profile
        server.owner_dev_apps = object()
        self.assertEqual(post(), (204, None))
        turn = QUESTION["history"][0]
        for broken in ({"url": "https://x"}, {"history": None}, {"history": [turn] * 4}, {"history": [{**turn, "role": "system"}]},
                       {"history": ["x"]}, {"user": ""}):
            self.assertEqual(post({**QUESTION, **broken})[0], 400)
        self.assertEqual(post(headers={"Origin": "https://pagina.example"})[0], 403)
        self.configure(mode=0o644)
        self.assertEqual(post(), (502, {"reason": "misconfigured"}))
        self.configure()
        original, owner_brain.answer = owner_brain.answer, lambda config, payload: payload["user"] + config["model"]
        self.addCleanup(setattr, owner_brain, "answer", original)
        self.assertEqual(post(), (200, {"text": "oim"}))
        server.local_session_locked = True
        self.assertEqual(post()[0], 423)


if __name__ == "__main__":
    unittest.main()
