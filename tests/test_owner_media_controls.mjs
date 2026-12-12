import assert from "node:assert/strict";
import test from "node:test";
import {
  applyAppearance, loadAppearance, mountOwnerMediaControls, shortcutMatches,
} from "../system/surface/ui/owner-media-controls.mjs";

test("shortcut matching is exact about modifiers", () => {
  assert.equal(shortcutMatches(
    { ctrlKey: true, shiftKey: true, altKey: false, key: "S" }, "ctrl+shift+s"), true);
  assert.equal(shortcutMatches(
    { ctrlKey: true, shiftKey: false, altKey: false, key: "s" }, "ctrl+shift+s"), false);
});

test("appearance persists and validates", () => {
  const store = new Map();
  const storage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
  };
  const root = { style: {}, dataset: {} };
  applyAppearance(root, { fontScale: 1.15, theme: "light", shortcuts: {} }, storage);
  assert.equal(root.style.fontSize, "18px");
  assert.equal(root.dataset.ordaxTheme, "light");
  assert.equal(loadAppearance(storage).fontScale, 1.15);
  store.set("ordax.owner-appearance.v1", "{quebrado");
  assert.equal(loadAppearance(storage).theme, "dark");
});

class FakeElement {
  constructor(tag) {
    this.tagName = tag; this.children = []; this.style = {}; this.dataset = {};
    this.listeners = {}; this.textContent = ""; this.hidden = false;
  }
  setAttribute() {}
  append(...nodes) { this.children.push(...nodes); }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  removeEventListener() {}
  remove() {}
}

test("missing microphone does not take the camera down", async () => {
  const doc = {
    createElement: (tag) => new FakeElement(tag),
    documentElement: new FakeElement("html"),
    addEventListener() {}, removeEventListener() {},
  };
  const slot = new FakeElement("div"); slot.ownerDocument = doc;
  const calls = [];
  const track = { stop() {} };
  const navigatorObject = { mediaDevices: { getUserMedia: async (constraints) => {
    calls.push(constraints);
    if (constraints.audio) { const e = new Error("no mic"); e.name = "NotFoundError"; throw e; }
    return { getTracks: () => [track] };
  } } };
  const controls = mountOwnerMediaControls(slot, {
    documentObject: doc, navigatorObject,
    storage: { getItem: () => null, setItem() {} },
    rootElement: doc.documentElement,
  });
  await controls.toggleCamera();
  assert.deepEqual(calls, [{ video: true, audio: true }, { video: true, audio: false }]);
  const section = slot.children[0];
  const status = section.children.find((el) => el.tagName === "p");
  assert.match(status.textContent, /microfone indisponível/);
  controls.destroy();
});
