import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_ai  # noqa: E402
import owner_brain  # noqa: E402

RELAY = "https://relay.example"
DEVICE = {"relayUrl": RELAY + "/", "key": "chave-do-aparelho", "name": "OrdaX USB", "id": "d1"}
ON = {"ligada": True, "nome": "Groq", "modelo": "m", "voz": True}
QUESTION = {"system": "regras", "history": [], "user": "oi"}


class Relay:
    def __init__(self, **answers):
        self.answers = {"/v1/ia": ON, "/v1/chat/completions": {"choices": [{"message": {"content": "olá"}}]}, **answers}
        self.requests = []

    def __call__(self, request, timeout):
        path = request.full_url.removeprefix(RELAY)
        self.requests.append((path, request.get_method(), request.get_header("Authorization")))
        answer = self.answers[path]
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "x", {"Retry-After": "90"}, io.BytesIO(b""))
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps(answer).encode())

    def paths(self):
        return [path for path, _method, _key in self.requests]


class OwnerAiTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        self.now = 0.0

    def pair(self, **changes):
        path = self.state / owner_ai.DEVICE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({**DEVICE, **changes}))

    def assistant(self, relay):
        return owner_ai.Assistant(owner_ai.Forge(relay, lambda: self.now))

    def reason(self, action, *arguments):
        with self.assertRaises(owner_brain.BrainError) as caught:
            action(*arguments)
        return str(caught.exception)

    def test_without_pairing_or_with_a_strange_relay_nothing_is_sent(self):
        relay = Relay()
        assistant = self.assistant(relay)
        self.assertIsNone(assistant.answer(self.state, QUESTION))
        for changes in ({"relayUrl": "http://relay.example"}, {"relayUrl": "https://u@relay.example"}, {"relayUrl": 7}, {"key": ""}, {"key": "a\nb"}):
            self.pair(**changes)
            self.assertIsNone(assistant.answer(self.state, QUESTION))
        self.assertEqual(relay.requests, [])
        self.assertEqual(self.reason(assistant.check_forge, self.state), "forge-unpaired")

    def test_the_forge_answers_with_this_computers_own_key(self):
        self.pair()
        relay = Relay()
        assistant = self.assistant(relay)
        self.assertEqual([assistant.answer(self.state, QUESTION) for _ in range(2)], ["olá", "olá"])
        key = "Bearer chave-do-aparelho"
        self.assertEqual(relay.requests, [("/v1/ia", "GET", key)] + [("/v1/chat/completions", "POST", key)] * 2)
        shown = assistant.describe(self.state)
        self.assertEqual(shown, {"state": "forge", "name": "Groq", "model": "m"})
        self.now = owner_ai.ON_SECONDS + 1
        assistant.answer(self.state, QUESTION)
        self.assertEqual(relay.paths().count("/v1/ia"), 2)

    def test_the_question_leaves_only_after_the_relay_says_it_is_on(self):
        self.pair()
        for off in ({"ligada": False}, {"ligada": "true"}, [], 404, 500, TimeoutError()):
            relay = Relay(**{"/v1/ia": off})
            assistant = self.assistant(relay)
            self.assertIsNone(assistant.answer(self.state, QUESTION))
            self.assertEqual(assistant.describe(self.state), {"state": "off"})
            self.assertNotIn("/v1/chat/completions", relay.paths())
        relay = Relay(**{"/v1/ia": {"ligada": False}})
        assistant = self.assistant(relay)
        assistant.answer(self.state, QUESTION)
        assistant.answer(self.state, QUESTION)
        self.assertEqual(relay.paths(), ["/v1/ia"])
        relay.answers["/v1/ia"] = ON
        self.now = owner_ai.OFF_SECONDS + 1
        self.assertEqual(assistant.answer(self.state, QUESTION), "olá")

    def test_turned_off_on_the_pc_and_other_refusals(self):
        self.pair()
        relay = Relay()
        assistant = self.assistant(relay)
        assistant.answer(self.state, QUESTION)
        relay.answers.update({"/v1/ia": {"ligada": False}, "/v1/chat/completions": 404})
        self.assertEqual(self.reason(assistant.answer, self.state, QUESTION), "forge-off")  # says it once
        self.assertIsNone(assistant.answer(self.state, QUESTION))
        self.assertEqual(assistant.describe(self.state), {"state": "off"})
        for code, reason in ((429, "limit"), (503, "unavailable"), (401, "forge-refused")):
            assistant = self.assistant(Relay(**{"/v1/chat/completions": code}))
            self.assertEqual(self.reason(assistant.answer, self.state, QUESTION), reason)
        self.assertEqual(self.reason(self.assistant(Relay(**{"/v1/ia": 401})).answer, self.state, QUESTION), "forge-refused")

    def test_a_pasted_key_comes_first(self):
        self.pair()
        own = {"url": "https://ia.example/v1/chat/completions", "model": "m", "key": "minha"}
        owner_brain.write_private(self.state / owner_brain.CONFIG, own)
        relay = Relay()
        assistant = self.assistant(relay)
        self.assertEqual(assistant.choose(self.state), own)
        self.assertEqual(assistant.describe(self.state)["state"], "on")
        self.assertEqual(relay.requests, [])
        self.assertTrue(assistant.check_forge(self.state)["pasted"])

    def test_the_check_looks_again_and_asks_one_question(self):
        self.pair()
        relay = Relay(**{"/v1/ia": {"ligada": False}})
        assistant = self.assistant(relay)
        self.assertEqual(self.reason(assistant.check_forge, self.state), "forge-off")
        relay.answers["/v1/ia"] = 404
        self.assertEqual(self.reason(assistant.check_forge, self.state), "forge-old")
        relay.answers["/v1/ia"] = ON
        self.assertEqual(assistant.check_forge(self.state), {"state": "forge", "name": "Groq", "model": "m", "pasted": False})
        self.assertEqual(relay.paths(), ["/v1/ia"] * 3 + ["/v1/chat/completions"])
        relay.answers["/v1/ia"] = TimeoutError()
        self.assertEqual(self.reason(assistant.check_forge, self.state), "unavailable")

    def test_the_voice_needs_a_yes_for_each_receiver(self):
        forge = {"forge": "Groq", "url": RELAY + "/v1/chat/completions"}
        self.assertFalse(owner_ai.agreed(self.state, forge))
        owner_ai.agree(self.state, forge)
        self.assertTrue(owner_ai.agreed(self.state, forge))
        self.assertFalse(owner_ai.agreed(self.state, {**forge, "forge": "Outra"}))
        self.assertFalse(owner_ai.agreed(self.state, {"url": "https://api.groq.com/openai/v1/chat/completions"}))


if __name__ == "__main__":
    unittest.main()
