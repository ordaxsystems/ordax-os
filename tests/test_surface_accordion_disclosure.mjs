import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

function walk(dir, out = []) {
  for (const name of readdirSync(join(root, dir))) {
    const path = join(dir, name);
    if (statSync(join(root, path)).isDirectory()) walk(path, out);
    else if (/\.(mjs|js|tsx|css|html)$/.test(name)) out.push(path);
  }
  return out;
}

test("disclosure inventory: native details exist, no accordion component", () => {
  const files = [...walk("system/surface/ui"), ...walk("system/surface/workspace")];
  const text = files.map((file) => read(file)).join("\n");
  assert.equal((text.match(/accordion/gi) ?? []).length, 0);
  assert.ok((text.match(/<details|createElement\("details"\)|node\(documentObject, "details"|el\(documentObject, "details"/g) ?? []).length >= 10);
  assert.ok((text.match(/aria-expanded/g) ?? []).length >= 20);
});

test("system technical disclosure survives repaint with its summary focus", () => {
  const source = read("system/surface/ui/system-overview-controls.mjs");
  assert.match(source, /technicalOpen: slot\.querySelector\("\.ordax-system-technical"\)\?\.open === true/);
  assert.match(source, /technical\.open = snapshot\.technicalOpen === true/);
  assert.match(source, /kind: "technical-summary"/);
  assert.match(source, /querySelectorAll\("button, summary"\)/);
});

test("expanded toggles name the dialog they control", () => {
  const power = read("system/surface/ui/power-controls.mjs");
  assert.match(power, /toggle\.setAttribute\("aria-haspopup", "dialog"\)/);
  assert.match(power, /toggle\.setAttribute\("aria-controls", "ordax-power-menu"\)/);
  assert.match(power, /overlay\.id = "ordax-power-menu"/);
  const shell = read("system/surface/workspace/components/web/shell.tsx");
  assert.equal((shell.match(/aria-haspopup="dialog"[^>]*aria-expanded|aria-expanded=\{(?:launcher|spaceMenu)\}[^>]*aria-haspopup="dialog"/g) ?? []).length, 2);
});

test("store presentation render keeps open disclosures open", () => {
  const app = read("system/surface/workspace/components/store/presentation/app.js");
  assert.match(app, /const openDetails=/);
  assert.match(app, /disclosureKey\(d,openSeen\),d\.open/);
  assert.match(app, /d\.open=true/);
});

test("summary has one owner per sheet: pointer and visible focus", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /summary \{ cursor: pointer; \}/);
  assert.match(tokens, /summary:focus-visible \{ outline: 2px solid var\(--ordax-focus\); outline-offset: 2px; \}/);
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\] summary \{ cursor: pointer; \}/);
  assert.match(meridian, /\[data-meridian\] summary:focus-visible \{ outline: 2px solid var\(--md-focus\); outline-offset: 2px; \}/);
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /summary\{cursor:pointer\}/);
  assert.match(store, /summary:focus-visible\{/);
});
