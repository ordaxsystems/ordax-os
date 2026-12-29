import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { button, glyph, iconButton, tag } from "../system/surface/ui/meridian/primitives.mjs";
import { icon } from "../system/surface/ui/meridian/icons.mjs";
import { sidebarAccountMarkup } from "../system/surface/ui/sidebar-account.mjs";

// HTML sink sweep: every innerHTML/dangerouslySetInnerHTML owner in the
// Surface must be classified here. A new sink file fails this test until its
// data origin is reviewed and recorded; user/host data must never become
// markup (escape it or use textContent/DOM APIs instead).
const SINK_OWNERS = new Map([
  // Own constant SVG/icon markup only.
  ["system/surface/ui/ask-controls.mjs", "constant icon"],
  ["system/surface/ui/ring-look.mjs", "constant icon"],
  ["system/surface/ui/update-controls.mjs", "constant icon"],
  ["system/surface/ui/power-controls.mjs", "constant icon"],
  ["system/surface/ui/space-switcher-controls.mjs", "constant icon"],
  ["system/surface/ui/desktop-shell.mjs", "catalog labels and constant icons"],
  ["system/surface/ui/first-run.mjs", "icon() lookup with fallback"],
  ["system/surface/ui/sidebar-account.mjs", "constant icon; view fields escaped"],
  ["system/surface/ui/surface.mjs", "shell markup from catalog; glyph lookup by app id"],
  // Markup builders whose interpolated values are escaped (esc/escapeMarkup)
  // or own scenario/example definitions.
  ["system/surface/ui/journeys/settings-mount.mjs", "escaped journey markup"],
  ["system/surface/ui/spaces/presentation/mount.mjs", "escaped example markup"],
  // Own bundled asset text (template.html), never host/user data.
  ["system/surface/ui/store-experience.mjs", "bundled template asset"],
  // Demo presentation; item fields escaped at interpolation.
  ["system/surface/workspace/components/store/presentation/app.js", "escaped demo catalog"],
  // Glyph/brand/account markup from own owners; account fields escaped.
  ["system/surface/workspace/components/central/desktop.tsx", "glyph lookup by app id"],
  ["system/surface/workspace/components/central/meridian-navigation.tsx", "brand/account markup, fields escaped"],
  ["system/surface/workspace/components/central/primitives.tsx", "account markup, fields escaped"],
]);

const SINK_PATTERN = /innerHTML|insertAdjacentHTML|document\.write|dangerouslySetInnerHTML|outerHTML\s*=|createContextualFragment/;
const FORBIDDEN_PATTERN = /insertAdjacentHTML|document\.write|createContextualFragment/;

async function* sourceFiles(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    if (entry.name === "node_modules") continue;
    const full = path.join(directory, entry.name);
    if (entry.isDirectory()) yield* sourceFiles(full);
    else if (/\.(mjs|js|tsx|ts|jsx)$/.test(entry.name)) yield full;
  }
}

test("every HTML sink owner is classified and no forbidden sink exists", async () => {
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
  const found = new Map();
  for (const area of ["system/surface/ui", "system/surface/workspace"]) {
    for await (const file of sourceFiles(path.join(root, area))) {
      const source = await readFile(file, "utf8");
      assert.doesNotMatch(source, FORBIDDEN_PATTERN, `${file} uses a forbidden HTML sink`);
      if (SINK_PATTERN.test(source)) {
        found.set(path.relative(root, file).split(path.sep).join("/"), true);
      }
    }
  }
  for (const file of found.keys()) {
    assert.ok(SINK_OWNERS.has(file), `${file} has an unclassified HTML sink; review its data origin and record it here`);
  }
  for (const file of SINK_OWNERS.keys()) {
    assert.ok(found.has(file), `${file} no longer has a sink; remove its stale classification`);
  }
});

test("markup builders never let a hostile value break out of its attribute", () => {
  const hostile = 'x"><img src=x onerror=alert(1)>';
  const outputs = [
    glyph("star", hostile),
    tag("ok", hostile),
    button("ok", "act", "", hostile),
    iconButton("ok", "act", "star", hostile),
    icon("star", hostile),
    sidebarAccountMarkup({
      displayName: hostile,
      initials: "<b>",
      connected: true,
      status: hostile,
      openLabel: hostile,
      storageLabel: hostile,
      storageShort: hostile,
      notificationsLabel: hostile,
      notificationsUnavailable: hostile,
    }),
  ];
  for (const html of outputs) {
    assert.ok(!html.includes("<img"), `hostile value became markup: ${html}`);
    assert.ok(!html.includes('onerror=alert(1)>'), `hostile value broke out: ${html}`);
  }
  // Legitimate values render unchanged.
  assert.match(glyph("star", "sage", 22), /md-glyph--sage/);
  assert.match(icon("star", 18), /width="18" height="18"/);
  assert.match(icon("star"), /width="20" height="20"/);
});
