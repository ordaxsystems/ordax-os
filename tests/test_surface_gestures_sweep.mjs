import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Gesture sweep: every reachable drag owner must claim its gesture from the
// browser (touch-action: pinch-zoom alone, so single touch/pen drags are not
// stolen for scroll while a second finger hands pinch to the browser and
// cancels the drag through pointercancel) and must start only on the primary button (a
// right/middle click or pen barrel button never moves a window). Multi-finger
// swipe/pinch are owned by ui/touchpad-gestures.mjs (wired by the Native
// composition); long-press and stylus have no owner or copy promise, so they
// may not appear in code without an owner here.
const root = fileURLToPath(new URL("..", import.meta.url));
const read = (path) => readFileSync(join(root, path), "utf8");

function surfaceFiles(dir) {
  return readdirSync(join(root, dir), { recursive: true })
    .filter((name) => /\.(mjs|tsx|ts)$/.test(name))
    .map((name) => join(dir, name).replaceAll("\\", "/"));
}

test("native window titlebar claims the touch/pen drag gesture", () => {
  const css = read("system/surface/ui/surface.css");
  const block = css.match(/\.ordax-window-titlebar \{([^}]*)\}/)?.[1] ?? "";
  assert.match(block, /touch-action:\s*pinch-zoom;/,
    "without touch-action:pinch-zoom the browser claims touch drags for scroll, or pinch is opted out");
  // The drag handler it serves stays primary-button and pointer-identified.
  const surface = read("system/surface/ui/surface.mjs");
  assert.match(surface, /event\.button !== 0/);
  assert.match(surface, /event\.pointerId !== dragSession\.pointerId/);
});

test("web window drag claims the gesture and starts only on the primary button", () => {
  const css = read("system/surface/workspace/styles.css");
  assert.match(css, /\.web-window-titlebar\{[^}]*touch-action:pinch-zoom/);
  assert.match(css, /\.web-window-resize\{[^}]*touch-action:pinch-zoom/);
  const win = read("system/surface/workspace/components/web/window.tsx");
  const start = win.match(/function start\([^)]*\) \{([\s\S]*?)\n  \}/)?.[1] ?? "";
  assert.match(start, /e\.button !== 0/,
    "right/middle click and pen barrel button must not start a move/resize drag");
  assert.match(win, /data\.pointerId !== e\.pointerId/);
});

test("no unowned gesture promise: swipe/pinch stay with their owner, long-press/stylus absent", () => {
  const files = [
    ...surfaceFiles("system/surface/ui"),
    ...surfaceFiles("system/surface/workspace"),
  ];
  assert.ok(files.length > 100, `inventory too small: ${files.length}`);
  // The one gesture owner, plus the Web window's pointercancel comment.
  const owned = new Set([
    "system/surface/ui/touchpad-gestures.mjs",
    "system/surface/workspace/components/web/window.tsx",
  ]);
  const banned = /\b(swipe|pinch|longPress|long-press|stylus|gesture|deslize|caneta)\b/i;
  const offenders = files.filter((file) => !owned.has(file) && banned.test(read(file)));
  assert.deepEqual(offenders, [],
    "a new gesture needs a drag owner with touch-action and primary-button rules above");
  // Long-press/stylus stay absent even inside the owner, and the owner is
  // actually wired by the Native composition, not dead code.
  assert.doesNotMatch(read("system/surface/ui/touchpad-gestures.mjs"),
    /\b(longPress|long-press|stylus|deslize|caneta)\b/i);
  assert.match(read("system/composition/native/main.mjs"), /attachTouchpadGestures\(root,/);
  // Touch itself is only claimed where it is handled: dock pan and hint
  // suppression, never a silent touch-only path.
  const touchOwners = files.filter((file) => /pointerType === "touch"/.test(read(file)));
  assert.deepEqual(touchOwners, ["system/surface/ui/sidebar-hints.mjs"]);
});
