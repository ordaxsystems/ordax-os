import assert from "node:assert/strict";
import test from "node:test";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(resolve(root, path), "utf8");

// The embedded Inter subset ships no liga/clig/dlig, but its calt feature
// (on by default) merges typed sequences such as "->", "=>", "-->" and
// "<=>" into single arrow glyphs, and host fallback families add their own
// common ligatures. In an OS shell the text on screen must read literally:
// a revealed password, SSID, capability id or diagnostic string must show
// exactly the characters it contains. One policy, declared by the token
// owners, disables optional ligatures everywhere; required shaping
// (rlig/ccmp, Arabic joining, combining-mark attachment) is untouched.
const POLICY = /font-variant-ligatures\s*:\s*none\s*;/;

test("token owner disables optional ligatures for the document and form controls", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /html\s*\{[^}]*font-variant-ligatures\s*:\s*none\s*;/s);
  assert.match(
    tokens,
    /input[^{]*textarea[^{]*select[^{]*button[^{]*\{[^}]*font-variant-ligatures\s*:\s*none\s*;/s,
  );
});

test("meridian and standalone store owners declare the same policy", () => {
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\]\s*\{[^}]*font-variant-ligatures\s*:\s*none\s*;/s);
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /body\s*\{[^}]*font-variant-ligatures\s*:\s*none\s*;/s);
  assert.match(
    store,
    /button[^{]*input[^{]*select[^{]*textarea[^{]*\{[^}]*font-variant-ligatures\s*:\s*none\s*;/s,
  );
});

test("no Surface sheet re-enables ligatures or contextual alternates", () => {
  const sheets = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(root, dir), { withFileTypes: true })) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) walk(path);
      else if (extname(entry.name) === ".css") sheets.push(path);
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  assert.ok(sheets.length > 20, `expected the Surface sheets, got ${sheets.length}`);
  for (const sheet of sheets) {
    const css = read(sheet);
    for (const match of css.matchAll(/font-variant-ligatures\s*:\s*([^;}]+)/g)) {
      assert.equal(match[1].trim(), "none", `${sheet} re-enables ligatures: ${match[0]}`);
    }
    assert.doesNotMatch(
      css,
      /font-feature-settings\s*:[^;}]*"(liga|clig|dlig|hlig|calt)"\s*(on|1)/,
      `${sheet} enables a ligature feature`,
    );
    assert.doesNotMatch(css, /[\uFB00-\uFB06]/, `${sheet} bakes a ligature codepoint`);
  }
});

test("ligature policy is documented and the embedded font stays the Inter owner", () => {
  const readme = read("system/surface/README.md");
  assert.match(readme, /## Ligatures rule/);
  assert.match(readme, /font-variant-ligatures: none/);
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /@font-face\s*\{[^}]*font-family:\s*"Inter"/s);
  assert.ok(POLICY.test(tokens));
});
