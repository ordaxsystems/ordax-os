import assert from "node:assert/strict";
import test from "node:test";
import {
  NATIVE_HOST_BRIDGE_READY_VALUE,
} from "../system/adapters/native/host-bridge.mjs";
import { mountOwnerBrowserShortcut } from "../system/adapters/native/owner-browser.mjs";

function fixture(ready) {
  const children = [];
  const posted = [];
  const dock = { append: (node) => children.push(node), querySelector: () => children[0] ?? null };
  const windowRef = Object.assign(new EventTarget(), {
    location: { protocol: "http:", hostname: "127.0.0.1", origin: "http://127.0.0.1:8765" },
    postMessage: (message) => posted.push(JSON.parse(message)),
    document: {
      documentElement: { getAttribute: () => (ready ? NATIVE_HOST_BRIDGE_READY_VALUE : null) },
      createElement: () => Object.assign(new EventTarget(), { dataset: {}, setAttribute() {} }),
    },
  });
  const announce = () => windowRef.dispatchEvent(
    new CustomEvent("ordax-browser-host", { detail: { type: "owner-browser.available" } }));
  return { windowRef, children, posted, announce, root: { querySelector: () => dock } };
}

test("the host's announcement adds one button that opens the browser", () => {
  const { windowRef, children, posted, announce, root } = fixture(true);
  mountOwnerBrowserShortcut(windowRef, root);
  assert.equal(children.length, 0);
  announce();
  announce();
  assert.equal(children.length, 1);
  children[0].dispatchEvent(new Event("click"));
  assert.deepEqual(posted, [{ type: "owner-browser.open" }]);
});

test("without the Native bridge there is no dead button", () => {
  const { windowRef, children, announce, root } = fixture(false);
  mountOwnerBrowserShortcut(windowRef, root);
  announce();
  assert.equal(children.length, 0);
});
