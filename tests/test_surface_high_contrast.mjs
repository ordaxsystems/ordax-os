import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const read = (path) => readFileSync(join(root, path), "utf8");

const OWNERS = [
  "system/surface/ui/tokens.css",
  "system/surface/ui/meridian.css",
  "system/surface/ui/central.css",
  "system/surface/ui/brand/symbol.css",
  "system/surface/workspace/components/central/styles.css",
  "system/surface/workspace/components/store/presentation/styles.css",
];

function luminance(hex) {
  const channels = [0, 2, 4].map((index) => parseInt(hex.slice(1).substr(index, 2), 16) / 255)
    .map((value) => (value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4));
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function ratio(foreground, background) {
  const [light, dark] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (light + 0.05) / (dark + 0.05);
}

function mix(foreground, alpha, background) {
  const parse = (hex) => [0, 2, 4].map((index) => parseInt(hex.slice(1).substr(index, 2), 16));
  const front = parse(foreground);
  const back = parse(background);
  return `#${front.map((value, index) => Math.round(value * alpha + back[index] * (1 - alpha))
    .toString(16).padStart(2, "0")).join("")}`;
}

test("every high-contrast owner honors the saved preference and the system request", () => {
  for (const owner of OWNERS) {
    const css = read(owner);
    assert.match(css, /data-ordax-contrast="high"/, `${owner} lost the saved-preference policy`);
    assert.match(css, /prefers-contrast:\s*more/, `${owner} ignores the system contrast request`);
  }
  // The system block in the token owner carries the same values as the
  // saved-preference blocks, so the two sources cannot drift apart.
  const tokens = read(OWNERS[0]);
  const media = tokens.slice(tokens.indexOf("@media (prefers-contrast: more)"));
  for (const value of ["#27364d", "#2c3c55", "#445c82", "#164baf", "#dceaff", "#cedff8", "#90b5ea", "#e0f3ff"]) {
    assert.equal(tokens.split(value).length - 1, 2, `${value} must appear in both contrast sources`);
    assert.ok(media.includes(value), `${value} missing from the system contrast block`);
  }
  // System selectors must beat the standard-palette alias sheet that loads
  // after tokens.css in both hosts.
  assert.match(media, /:root \[data-ordax-theme="light"\], html\[data-ordax-theme="light"\]/);
  assert.match(media, /:root \[data-ordax-theme="dark"\], html\[data-ordax-theme="dark"\]/);
});

test("focus, selected state and disabled text keep a non-color cue in high contrast", () => {
  const tokens = read(OWNERS[0]);
  const store = read(OWNERS[5]);
  for (const css of [tokens, store]) {
    // Two-tone focus ring: no single token contrasts both the light panel
    // and the dark rail, so the outline and the canvas ring cover one each.
    assert.match(css, /:focus-visible\s*\{\s*outline:\s*2px solid var\(--(?:ordax-focus|md-focus)\) ?!important;/);
    assert.match(css, /box-shadow:\s*0 0 0 4px var\(--(?:ordax-bg|md-canvas)\)/);
    // Selected state is an inset currentColor ring, never background alone.
    assert.match(css, /\[aria-selected="true"\][^{]*\{[^}]*box-shadow:\s*inset 0 0 0 2px currentColor/);
    assert.match(css, /\[aria-pressed="true"\]/);
    assert.match(css, /\[aria-current\]:not\(\[aria-current="false"\]\)/);
    // Disabled controls keep an opacity floor instead of fading to ~0.4.
    assert.match(css, /:disabled\s*\{\s*opacity:\s*0?\.8;?/);
  }
  // Both sources carry the policy, not only the saved preference.
  assert.match(tokens, /\[data-ordax-contrast="high"\] :is\(button, a, input/);
  assert.match(tokens.slice(tokens.indexOf("@media (prefers-contrast: more)")), /html :is\(button, a, input/);
  assert.match(store, /:host\(\[data-ordax-contrast="high"\]\) :is\(button,a,input/);
});

test("high-contrast token pairs stay readable, including disabled text", () => {
  const pairs = [
    ["#27364d", "#ffffff", 7], // light HC muted on panel
    ["#2c3c55", "#ffffff", 7], // light HC faint on panel
    ["#445c82", "#ffffff", 4.5], // light HC border on panel
    ["#164baf", "#ffffff", 4.5], // light HC focus on panel
    ["#dceaff", "#161f33", 7], // dark HC muted on panel
    ["#90b5ea", "#161f33", 4.5], // dark HC border on panel
    ["#e0f3ff", "#161f33", 4.5], // dark HC focus on panel
    ["#282c29", "#eae7df", 7], // Meridian HC muted (ink) on subtle
    ["#a44426", "#f1ded3", 4.5], // Meridian accent on accent-soft (selected)
    ["#296680", "#f4f2ed", 4.5], // Meridian focus on canvas
    ["#b4bcb3", "#272e2b", 4.5], // Meridian rail muted on rail
  ];
  for (const [foreground, background, minimum] of pairs) {
    assert.ok(ratio(foreground, background) >= minimum,
      `${foreground} on ${background} is ${ratio(foreground, background).toFixed(2)}, below ${minimum}`);
  }
  // At the 0.8 opacity floor, disabled text stays readable in both themes;
  // at the old 0.38-0.45 it fell to 2.30-3.95.
  assert.ok(ratio(mix("#14213b", 0.8, "#ffffff"), "#ffffff") >= 4.5);
  assert.ok(ratio(mix("#e3f0ff", 0.8, "#161f33"), "#161f33") >= 4.5);
  assert.ok(ratio(mix("#14213b", 0.45, "#ffffff"), "#ffffff") < 4.5);
});

test("inventory: no contrast owner is missing a source and forced colors stay opt-out free", () => {
  const cssFiles = [];
  const walk = (directory) => {
    for (const entry of readdirSync(join(root, directory))) {
      const path = join(directory, entry);
      if (statSync(join(root, path)).isDirectory()) walk(path);
      else if (path.endsWith(".css")) cssFiles.push(path.replaceAll("\\", "/"));
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  assert.ok(cssFiles.length >= 30, `expected the full CSS inventory, got ${cssFiles.length}`);
  for (const file of cssFiles) {
    const css = read(file);
    if (css.includes('data-ordax-contrast="high"')) {
      assert.match(css, /prefers-contrast:\s*more/,
        `${file} honors the saved preference but ignores the system request`);
    }
    if (css.includes("forced-color-adjust")) {
      assert.equal(file, "system/surface/ui/brand/symbol.css",
        `${file} opts out of forced colors; only the brand silhouette may`);
    }
  }
});
