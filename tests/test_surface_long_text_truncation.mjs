import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

// Long translations (de/fr) must never be cut without access to the full
// text: sentence/value containers wrap, truncated labels carry their own
// full text as title. See deliveries/fix-long-text-sweep-*.
const read = (path) => fs.readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

function ruleBody(css, selector) {
  const start = css.indexOf(`${selector} {`);
  assert.notEqual(start, -1, `missing rule ${selector}`);
  return css.slice(start, css.indexOf("}", start));
}

test("home tagline and system values wrap instead of truncating", () => {
  const identity = read("system/surface/ui/identity.css");
  const tagline = ruleBody(identity, ".meridian-native-workspace .ordax-home-tagline");
  assert.doesNotMatch(tagline, /text-overflow:\s*ellipsis|white-space:\s*nowrap/);

  const system = read("system/surface/ui/system.css");
  for (const selector of [
    ".ordax-system-card-value",
    ".ordax-system-fact dd",
    ".ordax-system-version-item strong",
    ".ordax-system-version-item span",
    ".ordax-system-history-item strong",
    ".ordax-system-capability strong",
    ".ordax-system-capability small",
  ]) {
    const body = ruleBody(system, selector);
    assert.doesNotMatch(body, /text-overflow:\s*ellipsis|white-space:\s*nowrap/, selector);
    assert.match(body, /overflow-wrap:\s*anywhere/, selector);
  }
});

test("truncated labels carry their own full text as title", () => {
  const expectations = [
    ["system/surface/ui/desktop-shell.mjs", 'setAttr(root.querySelector(".ordax-home-search"), "title", t("shell.home.preview.search"))'],
    ["system/surface/ui/surface.mjs", 'button, "title",'],
    ["system/surface/ui/account-overview-controls.mjs", "metricLabel.title = metric.label"],
    ["system/surface/ui/account-overview-controls.mjs", "identityName.title = sessionSnapshot.displayName"],
    ["system/surface/ui/space-switcher-controls.mjs", "optionName.title = space.name"],
    ["system/surface/ui/space-switcher-controls.mjs", "title.title = nextTitle"],
    ["system/surface/ui/settings-overview-controls.mjs", "ssidNode.title = entry.ssid"],
    ["system/surface/ui/settings-overview-controls.mjs", "headingSummary.title = summary"],
    ["system/surface/ui/settings-overview-controls.mjs", "interfaceDetail.title = detail"],
  ];
  for (const [path, needle] of expectations) {
    assert.ok(read(path).includes(needle), `${path}: ${needle}`);
  }
});
