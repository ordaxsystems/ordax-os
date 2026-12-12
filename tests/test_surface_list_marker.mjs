import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// List marker rule (system/surface/README.md): a ul/ol whose marker is
// removed (list-style: none, a sheet-wide ul reset, or the Tailwind
// preflight) keeps its list semantics with role="list" — Safari/VoiceOver
// drops the list role otherwise. A prose list that keeps its marker
// reserves the marker room on the inline-start side, never padding-left,
// so the marker is not clipped in RTL. A markerless step list names its
// current step with aria-current="step".

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const count = (text, needle) => text.split(needle).length - 1;

const MARKERLESS_SITES = [
  ["system/surface/ui/first-run.mjs", 'list.setAttribute("role", "list")', 1],
  ["system/surface/ui/surface.mjs", 'content.setAttribute("role", "list")', 1],
  ["system/surface/ui/native-store-catalog-preview.mjs", 'list.setAttribute("role", "list")', 1],
  ["system/surface/ui/journeys/view.mjs", 'role="list"', 4],
  ["system/surface/workspace/components/central/space-profile-apps.tsx", 'role="list"', 1],
  ["system/surface/workspace/components/store/catalog-summary.tsx", 'role="list"', 1],
  ["system/surface/workspace/components/intelligence/surface.tsx", 'role="list"', 1],
  ["system/surface/workspace/components/intelligence/results.tsx", 'role="list"', 4],
  ["system/surface/workspace/components/store/presentation/app.js", 'role="list"', 5],
];

test("markerless lists keep list semantics with role=list", () => {
  for (const [path, needle, expected] of MARKERLESS_SITES) {
    assert.equal(count(read(path), needle), expected, `${path}: ${needle}`);
  }
});

test("prose lists reserve marker room on the inline-start side", () => {
  const meridian = read("system/surface/workspace/components/central/meridian.css");
  assert.match(meridian, /\.meridian-profile-catalog ul \{padding-inline-start:20px;list-style:disc;\}/);
  assert.match(meridian, /\.meridian-integration-note ul \{list-style:disc;padding-bottom:14px;padding-inline-start:18px;\}/);
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /\.bullet-list\{[^}]*list-style:disc;[^}]*padding-inline-start:18px;/s);
  const workspace = read("system/surface/workspace/styles.css");
  for (const rule of [".oi-ingredients", ".oi-steps", ".oi-list"]) {
    const start = workspace.indexOf(`${rule}{`);
    assert.ok(start >= 0, rule);
    const body = workspace.slice(start, workspace.indexOf("}", start));
    assert.match(body, /padding-inline-start:/, rule);
    assert.doesNotMatch(body, /padding-left:/, rule);
  }
});

test("markerless step lists name the current step", () => {
  assert.match(read("system/surface/workspace/components/intelligence/surface.tsx"), /aria-current=\{k === idx \? 'step'/);
  assert.match(read("system/surface/workspace/components/intelligence/results.tsx"), /aria-current=\{current \? 'step'/);
  assert.match(read("system/surface/workspace/components/store/presentation/app.js"), /aria-current="step"/);
});

test("prose lists keep their native marker and semantics", () => {
  // No role="list" is needed where the marker stays: profile catalog,
  // integration note, store bullet list and the oi prose lists.
  assert.doesNotMatch(read("system/surface/workspace/components/central/profile-catalog.tsx"), /role="list"/);
  assert.doesNotMatch(read("system/surface/workspace/components/central/integration-note.tsx"), /role="list"/);
  assert.equal(count(read("system/surface/workspace/components/store/presentation/app.js"), 'class="bullet-list"'), 1);
});
