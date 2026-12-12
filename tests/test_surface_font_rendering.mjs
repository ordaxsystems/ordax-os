import assert from "node:assert/strict";
import test from "node:test";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const UI = path.join(ROOT, "system/surface/ui");
const WORKSPACE = path.join(ROOT, "system/surface/workspace");

async function cssFiles(dir) {
  const out = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...await cssFiles(full));
    else if (entry.name.endsWith(".css")) out.push(full);
  }
  return out;
}

async function allCss() {
  const files = [...await cssFiles(UI), ...await cssFiles(WORKSPACE)];
  return Promise.all(files.map(async (file) => ({
    file: path.relative(ROOT, file),
    text: await readFile(file, "utf8"),
  })));
}

function fontFaces(text) {
  return [...text.matchAll(/@font-face\s*\{([^}]*)\}/g)].map((m) => m[1]);
}

function descriptor(block, name) {
  const match = block.match(new RegExp(`${name}\\s*:\\s*([^;]+)`));
  return match ? match[1].replace(/\s+/g, "").replace(/["']/g, "") : null;
}

test("every @font-face describes the same vendored Inter face", async () => {
  const faces = [];
  for (const { file, text } of await allCss()) {
    for (const block of fontFaces(text)) faces.push({ file, block });
  }
  // Two vendored Inter faces (tokens.css plus the standalone Store preview)
  // and the metric-matched "Inter Fallback" local faces beside each.
  const interFaces = faces.filter(({ block }) => descriptor(block, "font-family") === "Inter");
  const fallbackFaces = faces.filter(({ block }) => descriptor(block, "font-family") === "InterFallback");
  assert.equal(interFaces.length, 2, "tokens.css plus the standalone Store preview");
  assert.equal(fallbackFaces.length, 8, "four local fallback families beside each Inter face");
  assert.equal(faces.length, interFaces.length + fallbackFaces.length, "no other @font-face owner");
  const [canonical, ...rest] = interFaces.sort((a, b) =>
    a.file.includes("tokens.css") ? -1 : b.file.includes("tokens.css") ? 1 : 0);
  for (const name of ["font-family", "font-style", "font-weight", "font-display", "unicode-range"]) {
    const expected = descriptor(canonical.block, name);
    assert.ok(expected, `canonical face declares ${name}`);
    for (const face of rest) {
      assert.equal(descriptor(face.block, name), expected,
        `${face.file} ${name} must match tokens.css`);
    }
  }
  assert.equal(descriptor(canonical.block, "font-display"), "swap",
    "text is never hidden while the local font loads");
});

test("no surface names a host-only font family", async () => {
  // Inter is canonical and vendored; Georgia and friends exist only on some
  // hosts, so naming one silently changes metrics on the OrdaX OS itself.
  // Script fallbacks are the exception (PingFang/YaHei for CJK, Geeza Pro /
  // Arial Hebrew / Tahoma for RTL): the latin Inter subset has no glyphs
  // for those scripts at all, so a named host fallback beats the default.
  const hostOnly = /\b(Georgia|Times New Roman|Arial(?! Hebrew)|Helvetica|Verdana|Trebuchet|Courier New|Palatino|Garamond)\b/;
  for (const { file, text } of await allCss()) {
    // The metric-matched "Inter Fallback" faces name local families as their
    // source only; stacks never name them, so they are not host authority.
    const stacks = text.replace(/@font-face\s*\{[^}]*font-family:\s*"?Inter Fallback"?;[^}]*\}/g, "");
    assert.doesNotMatch(stacks, hostOnly, `${file} names a host-only family`);
  }
});

test("workspace stacks keep the canonical system fallback chain", async () => {
  const styles = await readFile(path.join(WORKSPACE, "styles.css"), "utf8");
  for (const token of ["--font-sans", "--font-display"]) {
    const match = styles.match(new RegExp(`${token}:\\s*([^;]+);`));
    assert.ok(match, `${token} is declared`);
    assert.equal(match[1].trim(), '\'Inter\', \'Inter Fallback\', system-ui, "Segoe UI", "Noto Sans CJK SC", "Noto Sans CJK TC", "Noto Sans CJK JP", "Noto Sans CJK KR", "PingFang SC", "PingFang TC", "Hiragino Sans", "Microsoft YaHei", "Microsoft JhengHei", "Malgun Gothic", "Noto Sans Arabic", "Noto Naskh Arabic", "Noto Nastaliq Urdu", "Noto Sans Hebrew", "Geeza Pro", "Arial Hebrew", Tahoma, "Noto Sans", "Noto Sans Symbols 2", "Noto Sans Symbols", "Segoe UI Symbol", "Apple Symbols", "DejaVu Sans", "Noto Color Emoji", "Apple Color Emoji", "Segoe UI Emoji", sans-serif',
      `${token} must fall back like every other Surface stack`);
  }
  assert.doesNotMatch(styles, /--ordax-font-family/,
    "the never-defined override variable stays removed");
});

test("monospace comes from the single token", async () => {
  const tokens = await readFile(path.join(UI, "tokens.css"), "utf8");
  assert.match(tokens,
    /--ordax-font-mono:\s*ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;/);
  for (const { file, text } of await allCss()) {
    if (file.endsWith("tokens.css")) continue;
    assert.doesNotMatch(text, /font-family:\s*ui-monospace/,
      `${file} must use var(--ordax-font-mono), not a copied stack`);
  }
});

test("live battery percent uses tabular numerals", async () => {
  const surface = await readFile(path.join(UI, "surface.css"), "utf8");
  const block = surface.match(/\.ordax-quick-battery-status strong \{([^}]*)\}/);
  assert.ok(block, "battery percent rule exists");
  assert.match(block[1], /font-variant-numeric:\s*tabular-nums/,
    "proportional Inter digits would jitter as the percent changes");
});
