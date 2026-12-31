"""The courier delivers once, only when it is its turn, and never guesses."""
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
import owner_ai_courier as courier  # noqa: E402


class Page:
    def __init__(self) -> None:
        self.signed, self.wrote, self.opened, self.closed = True, [], [], 0
        self.path, self.login, self.draft, self.stuck, self.pictures = "chatgpt.com/", False, False, False, []
        self.turn = 0

    def signed_in(self): return self.signed
    def open(self, address): self.opened.append(address)
    def close(self): self.closed += 1

    def run(self, script, values, timeout=20):
        if script is courier.STATE:
            if self.wrote and not self.stuck:
                self.turn += 1
                self.path = "chatgpt.com/c/68aa11bb-22cc"
            return json.dumps({"login": self.login, "field": True, "empty": bool(self.wrote) and not self.stuck,
                               "busy": 0 < self.turn < 4, "path": self.path, "size": 10})
        if script is courier.WRITE:
            if self.draft:
                return json.dumps({"ok": False, "reason": "draft"})
            self.wrote.append(values["message"])
            return json.dumps({"ok": True})
        if script is courier.IMAGES:
            return json.dumps(self.pictures if self.turn > 1 else [])
        if script is courier.ANSWERED:
            return json.dumps({"text": "Pronto, aqui está."})
        return json.dumps({"data": "aW1n"})


class CourierTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "ordax/forge").mkdir(parents=True)
        (self.root / "ordax/forge/device.json").write_text(json.dumps(
            {"relayUrl": "https://relay.example", "key": "k", "name": "OrdaX"}))
        self.now, self.calls, self.queue, self.pc, self.refuse = 0.0, [], [], False, ()
        self.page = Page()
        self.courier = courier.AiCourier(str(self.root), self.page, self.answer, self.wait, lambda: self.now)

    def wait(self, seconds): self.now += seconds

    def answer(self, request, timeout=0):
        path, body = request.full_url.split("example", 1)[1], json.loads(request.data or b"null")
        self.calls.append((path, body))
        if path.endswith(self.refuse) and self.refuse:
            raise urllib.error.HTTPError(path, 409, "no", {}, None)
        value = {}
        if path == "/v1/devices":
            value = [{"primary": True, "online": self.pc}, {"primary": False, "online": True}]
        elif path.endswith("/claim"):
            value = {"claimed": self.queue.pop(0), "claim_token": "t"} if self.queue else {"claimed": None}
        return io.BytesIO(json.dumps(value).encode())

    def sent(self, end): return [body for path, body in self.calls if path.endswith(end)]

    def message(self, **more): return {"id": "trg_1", "message": "Olá", "kind": "etapa", "conversation_url": "nova", **more}

    def test_the_main_computer_comes_first(self) -> None:
        self.pc, self.queue = True, [self.message()]
        self.assertFalse(self.courier.round())
        self.assertFalse(self.sent("/claim"))

    def test_without_login_nothing_is_claimed(self) -> None:
        self.page.signed, self.queue = False, [self.message()]
        self.assertFalse(self.courier.round())
        self.assertFalse(self.sent("/claim"))

    def test_stopped_computer_and_mode_are_respected(self) -> None:
        self.pc, self.queue = True, [self.message()]
        (self.root / "ordax/forge/chamadas.json").write_text('{"modo": "sempre"}')
        (self.root / "ordax/forge/frozen").write_text("")
        self.assertFalse(self.courier.round())
        (self.root / "ordax/forge/frozen").unlink()
        self.assertTrue(self.courier.round())
        self.assertEqual(self.page.wrote, ["Olá"])

    def test_delivers_once_then_reports_address_picture_and_end(self) -> None:
        self.page.pictures = ["https://files.oaiusercontent.com/file-ABCDEFGH1?sig=1"]
        self.queue = [self.message()]
        self.assertTrue(self.courier.round())
        self.assertEqual(self.page.wrote, ["Olá"])
        self.assertEqual([b["phase"] for b in self.sent("/phase")], ["typing", "typed"])
        self.assertEqual(self.sent("/conversa"), [{"url": "https://chatgpt.com/c/68aa11bb-22cc"}])
        self.assertEqual(self.sent("/imagem"), [{"content_base64": "aW1n", "chave": "file-ABCDEFGH1"}])
        self.assertEqual(len(self.sent("/turno")), 1)
        self.assertEqual(self.page.closed, 1)

    def test_lost_ownership_types_nothing(self) -> None:
        self.refuse, self.queue = "/phase", [self.message()]
        self.assertTrue(self.courier.round())
        self.assertEqual(self.page.wrote, [])

    def test_named_failures(self) -> None:
        for setting, words in (("login", "login"), ("draft", "texto seu"), ("stuck", "não se confirmou")):
            with self.subTest(setting):
                self.setUp()
                setattr(self.page, setting, True)
                self.queue = [self.message()]
                self.assertTrue(self.courier.round())
                failed = [b for p, b in self.calls if p == "/v1/triggers/trg_1"]
                self.assertEqual(failed[0]["state"], "failed")
                self.assertIn(words, failed[0]["error"])

    def test_a_request_made_here_goes_out_once_even_with_the_pc_on(self) -> None:
        self.pc = True
        (self.root / courier.OWN).write_text('{"mensagem": "Uma ideia"}')
        self.assertTrue(self.courier.round())
        self.assertEqual(self.page.wrote, ["Uma ideia"])
        self.assertFalse(self.courier.round())
        self.assertEqual(self.calls, [("/v1/devices", None)])  # nothing of it leaves
        for bad in ("[]", "{", '{"mensagem": 3}'):
            (self.root / courier.OWN).write_text(bad)
            self.assertFalse(self.courier.round())

    def test_the_answer_to_a_request_made_here_stays_here(self) -> None:
        self.page.pictures = ["https://files.oaiusercontent.com/file-abcdefgh12/x.png"]
        (self.root / "ordax/forge/device.json").unlink()  # works without the Forge
        (self.root / courier.OWN).write_text('{"mensagem": "Desenhe"}')
        self.assertTrue(self.courier.round())
        folder = self.root / courier.ANSWER
        value = json.loads((folder / "resposta.json").read_text())
        self.assertEqual((value["texto"], value["pronto"], value["imagens"]), ("Pronto, aqui está.", True, ["imagem-1"]))
        self.assertEqual((folder / "imagem-1").read_bytes(), b"img")
        self.assertEqual(self.calls, [])
        # Going back to read it writes nothing in the conversation.
        (self.root / courier.OWN).write_text(json.dumps({"conversa": value["conversa"]}))
        self.assertTrue(self.courier.round())
        self.assertEqual(self.page.wrote, ["Desenhe"])
        self.assertEqual(self.page.opened[-1], value["conversa"])

    def test_a_fallen_screen_is_not_repeated(self) -> None:
        marker = self.root / courier.OPENING
        self.page.open = lambda _address: self.assertTrue(marker.exists())
        self.queue = [self.message(), self.message()]
        self.assertTrue(self.courier.round())
        self.assertFalse(marker.exists())
        marker.write_text(self.courier.running())
        self.assertFalse(self.courier.round())
        self.assertEqual(len(self.queue), 1)

    def test_an_update_or_a_restart_is_not_a_fall(self) -> None:
        version, marker = self.root / courier.VERSION, self.root / courier.OPENING
        version.write_text("a" * 40 + "\n")
        for left in (self.courier.running(), "1", "a" * 40 + " another-boot"):
            marker.write_text(left)
            version.write_text("b" * 40 + "\n")
            self.queue = [self.message()]
            self.assertTrue(self.courier.round(), left)
            self.assertFalse(marker.exists())
            version.write_text("a" * 40 + "\n")

    def test_only_chatgpt_conversations_are_opened(self) -> None:
        for bad in ("https://evil.example/c/12345678", "https://chatgpt.com/c/local-12345678", "http://chatgpt.com/c/12345678", 3):
            self.assertIsNone(courier.conversation(bad))
        self.assertEqual(courier.conversation("https://chatgpt.com/g/g-abc/c/12345678?x=1"), "https://chatgpt.com/g/g-abc/c/12345678")
        self.queue = [self.message(conversation_url="https://evil.example/c/12345678")]
        self.courier.round()
        self.assertEqual(self.page.opened, [])

    def test_a_long_answer_keeps_the_computer_present(self) -> None:
        original = self.page.run
        def slow(script, values, timeout=20):
            state = original(script, values, timeout)
            if script is courier.STATE and self.page.wrote and self.now < 400:
                state = json.dumps({**json.loads(state), "busy": True})
            return state
        self.page.run = slow
        self.queue = [self.message(), self.message(id="trg_2", conversation_url="https://chatgpt.com/c/12345678")]
        self.courier.round()
        self.assertIsNotNone(self.courier.held)
        self.assertTrue(self.courier.round())
        self.assertEqual(self.page.opened[-1], "https://chatgpt.com/c/12345678")


if __name__ == "__main__":
    unittest.main()
