import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const main = read("system/composition/native/main.mjs");

test("the ring mounts before anything slow, and the cover waits for it", () => {
  const ring = main.indexOf('import("./owner-ask.mjs")');
  assert.ok(ring > main.indexOf("const surface = mountSurface("));
  for (const slow of ["await storeCatalogCompositionPromise", 'await import("./store-windows.mjs")', "const externalAppMounts = await"]) {
    assert.ok(ring < main.indexOf(slow), slow);
  }
  assert.equal(main.split('import("./owner-ask.mjs")').length, 2);
  assert.match(main, /reportClientDiagnostic\("owner-ask", error\)\)\.finally\(showDesktop\);\s*\} else showDesktop\(\);/);
});

test("the window starts on the ground of the page, not on white", () => {
  const host = read("system/surface/runtime/ordax_browser_host.py");
  const page = read("system/composition/native/index.html");
  const ground = host.match(/ground\.parse\("(#[0-9a-f]{6})"\)/)[1];
  assert.ok(page.includes(`<html lang="und" data-meridian style="background:${ground}`));
  assert.ok(host.indexOf("self.surface_view.set_background_color(ground)") < host.indexOf("self.surface_view.load_uri(self.start_uri)"));
});

test("the parts of the earlier look that nothing draws are gone", () => {
  const sheets = ["surface", "identity", "meridian", "space-switcher", "central"].map((name) => read(`system/surface/ui/${name}.css`)).join("\n");
  for (const name of ["ordax-brand-symbol", "ordax-brand-rule", "ordax-status-action", "ordax-update-menu", "ordax-welcome-action",
    "ordax-home-symbol", "ordax-home-continuation-empty", "ordax-brandbar", "meridian-command"]) {
    assert.doesNotMatch(sheets, new RegExp(`\\.${name}\\b`), name);
  }
  // The field always comes with the ring, which hides the old launcher bar inside it.
  assert.doesNotMatch(read("system/surface/ui/central.css"), /\.ordax-ask \.ordax-home-search/);
});
