import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

function walk(dir, suffixes, out = []) {
  for (const name of readdirSync(join(root, dir))) {
    const path = join(dir, name);
    if (statSync(join(root, path)).isDirectory()) walk(path, suffixes, out);
    else if (suffixes.some((suffix) => name.endsWith(suffix))) out.push(path);
  }
  return out;
}

const hosts = walk("system/composition", [".html"]).filter((path) =>
  read(path).includes('name="viewport"'),
);

test("every host resizes content above the virtual keyboard", () => {
  assert.equal(hosts.length, 3, `viewport hosts: ${hosts.join(", ")}`);
  for (const host of hosts) {
    const meta = read(host).match(/<meta name="viewport" content="([^"]*)"/)[1];
    assert.match(meta, /interactive-widget=resizes-content/, host);
    assert.doesNotMatch(meta, /user-scalable=no|maximum-scale/, host);
  }
});

test("fixed and sticky bottom UI rides the shrunken layout viewport", () => {
  // 390x844 phone, 336px keyboard: resizes-content leaves a 508px layout
  // viewport; the lock card (~390px) and the first-run shell (the whole
  // layout viewport) then end above the keyboard instead of being overlaid
  // by it.
  const layoutHeight = 844 - 336;
  assert.ok((layoutHeight - 390) / 2 + 390 <= layoutHeight);
  assert.match(read("system/surface/ui/local-session-lock.css"), /position: fixed;\s+inset: 0;/);
  // The compensated display-scale height still falls back to 100dvh, so it
  // shrinks with the layout viewport above the keyboard.
  assert.match(read("system/surface/ui/first-run.css"), /\.ordax-first-run-shell \{[^}]*height:var\(--ordax-display-scale-viewport-height, 100dvh\);/);
  // The system's own keyboard does not shrink the viewport: the lock moves to the top.
  assert.match(read("system/surface/ui/local-session-lock.css"),
    /\.ordax-local-session-lock:has\(~ \.ordax-osk\[data-open="true"\]\) \{ place-items: start center; \}/);
});

test("coarse pointers get the 16px field floor and focus scroll margin", () => {
  for (const sheet of [
    "system/surface/ui/tokens.css",
    "system/surface/workspace/components/store/presentation/styles.css",
  ]) {
    const css = read(sheet);
    assert.match(css, /:where\(input, textarea, select\) \{\s+scroll-margin-block: 7rem;/, sheet);
    assert.match(css, /@media \(pointer: coarse\) \{[^}]*font-size: max\(16px, 1em\) !important;/s, sheet);
  }
  // The deliberately larger security secret field keeps its size on touch.
  assert.match(
    read("system/surface/ui/first-run.css"),
    /@media \(pointer: coarse\) \{\s+\.ordax-first-run\[data-first-run-step="security"\] \.ordax-first-run-security-panel input \{ font-size: 1\.5rem !important; \}/,
  );
});

test("inventory: small field sizes exist and their hosts load the floor", () => {
  const sheets = [
    ...walk("system/surface/ui", [".css"]),
    ...walk("system/surface/workspace", [".css"]),
  ];
  let small = 0;
  for (const sheet of sheets) {
    for (const rule of read(sheet).matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (!/\b(input|textarea|select)\b/.test(rule[1])) continue;
      const size = rule[2].match(/font-size:\s*([0-9.]+)(px|rem)/);
      if (size && Number(size[1]) * (size[2] === "rem" ? 16 : 1) < 16) small += 1;
    }
  }
  assert.ok(small >= 20, `expected the known small-field inventory, got ${small}`);
  // Native and Web both load tokens.css (the floor owner); the standalone
  // store preview loads the presentation sheet, which carries its own floor.
  assert.match(read("system/composition/native/index.html"), /surface\/ui\/tokens\.css/);
  assert.match(read("system/composition/web/main.tsx"), /surface\/ui\/tokens\.css/);
  assert.match(read("system/composition/web/store-preview/styles.css"), /store\/presentation\/styles\.css/);
  // No visualViewport/virtualKeyboard JS owner is needed once the layout
  // viewport itself resizes; guard against a second mechanism appearing.
  const sources = [
    ...walk("system/surface/ui", [".mjs", ".js"]),
    ...walk("system/surface/workspace", [".ts", ".tsx"]),
  ];
  for (const source of sources) {
    assert.doesNotMatch(read(source), /visualViewport|virtualKeyboard/, source);
  }
});
