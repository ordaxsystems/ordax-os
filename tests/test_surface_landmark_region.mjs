import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

test("rail chrome is not complementary and its nav slot carries the name", async () => {
  const [layout, navigation, account] = await Promise.all([
    read("system/surface/ui/sidebar-layout.mjs"),
    read("system/surface/workspace/components/central/meridian-navigation.tsx"),
    read("system/surface/ui/sidebar-account.mjs"),
  ]);
  assert.doesNotMatch(layout, /<aside/);
  assert.match(layout, /slot\.key === "navigation" \? ` aria-label=/);
  assert.doesNotMatch(navigation, /<aside/);
  assert.match(navigation, /'aria-label':slot\.key==='navigation'\?t\('shell\.nav\.primaryAria'\)/);
  assert.doesNotMatch(account, /<section class="account sidebar-account"/);
  assert.doesNotMatch(account, /card\.setAttribute\("aria-label"/);
});

test("taskbar and dock are named groups, not contentinfo", async () => {
  const [shell, navigation, web] = await Promise.all([
    read("system/surface/ui/desktop-shell.mjs"),
    read("system/surface/workspace/components/central/meridian-navigation.tsx"),
    read("system/surface/workspace/components/web/shell.tsx"),
  ]);
  assert.doesNotMatch(shell, /<footer class="ordax-dock/);
  assert.match(shell, /<div class="ordax-dock[^>]*role="group" aria-label=/);
  assert.doesNotMatch(navigation, /<footer className="desktop-taskbar/);
  assert.match(navigation, /<div className="desktop-taskbar[^>]*role="group" aria-label=\{t\('shell\.nav\.bottomAria'\)\}/);
  assert.doesNotMatch(web, /<footer className="web-systembar"/);
  assert.match(web, /<nav className="web-dock" aria-label=/);
});

test("home wrapper does not duplicate main as a region; embedded store mints no page landmarks", async () => {
  const [shell, template, firstRun, central] = await Promise.all([
    read("system/surface/ui/desktop-shell.mjs"),
    read("system/surface/workspace/components/store/presentation/template.html"),
    read("system/surface/ui/first-run.mjs"),
    read("system/surface/workspace/components/central/central.tsx"),
  ]);
  assert.match(shell, /<section class="ordax-desktop">/);
  assert.doesNotMatch(template, /<(aside|header|footer)[ >]/);
  assert.match(template, /<nav id="navigation" aria-label=/);
  assert.match(firstRun, /el\(documentObject, "div", "ordax-first-run-progress"\)/);
  assert.match(central, /<main className="os-main" aria-label=\{t\('shell\.presentation\.centralTitle'\)\}>/);
});

test("every primary search field sits in a named search landmark", async () => {
  const files = [
    "system/surface/ui/desktop-shell.mjs",
    "system/surface/ui/spaces/presentation/view.mjs",
    "system/surface/workspace/components/central/meridian-navigation.tsx",
    "system/surface/workspace/components/central/desktop.tsx",
    "system/surface/workspace/components/store/presentation/template.html",
    "system/surface/workspace/components/web/launcher.tsx",
    "system/surface/workspace/components/web/pages.tsx",
    "system/surface/workspace/components/web/app-content.tsx",
  ];
  let total = 0;
  for (const file of files) {
    const source = await read(file);
    const named = source.match(/role="search" aria-label=/g) ?? [];
    assert.ok(named.length >= 1, `${file} has a named search landmark`);
    total += named.length;
  }
  assert.equal(total, 10);
});
