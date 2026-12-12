import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

// Surfaces mounted on <body>, outside the display-scaled #ordax-root canvas.
const OUTSIDE_CANVAS = [
  ["system/surface/ui/first-run.mjs", "ordax-first-run"],
  ["system/surface/ui/local-session-lock.mjs", "ordax-local-session-lock"],
  ["system/surface/ui/journeys/settings-mount.mjs", "md-dialog--journey"],
];

test("zoom is never disabled in host viewport metas", async () => {
  for (const host of [
    "system/composition/native/index.html",
    "system/composition/web/index.html",
  ]) {
    const html = await read(host);
    assert.doesNotMatch(html, /user-scalable|maximum-scale|minimum-scale/, host);
  }
});

test("body-mounted overlays follow the display-scale factor", async () => {
  const tokens = await read("system/surface/ui/tokens.css");
  const zoomSelectors = [...tokens.matchAll(/([^{}]+)\{[^{}]*zoom\s*:[^{}]*\}/g)]
    .map((match) => match[1]);
  for (const [owner, className] of OUTSIDE_CANVAS) {
    const source = await read(owner);
    assert.match(source, /body\.append\(/, `${owner} mounts on body`);
    assert.ok(
      zoomSelectors.some((selector) => selector.includes(className)),
      `${className} (${owner}) has no display-scale zoom rule`,
    );
  }
  // Compensated bounds, mirroring the canvas, so zoom cannot overflow.
  assert.match(tokens, /body > :is\(\.ordax-first-run, \.ordax-local-session-lock\) \{[^}]*width: var\(--ordax-display-scale-viewport-width\);[^}]*height: var\(--ordax-display-scale-viewport-height\);/s);
  assert.match(tokens, /body > dialog\.md-dialog--journey \{[^}]*--ordax-display-scale-viewport-width[^}]*--ordax-display-scale-viewport-height/s);
});

test("first-run viewport heights use the compensated scale variable", async () => {
  const css = await read("system/surface/ui/first-run.css");
  const raw = css.replaceAll("var(--ordax-display-scale-viewport-height, 100dvh)", "");
  assert.doesNotMatch(raw, /100dvh/, "raw 100dvh inside the scaled overlay");
});
