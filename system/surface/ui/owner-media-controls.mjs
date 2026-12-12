// Owner media/appearance controls (sem barreiras): camera/microphone
// preview, screen capture/recording, font size, theme and keyboard
// shortcuts. Browser APIs only — no account, no entitlement. Every
// failure is named instead of silently doing nothing. Labels come
// from the i18n catalog (media.* in owner-terminal-media catalogs,
// 5 locales) via the injected translate; without one, the pt-BR
// source catalog is the fallback, never a raw message id.
import { OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-terminal-media.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

function defaultStorage() {
  try { return globalThis.localStorage ?? null; } catch { return null; }
}

export const OWNER_MEDIA_SCHEMA = "ordax.owner-media-controls/1";
const PREF_KEY = "ordax.owner-appearance.v1";
export const DEFAULT_SHORTCUTS = Object.freeze({
  screenshot: "ctrl+shift+s",
  record: "ctrl+shift+r",
  camera: "ctrl+shift+c",
  theme: "ctrl+shift+t",
});

export function shortcutMatches(event, combo) {
  if (!event || typeof combo !== "string") return false;
  const parts = combo.toLowerCase().split("+").map((p) => p.trim());
  const key = parts[parts.length - 1];
  return Boolean(event.ctrlKey) === parts.includes("ctrl")
    && Boolean(event.shiftKey) === parts.includes("shift")
    && Boolean(event.altKey) === parts.includes("alt")
    && String(event.key ?? "").toLowerCase() === key;
}

export function loadAppearance(storage) {
  try {
    const parsed = JSON.parse(storage?.getItem(PREF_KEY) ?? "null");
    return {
      fontScale: [0.9, 1, 1.15, 1.3].includes(parsed?.fontScale) ? parsed.fontScale : 1,
      theme: ["dark", "light"].includes(parsed?.theme) ? parsed.theme : "dark",
      shortcuts: { ...DEFAULT_SHORTCUTS, ...(parsed?.shortcuts ?? {}) },
    };
  } catch {
    return { fontScale: 1, theme: "dark", shortcuts: { ...DEFAULT_SHORTCUTS } };
  }
}

export function applyAppearance(root, appearance, storage) {
  if (root?.style) root.style.fontSize = `${Math.round(16 * appearance.fontScale)}px`;
  if (root?.dataset) root.dataset.ordaxTheme = appearance.theme;
  try { storage?.setItem(PREF_KEY, JSON.stringify(appearance)); } catch { /* fail-soft */ }
  return appearance;
}

function stopStream(stream) {
  for (const track of stream?.getTracks?.() ?? []) track.stop?.();
}

export function mountOwnerMediaControls(slot, {
  documentObject = slot?.ownerDocument,
  navigatorObject = globalThis.navigator,
  storage = defaultStorage(),
  rootElement = documentObject?.documentElement,
  onCapture = null,
  translate = fallbackTranslate,
} = {}) {
  if (!slot || !documentObject) return null;
  const doc = documentObject;
  const section = doc.createElement("section");
  section.dataset.ownerMediaControls = "";
  section.setAttribute("aria-label", translate("media.ariaLabel"));
  const title = doc.createElement("h3");
  title.textContent = translate("media.title");
  const status = doc.createElement("p");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  const video = doc.createElement("video");
  video.autoplay = true;
  video.muted = true;
  video.playsInline = true;
  video.hidden = true;
  video.style.maxWidth = "100%";
  const say = (text) => { status.textContent = text; };
  let appearance = loadAppearance(storage);
  applyAppearance(rootElement, appearance, storage);
  let stream = null;
  let recorder = null;
  let recordingStream = null;
  let chunks = [];

  const button = (label, action) => {
    const el = doc.createElement("button");
    el.type = "button";
    el.textContent = label;
    el.style.minHeight = "44px";
    el.addEventListener("click", () => { void action(); });
    section.append(el);
    return el;
  };

  async function toggleCamera() {
    if (stream) {
      stopStream(stream); stream = null; video.hidden = true;
      say(translate("media.cameraOff"));
      return;
    }
    const media = navigatorObject?.mediaDevices;
    if (!media?.getUserMedia) {
      say(translate("media.cameraUnavailable"));
      return;
    }
    try {
      try {
        stream = await media.getUserMedia({ video: true, audio: true });
      } catch (error) {
        // Camera and microphone are independent hardware: a missing or
        // busy microphone must not take the camera down with it.
        if (error?.name === "NotAllowedError") throw error;
        stream = await media.getUserMedia({ video: true, audio: false });
        video.srcObject = stream;
        video.hidden = false;
        say(translate("media.cameraOnNoMic"));
        return;
      }
      video.srcObject = stream;
      video.hidden = false;
      say(translate("media.cameraOn"));
    } catch (error) {
      stream = null;
      say(translate("media.cameraFailed", { error: error?.name ?? "erro" }));
    }
  }

  async function screenshot() {
    const media = navigatorObject?.mediaDevices;
    if (!media?.getDisplayMedia) {
      say(translate("media.screenshotUnavailable"));
      return null;
    }
    let display = null;
    try {
      display = await media.getDisplayMedia({ video: true });
      const track = display.getVideoTracks?.()[0];
      const settings = track?.getSettings?.() ?? {};
      const canvas = doc.createElement("canvas");
      canvas.width = settings.width ?? 1280;
      canvas.height = settings.height ?? 720;
      const captureVideo = doc.createElement("video");
      captureVideo.srcObject = display;
      await captureVideo.play?.();
      canvas.getContext("2d")?.drawImage(captureVideo, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((resolve) => canvas.toBlob?.(resolve, "image/png"));
      say(translate(blob ? "media.screenshotReady" : "media.screenshotEmpty"));
      onCapture?.({ kind: "screenshot", blob });
      return blob;
    } catch (error) {
      say(translate("media.screenshotCancelled", { error: error?.name ?? "erro" }));
      return null;
    } finally {
      stopStream(display);
    }
  }

  async function toggleRecording() {
    if (recorder) { recorder.stop(); return; }
    const media = navigatorObject?.mediaDevices;
    const Recorder = globalThis.MediaRecorder;
    if (!media?.getDisplayMedia || !Recorder) {
      say(translate("media.recordingUnavailable"));
      return;
    }
    try {
      const display = await media.getDisplayMedia({ video: true, audio: true });
      recordingStream = display;
      chunks = [];
      recorder = new Recorder(display);
      recorder.addEventListener?.("dataavailable", (e) => { if (e.data?.size) chunks.push(e.data); });
      recorder.addEventListener?.("stop", () => {
        stopStream(display);
        recordingStream = null;
        const blob = new Blob(chunks, { type: recorder.mimeType || "video/webm" });
        recorder = null;
        say(translate("media.recordingReady", { bytes: blob.size }));
        onCapture?.({ kind: "recording", blob });
      });
      recorder.start();
      say(translate("media.recording"));
    } catch (error) {
      recorder = null;
      say(translate("media.recordingCancelled", { error: error?.name ?? "erro" }));
    }
  }

  button(translate("media.cameraButton"), toggleCamera);
  button(translate("media.screenshotButton"), screenshot);
  button(translate("media.recordButton"), toggleRecording);
  button(translate("media.themeButton"), async () => {
    appearance = { ...appearance, theme: appearance.theme === "dark" ? "light" : "dark" };
    applyAppearance(rootElement, appearance, storage);
    say(translate(appearance.theme === "dark" ? "media.themeDark" : "media.themeLight"));
  });

  const fontLabel = doc.createElement("label");
  fontLabel.textContent = `${translate("media.fontSize")} `;
  const fontSelect = doc.createElement("select");
  fontSelect.setAttribute("aria-label", translate("media.fontSize"));
  for (const [value, label] of [[0.9, translate("media.fontSmall")], [1, translate("media.fontNormal")], [1.15, translate("media.fontLarge")], [1.3, translate("media.fontXLarge")]]) {
    const option = doc.createElement("option");
    option.value = String(value);
    option.textContent = label;
    option.selected = appearance.fontScale === value;
    fontSelect.append(option);
  }
  fontSelect.addEventListener("change", () => {
    appearance = { ...appearance, fontScale: Number(fontSelect.value) || 1 };
    applyAppearance(rootElement, appearance, storage);
    say(translate("media.fontAdjusted"));
  });
  fontLabel.append(fontSelect);
  section.append(fontLabel);

  const shortcuts = doc.createElement("p");
  shortcuts.textContent = translate("media.shortcuts");
  section.append(title, video, status, shortcuts);
  slot.append(section);

  const onKeydown = (event) => {
    const target = event.target;
    if (target?.closest?.("input, textarea, select, [contenteditable]")) return;
    const actions = {
      screenshot, record: toggleRecording, camera: toggleCamera,
      theme: async () => {
        appearance = { ...appearance, theme: appearance.theme === "dark" ? "light" : "dark" };
        applyAppearance(rootElement, appearance, storage);
      },
    };
    for (const [name, combo] of Object.entries(appearance.shortcuts)) {
      if (shortcutMatches(event, combo)) {
        event.preventDefault?.();
        void actions[name]?.();
        return;
      }
    }
  };
  doc.addEventListener?.("keydown", onKeydown);

  return Object.freeze({
    schema: OWNER_MEDIA_SCHEMA,
    toggleCamera, screenshot, toggleRecording,
    getAppearance: () => appearance,
    destroy() {
      stopStream(stream); stream = null;
      if (recorder) { try { recorder.stop(); } catch { /* already stopped */ } }
      stopStream(recordingStream); recordingStream = null;
      doc.removeEventListener?.("keydown", onKeydown);
      section.remove?.();
    },
  });
}
