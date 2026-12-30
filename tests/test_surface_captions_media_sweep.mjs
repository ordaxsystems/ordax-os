// Captions / media sweep guard: media now has exactly three named
// owners with proven ports, and no caption promise anywhere. (1) The
// sem-barreiras owner-media controls render a muted, hidden-until-live
// camera preview fed only by getUserMedia (mounted by the native
// composition into the System slot; the host serves the owner-media
// endpoint behind createOwnerSystemPorts.media). It is a live preview,
// not content playback: no track, no caption, no audio element, and
// every failure is named in a live status region. (2) Aura voice plays
// the host answer (new Audio / speechSynthesis fallback) only after a
// confirmed voice-conversation response, with the answer text always in
// the thread. (3) The owner-apps media panel plays the owner's local
// files through the element it creates; that element is also the proven
// port for the browser floating window (picture-in-picture): a named
// toggle button, state reflected from the element's own events, and
// every failure named in the live status region. The same panel is the
// one proven port for timed text: the host pairs WebVTT sidecar files
// with their video and the panel attaches each one as a track child of
// the playing element, with a named toggle button cycling off -> each
// language -> off and every load failure named in the live status
// region. Everywhere else the
// old trap holds: no media element, playback API or caption identifier,
// no caption/playback promise in any locale, the Store demo "Player de
// Mídia" stays presentation only awaiting the official catalog, and the
// file-space media-preview contract has no Surface consumer.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const textExtensions = new Set([".mjs", ".js", ".ts", ".tsx", ".css", ".json", ".html"]);

function walk(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else if (textExtensions.has(path.extname(entry.name))) out.push(full);
  }
  return out;
}

const surfaceFiles = [
  ...walk(path.join(root, "system/surface/ui")),
  ...walk(path.join(root, "system/surface/workspace")),
];
assert.ok(surfaceFiles.length > 100, "surface inventory must not be empty");

let checks = 0;

// 1. No media element, playback API or caption identifier anywhere in the
//    mounted Surface except the named owners below, and even they may
//    not carry caption/track terms. ("caption" alone is typography/
//    config naming, ".subtitle" keys are section subtitles and the
//    demo gallery's galleryCaptions are image alt text, none of which
//    is a caption track.)
const mediaIdentifiers = [
  "<video", "<audio", "<track",
  'createelement("video"', "createelement('video'",
  'createelement("audio"', "createelement('audio'",
  'createelement("track"', "createelement('track'",
  "texttrack", "htmlmediaelement", "mediasource", "autoplay",
  "playsinline", "picture-in-picture", "pictureinpicture",
  "legenda", "captions", "closed caption", "untertitel", "sous-titre",
  "subtítulos", "subtitles", "readmediapreview",
];
// The only files allowed media terms, each pinned to its proven port in
// check 2. Allowance is per term: owner-media may never carry a
// caption/track term, and owner-apps is allowed only the "captions"
// term its proven sidecar port needs plus its picture-in-picture term —
// track element/API terms stay banned even there. Owner-apps also owns
// "playsinline": its panel player sets playsInline so video plays in
// the panel instead of being forced fullscreen by the browser.
const mediaOwners = new Map([
  ["system/surface/ui/owner-media-controls.mjs",
    new Set(['createelement("video"', "autoplay", "playsinline"])],
  ["system/surface/ui/owner-apps-controls.mjs",
    new Set(["pictureinpicture", "captions", "playsinline"])],
]);
for (const file of surfaceFiles) {
  const rel = path.relative(root, file);
  const allowed = mediaOwners.get(rel) ?? new Set();
  const text = fs.readFileSync(file, "utf8").toLowerCase()
    .replaceAll("gallerycaptions", "");
  for (const term of mediaIdentifiers) {
    if (allowed.has(term)) continue;
    assert.ok(
      !text.includes(term),
      `${rel} must not render or promise media (${term}) without an owner`,
    );
  }
}
// galleryCaptionIds is demo image alt text, never a caption track.
const results = fs.readFileSync(
  path.join(root, "system/surface/workspace/components/intelligence/results.tsx"),
  "utf8",
);
assert.ok(results.includes("alt: t(galleryCaptionIds[k]!)"));
checks += 1;

// 2. The named owners' ports and honesty: owner-media is mounted by the
//    native composition, its preview is muted/hidden until a real
//    getUserMedia stream lands, tracks stop on toggle-off/destroy, and
//    failures are named via the media.* catalog in a live status
//    region. The host endpoint and client port exist. Aura audio plays
//    only a confirmed host answer whose text is recorded in-thread.
const ownerMedia = fs.readFileSync(
  path.join(root, "system/surface/ui/owner-media-controls.mjs"), "utf8");
assert.ok(ownerMedia.includes('OWNER_MEDIA_SCHEMA = "ordax.owner-media-controls/1"'));
assert.ok(ownerMedia.includes('doc.createElement("video")'));
assert.ok(ownerMedia.includes("video.muted = true"));
assert.ok(ownerMedia.includes("video.hidden = true"));
assert.ok(ownerMedia.includes("video.srcObject = stream"));
assert.ok(ownerMedia.includes("getUserMedia({ video: true, audio: true })"));
assert.ok(ownerMedia.includes("track.stop?.()"));
assert.ok(ownerMedia.includes('status.setAttribute("aria-live", "polite")'));
for (const id of ["media.cameraUnavailable", "media.cameraFailed",
  "media.screenshotUnavailable", "media.recordingUnavailable"]) {
  assert.ok(ownerMedia.includes(`translate("${id}"`), `owner-media must name ${id}`);
}
assert.ok(!/createElement\("(audio|track)"\)/.test(ownerMedia),
  "owner-media preview must not grow an audio element or caption track");
const ownerApps = fs.readFileSync(
  path.join(root, "system/surface/ui/owner-apps-controls.mjs"), "utf8");
assert.ok(ownerApps.includes("player.requestPictureInPicture()"),
  "owner-apps floating window must go through the playing element itself");
assert.ok(ownerApps.includes('"mediaPip"'),
  "owner-apps floating window must be a named toggle button");
assert.ok(ownerApps.includes('translate("ownerApps.media.pipUnavailable"'),
  "owner-apps must name a missing floating-window API");
assert.ok(ownerApps.includes('translate("ownerApps.media.pipFailed"'),
  "owner-apps must name a rejected floating-window request");
assert.ok(ownerApps.includes('make(doc, "track"'),
  "owner-apps must attach each paired sidecar as a track child of the playing element");
assert.ok(ownerApps.includes('track.kind = "captions"'),
  "owner-apps sidecar tracks must be caption tracks");
assert.ok(ownerApps.includes("player.playsInline = true"),
  "owner-apps panel player must opt into inline playback");
assert.ok(ownerApps.includes('"mediaVideoText"'),
  "owner-apps video text must be a named toggle button");
assert.ok(ownerApps.includes('translate("ownerApps.media.videoTextFailed"'),
  "owner-apps must name a sidecar that fails to load");
const ownerAppsHost = fs.readFileSync(
  path.join(root, "system/surface/runtime/owner_apps.py"), "utf8");
assert.ok(ownerAppsHost.includes('".vtt"'),
  "the owner-apps host must pair WebVTT sidecars with their video");
assert.ok(ownerAppsHost.includes('"captions"'),
  "the owner-apps host must carry the paired sidecars on the media item");
const nativeMain = fs.readFileSync(
  path.join(root, "system/composition/native/main.mjs"), "utf8");
assert.ok(nativeMain.includes("mountOwnerMediaControls(place,"));
const ownerDirect = fs.readFileSync(
  path.join(root, "system/composition/native/owner-direct.mjs"), "utf8");
assert.ok(ownerDirect.includes('"/__ordax/native/owner-media"'));
const hostServer = fs.readFileSync(
  path.join(root, "system/surface/runtime/native_host_server.py"), "utf8");
assert.ok(hostServer.includes('OWNER_MEDIA_PATH = "/__ordax/native/owner-media"'));
assert.ok(hostServer.includes('VOICE_CONVERSATION_PATH = "/__ordax/native/voice-conversation"'));
const aura = fs.readFileSync(
  path.join(root, "system/surface/workspace/components/intelligence/aura-content.tsx"),
  "utf8");
assert.ok(aura.includes("mimeType: blob.type, locale }"));
const voiceAdapter = fs.readFileSync(
  path.join(root, "system/adapters/native/voice-conversation.mjs"), "utf8");
assert.ok(voiceAdapter.includes('windowRef.fetch("/__ordax/native/voice-conversation"'));
assert.ok(aura.includes("conversation.record(payload.transcript"));
assert.ok(aura.includes("new Audio('data:'"));
checks += 1;

// 3. Catalog copy in every locale makes no caption or playback promise.
//    Section ".subtitle" keys are subtitles of headings, not caption
//    tracks, so only plural/track forms are banned here.
const catalogFiles = walk(path.join(root, "system/services/i18n/catalog"));
assert.ok(catalogFiles.length > 0);
const copyPromises = [
  "legenda", "captions", "closed caption", "untertitel", "sous-titre",
  "subtítulos", "subtitles", "autoplay",
];
for (const file of catalogFiles) {
  const text = fs.readFileSync(file, "utf8").toLowerCase();
  for (const term of copyPromises) {
    assert.ok(
      !text.includes(term),
      `${path.relative(root, file)} must not promise captions or playback (${term})`,
    );
  }
}
checks += 1;

// 4. The only media-shaped Store entry stays honest demo presentation:
//    awaiting the official catalog, native-only, and the preview fixtures
//    never enter the official catalog port. Settings keep exactly the
//    known sections (no media/captions section) and accessibility
//    preferences stay contrast/motion/text-scale (no caption preference).
const storeCatalog = fs.readFileSync(
  path.join(root, "system/surface/workspace/lib/store/catalog.mjs"),
  "utf8",
);
assert.ok(storeCatalog.includes("presentation only"));
const mediaEntry = storeCatalog.split("\n").find((line) => line.includes("id: 'media'"));
assert.ok(mediaEntry, "store media entry must exist to be pinned");
assert.ok(mediaEntry.includes("version: 'Aguardando catálogo oficial'"));
assert.ok(mediaEntry.includes("platforms: ['os']"));
assert.ok(mediaEntry.includes("requirements: ['OrdaX OS nativo']"));
const previewData = fs.readFileSync(
  path.join(root, "system/surface/workspace/components/store/presentation/preview-data.js"),
  "utf8",
);
assert.ok(previewData.includes("never enter the official catalog port"));

const settingsOwner = fs.readFileSync(
  path.join(root, "system/services/surface/settings-sections.mjs"),
  "utf8",
);
const sectionIds = [...settingsOwner.matchAll(/Object\.freeze\(\{ id: "([a-z]+)"/g)]
  .map((match) => match[1]);
assert.deepEqual(sectionIds, [
  "appearance", "display", "audio", "network", "devices", "notifications",
  "security", "backup", "regional", "accessibility", "intelligence",
]);

const accessibility = fs.readFileSync(
  path.join(root, "system/services/preferences/accessibility.mjs"),
  "utf8",
);
const preferenceIds = [...accessibility.matchAll(/"(accessibility\.[a-z-]+)"/g)]
  .map((match) => match[1]);
assert.deepEqual(
  [...new Set(preferenceIds)].sort(),
  ["accessibility.contrast", "accessibility.motion", "accessibility.text-scale"],
);
checks += 1;

console.log(`test_surface_captions_media_sweep: ${checks}/${checks} PASS`);