import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Drawer/sheet rule: the mounted drawers are the non-modal quick panels
// (network, battery, date/time, notifications) owned by
// system-tray-quick-panels.mjs. There is no `drawer`/`sheet` component.
const owner = readFileSync(
  new URL("../system/surface/ui/system-tray-quick-panels.mjs", import.meta.url),
  "utf8",
);
const shell = readFileSync(
  new URL("../system/surface/ui/desktop-shell.mjs", import.meta.url),
  "utf8",
);
const home = readFileSync(
  new URL("../system/surface/ui/home-concept.mjs", import.meta.url),
  "utf8",
);

test("every trigger of a panel carries the same expanded state", () => {
  // Network alone has three mounted triggers; syncing only the first made
  // the others announce the opposite of the panel's real state.
  const networkTriggers = `${shell}\n${home}`.match(
    /data-quick-panel-toggle="network"/g,
  ) ?? [];
  assert.ok(networkTriggers.length >= 2, "inventory: network is multi-trigger");
  assert.match(owner, /const syncTriggers = \(id, expanded\) => \{/);
  assert.match(owner, /for \(const trigger of triggers\(\)\) \{/);
  assert.doesNotMatch(owner, /triggerFor\(id\)\?\.setAttribute\("aria-expanded"/);
  assert.doesNotMatch(owner, /trigger\?\.setAttribute\("aria-expanded"/);
  assert.match(owner, /syncTriggers\(id, true\)/);
  assert.match(owner, /syncTriggers\(previousId, false\)/);
});

test("panel triggers name the dialog they open", () => {
  assert.match(owner, /trigger\.setAttribute\("aria-haspopup", "dialog"\)/);
  assert.match(shell, /data-quick-panel="network" role="dialog" aria-modal="false"/);
});

test("opening lands on content, not only on the close button", () => {
  assert.match(owner, /!node\.hasAttribute\("data-quick-panel-close"\)/);
  assert.doesNotMatch(
    owner,
    /querySelector\("\[data-quick-panel-autofocus\], button, input"\)/,
  );
});

test("closing never leaves focus inside the hidden panel", () => {
  assert.match(
    owner,
    /const focusInside = panel\?\.contains\(root\.ownerDocument\?\.activeElement\)/,
  );
  assert.match(owner, /if \(restore \|\| focusInside\) \{/);
});

test("Escape works from any trigger, not only the first mounted one", () => {
  assert.match(
    owner,
    /event\.target\.closest\?\.\("\[data-quick-panel-toggle\]"\)/,
  );
  assert.doesNotMatch(owner, /triggerFor/);
});
