import assert from "node:assert/strict";
import test from "node:test";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(resolve(root, path), "utf8");

// Text decoration had no owner: text-decoration-skip-ink, thickness and
// color were declared nowhere, ::spelling-error/::grammar-error nowhere,
// and inline text links were signalled by accent color alone (store
// .text-link, never underlined) or only on hover (store details/back,
// first-run quiet action — hover is unavailable on touch). One policy in
// the token owners, rest underline on the inline link classes.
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

const QUALITY =
  /text-underline-offset\s*:\s*0\.18em;[^}]*text-decoration-thickness\s*:\s*max\(1px,\s*0\.07em\);[^}]*text-decoration-skip-ink\s*:\s*auto;/s;

test("token owners declare underline quality and themed error wavy", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, new RegExp(`(^|\\n)a\\s*\\{[^}]*${QUALITY.source}`));
  assert.match(tokens, /::spelling-error,\s*::grammar-error\s*\{[^}]*text-decoration:\s*underline wavy var\(--ordax-danger/s);
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, new RegExp(`\\[data-meridian\\] a\\s*\\{[^}]*${QUALITY.source}`));
  assert.match(meridian, /\[data-meridian\] ::spelling-error,\s*\[data-meridian\] ::grammar-error\s*\{[^}]*underline wavy var\(--md-danger\)/s);
});

test("standalone store owner declares the same policy", () => {
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /(^|\n)a\{[^}]*text-underline-offset:0\.18em;[^}]*text-decoration-thickness:max\(1px,0\.07em\);[^}]*text-decoration-skip-ink:auto/s);
  assert.match(store, /::spelling-error,::grammar-error\{[^}]*text-decoration:underline wavy var\(--md-danger\)/s);
});

test("inline text links are underlined at rest, not color/hover only", () => {
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /\.text-link\{[^}]*text-decoration:underline;/s);
  const uiStore = read("system/surface/ui/store.css");
  assert.match(uiStore, /\.ordax-store-details-link,\s*\.ordax-store-back\s*\{[^}]*text-decoration:\s*underline;/s);
  assert.doesNotMatch(uiStore, /\.ordax-store-(details-link|back):hover\s*\{[^}]*text-decoration/s);
  const firstRun = read("system/surface/ui/first-run.css");
  assert.match(firstRun, /\.ordax-first-run-account-link\s*\{[^}]*text-decoration:underline;/s);
  assert.match(firstRun, /\.ordax-first-run-action\.ordax-first-run-action-quiet\s*\{[^}]*text-decoration:underline;/s);
  assert.match(firstRun, /\.ordax-first-run-action-quiet:disabled\s*\{[^}]*text-decoration:none;/s);
});

test("no visited differentiation; struck-through only for a completed owner note", () => {
  const all = sheets();
  assert.ok(all.length > 20, `expected the Surface sheets, got ${all.length}`);
  let underlines = 0;
  for (const sheet of all) {
    const css = read(sheet).replace(/\/\*[\s\S]*?\*\//g, "");
    assert.doesNotMatch(css, /:visited/, `${sheet} differentiates visited links`);
    // The one struck-through state in the current Surface is a completed
    // owner note title (data-done) — the conventional done affordance,
    // preserved; every other sheet/state stays unstruck.
    const withoutDoneNote = css.replace(
      /\.ordax-owner-notes-item-title\[data-done="true"\]\s*\{[^}]*\}/,
      "",
    );
    assert.doesNotMatch(withoutDoneNote, /line-through/, `${sheet} strikes through a state`);
    for (const match of css.matchAll(/text-decoration\s*:\s*([^;}]+)/g)) {
      assert.match(
        match[1].trim(),
        /^(none|line-through|underline( wavy var\(--[\w-]+(, #[0-9a-f]+)?\))?)$/,
        `${sheet} declares unexpected decoration: ${match[0]}`,
      );
      if (match[1].includes("underline")) underlines += 1;
    }
  }
  assert.ok(underlines >= 10, `expected rest underlines, got ${underlines}`);
});
