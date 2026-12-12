import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

// Dictation rule: dictated text must never be silently dropped, and voice
// must never be promised where no port backs it. Since this sweep was
// written, two real capture owners landed (sem barreiras): the Aura voice
// conversation and the owner media controls. Capture APIs are therefore
// confined to those named owners, on explicit user action with visible
// state and a stop path; everywhere else they remain forbidden, and
// entries without a connected port stay disabled and named unavailable.
// The first-run welcome voice hint is a known defect already fixed in the
// queue (help-discovery); this inventory tolerates it on the base and its
// absence once composed, but forbids any second dictation promise.

const root = fileURLToPath(new URL("..", import.meta.url));
const SCAN_DIRS = ["system/surface/ui", "system/surface/workspace", "system/composition"];
const EXTENSIONS = new Set([".mjs", ".js", ".ts", ".tsx", ".html"]);

// The only files allowed to touch capture/playback APIs, each behind an
// explicit toggle/button: Aura voice (mic -> transcribe -> answer) and
// owner media controls (camera/microphone preview, screen recording).
const CAPTURE_OWNERS = new Set([
  "system/surface/workspace/components/intelligence/aura-content.tsx",
  "system/surface/ui/owner-media-controls.mjs",
]);

function scanFiles() {
  const files = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir)) {
      const path = join(dir, entry);
      if (statSync(path).isDirectory()) walk(path);
      else if ([...EXTENSIONS].some((ext) => entry.endsWith(ext))) files.push(path);
    }
  };
  for (const dir of SCAN_DIRS) walk(join(root, dir));
  return files.map((path) => ({
    path: relative(root, path),
    text: readFileSync(path, "utf8"),
  }));
}

const files = scanFiles();
const byPath = new Map(files.map((file) => [file.path, file.text]));

test("capture APIs live only in the named voice/media owners", () => {
  // No speech-recognition port exists anywhere; dictation arrives as OS
  // text insertion, never through a Surface-owned recognizer.
  const recognizer = /SpeechRecognition|webkitSpeech/;
  const recognizerOffenders = files
    .filter((file) => recognizer.test(file.text)).map((file) => file.path);
  assert.deepEqual(recognizerOffenders, [],
    `speech recognition without a dictation port owner: ${recognizerOffenders}`);
  const capture = /getUserMedia|mediaDevices|MediaRecorder|speechSynthesis/;
  const offenders = files
    .filter((file) => capture.test(file.text) && !CAPTURE_OWNERS.has(file.path))
    .map((file) => file.path);
  assert.deepEqual(offenders, [],
    `capture API outside the named owners: ${offenders}`);
  // Both owners still exist, so the allowlist cannot silently rot into a
  // blanket permission for a file that no longer carries the safeguards.
  for (const owner of CAPTURE_OWNERS) {
    assert.match(byPath.get(owner) ?? "", capture, `capture owner missing: ${owner}`);
  }
});

test("Aura voice capture is explicit, visible, stoppable and named on failure", () => {
  const aura = byPath.get(
    "system/surface/workspace/components/intelligence/aura-content.tsx") ?? "";
  // Capture starts only from the explicit toggle, never on mount/render.
  assert.match(aura, /const toggleVoice = useCallback\(async \(\) => \{/,
    "Aura voice must start from the explicit toggle");
  assert.match(aura, /aria-pressed=\{voiceState === 'recording'\}/,
    "Recording state must be visible to assistive tech");
  assert.match(aura, /web\.aura\.chat\.voice\.stopAria/,
    "Recording control must name the stop action");
  assert.match(aura, /stream\.getTracks\(\)\.forEach\(track => track\.stop\(\)\)/,
    "Microphone tracks must stop when recording ends");
  assert.match(aura, /web\.aura\.chat\.feedback\.voice/,
    "Voice failure must be named, never silent");
});

test("dictated text insertion is never intercepted or filtered", () => {
  const interception = /beforeinput|compositionstart|compositionupdate|compositionend/;
  const offenders = files.filter((file) => interception.test(file.text)).map((file) => file.path);
  assert.deepEqual(offenders, [], `insertion interception would drop dictated text: ${offenders}`);
  // No pattern attribute silently rejects dictated prose on any field.
  const patternOwners = files
    .filter((file) => /\.pattern\s*=|pattern=/.test(file.text))
    .map((file) => file.path);
  assert.deepEqual(patternOwners, [], `pattern filter on a field: ${patternOwners}`);
});

test("prose fields accept insertion through input/change owners", () => {
  const aura = byPath.get("system/surface/workspace/components/intelligence/aura-content.tsx") ?? "";
  assert.match(aura, /onChange=\{event => setPrompt\(event\.target\.value\)\}/,
    "Aura prompt must adopt inserted (dictated) text through onChange");
  const intelligence = byPath.get("system/surface/workspace/components/intelligence/surface.tsx") ?? "";
  assert.match(intelligence, /onChange=\{e => dispatch\(\{ type: 'draft', value: e\.target\.value \}\)\}/,
    "Intelligence composer must adopt inserted (dictated) text through onChange");
  const memory = byPath.get("system/surface/ui/memory-review-controls.mjs") ?? "";
  assert.match(memory, /createElement\("textarea"\)/, "Memory prose textarea must exist");
  assert.doesNotMatch(memory, /readOnly\s*=\s*true|setAttribute\("readonly"/,
    "Memory prose must not be readonly against dictation");
});

test("microphone entries stay disabled and named unavailable, with no second promise", () => {
  const intelligence = byPath.get("system/surface/workspace/components/intelligence/surface.tsx") ?? "";
  assert.match(intelligence, /disabled aria-label=\{t\('web\.aura\.surface\.voice\.aria'\)\}/,
    "Intelligence microphone must stay disabled and named not connected");
  const firstRun = byPath.get("system/surface/ui/first-run.mjs") ?? "";
  assert.match(firstRun, /describe\.disabled = true;/,
    "First-run describe-by-voice must stay disabled");
  assert.match(firstRun, /A entrada por voz ainda não está disponível nesta jornada\./,
    "First-run must name voice input unavailable");
  // The welcome hint is the one known queued defect; never a second promise.
  const promises = files.filter((file) =>
    /configurar falando|diga “Aura|fale para|ditado|dictation/i.test(file.text));
  assert.ok(promises.length <= 1,
    `dictation promise without a port: ${promises.map((file) => file.path)}`);
  if (promises.length === 1) {
    assert.equal(promises[0].path, "system/surface/ui/first-run.mjs",
      "only the queued welcome hint may remain on the base");
  }
});
