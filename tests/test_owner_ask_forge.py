import importlib.util
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ordax_ask_forge_host", ROOT / "system/surface/runtime/native_host_server.py")
host = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(host)
import owner_ai  # noqa: E402
import owner_ask_forge  # noqa: E402
from owner_ask_forge import ForgeRefused  # noqa: E402

RELAY = "https://relay.example"
KEY = "chave-do-aparelho"
ACCOUNTS = [{"conta": "chatgpt/principal", "nome": "ChatGPT", "ligada": True}, {"conta": "muse/principal", "nome": "Muse", "ligada": True},
            {"conta": "claude/principal", "nome": "Claude", "ligada": False}, {"conta": 7}, "x"]


def pedido(**changes):
    return {"id": "p1", "texto": "um app de calculadora", "conta": "chatgpt/principal", "nome": "ChatGPT", "estado": "esperando",
            "resposta": None, "erro": None, "criado_em": "2026-12-29T10:00:00Z", "respondido_em": None, **changes}


class Relay:
    """The server of the contract, kept in memory."""

    def __init__(self):
        self.main = "chatgpt/principal"
        self.orders = []
        self.requests = []
        self.fail = None
        self.devices = {"padrao": None, "aparelhos": [
            {"id": "dev_pc", "nome": "OrdaX PC", "tipo": "computador", "apelidos": ["escritório"], "ligado": True, "este": False},
            {"id": "dev_x", "nome": "Coisa", "tipo": "geladeira"}, 3]}

    def __call__(self, request, timeout):
        self.requests.append(request)
        method, path = request.get_method(), request.full_url.removeprefix(RELAY)
        if isinstance(self.fail, Exception):
            raise self.fail
        if self.fail:
            code, body = self.fail
            raise urllib.error.HTTPError(request.full_url, code, "x", {}, io.BytesIO(body))
        body = json.loads(request.data) if request.data else None
        if (method, path) == ("GET", "/v1/pedidos"):
            answer = {"principal": self.main, "contas": ACCOUNTS, "pedidos": self.orders}
        elif (method, path) == ("PUT", "/v1/pedidos/principal"):
            self.main = body["conta"]
            answer = {"principal": self.main}
        elif (method, path) == ("POST", "/v1/pedidos"):
            answer = pedido(id=f"p{len(self.orders) + 1}", texto=body["texto"])
            if body.get("aparelho") == "dev_pc":
                answer.update(conta="aparelho", nome="Computador", aparelho="Computador", estado="respondido", resposta="Abri o Youtube no Computador.")
            self.orders.insert(0, answer)
        elif path == "/v1/aparelhos":
            self.devices.update({} if body is None else {"padrao": body["padrao"]})
            answer = self.devices
        else:
            raise AssertionError((method, path))
        return io.BytesIO(json.dumps(answer).encode())


class AskForgeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        self.now = 1000.0
        self.relay = Relay()
        self.ask = owner_ask_forge.AskForge(self.relay, lambda: self.now)

    def pair(self):
        path = self.state / owner_ai.DEVICE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"relayUrl": RELAY + "/", "key": KEY, "name": "n", "id": "d"}))

    def do(self, action, **fields):
        return self.ask.serve(self.state, {"action": action, **fields})

    def refused(self, action, **fields):
        with self.assertRaises(ForgeRefused) as caught:
            self.do(action, **fields)
        return caught.exception.reason, caught.exception.message

    def test_nothing_leaves_without_the_link_or_the_choice(self):
        self.assertEqual(self.do("news"), {"paired": False, "on": False, "name": None, "waiting": 0, "orders": []})
        self.assertFalse(self.do("status")["paired"])
        self.assertIsNone(self.do("send", text="oi"))
        self.assertEqual(self.refused("choose", account="chatgpt/principal")[0], "forge-unpaired")
        self.pair()
        self.assertTrue(self.do("news")["paired"])
        self.assertIsNone(self.do("send", text="oi"))
        self.assertEqual(self.relay.requests, [])

    def test_the_owner_chooses_and_goes_back_to_the_api(self):
        self.pair()
        now = self.do("status")
        self.assertEqual((now["main"], [(item["name"], item["on"]) for item in now["accounts"]]),
                         ("chatgpt/principal", [("ChatGPT", True), ("Muse", True), ("Claude", False)]))
        self.assertFalse(now["on"])
        self.assertEqual(self.do("choose", account="muse/principal"), {"on": True, "name": "Muse"})
        self.assertEqual(self.relay.main, "muse/principal")
        self.assertTrue(self.do("news")["on"])
        self.assertEqual(self.refused("choose", account="outra/conta")[0], "forge-says")
        self.assertEqual((self.state / owner_ask_forge.FILE).stat().st_mode & 0o777, 0o600)
        self.do("use-api")
        self.assertIsNone(self.do("send", text="oi"))
        self.assertFalse([request for request in self.relay.requests if request.get_method() == "POST"])

    def test_the_request_goes_with_this_computers_key_and_the_answer_comes_later(self):
        self.pair()
        self.do("choose", account="chatgpt/principal")
        order = self.do("send", text=" um app de calculadora ")
        self.assertEqual((order["state"], order["name"], order["finished"]), ("esperando", "ChatGPT", False))
        sent = self.relay.requests[-1]
        self.assertEqual((sent.get_method(), sent.get_header("Authorization"), sent.get_header("User-agent"), json.loads(sent.data)),
                         ("POST", f"Bearer {KEY}", "ordax-forge-link/1", {"texto": "um app de calculadora", "tentou": True}))
        self.relay.orders[0].update(erro="Nenhum aparelho pode entregar agora.")
        news = self.do("news")
        self.assertEqual((news["waiting"], news["orders"][0]["error"]), (1, "Nenhum aparelho pode entregar agora."))
        # Another desktop start: what was asked is still remembered.
        self.ask = owner_ask_forge.AskForge(self.relay, lambda: self.now)
        self.relay.orders[0].update(estado="respondido", resposta="Está pronto.\n\x1b[2Jrm -rf /", erro=None)
        news = self.do("news")
        self.assertEqual((news["waiting"], news["orders"][0]["reply"], news["orders"][0]["finished"]), (0, "Está pronto.\n[2Jrm -rf /", True))
        before = len(self.relay.requests)
        self.assertEqual(self.do("news")["orders"], [])
        self.assertEqual(len(self.relay.requests), before)  # nothing under way: no network
        self.assertEqual(self.do("orders")["orders"][0]["id"], "p1")

    def test_a_big_request_is_followed_until_the_job_ends(self):
        self.pair()
        self.do("choose", account="chatgpt/principal")
        self.do("send", text="um vídeo")
        job = {"id": "t1", "titulo": "Vídeo", "estado": "andando", "feitas": 3, "total": 8, "projeto": "Bíblia", "projeto_id": "x"}
        self.relay.orders[0].update(estado="respondido", resposta="Montei o plano.", tarefa=job)
        news = self.do("news")
        self.assertEqual((news["waiting"], news["orders"][0]["job"]),
                         (1, {"title": "Vídeo", "state": "andando", "done": 3, "total": 8, "project": "Bíblia"}))
        job.update(estado="pronta", feitas=8, projeto=None)
        news = self.do("news")
        self.assertEqual((news["waiting"], news["orders"][0]["finished"], news["orders"][0]["job"]["project"]), (0, True, None))
        self.assertIsNone(owner_ask_forge.job_of({"estado": "outro"}))

    def test_an_order_that_never_ends_or_vanished_stops_being_followed(self):
        self.pair()
        self.do("choose", account="chatgpt/principal")
        self.do("send", text="a")
        self.now += owner_ask_forge.WAIT_SECONDS + 1
        self.assertEqual(self.do("news")["waiting"], 0)
        self.do("send", text="b")
        self.relay.orders.clear()
        self.assertEqual(self.do("news")["waiting"], 0)

    def test_the_refusals_in_plain_words_and_never_the_key(self):
        self.pair()
        self.do("choose", account="chatgpt/principal")
        self.do("send", text="a")
        says = lambda text: json.dumps({"error": {"message": text}}).encode()
        for fail, expected in (((404, b""), ("forge-old-orders", None)), ((401, says("x")), ("forge-refused", None)),
                               ((409, says("Escolha a IA principal.")), ("forge-says", "Escolha a IA principal.")),
                               ((400, says(f"chave {KEY}")), ("forge-says", None)), ((409, b"<html>"), ("forge-says", None)),
                               ((500, says("x")), ("forge-silent", None)), ((302, b""), ("forge-silent", None)),
                               (TimeoutError(), ("forge-silent", None))):
            self.relay.fail = fail
            self.assertEqual(self.refused("send", text="oi"), expected)
            news = self.do("news")  # out of reach is not an end
            self.assertEqual((news["paired"], news["on"], news["waiting"], news["orders"]), (True, True, 1, []))

    def test_only_the_known_questions(self):
        for payload in ({}, {"action": "send"}, {"action": "send", "text": ""}, {"action": "send", "text": "a" * 6001}, {"action": "_call"},
                        {"action": "news", "x": 1}, {"action": "choose", "account": 1}, {"action": "serve"}):
            with self.assertRaises(ValueError):
                self.ask.serve(self.state, payload)

    def test_strange_orders_are_left_out(self):
        for strange in (None, [], pedido(estado="outro"), pedido(id=None), pedido(id=True)):
            self.assertIsNone(owner_ask_forge.order_of(strange))
        self.assertTrue(owner_ask_forge.order_of(pedido(resposta="a" * 70_000))["reply"].endswith("a…"))

    def test_the_page_gets_reasons_and_only_on_the_owner_usb(self):
        self.assertIn(owner_ask_forge.PATH, host.LOCKED_SENSITIVE_POST_PATHS)
        self.pair()
        handler = mock.Mock(path=owner_ask_forge.PATH, server=SimpleNamespace(owner_dev_apps=None, ask_forge=self.ask))
        serve = next(vars(item)["_serve_ask_forge"] for item in vars(host).values()
                     if isinstance(item, type) and "_serve_ask_forge" in vars(item))
        serve(handler)
        handler._empty.assert_called_once_with(404)
        handler.server.owner_dev_apps = object()
        self.relay.fail = (409, json.dumps({"error": {"message": "Nenhuma IA ligada."}}).encode())
        handler._read_json_body.return_value = {"action": "status"}
        with mock.patch.object(host, "_owner_state_root", return_value=self.state):
            serve(handler)
        handler._write_json.assert_called_once_with(502, {"reason": "forge-says", "message": "Nenhuma IA ligada."})

    # -- other devices of the owner -----------------------------------------------

    def test_an_order_for_a_device_goes_even_with_the_api_as_the_choice(self):
        self.pair()
        self.assertIsNone(self.do("send", text="oi"))
        order = self.do("send", text="abre o youtube", device="dev_pc")
        self.assertEqual((order["direct"], order["device"], order["reply"], order["finished"]), (True, "Computador", "Abri o Youtube no Computador.", True))
        self.assertEqual(json.loads(self.relay.requests[-1].data), {"texto": "abre o youtube", "tentou": True, "aparelho": "dev_pc"})
        self.do("send", text="no pc, abre o youtube", device=True)
        self.assertNotIn("aparelho", json.loads(self.relay.requests[-1].data))
        for device in (False, "", 3, None):
            with self.assertRaises(ValueError):
                self.do("send", text="oi", device=device)

    def test_the_devices_and_the_usual_one(self):
        self.assertEqual(self.do("devices"), {"devices": [], "main": None})
        self.assertEqual(self.refused("send", text="oi", device=True)[0], "forge-unpaired")
        self.assertFalse(self.do("take")["paired"])
        self.pair()
        now = self.do("devices")
        self.assertEqual(now, {"main": None, "devices": [{"id": "dev_pc", "name": "OrdaX PC", "kind": "computador", "nicknames": ["escritório"], "on": True, "here": False}]})
        saved = self.do("devices-save", main="dev_pc", names=[{"id": "dev_pc", "kind": "notebook", "nicknames": ["mesa"]}])
        self.assertEqual(saved["main"], "dev_pc")
        self.assertEqual(json.loads(self.relay.requests[-1].data), {"padrao": "dev_pc", "aparelhos": [{"id": "dev_pc", "tipo": "notebook", "apelidos": ["mesa"]}]})
        for names in ("x", [{"id": "a"}], [{"id": "a", "kind": "outro", "nicknames": []}]):
            with self.assertRaises(ValueError):
                self.do("devices-save", main=None, names=names)


if __name__ == "__main__":
    unittest.main()
