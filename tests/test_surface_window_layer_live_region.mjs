import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const read = (path) => readFile(new URL(path, import.meta.url), "utf8");

// The window layer hosts whole app windows. As a live region it announced
// every window addition and text mutation inside any app (opening a window,
// locale switches, list re-renders) to screen readers. Announcements stay
// in dedicated regions: focus moves to the window titlebar on open/restore,
// controls own their feedback regions, and the connectivity/capability
// status badges announce their own changes.
test("window layer is not a live region", async () => {
  const shell = await read("../system/surface/ui/desktop-shell.mjs");
  const layer = shell.match(/<div class="ordax-window-layer"[^>]*>/);
  assert.ok(layer, "window layer markup exists");
  assert.doesNotMatch(layer[0], /aria-live|role="(?:status|alert|log)"/);
});

test("status badges announce their own changes", async () => {
  const surface = await read("../system/surface/ui/surface.mjs");
  const badges = surface.match(/badge\.setAttribute\("aria-live", "polite"\);/g) ?? [];
  assert.equal(badges.length, 2, "connectivity and capability badges");
});

test("dedicated feedback region remains the announcement path", async () => {
  const feedback = await read("../system/surface/ui/surface-feedback.mjs");
  assert.match(feedback, /setAttribute\("aria-live", tone === "attention" \? "assertive" : "polite"\)/);
});
