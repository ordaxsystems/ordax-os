import assert from "node:assert/strict";
import test from "node:test";
import {
  AUDIO_OUTPUTS_SCHEMA,
  validateAudioOutputActionResult,
} from "../system/contracts/audio-outputs.mjs";
import {
  DISPLAY_OUTPUTS_SCHEMA,
  validateDisplayOutputActionResult,
} from "../system/contracts/display-outputs.mjs";
import { deviceOptionLabels, sanitizeDeviceLabel } from "../system/surface/ui/device-option-labels.mjs";
import { mountAudioOutputControls } from "../system/surface/ui/audio-output-controls.mjs";
import { mountDisplayOutputControls } from "../system/surface/ui/display-output-controls.mjs";

class FakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName;
    this.children = [];
    this.dataset = {};
    this.listeners = new Map();
    this.attributes = new Map();
    this.parentNode = null;
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.textContent = "";
  }
  append(...elements) {
    for (const element of elements) {
      element.parentNode = this;
      this.children.push(element);
    }
  }
  replaceChildren(...elements) {
    for (const child of this.children) child.parentNode = null;
    this.children = [];
    this.append(...elements);
  }
  removeChild(element) {
    const index = this.children.indexOf(element);
    if (index < 0) throw new Error("child not found");
    this.children.splice(index, 1);
    element.parentNode = null;
    return element;
  }
  setAttribute(name, value) { this.attributes.set(name, value); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  addEventListener(name, listener) { this.listeners.set(name, listener); }
  removeEventListener(name, listener) {
    if (this.listeners.get(name) === listener) this.listeners.delete(name);
  }
  dispatch(name) { this.listeners.get(name)?.({ target: this }); }
  contains(element) { return this.children.includes(element); }
}

function createDocument() {
  const documentObject = {
    createElement(tagName) { return new FakeElement(documentObject, tagName); },
  };
  return documentObject;
}

function find(root, predicate) {
  if (predicate(root)) return root;
  for (const child of root.children) {
    const match = find(child, predicate);
    if (match) return match;
  }
  return null;
}

const settle = async () => {
  await Promise.resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
  await Promise.resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
};

const audioSnapshot = (defaultOutputId = "a") => ({
  schema: AUDIO_OUTPUTS_SCHEMA,
  available: true,
  reason: null,
  defaultOutputId,
  outputs: [
    { id: "a", name: "USB Headset", muted: false, volumePercent: 50 },
    { id: "b", name: "USB Headset", muted: false, volumePercent: 50 },
    { id: "c", name: "Speakers\u202etxt.exe", muted: false, volumePercent: 50 },
  ],
});

test("device labels sanitize bidi/control, disambiguate duplicates, never unnamed", () => {
  assert.equal(sanitizeDeviceLabel("Speakers\u202etxt.exe"), "Speakers txt.exe");
  assert.equal(sanitizeDeviceLabel("A\u0007B\nC"), "A B C");
  assert.deepEqual(
    deviceOptionLabels(audioSnapshot().outputs),
    ["USB Headset (1)", "USB Headset (2)", "Speakers txt.exe"],
  );
  assert.deepEqual(
    deviceOptionLabels([{ id: "sink-9", name: "\u202e\u2066" }]),
    ["sink-9"],
  );
});

test("audio action result must reach the requested end state", () => {
  const lying = audioSnapshot("a");
  assert.throws(
    () => validateAudioOutputActionResult(lying, { kind: "route", outputId: "b" }),
    /end state/,
  );
  assert.throws(
    () => validateAudioOutputActionResult(lying, { kind: "volume", outputId: "a", volumePercent: 80 }),
    /end state/,
  );
  assert.throws(
    () => validateAudioOutputActionResult(lying, { kind: "mute", outputId: "a", muted: true }),
    /end state/,
  );
  assert.equal(
    validateAudioOutputActionResult(audioSnapshot("b"), { kind: "route", outputId: "b" }).defaultOutputId,
    "b",
  );
});

test("audio UI names a lying route readback instead of silent success", async () => {
  const documentObject = createDocument();
  const container = documentObject.createElement("div");
  const current = audioSnapshot("a");
  const port = {
    schema: AUDIO_OUTPUTS_SCHEMA,
    async read() { return structuredClone(current); },
    async setDefaultOutput() { return structuredClone(current); },
    async setVolume() { return structuredClone(current); },
    async setMuted() { return structuredClone(current); },
  };
  const mounted = mountAudioOutputControls(container, {
    documentObject,
    translate: (id) => id,
    port,
  });
  await settle();
  const select = find(mounted.element, (element) => element.dataset.audioOutput === "true");
  assert.deepEqual(
    select.children.map((option) => option.textContent),
    ["USB Headset (1)", "USB Headset (2)", "Speakers txt.exe"],
  );
  select.value = "b";
  select.dispatch("change");
  await settle();
  const status = find(mounted.element, (element) => element.attributes.get("role") === "status");
  assert.equal(status.textContent, "settings.audio.host.applyFailed");
  assert.equal(select.value, "a", "truthful readback keeps the real route visible");
  mounted.destroy();
});

const displaySnapshot = ({ currentModeId = "1920x1080@60", preview = null } = {}) => ({
  schema: DISPLAY_OUTPUTS_SCHEMA,
  available: true,
  reason: null,
  outputs: [{
    id: "DP-1",
    name: "Monitor\u202eX",
    enabled: true,
    modes: [
      { id: "1920x1080@60", width: 1920, height: 1080, refreshHz: 60, current: currentModeId === "1920x1080@60" },
      { id: "1280x720@60", width: 1280, height: 720, refreshHz: 60, current: currentModeId === "1280x720@60" },
    ],
  }],
  preview,
});

test("display action result must reach the requested end state", () => {
  assert.throws(
    () => validateDisplayOutputActionResult(displaySnapshot(), {
      kind: "preview", outputId: "DP-1", modeId: "1280x720@60",
    }),
    /end state/,
  );
  assert.throws(
    () => validateDisplayOutputActionResult(
      displaySnapshot({
        currentModeId: "1280x720@60",
        preview: { id: "preview-token-123456", outputId: "DP-1", modeId: "1280x720@60", expiresAt: 9999999999999 },
      }),
      { kind: "confirm", outputId: "DP-1", modeId: "1280x720@60" },
    ),
    /end state/,
  );
  assert.throws(
    () => validateDisplayOutputActionResult(
      displaySnapshot({ currentModeId: "1280x720@60" }),
      { kind: "revert", outputId: "DP-1", modeId: "1280x720@60", previousModeId: "1920x1080@60" },
    ),
    /end state/,
  );
  assert.ok(validateDisplayOutputActionResult(
    displaySnapshot({ currentModeId: "1280x720@60" }),
    { kind: "confirm", outputId: "DP-1", modeId: "1280x720@60" },
  ));
});

test("display UI names a lying preview readback instead of silent success", async () => {
  const documentObject = createDocument();
  const container = documentObject.createElement("div");
  const current = displaySnapshot();
  const port = {
    schema: DISPLAY_OUTPUTS_SCHEMA,
    async read() { return structuredClone(current); },
    async preview() { return structuredClone(current); },
    async confirm() { return structuredClone(current); },
    async revert() { return structuredClone(current); },
  };
  const mounted = mountDisplayOutputControls(container, {
    documentObject,
    translate: (id) => id,
    port,
  });
  await settle();
  const outputSelect = find(mounted.element, (element) => element.dataset.displayOutput === "true");
  assert.equal(outputSelect.children[0].textContent, "Monitor X");
  const modeSelect = find(mounted.element, (element) => element.dataset.displayMode === "true");
  modeSelect.value = "1280x720@60";
  modeSelect.dispatch("change");
  const previewButton = find(
    mounted.element,
    (element) => element.textContent === "settings.display.host.preview",
  );
  previewButton.dispatch("click");
  await settle();
  const status = find(mounted.element, (element) => element.attributes.get("role") === "status");
  assert.equal(status.textContent, "settings.display.host.applyFailed");
  mounted.destroy();
});
