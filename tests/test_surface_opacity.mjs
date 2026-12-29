import assert from "node:assert/strict";
import test from "node:test";
import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";

// Opacity rule: text is never faded with `opacity` (a muted token at 0.72
// measures ~3.4:1, below the 4.5:1 text floor), and the system
// reduced-transparency request is honored by every material owner.

const root = new URL("..", import.meta.url).pathname;
const read = (rel) => readFile(join(root, rel), "utf8");

async function cssFiles(dir) {
  const out = [];
  for (const entry of await readdir(join(root, dir), { withFileTypes: true })) {
    const rel = `${dir}/${entry.name}`;
    if (entry.isDirectory()) out.push(...(await cssFiles(rel)));
    else if (entry.name.endsWith(".css")) out.push(rel);
  }
  return out;
}

const lum = ([r, g, b]) => {
  const f = (c) => {
    c /= 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
};
const ratio = (a, b) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const over = (fg, a, bg) => fg.map((c, i) => Math.round(c * a + bg[i] * (1 - a)));

test("reduced transparency is honored by every material owner", async () => {
  const tokens = await read("system/surface/ui/tokens.css");
  assert.match(tokens, /@media \(prefers-reduced-transparency: reduce\)/);
  assert.match(tokens, /--ordax-wallpaper-opacity: 0;/);
  assert.match(tokens, /--ordax-glass: var\(--ordax-panel\);/);
  assert.match(tokens, /backdrop-filter: none !important;/);

  const meridian = await read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /@media \(prefers-reduced-transparency: reduce\)/);
  assert.match(meridian, /--ordax-wallpaper-opacity: 0;/);
  assert.match(meridian, /--md-desktop-label: #f6f3e7;/);
  assert.match(meridian, /backdrop-filter: none !important;/);

  const central = await read("system/surface/ui/central.css");
  assert.match(central, /@media \(prefers-reduced-transparency: reduce\)/);
  // Opaque glass: no alpha channel on the reduced-transparency values.
  assert.match(central, /--ct-glass: var\(--ordax-concept-glass-opaque\);/);
  assert.match(central, /--ct-glass-strong: var\(--ordax-concept-glass-strong-opaque\);/);
  assert.match(tokens, /--ordax-concept-glass-opaque: rgb\(8 28 35\);/);
  assert.match(tokens, /--ordax-concept-glass-strong-opaque: rgb\(5 22 28\);/);
  assert.match(central, /--ct-blur: none;/);

  const store = await read(
    "system/surface/workspace/components/store/presentation/styles.css",
  );
  assert.match(store, /@media\(prefers-reduced-transparency:reduce\)/);
  assert.match(store, /dialog::backdrop\{[^}]*backdrop-filter:none/);
});

test("no text-bearing rule fades with opacity (executable inventory)", async () => {
  // Mounted sheets only; workspace/styles.css is the declared orphan sheet.
  const files = [
    ...(await cssFiles("system/surface/ui")),
    ...(await cssFiles("system/surface/workspace/components")),
  ];
  const allowed =
    /:disabled|\[disabled\]|::before|::after|art|orbit|cover|chart|img|mock|subscription|sidebar-art|wifi|battery|wallpaper|data-active="false"|^(from|to|\d+%)$|location-slash|collection>svg|web-dock-minimized|hero|spaces-cover|spaces-hero|store-hero|boot|lock|progress|segment|bolt|dot|arc/;
  const offenders = [];
  for (const file of files) {
    const text = await read(file);
    for (const rule of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const selector = rule[1].trim().split("\n").pop().trim();
      const decl = rule[2].match(/(?:^|;)\s*opacity\s*:\s*([^;!]+)/);
      if (!decl) continue;
      const value = decl[1].trim();
      if (value === "1" || value.startsWith("var(")) continue;
      if (!allowed.test(selector)) offenders.push(`${file} | ${selector} | ${value}`);
    }
  }
  assert.deepEqual(offenders, []);
});

test("muted tokens clear the text floor only at full opacity", async () => {
  const meridian = await read("system/surface/ui/meridian.tokens.css");
  const mdMuted = meridian.match(/--md-muted:(#[0-9a-f]{6});/)[1];
  const mdCanvas = meridian.match(/--md-canvas:(#[0-9a-f]{6});/)[1];
  assert.ok(ratio(hex(mdMuted), hex(mdCanvas)) >= 4.5, "md-muted full opacity");
  // The old 0.85/0.7 fades are exactly what dropped it below the floor.
  assert.ok(ratio(over(hex(mdMuted), 0.85, hex(mdCanvas)), hex(mdCanvas)) < 4.5);
  assert.ok(ratio(over(hex(mdMuted), 0.7, hex(mdCanvas)), hex(mdCanvas)) < 4.5);

  const tokens = await read("system/surface/ui/tokens.css");
  const light = tokens.slice(tokens.indexOf('[data-ordax-theme="light"]'));
  const ordaxMuted = light.match(/--ordax-muted: (#[0-9a-f]{6});/)[1];
  assert.ok(ratio(hex(ordaxMuted), hex("#ffffff")) >= 4.5, "ordax muted full");
  assert.ok(ratio(over(hex(ordaxMuted), 0.72, hex("#ffffff")), hex("#ffffff")) < 4.5);
});

test("unavailable and pending state is marked without a fade", async () => {
  // Page rows say their state in words beside the name, at full ink.
  const account = await read("system/surface/ui/account-overview-controls.mjs");
  assert.match(account, /t\(`account\.profiles\.state\.\$\{plan\.state\}`\)/);
  const page = await read("system/surface/ui/section-page.css");
  assert.doesNotMatch(page, /(?:unavailable|blocked)"\][^{]*\{[^}]*opacity/);

  const store = await read(
    "system/surface/workspace/components/store/presentation/styles.css",
  );
  assert.match(store, /\.stage-list li\.pending\{\n  color:var\(--md-muted\)\n\}/);

  const readme = await read("system/surface/README.md");
  assert.match(readme, /## Opacity rule/);
  assert.match(readme, /prefers-reduced-transparency/);
});
