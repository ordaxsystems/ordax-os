import assert from "node:assert/strict";
import test from "node:test";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(resolve(root, path), "utf8");

// Line breaking had no owner: hyphens was declared nowhere and
// overflow-wrap:anywhere existed only as 56 per-spot opt-ins, so unbounded
// user text (a 60-char file name is ~374px at 12px, a 60-char URL ~406px
// at 13px) leaked out of any container nobody had remembered, and long
// words in narrow prose columns split silently with no hyphen. One policy
// in the token owners: anywhere document-wide (counts in min-content
// sizing, unlike break-word), prose paragraphs hyphenate with the synced
// document language, identifiers never hyphenate.
function sheets() {
  const found = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(root, dir), { withFileTypes: true })) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) walk(path);
      else if (extname(entry.name) === ".css") found.push(path);
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  return found;
}

test("token owner wraps anywhere for document and controls", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /html\s*\{[^}]*overflow-wrap\s*:\s*anywhere\s*;/s);
  assert.match(
    tokens,
    /input[^{]*textarea[^{]*select[^{]*button[^{]*\{[^}]*overflow-wrap\s*:\s*anywhere\s*;/s,
  );
});

test("prose hyphenates and identifiers never do", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /(^|\n)p\s*\{[^}]*hyphens\s*:\s*auto\s*;/s);
  assert.match(tokens, /code[^{]*pre[^{]*kbd[^{]*samp[^{]*\{[^}]*hyphens\s*:\s*manual\s*;/s);
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\] p\s*\{[^}]*hyphens\s*:\s*auto\s*;/s);
  assert.match(meridian, /\[data-meridian\] :is\(code, pre, kbd, samp\)\s*\{[^}]*hyphens\s*:\s*manual\s*;/s);
});

test("meridian and standalone store owners declare the same policy", () => {
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\][^{]*\{[^}]*overflow-wrap\s*:\s*anywhere\s*;/s);
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /body\s*\{[^}]*overflow-wrap\s*:\s*anywhere/s);
  assert.match(store, /(^|\n)p\s*\{[^}]*hyphens\s*:\s*auto/s);
  assert.match(store, /code,pre,kbd,samp\s*\{[^}]*hyphens\s*:\s*manual/s);
  assert.match(
    store,
    /button,input,select,textarea\s*\{[^}]*overflow-wrap\s*:\s*anywhere/s,
  );
});

test("no Surface sheet weakens wrapping or hyphenates outside prose", () => {
  const all = sheets();
  assert.ok(all.length > 20, `expected the Surface sheets, got ${all.length}`);
  let anywhere = 0;
  for (const sheet of all) {
    const css = read(sheet).replace(/\/\*[\s\S]*?\*\//g, "");
    assert.doesNotMatch(css, /word-break\s*:/, `${sheet} declares word-break`);
    for (const match of css.matchAll(/overflow-wrap\s*:\s*([^;}]+)/g)) {
      assert.equal(match[1].trim(), "anywhere", `${sheet} weakens overflow-wrap: ${match[0]}`);
      anywhere += 1;
    }
    for (const match of css.matchAll(/hyphens\s*:\s*([^;}]+)/g)) {
      assert.ok(
        ["auto", "manual"].includes(match[1].trim()),
        `${sheet} declares unexpected hyphens: ${match[0]}`,
      );
    }
  }
  assert.ok(anywhere >= 56, `expected the per-spot anywhere declarations, got ${anywhere}`);
});
