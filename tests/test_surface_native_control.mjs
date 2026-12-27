import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");
const tokens = read("system/surface/ui/tokens.css");
const meridian = read("system/surface/ui/meridian.tokens.css");
const store = read("system/surface/workspace/components/store/presentation/styles.css");
const firstRun = read("system/surface/ui/first-run.css");
const readme = read("system/surface/README.md");

test("each owner makes native controls inherit font, ink, and letter-spacing", () => {
  assert.match(tokens, /button, input, select, textarea \{\s*font: inherit;\s*color: inherit;\s*letter-spacing: inherit;\s*\}/);
  assert.match(meridian, /\[data-meridian\] :is\(button, input, select, textarea\) \{\s*font: inherit;\s*color: inherit;\s*letter-spacing: inherit;\s*\}/);
  assert.match(store, /button,input,select,textarea\{\s*font:inherit;\s*color:inherit;\s*letter-spacing:inherit\s*\}/);
});

test("a bare button has no UA face or border in any owner", () => {
  assert.match(tokens, /^button \{ background: transparent; border: 0; \}$/m);
  assert.match(meridian, /^:where\(\[data-meridian\] button\) \{ background: transparent; border: 0; \}$/m);
  // Never with specificity: it used to erase every screen's own button look.
  assert.doesNotMatch(meridian, /^\[data-meridian\] button \{/m);
  assert.match(store, /button\{\s*background:transparent\s*\}/);
  assert.match(store, /button\{\s*border:0\s*\}/);
});

test("textarea resize and host glyph policy live in every owner", () => {
  for (const css of [tokens, meridian, store]) {
    assert.match(css, /textarea[^{]*\{\s*resize: ?vertical;?\s*\}/);
    assert.match(css, /input\[type="search"\]::-webkit-search-cancel-button[^{]*\{\s*cursor: ?pointer;?\s*\}/);
    assert.match(css, /input::-ms-reveal[^{]*input::-ms-clear[^{]*\{\s*display: ?none;?\s*\}/);
  }
});

test("the keyboard summary replaces its hidden marker with a state chevron", () => {
  assert.match(firstRun, /ordax-first-run-keyboard-summary::-webkit-details-marker \{ display: none; \}/);
  assert.match(firstRun, /ordax-first-run-keyboard-summary::after \{[^}]*content: "\\203A";/);
  assert.match(firstRun, /ordax-first-run-keyboard\[open\] \.ordax-first-run-keyboard-summary::after \{\s*transform: rotate\(90deg\);/);
  assert.match(readme, /## Native control rule/);
});
