import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

// Long list rule: a contract-bounded list renders every item in a
// scrollable region; a presentation cap must never silently hide the
// connected/saved/selected item or make older records unreachable.
test("wifi lists render every contract-bounded network", () => {
  for (const owner of [
    "system/surface/ui/network-quick-panel.mjs",
    "system/surface/ui/first-run.mjs",
    "system/surface/ui/settings-overview-controls.mjs",
  ]) {
    const source = read(owner);
    assert.doesNotMatch(source, /networks[^\n]*\.slice\(0,/, owner);
    assert.doesNotMatch(source, /\.slice\(0, (?:MAX_QUICK_NETWORKS|10)\)/, owner);
  }
  assert.match(read("system/contracts/network-management.mjs"), /MAX_NETWORKS = 32/);
});

test("system history renders every recorded delivery", () => {
  const source = read("system/surface/ui/system-overview-controls.mjs");
  assert.doesNotMatch(source, /historySnapshot\.(?:applications|releases)\.slice\(/);
  assert.match(source, /className: "ordax-page-scroll"/);
});

test("long lists scroll inside their owner region", () => {
  const regions = [
    ["system/surface/ui/surface.css", ".ordax-quick-network-list"],
    ["system/surface/ui/first-run.css", ".ordax-first-run-network-list"],
  ];
  for (const [path, selector] of regions) {
    const css = read(path);
    const block = css.slice(css.indexOf(selector));
    assert.match(block.slice(0, 400), /max-height:/, selector);
    assert.match(block.slice(0, 400), /overflow(?:-y)?:\s*auto/, selector);
  }
  // Lists inside a page take the room that is left and scroll there.
  const page = read("system/surface/ui/section-page.css");
  assert.match(page, /\.ordax-page-scroll > \.ordax-page-rows \{[^}]*min-height:0/);
  assert.match(page, /\.ordax-page-rows \{[^}]*overflow:hidden auto/);
  assert.match(read("system/surface/README.md"), /## Long list rule/);
});

test("remaining presentation caps are declared previews only", () => {
  // Home continuation/pending, installed-app tiles and running-window
  // tiles are previews that lead to the full surface; any new silent
  // slice cap in the Surface owners fails this inventory.
  const allowed = new Set([
    "system/surface/ui/application-presentations.mjs",
    "system/surface/ui/home-continuation.mjs",
    "system/surface/ui/home-pending.mjs",
    "system/surface/ui/surface.mjs",
  ]);
  const offenders = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(root, dir))) {
      const path = `${dir}/${entry}`;
      if (statSync(join(root, path)).isDirectory()) walk(path);
      else if (/\.(?:mjs|tsx)$/.test(entry) && !allowed.has(path)) {
        const source = read(path);
        for (const match of source.matchAll(/\.slice\(0,\s*(?:[A-Z_]+|\d+)\)/g)) {
          const line = source.slice(0, match.index).split("\n").at(-1);
          if (/split|trim|prompt|title|name|value|query|partial|initials|journey|answer|message|history: \[|entries:/.test(line)) continue;
          offenders.push(`${path}: ${line.trim()}`);
        }
      }
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  assert.deepEqual(offenders, []);
});
