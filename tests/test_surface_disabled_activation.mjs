import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

const read = (path) => readFile(new URL(path, import.meta.url), "utf8");

// A disabled button must be inert however activation arrives. Native
// click/Enter/Space are suppressed by the browser, but delegated handlers
// also receive synthetic clicks (keyboard shortcuts calling .click(),
// assistive-tech dispatch, a button disabled between keydown and keyup),
// and dispatchEvent bypasses the native disabled suppression entirely.
// The handler that rendered `disabled` is the root guard.
test("disabled Store and Space-switcher buttons cannot be activated via delegation", async () => {
  const store = await read("../system/surface/ui/store-overview-controls.mjs");
  const onClick = store.slice(store.indexOf("const onClick = (event) => {"));
  const guard = onClick.indexOf('event.target.closest?.("button")?.disabled');
  assert.ok(guard !== -1, "store onClick must refuse disabled buttons");
  assert.ok(
    guard < onClick.indexOf("activation.publish"),
    "disabled guard runs before any activation",
  );
  assert.ok(
    guard < onClick.indexOf("requestLifecycle"),
    "disabled guard runs before any lifecycle request",
  );
  // The destructive remove confirmation must itself render disabled while
  // another request is in flight, like every other operation button.
  assert.match(store, /confirmButton\.disabled = pendingRequest !== null \|\| localPending;/);

  const switcher = await read("../system/surface/ui/space-switcher-controls.mjs");
  assert.match(
    switcher,
    /if \(!action \|\| action\.disabled \|\| !control\.contains\(action\)/,
    "space switcher selection must refuse disabled options",
  );
});
