import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { basename, join } from "node:path";
import { fileURLToPath } from "node:url";

// Voice / dictation sweep guard: voice now exists, but only behind named
// owners with a real port. The Aura voice conversation
// (aura-content.tsx) captures on explicit tap, shows a recording state
// with a stop that stops the recorder and the mic tracks, and posts to
// the host endpoint /__ordax/native/voice-conversation, whose pipeline
// (voice_conversation.py) transcribes with whisper.cpp, answers with the
// local llama and speaks with piper/espeak. Every stage without its
// binary/model fails honest and named (whisper-unavailable,
// llama-unavailable, tts-unavailable as speakReason) and the endpoint
// answers 503 {available:false, reason}; the UI surfaces a named
// unavailable alert instead of faking a transcript or an answer. The
// owner media controls (owner-media-controls.mjs) own camera/microphone
// preview and screen recording with named failure copy. Capture APIs
// are confined to those two files; there is still no SpeechRecognition
// port anywhere. Entries without a connected port stay disabled and
// named unavailable (first-run Spaces describe button, Intelligence
// composer mic), the store Whisper entry stays illustrative with a
// non-homologated engine (it is not the host whisper.cpp path), and
// catalog voice copy may only name unavailability -- or the
// media.camera* labels backed by the owner-media port. A voice promise
// anywhere else, without its port, fails this guard.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const read = (relative) => readFileSync(join(root, relative), "utf8");

const surfaceCode = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
].filter((path) => /\.(mjs|tsx|ts|js)$/.test(path));

// The only Surface files allowed to touch capture/playback APIs, each
// behind an explicit user action with visible state and a stop path.
const CAPTURE_OWNERS = new Set([
  "system/surface/ui/owner-media-controls.mjs",
  "system/surface/workspace/components/intelligence/aura-content.tsx",
]);

const captureApi =
  /getUserMedia|mediaDevices|MediaRecorder|speechSynthesis|SpeechSynthesisUtterance|dictation|voiceInput|voice-input|startListening|stopListening|wakeWord|wake-word/i;

test("capture APIs live only in the named owners, each backed by its port", () => {
  // No speech-recognition port exists anywhere; transcription is the
  // host whisper.cpp pipeline, never a Surface-owned recognizer.
  const recognizerOffenders = surfaceCode
    .filter((path) => /SpeechRecognition|webkitSpeech/.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length));
  assert.deepEqual(recognizerOffenders, []);

  const offenders = surfaceCode
    .filter((path) => captureApi.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length))
    .filter((path) => !CAPTURE_OWNERS.has(path));
  assert.deepEqual(offenders, []);

  // Aura voice: explicit tap, visible recording state, a stop that
  // stops recorder and mic tracks, and the host voice-conversation
  // port as the only transcription/answer path. speechSynthesis is
  // only the spoken fallback for an answer the host already returned
  // without audio; failure is a named alert, never a faked exchange.
  const aura = read(
    "system/surface/workspace/components/intelligence/aura-content.tsx",
  );
  assert.match(aura, /navigator\.mediaDevices\.getUserMedia\(\{ audio: true \}\)/);
  assert.match(aura, /voiceConversation\.converse\(\{ audioBase64: btoa\(binary\), mimeType: blob.type, locale }\)/);
  const voiceAdapter = read("system/adapters/native/voice-conversation.mjs");
  assert.match(voiceAdapter, /windowRef\.fetch\("\/__ordax\/native\/voice-conversation"/);
  assert.match(aura, /recorderRef\.current\?\.stop\(\)/);
  assert.match(aura, /stream\.getTracks\(\)\.forEach\(track => track\.stop\(\)\)/);
  assert.match(aura, /aria-pressed=\{voiceState === 'recording'\}/);
  assert.match(aura, /web\.aura\.chat\.voice\.stopAria'\) : t\('web\.aura\.chat\.voice\.aria'/);
  assert.match(
    aura,
    /voiceState === 'error' && <p[^>]*role="alert">\{t\('web\.aura\.chat\.feedback\.voice'\)\}/,
  );
  assert.ok(
    aura.indexOf("if (payload.audioBase64)") <
      aura.indexOf("'speechSynthesis' in window"),
    "speechSynthesis must stay the fallback after the host answer",
  );

  // Owner media controls: camera/microphone preview and screen
  // recording name every failure instead of silently doing nothing,
  // and toggling off / destroying stops the stream tracks.
  const media = read("system/surface/ui/owner-media-controls.mjs");
  assert.match(media, /media\.getUserMedia\(\{ video: true, audio: true \}\)/);
  assert.match(media, /translate\("media\.cameraUnavailable"\)/);
  assert.match(media, /translate\("media\.cameraFailed", \{ error:/);
  assert.match(media, /translate\("media\.recordingUnavailable"\)/);
  assert.match(media, /stopStream\(stream\); stream = null;/);
});

test("host voice pipeline fails honest and named without binary or model", () => {
  // The endpoint the Aura button posts to is wired in the native host
  // and answers a named 503, never a fabricated transcript/answer.
  const host = read("system/surface/runtime/native_host_server.py");
  assert.match(host, /VOICE_CONVERSATION_PATH = "\/__ordax\/native\/voice-conversation"/);
  assert.match(host, /self\._write_json\(200, voice_conversation\(payload\)\)/);
  assert.match(
    host,
    /except VoiceError as exc:\s*\n\s*self\._write_json\(503, \{"schema": "ordax\.voice-conversation\/1", "available": False, "reason": exc\.reason\}\)/,
  );

  // Transcription requires the whisper binary AND an existing model
  // file; the answer requires the local llama; speech prefers piper
  // with its model file, falls back to espeak, and otherwise returns
  // the text answer with speakReason named instead of pretending.
  const pipeline = read("system/surface/runtime/voice_conversation.py");
  assert.match(pipeline, /if not whisper or not model or not os\.path\.isfile\(model\):\s*\n\s*raise VoiceError\("whisper-unavailable"\)/);
  assert.match(pipeline, /raise VoiceError\("llama-unavailable"\)/);
  assert.match(pipeline, /if piper and piper_model and os\.path\.isfile\(piper_model\):/);
  assert.match(pipeline, /elif espeak:/);
  assert.match(pipeline, /return None, "tts-unavailable"/);
  assert.match(pipeline, /"speakReason": None if audio_out else engine_or_reason/);

  // The owner voice status path names the missing piece the same way.
  const ownerVoice = read("system/surface/runtime/owner_voice.py");
  assert.match(ownerVoice, /"whisper-binary-missing"/);
  assert.match(ownerVoice, /"whisper-model-missing-drop-ggml-model-in-voice-dir"/);
  assert.match(ownerVoice, /"tts-missing"/);
});

test("voice entries without a port stay disabled and named unavailable", () => {
  const firstRun = read("system/surface/ui/first-run.mjs");
  // Spaces describe-by-voice: this journey has no voice port, so the
  // button stays disabled with the reason in visible copy and title.
  assert.match(
    firstRun,
    /Prefere descrever\? A entrada por voz ainda não está disponível nesta jornada\./,
  );
  assert.match(firstRun, /describe\.disabled = true;/);
  assert.match(
    firstRun,
    /describe\.title = translateFirstRunText\(draft\.locale, "Entrada por voz ainda não está disponível"\);/,
  );

  // The Intelligence composer mic is not the Aura voice port; it stays
  // disabled and named not connected.
  const intelligence = read(
    "system/surface/workspace/components/intelligence/surface.tsx",
  );
  assert.match(
    intelligence,
    /disabled aria-label=\{t\('web\.aura\.surface\.voice\.aria'\)\} title=\{t\('web\.aura\.surface\.voice\.title'\)\}/,
  );

  // The connected entry is the Aura button: a live toggle, never
  // labelled unavailable/not connected.
  const aura = read(
    "system/surface/workspace/components/intelligence/aura-content.tsx",
  );
  assert.match(aura, /onClick=\{\(\) => void toggleVoice\(\)\}/);
  assert.doesNotMatch(aura, /não conectada|ainda não está disponível/);

  // The store Whisper model stays illustrative, never installable voice.
  const catalog = read("system/surface/workspace/lib/store/catalog.mjs");
  const whisper = catalog
    .split("\n")
    .find((line) => line.includes("id: 'whisper'"));
  assert.ok(whisper, "whisper catalog entry not found");
  assert.match(whisper, /illustrative: true/);
  assert.match(whisper, /não homologado/);
});

test("no voice preference or settings section, catalog copy stays honest", async () => {
  const { listPreferenceDefinitions } = await import(
    "../system/services/preferences/catalog.mjs"
  );
  const ids = listPreferenceDefinitions().map((definition) => definition.id);
  assert.deepEqual(
    ids.filter((id) => /voice|dictation|speech|microphone|voz/i.test(id)),
    [],
  );

  const { SETTINGS_SECTIONS } = await import(
    "../system/services/surface/settings-sections.mjs"
  );
  assert.deepEqual(
    SETTINGS_SECTIONS.map((section) => section.id).sort(),
    [
      "accessibility",
      "appearance",
      "audio",
      "display",
      "intelligence",
      "network",
      "notifications",
      "regional",
      "security",
    ],
  );

  // Catalog voice copy may only name unavailability (or the dormant
  // scenario/permission labels), except the media.camera* labels in
  // the owner-terminal-media catalogs, which are backed by the
  // owner-media-controls getUserMedia port. Any other voice promise
  // in copy, without a port behind it, is an offender.
  const voiceLine =
    /voice|voz|vocal|spracheingabe|sprachinteraktion|microphone|microfone|micrófono|mikrofon/i;
  const allowed =
    /não está disponível|indisponível|unavailable|not available|isn't available|no está disponible|no disponible|nicht verfügbar|pas encore disponible|n['’]est pas disponible|n’a été utilisé|foi acessado|was accessed|accedió|zugegriffen|Rede \/ câmera \/ microfone|Network \/ camera \/ microphone|Réseau \/ caméra \/ microphone|Red \/ cámara \/ micrófono|Netzwerk \/ Kamera \/ Mikrofon/i;
  const mediaCameraLabel = /"media\.camera(Button|On|OnNoMic|Off|Failed|Unavailable)":/;
  // Aura chat voice labels are backed by the Aura voice port
  // (microphone -> transcription -> local engine, failure named in
  // web.aura.chat.feedback.voice); the demo surface voice labels name
  // the missing connection. Both live in the web-aura catalogs.
  const auraVoiceLabel = /"web\.aura\.(chat|surface)\.voice\.|"web\.aura\.chat\.feedback\.voice":/;
  // Named non-voice copy swept in by substring: the Web shell settings
  // detail denies microphone grants (honest unavailability), and the
  // account billing labels only contain "voice" inside "invoices".
  const namedNonVoice = /"web\.shell\.settingsApp\.permissionsDetail":|"web\.account\.(capability\.invoicesReceipts|section\.billing\.title)":/;
  const offenders = [];
  for (const path of [
    ...walk(join(root, "system/services/i18n/catalog")),
    join(root, "system/services/i18n/first-run.mjs"),
    join(root, "system/services/i18n/surface.mjs"),
  ].filter((entry) => entry.endsWith(".mjs"))) {
    const backedByMediaPort =
      basename(path).startsWith("owner-terminal-media");
    const backedByAuraVoicePort = basename(path).startsWith("web-aura");
    for (const line of readFileSync(path, "utf8").split("\n")) {
      if (!voiceLine.test(line) || allowed.test(line)) continue;
      if (backedByMediaPort && mediaCameraLabel.test(line)) continue;
      if (backedByAuraVoicePort && auraVoiceLabel.test(line)) continue;
      if (namedNonVoice.test(line)) continue;
      offenders.push(`${path.slice(root.length)}: ${line.trim()}`);
    }
  }
  assert.deepEqual(offenders, []);
});
