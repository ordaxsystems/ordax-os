import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

import {
  captureScrollPosition,
  restoreScrollPosition,
  scrollRestoreDecision,
} from "../system/surface/ui/scroll-restore.mjs";

const list = { view: "discover", detailId: null };
const detail = { view: "discover", detailId: "app-40" };
const deep = { scrollTop: 2000, scrollLeft: 0 };

test("same place repaint restores the deliberate scroll position", () => {
  assert.deepEqual(scrollRestoreDecision(list, list, deep, null),
    { action: "restore", position: deep });
  assert.deepEqual(scrollRestoreDecision(detail, detail, deep, null),
    { action: "restore", position: deep });
});

test("opening a detail saves the list position; returning restores it", () => {
  assert.deepEqual(scrollRestoreDecision(list, detail, deep, null),
    { action: "save-list", position: deep });
  // The browser clamps the short detail toward the top, so the captured
  // position on return is near zero; the saved list position must win or
  // the refocused card sits off-screen.
  assert.deepEqual(
    scrollRestoreDecision(detail, list, { scrollTop: 0, scrollLeft: 0 }, deep),
    { action: "restore-list", position: deep });
  assert.deepEqual(scrollRestoreDecision(detail, list, deep, null),
    { action: "leave", position: null });
});

test("first paint and view arrival are left to the navigation owner", () => {
  assert.deepEqual(scrollRestoreDecision(null, list, deep, null),
    { action: "leave", position: null });
  assert.deepEqual(
    scrollRestoreDecision(list, { view: "installed", detailId: null }, deep, deep),
    { action: "leave", position: null });
});

test("capture/restore round-trips and fails closed without an element", () => {
  const element = { scrollTop: 640, scrollLeft: 12 };
  assert.deepEqual(captureScrollPosition(element), { scrollTop: 640, scrollLeft: 12 });
  assert.equal(restoreScrollPosition(element, { scrollTop: 0, scrollLeft: 0 }), true);
  assert.equal(element.scrollTop, 0);
  assert.equal(captureScrollPosition(null), null);
  assert.equal(restoreScrollPosition(null, deep), false);
  assert.deepEqual(captureScrollPosition({ scrollTop: Number.NaN, scrollLeft: "x" }),
    { scrollTop: 0, scrollLeft: 0 });
});

test("native Store wires the scroll-restore owner around its repaint", async () => {
  const source = await readFile(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url), "utf8");
  assert.match(source, /scrollRestoreDecision\(/);
  assert.match(source, /captureScrollPosition\(windowBody\)/);
  assert.match(source, /restoreScrollPosition\(windowBody, scrollDecision\.position\)/);
  assert.match(source, /savedListScroll = scrollDecision\.position/);
  // Returning refocuses the card without scrolling: only correct because
  // the saved list position was restored first.
  assert.match(source, /focusStoreCatalogReturn/);
});
