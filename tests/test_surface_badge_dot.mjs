import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
const palettes = read('../system/surface/ui/color-palettes.css');
const badgeCss = read('../system/surface/ui/notification-center.css');
const surfaceCss = read('../system/surface/ui/surface.css');
const controls = read('../system/surface/ui/notification-center-controls.mjs');
const contract = read('../system/contracts/notifications.mjs');

// OKLCH -> linear sRGB -> relative luminance, for the palette token pairs.
function luminance([L, C, h]) {
  const rad = (h * Math.PI) / 180;
  const a = C * Math.cos(rad);
  const b = C * Math.sin(rad);
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
  const r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s;
  const g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s;
  const bl = -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s;
  return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
}
function ratio(x, y) {
  const [hi, lo] = [luminance(x), luminance(y)].sort((p, q) => q - p);
  return (hi + 0.05) / (lo + 0.05);
}
function token(block, name) {
  const match = block.match(new RegExp(`${name}:\\s*oklch\\(([\\d.]+) ([\\d.]+) ([\\d.]+)\\)`));
  assert.ok(match, `${name} must be an oklch token`);
  return match.slice(1).map(Number);
}
const light = palettes.slice(0, palettes.indexOf('[data-theme="dark"]'));
const dark = palettes.slice(palettes.indexOf('[data-theme="dark"]'), palettes.indexOf(':root {', palettes.indexOf('[data-theme="dark"]')));

test('badge ink is the ink on the accent, readable in both standard palettes', () => {
  // The badge and the primary quick action paint --ordax-accent behind
  // --ordax-accent-ink. The alias must resolve to an ink chosen for the
  // accent, not for --primary: in the light palette both accent-foreground
  // and primary-foreground are dark, which measured 1.40:1.
  assert.match(palettes, /--ordax-accent:\s*var\(--accent-foreground\)/);
  assert.match(palettes, /--ordax-accent-ink:\s*var\(--accent-ink\)/);
  for (const [name, block] of [['light', light], ['dark', dark]]) {
    const accent = token(block, '--accent-foreground');
    const ink = token(block, '--accent-ink');
    assert.ok(ratio(accent, ink) >= 4.5, `${name} badge contrast ${ratio(accent, ink).toFixed(2)}:1`);
  }
});

test('unread badge count is bounded by contract and announced once via the tray label', () => {
  assert.match(contract, /MAX_NOTIFICATIONS = 64/);
  assert.match(controls, /badge\.setAttribute\("aria-hidden", "true"\)/);
  assert.match(controls, /tray\.setAttribute\("aria-label", snapshot \? trayAriaLabel\(snapshot, t\)/);
  assert.match(controls, /badge\.hidden = !attentionVisible/);
});

test('badge geometry scales with the text it carries', () => {
  const badge = badgeCss.match(/\.ordax-notification-badge \{([^}]*)\}/)[1];
  assert.match(badge, /min-width:\s*0\.9375rem/);
  assert.match(badge, /min-height:\s*0\.9375rem/);
  assert.match(badge, /line-height:\s*1;/);
  assert.doesNotMatch(badge, /height:\s*15px|line-height:\s*11px/);
});

test('status dots keep their shape in flex rows', () => {
  const dot = surfaceCss.match(/\.ordax-area-dot \{([^}]*)\}/)[1];
  assert.match(dot, /flex:\s*none/);
  const quick = surfaceCss.match(/\.ordax-quick-network-dot \{([^}]*)\}/)[1];
  assert.match(quick, /flex:\s*0 0 auto/);
});
