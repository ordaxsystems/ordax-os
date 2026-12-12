import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  applyScalePreferences,
  resolveScalePreferences,
} from "../system/services/preferences/scale.mjs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

test("scale owner projects saved text/display scale and falls back on invalid", () => {
  const attributes = new Map();
  const element = { setAttribute: (name, value) => attributes.set(name, value) };
  const applied = applyScalePreferences(element, {
    "accessibility.text-scale": "extra-large",
    "display.scale": "large",
  });
  assert.deepEqual(applied, { textScale: "extra-large", displayScale: "large" });
  assert.equal(attributes.get("data-ordax-text-scale"), "extra-large");
  assert.equal(attributes.get("data-ordax-display-scale"), "large");
  assert.deepEqual(
    resolveScalePreferences({ "accessibility.text-scale": "huge", "display.scale": 2 }),
    { textScale: "standard", displayScale: "automatic" },
  );
  assert.deepEqual(resolveScalePreferences(null), {
    textScale: "standard",
    displayScale: "automatic",
  });
});

test("compositions apply saved scale before the workspace mounts", () => {
  const web = read("system/composition/web/main.tsx");
  assert.match(web, /applyScalePreferences\(document\.documentElement, preferences\.getSnapshot\(\)\)/);
  assert.ok(
    web.indexOf("applyScalePreferences(document.documentElement") <
      web.indexOf("createRoot(compositionRoot)"),
    "web scale applies before the React root renders",
  );
  const native = read("system/composition/native/main.mjs");
  assert.match(native, /applyScalePreferences\(document\.documentElement, regionalRecovery\.snapshot\)/);
  assert.ok(
    native.indexOf("applyScalePreferences(document.documentElement") <
      native.indexOf("mountSurface("),
    "native scale applies before the Surface mount",
  );
});

test("surfaces outside the zoomed canvas follow the display scale", () => {
  const tokens = read("system/surface/ui/tokens.css");
  for (const selector of [
    ".ordax-boot-screen-card",
    "body > [data-sonner-toaster]",
    'body > [role="dialog"]',
  ]) {
    assert.ok(tokens.includes(selector), `${selector} joins the display-scale rule`);
  }
  assert.match(tokens, /body > \[role="dialog"\] \{[^}]*zoom: var\(--ordax-display-scale-factor\)/);
  assert.match(
    tokens,
    /body > \[role="dialog"\] \{[^}]*width: calc\(100vw \/ var\(--ordax-display-scale-factor\)\)/,
    "zoomed dialog width is compensated so it still fits the viewport",
  );
  // The shell and provider project through the same owner, not ad-hoc attrs.
  assert.match(read("system/surface/ui/surface.mjs"), /applyScalePreferences\(documentElement, state\.preferences\)/);
  assert.match(
    read("system/surface/workspace/components/central/preferences-context.tsx"),
    /applyScalePreferences\(root, snapshot\)/,
  );
});
