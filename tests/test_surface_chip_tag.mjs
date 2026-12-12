import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

const read = (p) => readFile(new URL(`../${p}`, import.meta.url), "utf8");

function luminance(hex) {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
function contrast(a, b) {
  const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}
function mix(a, b, p) {
  const A = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const B = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return "#" + A.map((x, i) => Math.round(x * p + B[i] * (1 - p)).toString(16).padStart(2, "0")).join("");
}

test("neutral tag ink clears 4.5:1 on its fill in both themes", async () => {
  const tokens = await read("system/surface/ui/meridian.tokens.css");
  const pick = (name, block) => block.match(new RegExp(`${name}:(#[0-9a-f]{6})`))[1];
  const [light, dark] = tokens.split('[data-theme="dark"]');
  for (const block of [light, dark]) {
    const ink = mix(pick("--md-muted", block), pick("--md-ink", block), 0.82);
    assert.ok(contrast(ink, pick("--md-subtle", block)) >= 4.5, ink);
  }
  for (const sheet of [
    "system/surface/ui/spaces/presentation/styles.css",
    "system/surface/workspace/components/store/presentation/styles.css",
  ]) {
    assert.match(await read(sheet), /color:color-mix\(in srgb,var\(--md-muted\) 82%,var\(--md-ink\)\)/);
  }
});

test("tone tags keep paired ink clearing 4.5:1", async () => {
  const tokens = await read("system/surface/ui/meridian.tokens.css");
  const [light, dark] = tokens.split('[data-theme="dark"]');
  const pick = (name, block) => block.match(new RegExp(`${name}:(#[0-9a-f]{6})`))[1];
  for (const block of [light, dark]) {
    for (const tone of ["sage", "blue", "amber", "rose"]) {
      assert.ok(contrast(pick(`--md-${tone}`, block), pick(`--md-${tone}-soft`, block)) >= 4.5, tone);
    }
    assert.ok(contrast(pick("--md-accent", block), pick("--md-accent-soft", block)) >= 4.5, "clay");
  }
});

test("disclosure tag is never hidden at narrow widths", async () => {
  const sheet = await read("system/surface/workspace/styles.css");
  assert.doesNotMatch(sheet, /\.oi-demo-tag\{display:none\}/);
  assert.match(sheet, /\.oi-demo-tag\{font-size:0\.625rem;flex:none;/);
});

test("tag type is in rem, not frozen px", async () => {
  const spaces = await read("system/surface/ui/spaces/presentation/styles.css");
  assert.doesNotMatch(spaces, /\.md-tag\{[^}]*font-size:\d+px/);
  const sheet = await read("system/surface/workspace/styles.css");
  assert.doesNotMatch(sheet, /\.oi-(demo|sim)-tag\{[^}]*font-size:\d+px/);
});
