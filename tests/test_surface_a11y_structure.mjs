import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFile(resolve(ROOT, path), "utf8");

// Placeholder is not an accessible name: memory review fields must carry
// the catalogued copy as aria-label as well.
const memory = await read("system/surface/ui/memory-review-controls.mjs");
assert.ok(memory.includes('search.setAttribute("aria-label", copy.searchPlaceholder)'));
assert.ok(memory.includes('createInput.setAttribute("aria-label", copy.addPlaceholder)'));

// aria-label on a generic element is ignored; named indicators need a role.
const sidebar = await read("system/surface/ui/sidebar-account.mjs");
assert.ok(/storage-track[^>]*role="img"[^>]*aria-label=/.test(sidebar));
const primitives = await read(
  "system/surface/workspace/components/central/primitives.tsx",
);
assert.ok(primitives.includes('className="avatar" role="img" aria-label={isolateDisplayText(displayName)}'));

// Tabs must be the complete APG pattern, not role="tab" alone.
const results = await read(
  "system/surface/workspace/components/intelligence/results.tsx",
);
for (const marker of [
  "aria-controls={panelId}",
  "tabIndex={index === selectedIndex ? 0 : -1}",
  "'ArrowRight'",
  "'ArrowLeft'",
  "'Home'",
  "'End'",
  'role="tabpanel"',
  "aria-labelledby={tabId(selectedIndex)}",
  // Modal lightbox: Tab stays inside, focus returns to the opener.
  "zoomOpener.current?.focus()",
  "e.key === 'Tab'",
]) {
  assert.ok(results.includes(marker), `missing a11y marker: ${marker}`);
}
assert.equal(results.includes("onClick={() => setZoom(null)}"), false);
// Interactive children inside role="img" become presentational.
assert.equal(results.includes('className="oi-bars" role="img"'), false);
assert.ok(results.includes('className="oi-bars" role="group"'));

// Web window move must be keyboard-reachable like the Native titlebar.
const webWindow = await read("system/surface/workspace/components/web/window.tsx");
assert.ok(webWindow.includes('className="web-window-titlebar" tabIndex={0}'));
assert.ok(webWindow.includes("e.altKey"));
assert.ok(webWindow.includes("t('surface.window.move', { app: appName })"));
const styles = await read("system/surface/workspace/styles.css");
assert.ok(styles.includes(".web-window-titlebar:focus-visible"));

console.log("SURFACE_A11Y_STRUCTURE=PASS");
