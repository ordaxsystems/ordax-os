import assert from "node:assert/strict";
import test from "node:test";
import {
  NATIVE_HOST_BRIDGE_READY_VALUE,
} from "../system/adapters/native/host-bridge.mjs";
import { mountOwnerToolShortcuts } from "../system/adapters/native/owner-tools.mjs";

function fixture(ready) {
  const children = [];
  const posted = [];
  const dock = { append: (node) => children.push(node),
    querySelector: (selector) => children.find((node) => selector.includes(`"${node.dataset.ownerTool}"`)) ?? null };
  const windowRef = Object.assign(new EventTarget(), {
    location: { protocol: "http:", hostname: "127.0.0.1", origin: "http://127.0.0.1:8765" },
    postMessage: (message) => posted.push(JSON.parse(message)),
    document: {
      documentElement: { getAttribute: () => (ready ? NATIVE_HOST_BRIDGE_READY_VALUE : null) },
      createElement: () => Object.assign(new EventTarget(), { dataset: {}, setAttribute() {} }),
    },
  });
  const announce = () => windowRef.dispatchEvent(
    new CustomEvent("ordax-browser-host", { detail: { type: "owner-tools.available" } }));
  return { windowRef, children, posted, announce, root: { querySelector: () => dock } };
}

test("the host's announcement adds each tool once, and each opens its own window", () => {
  const { windowRef, children, posted, announce, root } = fixture(true);
  mountOwnerToolShortcuts(windowRef, root);
  assert.equal(children.length, 0);
  announce();
  announce();
  assert.equal(children.length, 3);
  for (const button of children) button.dispatchEvent(new Event("click"));
  assert.deepEqual(posted, [{ type: "owner-files.open", target: "", timeZone: "UTC" }, { type: "owner-browser.open" }, { type: "owner-remote-access.open" }]);
});

test("without the Native bridge there is no dead button", () => {
  const { windowRef, children, announce, root } = fixture(false);
  mountOwnerToolShortcuts(windowRef, root);
  announce();
  assert.equal(children.length, 0);
});

test("a folder link opens the plain Files window only while the app is not installed", () => {
  const { windowRef, posted, announce } = fixture(true);
  let installed = null;
  const root = Object.assign(new EventTarget(), { querySelector: () => installed });
  mountOwnerToolShortcuts(windowRef, root);
  announce();
  const link = { dataset: { appTarget: "/Downloads" }, closest: () => link };
  const click = () => {
    const event = new Event("click", { cancelable: true });
    Object.defineProperty(event, "target", { value: link });
    root.dispatchEvent(event);
  };
  click();
  installed = {};
  click();
  assert.deepEqual(posted, [{ type: "owner-files.open", target: "/Downloads", timeZone: "UTC" }]);
});

test("once Forge is here it is the browser: the shelf, the assistant and the machine's keys", () => {
  const { windowRef, posted, announce } = fixture(true);
  const shell = { dataset: {} };
  const shelf = { dataset: {} };
  const root = Object.assign(new EventTarget(), { dataset: {},
    querySelector: (selector) => (selector === "[data-ordax-shell]" ? shell : null), querySelectorAll: () => [shelf] });
  windowRef.KeyboardEvent = class extends Event { constructor(type, options) { super(type, options); this.key = options.key; } };
  const keys = [];
  windowRef.document.dispatchEvent = (event) => keys.push(event.key);
  mountOwnerToolShortcuts(windowRef, root);
  announce();
  const host = (detail) => windowRef.dispatchEvent(new CustomEvent("ordax-browser-host", { detail }));
  const link = { closest: (selector) => (selector.includes('"internet"') ? link : null) };
  const click = () => {
    const event = new Event("click", { cancelable: true });
    Object.defineProperty(event, "target", { value: link });
    root.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const site = () => windowRef.dispatchEvent(new CustomEvent("ordax:open-site", { detail: { url: "https://a.test/" }, cancelable: true }));
  assert.equal(click(), false);
  assert.equal(site(), true);
  assert.deepEqual(posted, []);
  host({ type: "owner-forge.state", ready: true });
  assert.equal(root.dataset.forgeBrowser, "true");
  assert.equal(click(), true);
  assert.equal(site(), false);
  assert.deepEqual(posted, [{ type: "owner-forge.open" }, { type: "owner-forge.open", url: "https://a.test/" }]);
  host({ type: "owner-panel.state", visible: "forge" });
  assert.deepEqual([shell.dataset.ownerFront, shelf.dataset.front], ["forge", "true"]);
  host({ type: "owner-panel.state", visible: null });
  assert.deepEqual([shell.dataset.ownerFront, shelf.dataset.front], ["", "false"]);
  host({ type: "owner-forge.key", key: "MonBrightnessUp" });
  assert.deepEqual(keys, ["BrightnessUp"]);
});
