import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

const surface = new URL("../system/surface/", import.meta.url).pathname;

function cssFiles(dir, prefix) {
  const out = [];
  for (const entry of readdirSync(join(surface, dir), { withFileTypes: true })) {
    if (entry.isDirectory()) out.push(...cssFiles(join(dir, entry.name), prefix));
    else if (entry.name.endsWith(".css")) out.push(join(dir, entry.name));
  }
  return out;
}

const files = [...cssFiles("ui"), ...cssFiles("workspace")];

// Rules in cascade order per file: selector text -> merged declarations,
// later declarations win, mirroring same-specificity cascade.
function rules(rel) {
  const text = readFileSync(join(surface, rel), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const out = [];
  for (const match of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selector = match[1].replace(/\s+/g, " ").trim();
    const decl = {};
    for (const part of match[2].split(";")) {
      const at = part.indexOf(":");
      if (at > 0) decl[part.slice(0, at).trim()] = part.slice(at + 1).trim();
    }
    out.push({ selector, decl });
  }
  return out;
}

const byFile = new Map(files.map(rel => [rel, rules(rel)]));

// Effective value of a property for rules whose selector contains `needle`.
function effective(rel, needle, property) {
  let value;
  for (const rule of byFile.get(rel)) {
    if (rule.selector.includes(needle) && property in rule.decl) value = rule.decl[property];
  }
  return value;
}

test("shell root never chains a swipe to the browser", () => {
  assert.equal(effective("ui/tokens.css", "html", "overscroll-behavior"), "none");
  assert.equal(effective("workspace/styles.css", "html,body", "overscroll-behavior"), "none");
});

test("overlay scrollers contain their scroll", () => {
  const overlays = [
    ["ui/notification-center.css", ".ordax-quick-panel-notifications"],
    ["ui/space-switcher.css", ".ordax-space-switcher-list"],
    ["ui/space-switcher.css", ".ordax-space-switcher-menu"],
    ["ui/identity.css", ".ordax-launcher-panel"],
    ["ui/identity.css", ".meridian-native-area-menu .ordax-area-switcher"],
    ["ui/surface.css", ".ordax-quick-panel"],
    ["ui/surface.css", ".ordax-quick-network-list"],
    ["ui/journeys/styles.css", ".md-dialog"],
    ["ui/spaces/presentation/styles.css", ".md-space-dialog"],
    ["workspace/styles.css", ".search-results"],
    ["workspace/styles.css", ".mobile-more"],
    ["workspace/styles.css", ".web-launcher"],
    ["workspace/styles.css", ".web-overview"],
    ["workspace/styles.css", ".oi-history"],
    ["workspace/components/central/styles.css", ".desktop-start-menu"],
    ["workspace/components/central/meridian.css", ".desktop-menu-apps"],
    ["workspace/components/store/presentation/styles.css", ".presentation-scroll"],
    ["workspace/components/store/presentation/styles.css", ".sidebar"],
    ["workspace/components/store/presentation/styles.css", ".compare-wrap"],
  ];
  for (const [rel, selector] of overlays) {
    assert.equal(effective(rel, selector, "overscroll-behavior"), "contain", `${rel} ${selector}`);
  }
});

test("horizontal rails contain the inline axis and keep a discoverable bar", () => {
  const rails = [
    ["ui/account.css", ".ordax-account-navigation"],
    ["ui/settings.css", ".ordax-settings-navigation"],
    ["ui/system.css", ".ordax-system-navigation"],
    ["ui/store.css", ".ordax-store-nav"],
    ["ui/workspace-areas.css", ".ordax-area-switcher"],
    ["ui/first-run.css", ".ordax-first-run-steps"],
    ["workspace/styles.css", ".web-app-tabs"],
    ["workspace/styles.css", ".web-launcher-categories"],
    ["workspace/styles.css", ".oi-tabs"],
    ["workspace/styles.css", ".web-dock"],
    ["workspace/components/central/styles.css", ".aura-modes"],
    ["workspace/components/central/styles.css", ".desktop-running-apps"],
    ["workspace/components/store/presentation/styles.css", ".detail-tabs"],
  ];
  for (const [rel, selector] of rails) {
    const contain = effective(rel, selector, "overscroll-behavior-x")
      ?? effective(rel, selector, "overscroll-behavior");
    assert.equal(contain, "contain", `${rel} ${selector} inline contain`);
    assert.equal(effective(rel, selector, "scrollbar-width"), "thin", `${rel} ${selector} bar`);
  }
  // Desktop shortcuts scroll on both axes with no edge affordance: thin bar.
  assert.equal(effective("ui/meridian.css", ".ordax-desktop-shortcuts", "scrollbar-width"), "thin");
});

test("inventory: hidden bars and touch-action claims stay allowlisted", () => {
  let scrollRules = 0;
  const hidden = [];
  const claims = [];
  for (const [rel, fileRules] of byFile) {
    const effectiveBySelector = new Map();
    for (const rule of fileRules) {
      // Split selector lists at top-level commas so a later grouped rule
      // overrides the same individual selector it names.
      const parts = [];
      let depth = 0, current = "";
      for (const char of rule.selector) {
        if (char === "(") depth++;
        if (char === ")") depth--;
        if (char === "," && depth === 0) { parts.push(current.trim()); current = ""; }
        else current += char;
      }
      parts.push(current.trim());
      for (const part of parts) {
        const merged = effectiveBySelector.get(part) ?? {};
        Object.assign(merged, rule.decl);
        effectiveBySelector.set(part, merged);
      }
      const overflow = [rule.decl.overflow, rule.decl["overflow-x"], rule.decl["overflow-y"]];
      if (overflow.some(value => value && ["auto", "scroll"].includes(value.split(" ")[0]))) scrollRules++;
      if (rule.decl["touch-action"] === "none") claims.push(`${rel} ${rule.selector}`);
    }
    for (const [selector, decl] of effectiveBySelector) {
      if (decl["scrollbar-width"] === "none") hidden.push(`${rel} ${selector}`);
    }
  }
  assert.ok(scrollRules >= 70, `scroll-container inventory shrank: ${scrollRules}`);
  // Only the dock hides its bar, replaced by the data-driven scroll-edge mask.
  assert.deepEqual(hidden.filter(entry => !entry.includes("dock")), []);
  assert.ok(hidden.length >= 1, "dock hidden-bar rule vanished from inventory");
  // Only drag surfaces claim touch-action:none; scroll containers never do.
  assert.deepEqual(
    claims.filter(entry => !/titlebar|resize/.test(entry)),
    [],
  );
});
