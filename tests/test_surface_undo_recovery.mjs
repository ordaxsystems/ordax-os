import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { mountDisplayOutputControls } from "../system/surface/ui/display-output-controls.mjs";
import { DISPLAY_OUTPUTS_SCHEMA } from "../system/contracts/display-outputs.mjs";

// Undo/recovery sweep: the display preview is a time-boxed undo window
// (keep/revert within 15 s) and the settings journey promises undo to the
// previous configuration. Focus must survive the window transitions, and
// undo must restore the configuration applied before the latest cycle.

class FakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName;
    this.children = [];
    this.dataset = {};
    this.listeners = new Map();
    this.attributes = new Map();
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.textContent = "";
  }
  append(...elements) { this.children.push(...elements); }
  replaceChildren(...elements) { this.children = [...elements]; }
  setAttribute(name, value) { this.attributes.set(name, value); }
  addEventListener(name, listener) { this.listeners.set(name, listener); }
  removeEventListener(name, listener) {
    if (this.listeners.get(name) === listener) this.listeners.delete(name);
  }
  dispatch(name) { this.listeners.get(name)?.({ target: this }); }
  contains(candidate) { return this === candidate || this.children.some((c) => c.contains(candidate)); }
  focus() {
    if (this.hidden || this.disabled) return;
    this.ownerDocument.activeElement = this;
  }
}

function find(root, predicate) {
  if (predicate(root)) return root;
  for (const child of root.children) {
    const match = find(child, predicate);
    if (match) return match;
  }
  return null;
}

const snapshot = ({ currentModeId = "1920x1080@60", preview = null } = {}) => ({
  schema: DISPLAY_OUTPUTS_SCHEMA,
  available: true,
  reason: null,
  outputs: [{
    id: "DP-1", name: "Monitor", enabled: true, currentModeId,
    modes: [
      { id: "1920x1080@60", width: 1920, height: 1080, refreshHz: 60, current: currentModeId === "1920x1080@60" },
      { id: "1280x720@60", width: 1280, height: 720, refreshHz: 60, preferred: true, current: currentModeId === "1280x720@60" },
    ],
  }],
  preview,
});
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

async function mountPreview({ failRevert = false } = {}) {
  const documentObject = {
    activeElement: null,
    createElement(tagName) { return new FakeElement(documentObject, tagName); },
  };
  const container = documentObject.createElement("div");
  let current = snapshot();
  let now = 1000;
  const port = {
    schema: DISPLAY_OUTPUTS_SCHEMA,
    async read() { return current; },
    async preview(outputId, modeId) {
      current = snapshot({ currentModeId: modeId, preview: { id: "preview-token-123456", outputId, modeId, expiresAt: now + 15000 } });
      return current;
    },
    async confirm() { current = snapshot({ currentModeId: "1280x720@60" }); return current; },
    async revert() {
      if (failRevert) throw new Error("revert failed");
      current = snapshot();
      return current;
    },
  };
  const mounted = mountDisplayOutputControls(container, {
    documentObject,
    translate: (id, values = {}) => values.seconds === undefined ? id : `${id}:${values.seconds}`,
    port,
    now: () => now,
    setIntervalFn: () => 1,
    clearIntervalFn: () => {},
  });
  await settle();
  const byText = (text) => find(mounted.element, (el) => el.textContent === text);
  const modeSelect = find(mounted.element, (el) => el.dataset.displayMode === "true");
  modeSelect.value = "1280x720@60";
  modeSelect.dispatch("change");
  return { documentObject, mounted, byText, expire: () => { now += 16000; } };
}

test("display preview moves focus to Keep inside the revert window", async () => {
  const { documentObject, mounted, byText } = await mountPreview();
  const previewButton = byText("settings.display.host.preview");
  previewButton.focus();
  previewButton.dispatch("click");
  await settle();
  assert.equal(documentObject.activeElement, byText("settings.display.host.keep"),
    "focus must land on Keep, not drop to body while the 15 s window runs");
  mounted.destroy();
});

test("revert and keep return focus to a visible control", async () => {
  const first = await mountPreview();
  first.byText("settings.display.host.preview").dispatch("click");
  await settle();
  const revert = first.byText("settings.display.host.revert");
  revert.focus();
  revert.dispatch("click");
  await settle();
  assert.equal(first.documentObject.activeElement, first.byText("settings.display.host.preview"),
    "after revert, focus returns to Preview instead of the hidden Revert");
  first.mounted.destroy();

  const second = await mountPreview();
  second.byText("settings.display.host.preview").dispatch("click");
  await settle();
  const keep = second.byText("settings.display.host.keep");
  keep.focus();
  keep.dispatch("click");
  await settle();
  const active = second.documentObject.activeElement;
  assert.ok(active && !active.hidden && !active.disabled,
    "after keep, focus lands on a visible enabled control (mode select)");
  second.mounted.destroy();
});

test("failed revert keeps focus inside the still-open window", async () => {
  const { documentObject, mounted, byText } = await mountPreview({ failRevert: true });
  byText("settings.display.host.preview").dispatch("click");
  await settle();
  const revert = byText("settings.display.host.revert");
  revert.focus();
  revert.dispatch("click");
  await settle();
  assert.equal(documentObject.activeElement, byText("settings.display.host.keep"),
    "a failed revert leaves the window open with focus on Keep");
  mounted.destroy();
});

test("settings journey undo restores the last applied configuration", async () => {
  // The journey mount needs a real dialog/DOM (jsdom-only in probes), so this
  // pins the restore-point invariant in the owner: completing a cycle moves
  // the restore point to the previously applied values, and undo makes the
  // restored values the applied ones. A stale first-open snapshot fails here.
  const source = await readFile(
    new URL("../system/surface/ui/journeys/settings-mount.mjs", import.meta.url), "utf8");
  assert.match(source, /next\.beforeEdit = \{ \.\.\.\(state\.lastApplied \?\? state\.beforeEdit\) \}/,
    "complete must move the undo restore point to the last applied values");
  assert.match(source, /next\.lastApplied = \{ \.\.\.state\.beforeEdit \}/,
    "undo must make the restored values the applied ones");
  assert.match(source, /state\.lastApplied = \{ \.\.\.state\.fields \}/,
    "first open seeds the applied values");
});

test("memory deletion without undo names its irreversibility in every locale", async () => {
  const { ACCOUNT_SOURCE_MESSAGES, ACCOUNT_ENGLISH_MESSAGES } = await import(
    "../system/services/i18n/catalog/account.mjs");
  const locales = await import(
    "../system/services/i18n/catalog/account-memory-spaces-locales.mjs");
  const catalogs = [
    [ACCOUNT_SOURCE_MESSAGES, "Não há como desfazer"],
    [ACCOUNT_ENGLISH_MESSAGES, "cannot be undone"],
    [locales.SURFACE_ACCOUNT_MEMORY_SPACES_SPANISH_MESSAGES, "No se puede deshacer"],
    [locales.SURFACE_ACCOUNT_MEMORY_SPACES_GERMAN_MESSAGES, "nicht rückgängig"],
    [locales.SURFACE_ACCOUNT_MEMORY_SPACES_FRENCH_MESSAGES, "irréversible"],
  ];
  for (const [catalog, marker] of catalogs) {
    for (const key of ["account.memory.review.removePrompt", "account.memory.review.clearAllPrompt"]) {
      assert.ok(catalog[key]?.includes(marker), `${key} must name irreversibility (${marker})`);
    }
  }
});
