import base64
import json
import os
import sys
import subprocess
import tempfile
import unittest
from unittest import mock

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
        self.assertIn("voice_conversation(payload, state_root=_owner_state_root(self.server))", host)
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
        self.assertIn("web.aura.chat.voice.aria", ui)
        with open(os.path.join(
                ROOT, "system/services/i18n/catalog/web-aura.mjs"),
                encoding="utf-8") as handle:
            self.assertIn('"web.aura.chat.voice.aria": "Falar com a Aura"',
                          handle.read())
        # Voice turn must carry the conversation scope or the store drops
        # it; error state must stay retryable; recording is bounded.
        self.assertIn("}, forScope);", ui)
        self.assertIn("voiceState !== 'error'", ui)
        self.assertIn("60_000", ui)
        self.assertIn("locale });", ui)


    def test_transcribe_timeout_is_named_and_locale_maps(self):
        with tempfile.NamedTemporaryFile() as model:
            env = {"ORDAX_WHISPER_BIN": "/bin/true", "ORDAX_WHISPER_MODEL": model.name,
                   "ORDAX_FFMPEG_BIN": "/nonexistent-ffmpeg"}
            with mock.patch.dict(os.environ, env):
                def runner(*args, **kwargs):
                    raise subprocess.TimeoutExpired(args[0], 1)
                with self.assertRaises(voice.VoiceError) as ctx:
                    voice.transcribe(b"RIFFfake", runner=runner, locale="en-US")
                self.assertEqual(ctx.exception.reason, "transcribe-timeout")
                self.assertEqual(voice._whisper_language("pt-BR"), "pt")
                self.assertEqual(voice._whisper_language("../../etc"), "pt")

    def test_llama_remote_url_refused_and_espeak_text_via_stdin(self):
        with mock.patch.dict(os.environ, {"ORDAX_LLAMA_URL": "http://example.com:8080"}):
            with self.assertRaises(voice.VoiceError) as ctx:
                voice.ask_llama("oi", opener=lambda *a, **k: None)
            self.assertEqual(ctx.exception.reason, "llama-unavailable")
        seen = {}
        def runner(cmd, **kwargs):
            seen["cmd"] = cmd; seen["input"] = kwargs.get("input")
            with open(cmd[cmd.index("-w") + 1], "wb") as handle:
                handle.write(b"RIFF")
            return subprocess.CompletedProcess(cmd, 0)
        with mock.patch.dict(os.environ, {"ORDAX_ESPEAK_BIN": "/bin/true"}):
            with mock.patch.object(voice, "_which", side_effect=lambda env, *n: "/bin/true" if "ESPEAK" in env else None):
                audio, engine = voice.speak("--help", runner=runner)
        self.assertEqual(engine, "espeak-ng")
        self.assertNotIn("--help", seen["cmd"])
        self.assertEqual(seen["input"], "--help")

    def test_oversized_base64_rejected_before_decode(self):
        with self.assertRaises(voice.VoiceError) as ctx:
            voice.voice_conversation({"audioBase64": "A" * (voice.MAX_AUDIO_BYTES * 2)})
        self.assertEqual(ctx.exception.reason, "audio-invalid")


class VoiceDiscoveryTest(unittest.TestCase):
    def test_state_voice_dir_and_llama_default(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "ordax" / "voice"; d.mkdir(parents=True)
            (d / "ggml-tiny.bin").write_bytes(b"m")
            seen = {}
            class Done: returncode = 0
            def runner(argv, **kwargs):
                if "-of" not in argv:
                    # ffmpeg 16 kHz normalization runs first when present;
                    # its output wav is the last argument.
                    Path(argv[-1]).write_bytes(b"RIFFfake")
                    return Done()
                seen["argv"] = argv
                Path(argv[argv.index("-of") + 1] + ".txt").write_text("oi")
                return Done()
            old = {k: os.environ.pop(k, None)
                   for k in ("ORDAX_WHISPER_BIN", "ORDAX_WHISPER_MODEL")}
            try:
                # Model dropped in the owner voice dir is found even with
                # no env configured (the pre-fix pipeline never saw it).
                import shutil as _sh
                if _sh.which("whisper-cli") or True:
                    (d / "whisper-cli").write_bytes(b"x")
                    os.chmod(d / "whisper-cli", 0o755)
                self.assertEqual(
                    voice.transcribe(b"RIFFfake", runner=runner, state_root=tmp), "oi")
                self.assertIn(str(d / "ggml-tiny.bin"), seen["argv"])
            finally:
                for k, v in old.items():
                    if v is not None: os.environ[k] = v
        # Llama default is the local-ai port, with bearer key when present.
        seen = {}
        class Response:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, limit):
                return json.dumps({"choices": [{"message": {"content": "Oi."}}]}).encode()
        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["auth"] = request.get_header("Authorization")
            return Response()
        old = {k: os.environ.pop(k, None) for k in
               ("ORDAX_LLAMA_URL", "ORDAX_LLAMA_API_KEY", "ORDAX_LOCAL_AI_AUTH_FILE")}
        os.environ["ORDAX_LLAMA_API_KEY"] = "test-key"
        try:
            voice.ask_llama("oi", opener=opener)
        finally:
            os.environ.pop("ORDAX_LLAMA_API_KEY", None)
            for k, v in old.items():
                if v is not None: os.environ[k] = v
        self.assertTrue(seen["url"].startswith("http://127.0.0.1:17865/"), seen["url"])
        self.assertEqual(seen["auth"], "Bearer test-key")


if __name__ == "__main__":
    unittest.main()
