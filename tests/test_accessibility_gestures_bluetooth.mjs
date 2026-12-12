import assert from "node:assert/strict";
import test from "node:test";
import {
  normalizeAccessibilitySettings, applyAccessibilitySettings, createAnnouncer,
  mountAccessibilityControls, ACCESSIBILITY_STORAGE_KEY,
} from "../system/surface/ui/accessibility-controls.mjs";
import { createGestureRecognizer } from "../system/surface/ui/touchpad-gestures.mjs";
import { mountBluetoothControls, captivePortalBanner } from "../system/surface/ui/bluetooth-controls.mjs";
import { translateSurfaceMessage } from "../system/services/i18n/surface.mjs";
import {
  OWNER_ACCESSIBILITY_BLUETOOTH_SOURCE_MESSAGES,
  OWNER_ACCESSIBILITY_BLUETOOTH_ENGLISH_MESSAGES,
} from "../system/services/i18n/catalog/owner-accessibility-bluetooth.mjs";
import {
  SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_SPANISH_MESSAGES,
  SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_GERMAN_MESSAGES,
  SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/owner-accessibility-bluetooth-locales.mjs";

class El {
  constructor(doc, tag) { this.ownerDocument = doc; this.tagName = tag; this.children = []; this.dataset = {}; this.listeners = new Map(); this.attrs = new Map(); this.style = { setProperty(k, v) { this[k] = v; } }; this.classList = { toggle() {} }; this.textContent = ""; this.disabled = false; }
  append(...e) { this.children.push(...e); }
  replaceChildren(...e) { this.children = [...e]; }
  setAttribute(k, v) { this.attrs.set(k, v); }
  addEventListener(n, f) { this.listeners.set(n, f); }
  removeEventListener(n) { this.listeners.delete(n); }
  dispatch(n, ev = {}) { this.listeners.get(n)?.({ target: this, ...ev }); }
  contains(c) { return this === c || this.children.some((x) => x.contains(c)); }
  remove() {}
}
const makeDoc = () => { const doc = { listeners: new Map(), createElement: (t) => new El(doc, t), addEventListener(n, f) { this.listeners.set(n, f); }, removeEventListener(n) { this.listeners.delete(n); } }; doc.documentElement = new El(doc, "html"); return doc; };
const find = (root, pred) => pred(root) ? root : root.children.map((c) => find(c, pred)).find(Boolean) ?? null;
const settle = () => new Promise((r) => setTimeout(r, 0));

test("accessibility settings clamp zoom and apply contrast/motion", () => {
  assert.equal(normalizeAccessibilitySettings({ zoom: 9 }).zoom, 2);
  assert.equal(normalizeAccessibilitySettings({ zoom: 0.1 }).zoom, 0.8);
  assert.equal(normalizeAccessibilitySettings(null).announce, true);
  const doc = makeDoc();
  applyAccessibilitySettings(doc.documentElement, { zoom: 1.5, highContrast: true, reduceMotion: true });
  assert.equal(doc.documentElement.style.fontSize, "150%");
  assert.equal(doc.documentElement.dataset.ordaxHighContrast, "true");
});

test("announcer uses one polite and one assertive live region", () => {
  const doc = makeDoc(); const parent = new El(doc, "body");
  const announcer = createAnnouncer(doc, parent);
  assert.equal(parent.children.length, 2);
  announcer.announce("Wi-Fi conectado");
  assert.equal(parent.children[0].textContent, "Wi-Fi conectado");
  announcer.announce("Erro", { urgent: true });
  assert.equal(parent.children[1].attrs.get("aria-live"), "assertive");
});

test("accessibility controls persist and Ctrl+ zooms", () => {
  const doc = makeDoc(); const container = new El(doc, "div");
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  const mounted = mountAccessibilityControls(container, { documentObject: doc, storage });
  doc.listeners.get("keydown")({ ctrlKey: true, key: "+", preventDefault() {} });
  assert.equal(mounted.settings.zoom, 1.1);
  assert.equal(JSON.parse(store.get(ACCESSIBILITY_STORAGE_KEY)).zoom, 1.1);
  mounted.destroy();
});

test("gestures: 3-finger swipe and pinch with cooldown", () => {
  const seen = []; let now = 0;
  const g = createGestureRecognizer({ onGesture: (x) => seen.push(x), now: () => now });
  g.pointerDown(1, 0, 0); g.pointerDown(2, 10, 0); g.pointerDown(3, 20, 0);
  g.pointerMove(1, 80, 0); g.pointerMove(2, 90, 0); g.pointerMove(3, 100, 0);
  assert.equal(seen[0].type, "swipe"); assert.equal(seen[0].direction, "right");
  now = 1000;
  const g2 = createGestureRecognizer({ onGesture: (x) => seen.push(x), now: () => now });
  g2.pointerDown(1, 0, 0); g2.pointerDown(2, 100, 0);
  g2.pointerMove(2, 140, 0);
  assert.equal(seen[1].type, "pinch"); assert.equal(seen[1].direction, "out");
});

test("bluetooth controls pair flow and captive banner", async () => {
  const doc = makeDoc(); const container = new El(doc, "div");
  const calls = [];
  let snap = { available: true, powered: true, devices: [{ address: "AA:BB:CC:DD:EE:FF", name: "Fone", paired: false, connected: false }] };
  const port = { read: async () => snap, scan: async () => snap, act: async (a, addr) => { calls.push([a, addr]); snap = { ...snap, devices: [{ ...snap.devices[0], paired: true, connected: true }] }; return snap; } };
  const mounted = mountBluetoothControls(container, { documentObject: doc, port });
  await settle();
  const pair = find(mounted.element, (e) => e.dataset.bluetoothAction === "pair");
  assert.ok(pair); pair.dispatch("click"); await settle();
  assert.deepEqual(calls, [["pair", "AA:BB:CC:DD:EE:FF"]]);
  assert.ok(find(mounted.element, (e) => e.dataset.bluetoothAction === "disconnect"));
  mounted.destroy();
  assert.equal(captivePortalBanner(doc, { state: "online" }), null);
  const banner = captivePortalBanner(doc, { state: "captive", portalUrl: "http://login.local/" }, { onOpenPortal() {} });
  assert.equal(banner.attrs.get("role"), "alert");
});

test("accessibility/bluetooth labels localize through the catalog in all 5 locales", async () => {
  const catalogs = {
    "pt-BR": OWNER_ACCESSIBILITY_BLUETOOTH_SOURCE_MESSAGES,
    "en-US": OWNER_ACCESSIBILITY_BLUETOOTH_ENGLISH_MESSAGES,
    "es-ES": SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_SPANISH_MESSAGES,
    "de-DE": SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_GERMAN_MESSAGES,
    "fr-FR": SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_FRENCH_MESSAGES,
  };
  const keys = Object.keys(catalogs["pt-BR"]).sort();
  assert.ok(keys.length >= 30);
  for (const [locale, catalog] of Object.entries(catalogs)) {
    assert.deepEqual(Object.keys(catalog).sort(), keys, `${locale} key parity`);
    for (const key of keys) {
      assert.equal(
        translateSurfaceMessage(locale, key, { zoom: 100, contrast: "x", motion: "y", count: 1, name: "n", state: "s", action: "a" }),
        catalog[key].replace(/\{(\w+)\}/g, (_m, k) => ({ zoom: 100, contrast: "x", motion: "y", count: 1, name: "n", state: "s", action: "a" })[k]),
        `${locale} ${key} is wired into the Surface catalog`,
      );
    }
  }
  const en = (id, params) => translateSurfaceMessage("en-US", id, params);
  const doc = makeDoc(); const container = new El(doc, "div");
  const storage = { getItem: () => null, setItem() {} };
  const mounted = mountAccessibilityControls(container, { documentObject: doc, storage, translate: en });
  assert.ok(find(mounted.element, (e) => e.textContent === "Screen reader announcements"));
  assert.ok(find(mounted.element, (e) => e.textContent === "Accessibility"));
  mounted.destroy();
  const btContainer = new El(doc, "div");
  const bt = mountBluetoothControls(btContainer, { documentObject: doc, port: null, translate: en });
  assert.ok(find(bt.element, (e) => e.textContent === "Search for devices"));
  assert.ok(find(bt.element, (e) => e.textContent === "Bluetooth is available in OrdaX installed on the USB drive."));
  bt.destroy();
  const banner = captivePortalBanner(doc, { state: "captive", portalUrl: "http://login.local/" }, { onOpenPortal() {}, translate: en });
  assert.ok(find(banner, (e) => e.textContent === "Open the network sign-in page"));
});
