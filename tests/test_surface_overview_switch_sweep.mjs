import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
function walk(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    return entry.isDirectory() ? walk(path) : [path];
  });
}
const surfaceFiles = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
].filter((path) => /\.(mjs|tsx?|css)$/.test(path));
const read = (relative) => readFileSync(join(root, relative), "utf8");

test("no Alt+Tab or window-overview promise exists to keep", () => {
  for (const path of surfaceFiles) {
    const source = readFileSync(path, "utf8");
    assert.doesNotMatch(
      source,
      /alt\+tab|alt-tab|altTab|windowSwitcher|mission control/i,
      path,
    );
  }
});

test("native dock label names the toggle end state", () => {
  const surface = read("system/surface/ui/surface.mjs");
  // Activation of the active dock window minimizes it; Home only focuses.
  assert.match(surface, /type: active \? "window\.minimize" : "window\.focus"/);
  assert.match(surface, /!runningButton\.hasAttribute\("data-home-open-window"\)/);
  const owner = surface.match(
    /const dockActionMessageId = \(area, windowState\) =>([\s\S]*?);\n/,
  );
  assert.ok(owner, "dockActionMessageId owner exists");
  assert.match(owner[1], /windowState\.minimized[\s\S]*"surface\.dock\.restore"/);
  assert.match(
    owner[1],
    /area\.activeWindowId === windowState\.id[\s\S]*"surface\.window\.minimize"/,
  );
  assert.match(owner[1], /"surface\.dock\.focus"/);
  // Both dock renderers (pinned and running) consume the one owner.
  assert.equal(surface.split("dockActionMessageId(area, windowState)").length - 1, 2);
});

test("central dock label matches focus/restore dispatch", () => {
  const navigation = read(
    "system/surface/workspace/components/central/meridian-navigation.tsx",
  );
  // Current label is richer than the original sweep form: minimized
  // restores, the selected window names itself active, others focus —
  // each with the state suffix, matching the focus/open dispatch below.
  assert.match(
    navigation,
    // Localized catalog ids; pt-BR sources keep the same wording.
    /aria-label=\{window\?t\(window\.minimized\?'web\.central\.dock\.restoreAria':selected\?'web\.central\.dock\.activeAria':'web\.central\.dock\.focusAria',\{title:displayCentralName\(t,window\.title\),state:label\}\)/,
  );
  assert.match(
    navigation,
    /dispatch\(\{type:window\.minimized\?'open':'focus',title:window\.title\}\)/,
  );
});
