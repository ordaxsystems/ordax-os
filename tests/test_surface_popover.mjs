import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const shell = read("system/surface/ui/desktop-shell.mjs");
const surface = read("system/surface/ui/surface.mjs");
const hints = read("system/surface/ui/sidebar-hints.mjs");

test("popover triggers name the dialog they open", () => {
  const triggers = shell.match(/aria-haspopup="dialog"/g) ?? [];
  assert.equal(triggers.length, 3, "area toggle + both navigation toggles");
  assert.match(shell, /data-native-area-menu role="dialog" aria-modal="false" aria-label=/);
  assert.match(shell, /data-native-navigation-menu role="dialog" aria-modal="false" aria-labelledby=/);
});

test("closing a popover never strands focus inside the hidden panel", () => {
  assert.match(surface, /const rescueFocus = !open && areaMenu\.contains\(root\.ownerDocument\.activeElement\)/);
  assert.match(surface, /if \(restoreFocus \|\| rescueFocus\) areaMenuToggle\.focus/);
  assert.match(surface, /const rescueFocus = navigationMenu\.contains\(root\.ownerDocument\.activeElement\)/);
  assert.match(surface, /\(restoreFocus \|\| rescueFocus\) && navigationMenuTrigger\?\.isConnected/);
});

test("sidebar hint dismisses on activation and revalidates while shown", () => {
  assert.match(hints, /\(event\.key === "Escape" && !event\.defaultPrevented\) \|\| event\.key === "Enter" \|\| event\.key === " "/);
  assert.match(hints, /new viewport\.MutationObserver/);
  assert.match(hints, /!active\.isConnected \|\| active\.disabled \|\| sidebarIsExpanded\(sidebar\)/);
  assert.match(hints, /observer\?\.disconnect\(\)/);
});

test("hint title stays truthful when the button state changes", () => {
  assert.match(hints, /title !== activeTitle/);
  assert.match(hints, /hint\.textContent = title/);
  assert.match(hints, /role", "tooltip"/);
});
