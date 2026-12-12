import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (f) => readFileSync(join(root, f), "utf8");

const RAILS = [
  // [file, selector fragment that must carry clip room, ring extent px]
  ["system/surface/ui/store.css", ".ordax-store-nav", 5],
  ["system/surface/ui/identity.css", ".meridian-native-dock", 4],
  ["system/surface/workspace/components/central/meridian.css", ".meridian-dock", 4],
  ["system/surface/ui/notification-center.css", ".ordax-notification-scroll", 4],
  ["system/surface/ui/workspace-areas.css", ".ordax-area-switcher", 3],
  ["system/surface/ui/surface.css", ".ordax-quick-network-list", 3],
  ["system/surface/ui/space-switcher.css", ".ordax-space-switcher-list", 4],
  ["system/surface/workspace/components/central/styles.css", ".desktop-running-apps", 4],
  ["system/surface/workspace/components/central/styles.css", ".favorite-choices", 6],
  ["system/surface/workspace/components/central/styles.css", ".aura-modes", 6],
];

function ruleBody(css, selector) {
  // last rule whose selector list contains the fragment and scrolls
  const bodies = [];
  for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (m[1].includes(selector) && /overflow/.test(m[2])) bodies.push(m[2]);
  }
  return bodies.join(";");
}

test("clip-room token is one value in both token owners", () => {
  assert.match(read("system/surface/ui/tokens.css"), /--ordax-focus-clip-room:\s*6px/);
  assert.match(read("system/surface/ui/meridian.tokens.css"), /--md-focus-clip-room:\s*6px/);
});

test("flush scroll rails reserve clip room for the focus ring", () => {
  for (const [file, selector, ring] of RAILS) {
    const body = ruleBody(read(file), selector);
    assert.ok(body, `${selector} scroll rule missing in ${file}`);
    assert.match(body, /focus-clip-room/, `${selector} reserves no clip room`);
    assert.ok(6 >= ring, `${selector} ring ${ring}px exceeds clip room`);
    assert.match(body, /margin[^;]*-\s*1 \* var\(--(?:md|ordax)-focus-clip-room/,
      `${selector} clip room is not layout-compensated`);
  }
});

test("tab rails draw the ring inside the tab, off the clip edge", () => {
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  const ws = read("system/surface/workspace/styles.css");
  assert.match(store, /\.detail-tabs button:focus-visible\{outline-offset:-2px\}/);
  assert.match(ws, /\.oi-tabs button:focus-visible\{outline-offset:-2px\}/);
  assert.match(ws, /\.web-app-tabs button:focus-visible\{outline-offset:-2px\}/);
});

test("inventory: rounded flush surfaces clip, no clip-margin reliance", () => {
  const dirs = ["system/surface/ui", "system/surface/workspace"];
  let cssFiles = 0, radius = 0, hidden = 0, clipMargin = 0;
  const walk = (d) => {
    for (const e of readdirSync(join(root, d))) {
      const p = join(d, e);
      if (statSync(join(root, p)).isDirectory()) walk(p);
      else if (p.endsWith(".css")) {
        cssFiles++;
        const t = readFileSync(join(root, p), "utf8");
        radius += (t.match(/border-radius\s*:/g) || []).length;
        hidden += (t.match(/overflow(?:-[xy])?\s*:\s*hidden/g) || []).length;
        clipMargin += (t.match(/overflow-clip-margin/g) || []).length;
      }
    }
  };
  dirs.forEach(walk);
  assert.ok(cssFiles >= 32 && radius >= 600 && hidden >= 100,
    `inventory shrank: ${cssFiles} css, ${radius} radius, ${hidden} hidden`);
  assert.equal(clipMargin, 0, "overflow-clip-margin does not apply to scroll rails");
  // windows/cards/heroes with flush children keep overflow:hidden
  assert.match(read("system/surface/ui/surface.css"), /\.ordax-window \{[^}]*overflow: hidden/);
  assert.match(read("system/surface/ui/spaces/presentation/styles.css"),
    /\.md-spaces-card\{[^}]*overflow:hidden/);
  assert.match(read("system/surface/ui/spaces/presentation/styles.css"),
    /\.md-spaces-hero\{[^}]*overflow:hidden/);
});
