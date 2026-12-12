import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const read = (rel) => readFileSync(join(root, rel), "utf8");

// Select dropdown policy: native arrow keeps >=28px inline-end room, the
// opened list is themed by the token owners, long choices ellipsize and
// shrink instead of forcing their container wider. See
// system/surface/README.md, "Select dropdown rule".

const OWNERS = [
  ["system/surface/ui/tokens.css", "var(--ordax-panel)", "var(--ordax-text)", "var(--ordax-muted)"],
  ["system/surface/ui/meridian.tokens.css", "var(--md-surface)", "var(--md-ink)", "var(--md-muted)"],
  ["system/surface/workspace/components/store/presentation/styles.css", "var(--md-surface)", "var(--md-ink)", "var(--md-muted)"],
];

function cssFiles(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) out.push(...cssFiles(path));
    else if (name.endsWith(".css")) out.push(path);
  }
  return out;
}

function rules(css) {
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const out = [];
  for (const match of clean.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    out.push({ selector: match[1].replace(/\s+/g, " ").trim(), body: match[2] });
  }
  return out;
}

function splitValues(value) {
  const parts = [];
  let depth = 0;
  let current = "";
  for (const ch of value.trim()) {
    if (ch === "(") depth += 1;
    if (ch === ")") depth -= 1;
    if (/\s/.test(ch) && depth === 0) {
      if (current) parts.push(current);
      current = "";
    } else current += ch;
  }
  if (current) parts.push(current);
  return parts;
}

// Inline-end room in px, or null when the value cannot prove >=28px.
function roomPx(value) {
  if (!value) return null;
  const v = value.trim();
  let m = v.match(/^([\d.]+)px$/);
  if (m) return Number(m[1]);
  m = v.match(/^([\d.]+)rem$/);
  if (m) return Number(m[1]) * 16;
  m = v.match(/^calc\((\d+) \* var\(--fr-u\)\)$/);
  if (m) return Number(m[1]) >= 56 ? 28 : null; // --fr-u is a fluid unit near 0.5-1px
  if (v === "var(--ordax-space-3)") return 12;
  if (v === "0") return 0;
  return null;
}

function declaredRoom(body) {
  const inline = body.match(/padding-inline\s*:\s*([^;]+)/);
  if (inline) {
    const parts = splitValues(inline[1]);
    return roomPx(parts[1] ?? parts[0]);
  }
  const end = body.match(/padding-inline-end\s*:\s*([^;]+)/);
  if (end) return roomPx(end[1]);
  const shorthand = body.match(/(?:^|;)\s*padding\s*:\s*([^;]+)/);
  if (!shorthand) return undefined; // rule does not touch padding
  const parts = splitValues(shorthand[1]);
  if (parts.length === 4) return null; // physical right room breaks in RTL
  return roomPx(parts.length === 1 ? parts[0] : parts[1]);
}

const SELECT_CLASSES = ["ordax-settings-audio-select", "compact-window-switcher"];
const isSelectRule = (selector) =>
  /(?<![\w-])select(?![\w-])/.test(selector) ||
  SELECT_CLASSES.some((name) => selector.includes(`.${name}`));

test("token owners theme the opened list and reserve arrow room", () => {
  for (const [rel, bg, ink, muted] of OWNERS) {
    const css = read(rel);
    assert.match(css, /select[^{]*\{[^}]*padding-inline-end:\s*2rem/, `${rel}: arrow room`);
    assert.match(css, /select[^{]*\{[^}]*text-overflow:\s*ellipsis/, `${rel}: ellipsis`);
    assert.match(css, /select[^{]*\{[^}]*min-width:\s*0/, `${rel}: shrink`);
    assert.ok(
      css.includes(`select :is(option,optgroup)`) || css.includes(`select :is(option, optgroup)`),
      `${rel}: option/optgroup rule`,
    );
    assert.ok(css.includes(`background-color:${bg}`) || css.includes(`background-color: ${bg}`), `${rel}: list bg`);
    assert.ok(css.includes(`color:${ink}`) || css.includes(`color: ${ink}`), `${rel}: list ink`);
    assert.match(css, /option:disabled/, `${rel}: disabled option`);
    assert.ok(css.includes(muted), `${rel}: disabled ink token`);
  }
});

test("every mounted select padding rule reserves at least 28px inline-end", () => {
  const files = [
    ...cssFiles(join(root, "system/surface/ui")),
    ...cssFiles(join(root, "system/surface/workspace")),
  ].filter((path) => relative(root, path) !== "system/surface/workspace/styles.css");
  const failures = [];
  let checked = 0;
  for (const path of files) {
    const rel = relative(root, path);
    const fileRules = rules(readFileSync(path, "utf8"));
    fileRules.forEach((rule, index) => {
      if (!isSelectRule(rule.selector) || rule.selector.includes("option")) return;
      const room = declaredRoom(rule.body);
      if (room === undefined) return;
      checked += 1;
      if (room !== null && room >= 28) return;
      // A later select-only longhand in the same sheet, sharing the first
      // class of this rule, composes over the shorthand.
      const firstClass = rule.selector.match(/\.([\w-]+)/)?.[1];
      const covered = fileRules.slice(index + 1).some((later) => {
        if (!isSelectRule(later.selector) || later.selector.includes("option")) return false;
        if (firstClass && !later.selector.includes(`.${firstClass}`)) return false;
        const laterRoom = declaredRoom(later.body);
        return laterRoom !== undefined && laterRoom !== null && laterRoom >= 28 &&
          /padding-inline-end/.test(later.body);
      });
      if (!covered) failures.push(`${rel}: ${rule.selector} room=${room}`);
    });
  }
  assert.ok(checked >= 15, `inventory too small: ${checked}`);
  assert.deepEqual(failures, []);
});

test("no select loses its arrow or reserves room on the physical side", () => {
  const files = [
    ...cssFiles(join(root, "system/surface/ui")),
    ...cssFiles(join(root, "system/surface/workspace")),
  ].filter((path) => relative(root, path) !== "system/surface/workspace/styles.css");
  for (const path of files) {
    for (const rule of rules(readFileSync(path, "utf8"))) {
      if (!isSelectRule(rule.selector)) continue;
      assert.doesNotMatch(rule.body, /appearance\s*:\s*none/, `${relative(root, path)}: ${rule.selector}`);
      assert.doesNotMatch(rule.body, /padding-right\s*:/, `${relative(root, path)}: ${rule.selector}`);
    }
  }
});

function luminance(hex) {
  const rgb = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
}
const contrast = (a, b) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

test("themed list ink clears 4.5:1 in both themes and the rule is documented", () => {
  const tokens = read("system/surface/ui/tokens.css");
  const meridian = read("system/surface/ui/meridian.tokens.css");
  const pick = (css, name) => [...css.matchAll(new RegExp(`${name}:\\s*(#[0-9a-f]{6})`, "gi"))].map((m) => m[1]);
  // First match is dark (ordax) / light (meridian); both themes must pass.
  for (const [bg, ink] of [
    [pick(tokens, "--ordax-panel")[0], pick(tokens, "--ordax-text")[0]],
    [pick(tokens, "--ordax-panel")[1], pick(tokens, "--ordax-text")[1]],
    [pick(meridian, "--md-surface")[0], pick(meridian, "--md-ink")[0]],
    [pick(meridian, "--md-surface")[1], pick(meridian, "--md-ink")[1]],
  ]) {
    assert.ok(contrast(bg, ink) >= 4.5, `${ink} on ${bg} = ${contrast(bg, ink).toFixed(2)}`);
  }
  assert.match(read("system/surface/README.md"), /## Select dropdown rule/);
});
