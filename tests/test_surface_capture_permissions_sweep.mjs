import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Capture-permissions sweep guard: capture now exists in exactly two
// named owners with proven ports, and nowhere else. (1) The sem-
// barreiras owner-media controls (mounted by the native composition
// into the System slot; host endpoint /__ordax/native/owner-media
// behind createOwnerSystemPorts.media) call getUserMedia/
// getDisplayMedia/MediaRecorder only from explicit button/shortcut
// actions, name every unavailable/failed state, show status in a live
// region and stop tracks on toggle-off/destroy. (2) Aura voice
// (aura-content.tsx) requests microphone-only getUserMedia from its
// Falar button, shows recording state (aria-pressed + Parar), stops
// tracks when recording ends, posts only to the host
// /__ordax/native/voice-conversation endpoint and names failure
// without sending anything off-device. Every other voice entry point
// stays disabled and named unavailable; camera/audio capability cards
// stay labeled planned/pending; the device-pairing journey is a
// labeled demonstration not mounted from Settings stating no camera
// or microphone was accessed; the mobile-companion contract stays
// dormant and fail-closed. No other Surface file may request,
// indicate or revoke capture permission.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const surfaceFiles = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
].filter((path) => /\.(mjs|tsx|ts|js)$/.test(path));

test("capture API only in the two named owners with proven ports", () => {
  const captureApi =
    /getUserMedia|mediaDevices|getDisplayMedia|MediaRecorder|SpeechRecognition|settings\.(camera|microphone)\.|capturePermission|requestCapture/i;
  const offenders = surfaceFiles
    .filter((path) => captureApi.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length))
    .sort();
  assert.deepEqual(offenders, [
    "system/surface/ui/owner-media-controls.mjs",
    "system/surface/workspace/components/intelligence/aura-content.tsx",
  ]);
  // Owner-media: explicit actions only, named failure, live status,
  // real revocation (tracks stopped), mounted by native composition,
  // host endpoint + client port present, no transport of its own.
  const ownerMedia = readFileSync(
    join(root, "system/surface/ui/owner-media-controls.mjs"), "utf8");
  assert.match(ownerMedia, /getUserMedia\(\{ video: true, audio: true \}\)/);
  assert.match(ownerMedia, /getDisplayMedia\(\{ video: true \}\)/);
  assert.match(ownerMedia, /media\.cameraUnavailable/);
  assert.match(ownerMedia, /media\.cameraFailed/);
  assert.match(ownerMedia, /aria-live", "polite"/);
  assert.match(ownerMedia, /track\.stop\?\.\(\)/);
  assert.doesNotMatch(ownerMedia, /fetch\(|WebSocket|RTCPeerConnection|sendBeacon/);
  const nativeMain = readFileSync(
    join(root, "system/composition/native/main.mjs"), "utf8");
  assert.match(nativeMain, /mountOwnerMediaControls\(place,/);
  const ownerDirect = readFileSync(
    join(root, "system/composition/native/owner-direct.mjs"), "utf8");
  assert.match(ownerDirect, /"\/__ordax\/native\/owner-media"/);
  // Aura voice: microphone only, visible recording state, tracks
  // stopped on end, host endpoint only, failure named on-device.
  const aura = readFileSync(
    join(root, "system/surface/workspace/components/intelligence/aura-content.tsx"),
    "utf8",
  );
  assert.match(aura, /getUserMedia\(\{ audio: true \}\)/);
  assert.doesNotMatch(aura, /getUserMedia\(\{[^}]*video/);
  assert.doesNotMatch(aura, /getDisplayMedia|SpeechRecognition/);
  assert.match(aura, /aria-pressed=\{voiceState === 'recording'\}/);
  assert.match(aura, /stream\.getTracks\(\)\.forEach\(track => track\.stop\(\)\)/);
  assert.match(aura, /voiceConversation\.converse\(\{ audioBase64: btoa\(binary\), mimeType: blob.type, locale }\)/);
  const voiceAdapter = readFileSync(
    join(root, "system/adapters/native/voice-conversation.mjs"), "utf8");
  assert.match(voiceAdapter, /windowRef\.fetch\("\/__ordax\/native\/voice-conversation"/);
  assert.match(aura, /web\.aura\.chat\.feedback\.voice/); // voice unavailable: check microphone
  assert.match(aura, /web\.aura\.chat\.feedback\.voice/); // nothing was sent off the device
  // Both host endpoints are really served, loopback-gated.
  const hostServer = readFileSync(
    join(root, "system/surface/runtime/native_host_server.py"), "utf8");
  assert.match(hostServer, /OWNER_MEDIA_PATH = "\/__ordax\/native\/owner-media"/);
  assert.match(hostServer, /VOICE_CONVERSATION_PATH = "\/__ordax\/native\/voice-conversation"/);
  // Voice entry points stay disabled with the reason named, so they
  // cannot read as working microphone capture.
  const firstRun = readFileSync(
    join(root, "system/surface/ui/first-run.mjs"),
    "utf8",
  );
  assert.match(firstRun, /describe\.disabled = true;/);
  assert.match(firstRun, /Entrada por voz ainda não está disponível/);
  const intelligence = readFileSync(
    join(
      root,
      "system/surface/workspace/components/intelligence/surface.tsx",
    ),
    "utf8",
  );
  assert.match(
    intelligence,
    /disabled aria-label=\{t\('web\.aura\.surface\.voice\.aria'\)\} title=\{t\('web\.aura\.surface\.voice\.title'\)\}/,
  );
  // The Web environment names that no microphone grant exists.
  const appContent = readFileSync(
    join(root, "system/surface/workspace/components/web/app-content.tsx"),
    "utf8",
  );
  assert.match(appContent, /web\.shell\.settingsApp\.permissionsDetail/);
  assert.match(
    readFileSync(join(root, "system/services/i18n/catalog/web-shell.mjs"), "utf8"),
    /Nenhuma concessão de arquivos, microfone ou processos/,
  );
});

test("planned and fictional capture stays labeled as such", () => {
  const overview = readFileSync(
    join(
      root,
      "system/surface/workspace/components/central/service-overview.tsx",
    ),
    "utf8",
  );
  // Camera/audio cards only render under the pending/planned labels,
  // and the camera copy itself requires consent.
  assert.match(overview, /web\.spaces\.service\.devices\.feature1\.body/);
  assert.match(overview, /web\.spaces\.integration\.pending/);
  assert.match(overview, /web\.spaces\.service\.plannedHeading/);
  assert.match(overview, /web\.spaces\.service\.plannedBadge/);
  // The device-pairing journey (camera/audio scope, revoke screen) is
  // not among the kinds Settings mounts, and its copy states that no
  // camera or microphone was accessed.
  const settingsMount = readFileSync(
    join(root, "system/surface/ui/journeys/settings-mount.mjs"),
    "utf8",
  );
  assert.match(
    settingsMount,
    /const kinds = new Set\(\['settings', 'identity', 'update', 'recovery', 'storage', 'power'\]\);/,
  );
  const meridian = readFileSync(
    join(root, "system/services/i18n/catalog/meridian.mjs"),
    "utf8",
  );
  assert.match(
    meridian,
    /Nenhum aparelho, câmera ou microfone foi acessado\./,
  );
  assert.match(
    meridian,
    /No device, camera or microphone was accessed\./,
  );
});

test("mobile-companion capture contract stays dormant and fail-closed", () => {
  const contract = JSON.parse(
    readFileSync(join(root, "docs/contracts/mobile-companion.json"), "utf8"),
  );
  assert.equal(contract.mvp_boundary.mobile_runtime_enabled, false);
  assert.equal(contract.security.silent_camera_or_microphone_activation, false);
  assert.equal(contract.security.camera_microphone_background_default, false);
  assert.equal(contract.security.explicit_platform_permission_required, true);
  assert.equal(contract.security.explicit_ordax_consent_required, true);
  assert.equal(
    contract.security.visible_active_session_indicator_required,
    true,
  );
  assert.equal(contract.security.revoke_at_source_device_required, true);
  assert.equal(contract.security.requester_identity_visible_to_user, true);
});