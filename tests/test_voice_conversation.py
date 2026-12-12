import base64
import json
import os
import struct
import sys
import tempfile
import subprocess
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "system", "surface", "runtime"))
import voice_conversation as voice
READY_WAV = bytes.fromhex("524946462400000057415645666d74201000000001000100803e0000007d0000020010006461746100000000")  # PCM 16 kHz mono 16-bit: whisper-ready, no conversion
  # noqa: E402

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

    @staticmethod
    def _wav(rate=16000, channels=1, bits=16, frames=1600):
        data = b"\x00\x00" * frames * channels
        header = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack(
            "<IHHIIHH", 16, 1, channels, rate,
            rate * channels * bits // 8, channels * bits // 8, bits)
        return header + b"data" + struct.pack("<I", len(data)) + data

    def _transcribe_env(self):
        tmp = tempfile.mkdtemp(prefix="ordax-voice-test-")
        whisper = os.path.join(tmp, "whisper-cli")
        ffmpeg = os.path.join(tmp, "ffmpeg")
        model = os.path.join(tmp, "model.bin")
        for path in (whisper, ffmpeg, model):
            with open(path, "wb") as handle:
                handle.write(b"x")
        os.chmod(whisper, 0o755)
        os.chmod(ffmpeg, 0o755)
        saved = {key: os.environ.get(key) for key in
                 ("ORDAX_WHISPER_BIN", "ORDAX_WHISPER_MODEL", "ORDAX_FFMPEG_BIN")}
        os.environ["ORDAX_WHISPER_BIN"] = whisper
        os.environ["ORDAX_WHISPER_MODEL"] = model
        os.environ["ORDAX_FFMPEG_BIN"] = ffmpeg
        return saved, ffmpeg

    @staticmethod
    def _restore_env(saved):
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_wav_format_parser(self):
        self.assertEqual(voice._wav_format(self._wav(48000, 2)), (1, 2, 48000, 16))
        self.assertEqual(voice._wav_format(self._wav()), (1, 1, 16000, 16))
        self.assertIsNone(voice._wav_format(b"RIFFshort"))
        self.assertIsNone(voice._wav_format(b"webm-bytes-not-riff" * 4))

    def test_nonconforming_wav_is_converted_before_whisper(self):
        saved, ffmpeg = self._transcribe_env()
        calls = []

        class Result:
            returncode = 0

        def runner(argv, **kwargs):
            calls.append(argv)
            if argv[0] == ffmpeg:
                with open(argv[-1], "wb") as handle:
                    handle.write(self._wav())
            else:
                out = argv[argv.index("-of") + 1]
                with open(out + ".txt", "w", encoding="utf-8") as handle:
                    handle.write("texto ditado")
            return Result()

        try:
            text = voice.transcribe(self._wav(48000, 2), "audio/wav", runner=runner)
        finally:
            self._restore_env(saved)
        self.assertEqual(text, "texto ditado")
        self.assertEqual(calls[0][0], ffmpeg, "48 kHz stereo wav must be normalized first")
        self.assertIn("16000", calls[0])

    def test_conforming_wav_passes_through_without_ffmpeg(self):
        saved, _ffmpeg = self._transcribe_env()
        os.environ["ORDAX_FFMPEG_BIN"] = "/nonexistent/ffmpeg"
        calls = []

        class Result:
            returncode = 0

        def runner(argv, **kwargs):
            calls.append(argv)
            out = argv[argv.index("-of") + 1]
            with open(out + ".txt", "w", encoding="utf-8") as handle:
                handle.write("direto")
            return Result()

        try:
            text = voice.transcribe(self._wav(), "audio/wav", runner=runner)
        finally:
            self._restore_env(saved)
        self.assertEqual(text, "direto")
        self.assertEqual(len(calls), 1, "16 kHz mono wav must not need ffmpeg")

    def test_nonconforming_wav_without_ffmpeg_is_named(self):
        saved, _ffmpeg = self._transcribe_env()
        os.environ["ORDAX_FFMPEG_BIN"] = "/nonexistent/ffmpeg"
        try:
            with self.assertRaises(voice.VoiceError) as ctx:
                voice.transcribe(self._wav(44100, 2), "audio/wav",
                                 runner=lambda *a, **k: None)
            self.assertEqual(ctx.exception.reason, "audio-convert-unavailable")
        finally:
            self._restore_env(saved)

    def test_silence_markers_are_not_voice_commands(self):
        # whisper.cpp answers silence/noise/music with an annotation, not
        # a transcript. It must fail named transcribe-no-speech and never
        # reach the LLM as a command nobody spoke.
        class Result:
            returncode = 0

        def runner_for(marker):
            def runner(cmd, **kwargs):
                out = cmd[cmd.index("-of") + 1]
                with open(out + ".txt", "w", encoding="utf-8") as handle:
                    handle.write(marker)
                return Result()
            return runner

        keys = ("ORDAX_WHISPER_BIN", "ORDAX_WHISPER_MODEL")
        old = {k: os.environ.get(k) for k in keys}
        with tempfile.TemporaryDirectory() as tmp:
            model = os.path.join(tmp, "ggml.bin")
            with open(model, "wb") as handle:
                handle.write(b"model")
            os.environ["ORDAX_WHISPER_BIN"] = "/bin/true"
            os.environ["ORDAX_WHISPER_MODEL"] = model
            try:
                for marker in ("[BLANK_AUDIO]", "[ Silence ]", "(silence)",
                               "[Music]", "  [BLANK_AUDIO]. "):
                    with self.assertRaises(voice.VoiceError) as ctx:
                        voice.transcribe(READY_WAV, runner=runner_for(marker))
                    self.assertEqual(ctx.exception.reason, "transcribe-no-speech", marker)
                # A marker next to real speech is stripped, speech survives.
                self.assertEqual(
                    voice.transcribe(READY_WAV, runner=runner_for("[Music] que horas são?")),
                    "que horas são?")
                # The full pipeline refuses before the asker is ever called.
                with self.assertRaises(voice.VoiceError):
                    voice.voice_conversation(
                        {"audioBase64": base64.b64encode(READY_WAV).decode(),
                         "mimeType": "audio/wav"},
                        transcriber=lambda a, m: voice.transcribe(
                            a, m, runner=runner_for("[BLANK_AUDIO]")),
                        asker=lambda text: (_ for _ in ()).throw(
                            AssertionError("phantom command reached the LLM")),
                        speaker=lambda text: (None, "tts-unavailable"),
                    )
            finally:
                for key, value in old.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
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

    def test_speak_falls_back_to_espeak_and_rejects_empty_wav(self):
        import tempfile

        class Result:
            def __init__(self, rc):
                self.returncode = rc

        with tempfile.TemporaryDirectory() as tmp:
            piper = os.path.join(tmp, "piper")
            espeak = os.path.join(tmp, "espeak-ng")
            model = os.path.join(tmp, "voice.onnx")
            for path in (piper, espeak, model):
                with open(path, "wb") as handle:
                    handle.write(b"x")
            os.chmod(piper, 0o755)
            os.chmod(espeak, 0o755)
            old = {k: os.environ.get(k) for k in
                   ("ORDAX_PIPER_BIN", "ORDAX_PIPER_MODEL", "ORDAX_ESPEAK_BIN")}
            os.environ.update(ORDAX_PIPER_BIN=piper, ORDAX_PIPER_MODEL=model,
                              ORDAX_ESPEAK_BIN=espeak)
            try:
                def runner(argv, **kwargs):
                    out = argv[argv.index("--output_file") + 1] \
                        if "--output_file" in argv else argv[argv.index("-w") + 1]
                    if argv[0] == piper:
                        return Result(3)  # configured piper fails to run
                    with open(out, "wb") as handle:
                        handle.write(b"RIFFespeak")
                    return Result(0)

                audio, engine = voice.speak("olá", runner=runner)
                self.assertEqual((audio, engine), (b"RIFFespeak", "espeak-ng"))

                def empty_piper(argv, **kwargs):
                    out = argv[argv.index("--output_file") + 1] \
                        if "--output_file" in argv else argv[argv.index("-w") + 1]
                    with open(out, "wb") as handle:
                        handle.write(b"RIFFespeak" if argv[0] == espeak else b"")
                    return Result(0)

                # An empty wav is not a successful utterance: fall back.
                audio, engine = voice.speak("olá", runner=empty_piper)
                self.assertEqual((audio, engine), (b"RIFFespeak", "espeak-ng"))

                def all_fail(argv, **kwargs):
                    return Result(2)

                self.assertEqual(voice.speak("olá", runner=all_fail),
                                 (None, "tts-failed"))
            finally:
                for key, value in old.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value

    def _voice_env(self):
        keys = ("ORDAX_PIPER_BIN", "ORDAX_PIPER_MODEL", "ORDAX_ESPEAK_BIN",
                "ORDAX_WHISPER_BIN", "ORDAX_WHISPER_MODEL", "ORDAX_FFMPEG_BIN", "PATH")
        old = {k: os.environ.get(k) for k in keys}
        for key in keys[:-1]:
            os.environ.pop(key, None)
        return old

    def _restore_env(self, old):
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _drop_piper(self, state_root, name="pt_BR-voz.onnx"):
        voice_dir = os.path.join(state_root, "ordax", "voice")
        os.makedirs(voice_dir)
        piper = os.path.join(voice_dir, "piper")
        model = os.path.join(voice_dir, name)
        for path in (piper, model):
            with open(path, "wb") as handle:
                handle.write(b"x")
        os.chmod(piper, 0o755)
        return piper, model

    def test_speak_discovers_piper_in_voice_dir(self):
        # Nothing in the image sets ORDAX_PIPER_*: the documented drop-in
        # provisioning (piper + *.onnx in <state>/ordax/voice) must be
        # enough for the conversation to speak with Piper.
        class Result:
            returncode = 0

        seen = {}

        def runner(argv, **kwargs):
            seen["argv"] = argv
            out = argv[argv.index("--output_file") + 1]
            with open(out, "wb") as handle:
                handle.write(b"RIFFpiper")
            return Result()

        old = self._voice_env()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["PATH"] = tmp  # no piper/espeak on PATH
                state = os.path.join(tmp, "state")
                piper, model = self._drop_piper(state)
                # A second voice must not shadow the sorted-first one.
                with open(os.path.join(state, "ordax", "voice", "zz-outra.onnx"), "wb") as handle:
                    handle.write(b"x")
                audio, engine = voice.speak("olá", runner=runner, state_root=state)
                self.assertEqual((audio, engine), (b"RIFFpiper", "piper"))
                self.assertEqual(seen["argv"][0], piper)
                self.assertEqual(seen["argv"][seen["argv"].index("--model") + 1], model)
        finally:
            self._restore_env(old)

    def test_speak_env_configuration_wins_over_discovery(self):
        class Result:
            returncode = 0

        seen = {}

        def runner(argv, **kwargs):
            seen["argv"] = argv
            out = argv[argv.index("--output_file") + 1]
            with open(out, "wb") as handle:
                handle.write(b"RIFFenv")
            return Result()

        old = self._voice_env()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["PATH"] = tmp
                state = os.path.join(tmp, "state")
                self._drop_piper(state)
                env_piper = os.path.join(tmp, "env-piper")
                env_model = os.path.join(tmp, "env-voz.onnx")
                for path in (env_piper, env_model):
                    with open(path, "wb") as handle:
                        handle.write(b"x")
                os.chmod(env_piper, 0o755)
                os.environ.update(ORDAX_PIPER_BIN=env_piper, ORDAX_PIPER_MODEL=env_model)
                audio, engine = voice.speak("olá", runner=runner, state_root=state)
                self.assertEqual((audio, engine), (b"RIFFenv", "piper"))
                self.assertEqual(seen["argv"][0], env_piper)
                self.assertEqual(seen["argv"][seen["argv"].index("--model") + 1], env_model)
        finally:
            self._restore_env(old)

    def test_pipeline_passes_state_root_to_default_speaker(self):
        seen = {}
        original = voice.speak

        def fake_speak(text, *, runner=None, state_root=None, language=None):
            seen["state_root"] = state_root
            return b"RIFFanswer", "piper"

        voice.speak = fake_speak
        try:
            result = voice.voice_conversation(
                {"text": "oi"},
                asker=lambda text: ("Olá!", "llama"),
                state_root="/state-x",
            )
        finally:
            voice.speak = original
        self.assertEqual(seen["state_root"], "/state-x")
        self.assertEqual(result["speakEngine"], "piper")

    def _drop_whisper(self, state_root, model_name="ggml-base.bin", executable=True):
        voice_dir = os.path.join(state_root, "ordax", "voice")
        os.makedirs(voice_dir)
        binary = os.path.join(voice_dir, "whisper-cli")
        model = os.path.join(voice_dir, model_name)
        for path in (binary, model):
            with open(path, "wb") as handle:
                handle.write(b"x")
        if executable:
            os.chmod(binary, 0o755)
        return binary, model

    def _whisper_runner(self, seen, text="que horas são?"):
        class Result:
            returncode = 0

        def runner(argv, **kwargs):
            seen["argv"] = argv
            out = argv[argv.index("-of") + 1]
            with open(out + ".txt", "w", encoding="utf-8") as handle:
                handle.write(text)
            return Result()

        return runner

    def test_transcribe_discovers_whisper_in_voice_dir(self):
        seen = {}
        old = self._voice_env()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["PATH"] = tmp  # no whisper-cli on PATH
                state = os.path.join(tmp, "state")
                binary, model = self._drop_whisper(state)
                text = voice.transcribe(READY_WAV, runner=self._whisper_runner(seen),
                                        state_root=state)
                self.assertEqual(text, "que horas são?")
                self.assertEqual(seen["argv"][0], binary)
                self.assertEqual(seen["argv"][seen["argv"].index("-m") + 1], model)
        finally:
            self._restore_env(old)

    def test_transcribe_env_configuration_wins_over_discovery(self):
        seen = {}
        old = self._voice_env()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["PATH"] = tmp
                state = os.path.join(tmp, "state")
                self._drop_whisper(state)
                env_bin = os.path.join(tmp, "env-whisper")
                env_model = os.path.join(tmp, "env-model.bin")
                for path in (env_bin, env_model):
                    with open(path, "wb") as handle:
                        handle.write(b"x")
                os.chmod(env_bin, 0o755)
                os.environ.update(ORDAX_WHISPER_BIN=env_bin, ORDAX_WHISPER_MODEL=env_model)
                voice.transcribe(READY_WAV, runner=self._whisper_runner(seen),
                                 state_root=state)
                self.assertEqual(seen["argv"][0], env_bin)
                self.assertEqual(seen["argv"][seen["argv"].index("-m") + 1], env_model)
        finally:
            self._restore_env(old)

    def test_transcribe_discovery_model_order_and_executable_gate(self):
        seen = {}
        old = self._voice_env()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["PATH"] = tmp
                state = os.path.join(tmp, "state")
                # whisper*.bin alone is a valid fallback pattern.
                binary, fallback = self._drop_whisper(state, model_name="whisper-small.bin")
                voice.transcribe(READY_WAV, runner=self._whisper_runner(seen),
                                 state_root=state)
                self.assertEqual(seen["argv"][seen["argv"].index("-m") + 1], fallback)
                # A ggml-*.bin dropped later wins (owner_voice pattern order).
                ggml = os.path.join(state, "ordax", "voice", "ggml-base.bin")
                with open(ggml, "wb") as handle:
                    handle.write(b"x")
                voice.transcribe(READY_WAV, runner=self._whisper_runner(seen),
                                 state_root=state)
                self.assertEqual(seen["argv"][seen["argv"].index("-m") + 1], ggml)
                # A dropped binary without the executable bit is not
                # discovered: named whisper-unavailable, never a crash.
                os.chmod(binary, 0o644)
                with self.assertRaises(voice.VoiceError) as ctx:
                    voice.transcribe(READY_WAV, runner=self._whisper_runner(seen),
                                     state_root=state)
                self.assertEqual(ctx.exception.reason, "whisper-unavailable")
        finally:
            self._restore_env(old)

    def test_pipeline_passes_state_root_to_default_transcriber(self):
        seen = {}
        original = voice.transcribe

        def fake_transcribe(audio, mime, **kwargs):
            seen["state_root"] = kwargs.get("state_root")
            return "pergunta"

        voice.transcribe = fake_transcribe
        try:
            result = voice.voice_conversation(
                {"audioBase64": base64.b64encode(b"RIFFfake").decode(),
                 "mimeType": "audio/wav"},
                asker=lambda text: ("Resposta.", "llama"),
                speaker=lambda text: (None, "tts-unavailable"),
                state_root="/state-x",
            )
        finally:
            voice.transcribe = original
        self.assertEqual(seen["state_root"], "/state-x")
        self.assertEqual(result["transcript"], "pergunta")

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
                    voice.transcribe(READY_WAV, runner=runner, locale="en-US")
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
