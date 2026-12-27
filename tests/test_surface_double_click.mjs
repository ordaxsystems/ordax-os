import test from "node:test";
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import { join } from "node:path";
import { createTitlebarDoubleClickGuard } from "../system/services/surface/titlebar-double-click.mjs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

test("two unmoved primary presses on the same window maximize", () => {
  const guard = createTitlebarDoubleClickGuard();
  guard.recordPress("files", false);
  guard.recordPress("files", false);
  assert.equal(guard.accepts("files", 0), true);
});

test("a dragged press vetoes the double-click in either position", () => {
  const dragFirst = createTitlebarDoubleClickGuard();
  dragFirst.recordPress("files", true);
  dragFirst.recordPress("files", false);
  assert.equal(dragFirst.accepts("files", 0), false);

  const dragSecond = createTitlebarDoubleClickGuard();
  dragSecond.recordPress("files", false);
  dragSecond.recordPress("files", true);
  assert.equal(dragSecond.accepts("files", 0), false);

  // A later genuine double-click is not vetoed by the older drag.
  dragFirst.recordPress("files", false);
  assert.equal(dragFirst.accepts("files", 0), true);
});

test("only the primary button maximizes, and only on the pressed window", () => {
  const guard = createTitlebarDoubleClickGuard();
  guard.recordPress("files", false);
  guard.recordPress("files", false);
  assert.equal(guard.accepts("files", 2), false);
  assert.equal(guard.accepts("files", 1), false);
  assert.equal(guard.accepts("store", 0), false);
});

test("inventory: two window double-click owners plus the keyboard fallback, both guarded, titlebars unselectable", async () => {
  const owners = [];
  async function walk(dir) {
    for (const entry of await readdir(join(root, dir), { withFileTypes: true })) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) await walk(path);
      else if (/\.(mjs|tsx)$/.test(entry.name)) {
        const text = await readFile(join(root, path), "utf8");
        if (/dblclick|onDoubleClick/.test(text)) owners.push(path.replaceAll("\\", "/"));
      }
    }
  }
  await walk("system/surface/ui");
  await walk("system/surface/workspace");
  // osk.mjs: opens the on-screen keyboard for a notebook without a working one.
  const oskIndex = owners.indexOf("system/surface/ui/osk.mjs");
  assert.notEqual(oskIndex, -1);
  owners.splice(oskIndex, 1);
  assert.deepEqual(owners.sort(), [
    "system/surface/ui/surface.mjs",
    "system/surface/workspace/components/web/window.tsx",
  ]);

  const native = await readFile(join(root, owners[0]), "utf8");
  assert.match(native, /titlebarDoubleClick\.recordPress\(current\.windowId, current\.moved\)/);
  assert.match(native, /titlebarDoubleClick\.accepts\(windowNode\.dataset\.windowId, event\.button\)/);
  const web = await readFile(join(root, owners[1]), "utf8");
  assert.match(web, /recordPress\(win\.appId, data\.moved\)/);
  assert.match(web, /accepts\(win\.appId, e\.button\)/);

  const nativeCss = await readFile(join(root, "system/surface/ui/surface.css"), "utf8");
  assert.match(nativeCss, /\.ordax-window-titlebar \{[^}]*user-select: none;/);
  const webCss = await readFile(join(root, "system/surface/workspace/styles.css"), "utf8");
  assert.match(webCss, /\.web-window-titlebar\{[^}]*user-select:none\}/);
});
