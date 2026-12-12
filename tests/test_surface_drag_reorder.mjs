import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

// No reachable list in the Surface is drag-reorderable (no draggable /
// dragstart / drop targets in ui+workspace). The only drags are window
// move/resize, Native and Web. Both must cancel honestly: a cancelled
// gesture restores the origin, a second pointer cannot steal the drag,
// and a focus click with jitter does not move the window.
const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

test("Web window drag reverts on pointercancel and guards pointer identity", async () => {
  const web = await read("system/surface/workspace/components/web/window.tsx");
  assert.match(web, /if \(drag\.current\) return;/, "second pointer must not steal the drag");
  assert.match(web, /data\.pointerId !== e\.pointerId/, "end must ignore other pointers");
  assert.match(web, /e\.type === 'pointercancel' && data\.moved/, "cancel must revert live geometry");
  assert.match(
    web,
    /dispatch\(\{ type: 'geometry', appId: win\.appId, x: data\.x, y: data\.y, width: data\.width, height: data\.height \}\)/,
    "revert must restore the drag origin",
  );
  assert.match(web, /Math\.abs\(e\.clientX - data\.startX\) \+ Math\.abs\(e\.clientY - data\.startY\) < 3/,
    "focus-click jitter must stay under the Native 3px threshold");
});

test("Native window drag guards second pointer and Escape cancels", async () => {
  const native = await read("system/surface/ui/surface.mjs");
  assert.match(native, /const onPointerDown = \(event\) => \{\n    \/\/ A second pointer[^\n]*\n    if \(dragSession\) return;/);
  assert.match(native, /if \(dragSession && event\.key === "Escape"\)/);
  // Existing honest paths stay: cancel reverts via render, up commits move.
  assert.match(native, /const onPointerCancel = \(event\) => finishPointerDrag\(event, false\);/);
  assert.match(native, /dispatch\(\{ type: "window\.move", windowId: current\.windowId/);
});

test("no drag-reorder surface exists to lose order", async () => {
  const { readdir } = await import("node:fs/promises");
  const roots = ["system/surface/ui", "system/surface/workspace"];
  const offenders = [];
  async function walk(dir) {
    for (const entry of await readdir(new URL(`../${dir}`, import.meta.url), { withFileTypes: true })) {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) await walk(path);
      else if (/\.(mjs|tsx|ts)$/.test(entry.name)) {
        const source = await read(path);
        if (/draggable|onDragStart|onDragOver|onDrop/.test(source)) offenders.push(path);
      }
    }
  }
  for (const root of roots) await walk(root);
  assert.deepEqual(offenders, [], "new drag-reorder must arrive with persistence + keyboard path");
});
