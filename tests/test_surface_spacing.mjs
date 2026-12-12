import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (rel) => readFileSync(join(root, rel), "utf8");

// One spacing owner per sheet: prose elements carry no UA margin, so rhythm
// is owned by the container (gap/padding) or an explicit class margin. The
// host stylesheet must never double a gap, collapse margin through a
// parent, or indent dd/ul/figure by its own 40px.
const PROSE = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "dl", "dd", "figure", "blockquote"];

test("spacing owners zero prose margin in all three sheets", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /h1, h2, h3, h4, h5, h6, p, ul, ol, dl, dd, figure, blockquote \{\n  margin: 0;\n\}/);
  assert.match(tokens, /ul, ol \{\n  padding-inline-start: 0;\n\}/);
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\] :is\(h1,h2,h3,h4,h5,h6,p,ul,ol,dl,dd,figure,blockquote\)\{margin:0;\}/);
  assert.match(meridian, /\[data-meridian\] :is\(ul,ol\)\{padding-inline-start:0;\}/);
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /h1,h2,h3,h4,h5,h6,p,ul,ol,dl,dd,figure,blockquote\{\n  margin:0\n\}/);
  assert.match(store, /ul,ol\{\n  padding-inline-start:0\n\}/);
  for (const tag of PROSE) assert.ok(tokens.includes(tag), tag);
});

function cssFiles(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) out.push(...cssFiles(p));
    else if (name.endsWith(".css")) out.push(p);
  }
  return out;
}

test("spacing inventory: gap owns rhythm, negative margins stay rare", () => {
  const files = cssFiles(join(root, "system/surface/ui"))
    .concat(cssFiles(join(root, "system/surface/workspace")));
  assert.ok(files.length >= 32, `css files ${files.length}`);
  let margin = 0, padding = 0, gap = 0, negative = 0;
  for (const f of files) {
    const s = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    for (const m of s.matchAll(/(margin(?:-[a-z-]+)?|padding(?:-[a-z-]+)?|gap)\s*:\s*([^;}]+)/g)) {
      if (m[1].startsWith("margin")) { margin++; if (/(^|\s)-/.test(m[2])) negative++; }
      else if (m[1].startsWith("padding")) padding++;
      else gap++;
    }
  }
  // Floors, not exact pins: the queue adds declarations as it composes.
  assert.ok(margin >= 1000, `margin ${margin}`);
  assert.ok(padding >= 1200, `padding ${padding}`);
  assert.ok(gap >= 1100, `gap ${gap}`);
  assert.ok(negative <= 20, `negative margins ${negative}`);
});

test("space token scale is rem in both token owners", () => {
  const tokens = read("system/surface/ui/tokens.css");
  const meridian = read("system/surface/ui/meridian.tokens.css");
  for (let i = 1; i <= 7; i++) {
    assert.match(tokens, new RegExp(`--ordax-space-${i}: [\\d.]+rem;`));
    assert.match(meridian, new RegExp(`--md-space-${i}:[\\d.]+rem;`));
  }
});

test("no sheet reintroduces a UA-margin prose reset of its own", () => {
  // Per-point prose margin resets are the leak this owner replaces: a rule
  // whose selector is only prose tags (optionally scoped) may set margin
  // only in the three owner sheets.
  const owners = new Set(["tokens.css", "meridian.tokens.css", "styles.css"]);
  const files = cssFiles(join(root, "system/surface/ui"));
  const offenders = [];
  for (const f of files) {
    const base = f.split("/").pop();
    if (owners.has(base)) continue;
    const s = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    for (const m of s.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const sel = m[1].trim();
      if (/^(\[data-meridian\]\s*)?:is\(h1/.test(sel) && /margin\s*:\s*0/.test(m[2])) {
        offenders.push(`${base}: ${sel.slice(0, 60)}`);
      }
    }
  }
  assert.deepEqual(offenders, []);
});
