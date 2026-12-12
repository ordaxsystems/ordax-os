import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { AUDIO_OUTPUTS_SCHEMA } from "../system/contracts/audio-outputs.mjs";
import { DISPLAY_OUTPUTS_SCHEMA } from "../system/contracts/display-outputs.mjs";
import { mountAudioOutputControls } from "../system/surface/ui/audio-output-controls.mjs";
import { mountDisplayOutputControls } from "../system/surface/ui/display-output-controls.mjs";
import {
  runSettingsActionWithDeadline,
  SETTINGS_ACTION_TIMEOUT_MS,
} from "../system/surface/ui/settings-action-deadline.mjs";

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
  contains(element) {
    return this === element || this.children.some((child) => child.contains?.(element));
  }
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

const settle = async (ms = 40) => {
  await new Promise((resolve) => setTimeout(resolve, ms));
};
const hung = () => new Promise(() => {});

test("settings deadline names a hung action and ignores a late rejection", async () => {
  assert.equal(SETTINGS_ACTION_TIMEOUT_MS, 30_000);
  await assert.rejects(
    runSettingsActionWithDeadline(hung, 10),
    (error) => error?.code === "settings-action-deadline",
  );
  let rejectLate;
  const late = new Promise((_, reject) => { rejectLate = reject; });
  await assert.rejects(
    runSettingsActionWithDeadline(() => late, 10),
    (error) => error?.code === "settings-action-deadline",
  );
  // A late host rejection after the deadline must not surface unhandled.
  rejectLate(new Error("late host failure"));
  await settle(10);
  assert.equal(await runSettingsActionWithDeadline(async () => 7, 1000), 7);
});

test("hung audio apply returns the controls with a named failure and retry", async () => {
  const snapshot = {
    schema: AUDIO_OUTPUTS_SCHEMA,
    available: true,
    reason: null,
    defaultOutputId: "a",
    outputs: [
      { id: "a", name: "A", muted: false, volumePercent: 50 },
      { id: "b", name: "B", muted: false, volumePercent: 50 },
    ],
  };
  let muteCalls = 0;
  const port = {
    schema: AUDIO_OUTPUTS_SCHEMA,
    read: async () => snapshot,
    setDefaultOutput: async () => snapshot,
    setVolume: async () => snapshot,
    setMuted: () => { muteCalls += 1; return hung(); },
  };
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const controls = mountAudioOutputControls(root, {
    documentObject,
    translate: (id) => id,
    port,
    actionTimeoutMs: 15,
  });
  await settle();
  const mute = find(root, (element) => element.dataset.audioMute);
  mute.dispatch("click");
  await settle(60);
  assert.equal(mute.disabled, false);
  assert.equal(find(root, (element) => element.dataset.audioRefresh).disabled, false);
  assert.equal(
    find(root, (element) => element.className?.includes("audio-status")).textContent,
    "settings.audio.host.applyFailed",
  );
  mute.dispatch("click");
  await settle();
  assert.equal(muteCalls, 2);
  controls.destroy();
});

test("hung display read returns the retry with a named failure", async () => {
  const port = {
    schema: DISPLAY_OUTPUTS_SCHEMA,
    read: () => hung(),
    preview: async () => { throw new Error("unreachable"); },
    confirm: async () => { throw new Error("unreachable"); },
    revert: async () => { throw new Error("unreachable"); },
  };
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const controls = mountDisplayOutputControls(root, {
    documentObject,
    translate: (id) => id,
    port,
    actionTimeoutMs: 15,
  });
  await settle(60);
  const retry = find(root, (element) => element.dataset.settingsDisplayRetry);
  assert.equal(retry.hidden, false);
  assert.equal(retry.disabled, false);
  assert.equal(
    find(root, (element) => element.className?.includes("display-status")).textContent,
    "settings.display.host.readFailed",
  );
  controls.destroy();
});

test("every awaited Settings host call runs through the deadline owner", async () => {
  const owners = [
    "system/surface/ui/settings-overview-controls.mjs",
    "system/surface/ui/audio-output-controls.mjs",
    "system/surface/ui/display-output-controls.mjs",
  ];
  for (const owner of owners) {
    const source = await readFile(new URL(`../${owner}`, import.meta.url), "utf8");
    assert.match(source, /runSettingsActionWithDeadline/, owner);
    // No awaited port/operation call may bypass the deadline owner. The
    // wrapped forms pass a thunk, so a direct `await <port>.` or
    // `await operation(` / `await action(` is a regression.
    assert.doesNotMatch(
      source,
      /await\s+(?:\w*[Pp]ort|operation|action|runNetworkManagementAction)\s*[.(]/,
      owner,
    );
    assert.doesNotMatch(source, /\.lock\(\)\.catch/, owner);
  }
  const overview = await readFile(
    new URL("../system/surface/ui/settings-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  const wrapped = overview.match(/runSettingsActionWithDeadline\(/g) ?? [];
  // connector status/configure, keyboard read/configure, network read,
  // management status/action, local-session lock and configure/remove,
  // plus the display layout action added after this sweep.
  assert.equal(wrapped.length, 10);
});
