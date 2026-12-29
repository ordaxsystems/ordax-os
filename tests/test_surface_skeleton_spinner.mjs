import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "system", "surface");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");

test("store skeleton announces once and placeholders are decorative", () => {
  const app = read("workspace/components/store/presentation/app.js");
  assert.match(app, /class="app-grid" aria-busy="true"/);
  assert.match(app, /class="sr-only" role="status">Carregando catálogo…/);
  assert.match(app, /class="skeleton" aria-hidden="true"/);
  assert.match(app, /class="loading-heading" aria-hidden="true"/);
});

test("skeleton is visible, pulses, and reduced motion stops it", () => {
  const css = read("workspace/components/store/presentation/styles.css");
  const skeleton = css.match(/\.skeleton\{([^}]*)\}/)[1];
  assert.match(skeleton, /border:1px solid var\(--md-border\)/);
  assert.match(skeleton, /animation:skeleton-pulse/);
  assert.match(css, /@keyframes skeleton-pulse/);
  assert.match(css, /prefers-reduced-motion:reduce\)\{\s*\*\{[^}]*animation:none!important/);
});

test("home loading rows are not individual live regions", () => {
  const home = read("ui/home-concept.mjs");
  assert.doesNotMatch(home, /data-home-status-value[^>]*aria-live/);
  // The connection summary remains the single live announcement.
  assert.match(home, /data-home-status-connection[^>]*aria-live="polite"/);
});

test("loading regions carry aria-busy and a status name; spinner class is mounted", () => {
  const switcher = read("ui/space-switcher-controls.mjs");
  assert.match(switcher, /list\.setAttribute\("aria-busy", "true"\)/);
  assert.match(switcher, /loadingNote\.setAttribute\("role", "status"\)/);
  const account = read("ui/account-overview-controls.mjs");
  assert.match(account, /if \(loading\) status\.setAttribute\("aria-busy", "true"\)/);
  assert.match(read("ui/page-kit.mjs"), /copy\.setAttribute\("aria-live", "polite"\)/);
  const members = read("workspace/components/central/space-members-panel.tsx");
  assert.match(members, /aria-busy=\{loadingMore( \|\| undefined)?\}/);
  assert.match(members, /<span role="status">\{t\('web\.spaces\.members\.capabilityLoading'\)\}/);
  const results = read("workspace/components/intelligence/results.tsx");
  assert.doesNotMatch(results, /oi-spin/);
  assert.equal((results.match(/Loader2 className="animate-spin" aria-hidden="true"/g) || []).length, 2);
});
