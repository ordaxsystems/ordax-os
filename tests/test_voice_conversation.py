import base64
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "system", "surface", "runtime"))
import voice_conversation as voice  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


class VoiceConversationTest(unittest.TestCase):
    def test_pipeline_transcribe_llama_speak(self):
        result = voice.voice_conversation(
            {"audioBase64": base64.b64encode(b"RIFFfake").decode(), "mimeType": "audio/wav"},
            transcriber=lambda audio, mime: "que horas são?",
            asker=lambda text: ("São três da tarde.", "llama-3.1-8b"),
            speaker=lambda text: (b"RIFFanswer", "piper"),
        )
        self.assertEqual(result["transcript"], "que horas são?")
        self.assertEqual(result["answer"], "São três da tarde.")
        self.assertEqual(base64.b64decode(result["audioBase64"]), b"RIFFanswer")
        self.assertEqual(result["speakEngine"], "piper")
        self.assertIsNone(result["speakReason"])

    def test_text_skips_transcribe_and_tts_unavailable_is_named(self):
        result = voice.voice_conversation(
            {"text": "oi"},
            transcriber=lambda *a: (_ for _ in ()).throw(AssertionError("must not transcribe")),
            asker=lambda text: ("Olá!", "llama"),
            speaker=lambda text: (None, "tts-unavailable"),
        )
        self.assertEqual(result["transcript"], "oi")
        self.assertIsNone(result["audioBase64"])
        self.assertEqual(result["speakReason"], "tts-unavailable")

    def test_missing_audio_and_whisper_unavailable(self):
        with self.assertRaises(voice.VoiceError):
            voice.voice_conversation({})
        old = {k: os.environ.pop(k, None) for k in ("ORDAX_WHISPER_BIN", "ORDAX_WHISPER_MODEL")}
        try:
            with self.assertRaises(voice.VoiceError) as ctx:
                voice.transcribe(b"RIFFfake", runner=lambda *a, **k: None)
            # No configured model: named, never faked. (A whisper binary on
            # PATH still lacks a model, so the reason holds either way.)
            self.assertEqual(ctx.exception.reason, "whisper-unavailable")
        finally:
            for key, value in old.items():
                if value is not None:
                    os.environ[key] = value

    def test_llama_http_contract(self):
        seen = {}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                return json.dumps({"choices": [{"message": {"content": "Resposta."}}]}).encode()

        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["body"] = json.loads(request.data.decode())
            return Response()

        answer, model = voice.ask_llama("pergunta", opener=opener)
        self.assertEqual(answer, "Resposta.")
        self.assertTrue(seen["url"].endswith("/v1/chat/completions"))
        self.assertEqual(seen["body"]["messages"][-1]["content"], "pergunta")

    def test_host_and_ui_wiring(self):
        with open(os.path.join(ROOT, "system/surface/runtime/native_host_server.py"),
                  encoding="utf-8") as handle:
            host = handle.read()
        self.assertIn('VOICE_CONVERSATION_PATH = "/__ordax/native/voice-conversation"', host)
        self.assertIn("voice_conversation(payload)", host)
        with open(os.path.join(
                ROOT, "system/surface/workspace/components/intelligence/aura-content.tsx"),
                encoding="utf-8") as handle:
            ui = handle.read()
        self.assertIn("getUserMedia", ui)
        # Shared presentation consumes the optional voice port; only the
        # native adapter names the native endpoint.
        self.assertNotIn("/__ordax/native/", ui)
        self.assertIn("voiceConversation.converse", ui)
        with open(os.path.join(
                ROOT, "system/adapters/native/voice-conversation.mjs"),
                encoding="utf-8") as handle:
            adapter = handle.read()
        self.assertIn("/__ordax/native/voice-conversation", adapter)
        self.assertIn("speechSynthesis", ui)
        self.assertIn("web.aura.chat.voice.talk", ui)


if __name__ == "__main__":
    unittest.main()
