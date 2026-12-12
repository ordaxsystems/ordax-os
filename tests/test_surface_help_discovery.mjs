import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

// Help/discovery inventory: every announced shortcut and help destination in
// the mounted Surface, with the live handler or destination that backs it.
// A new announcement must be registered here with its backing owner.
const ANNOUNCED = [
  // [announcement file, announcement needle, backing file, backing needle]
  ["system/surface/ui/desktop-shell.mjs", "<kbd>Ctrl K</kbd>",
   "system/surface/ui/surface.mjs", "event.key.toLocaleLowerCase() === \"k\""],
  ["system/surface/ui/desktop-shell.mjs", "<kbd>Esc</kbd>",
   "system/surface/ui/surface.mjs", "event.key === \"Escape\" && state.launcherOpen"],
  // Announcement copy lives in the catalog (pt-BR: 'Buscar · Ctrl K').
  ["system/surface/workspace/components/central/meridian-navigation.tsx", "t('shell.nav.searchShortcut')",
   "system/surface/workspace/components/central/meridian-navigation.tsx", "event.key.toLowerCase()==='k'"],
  ["system/surface/workspace/components/web/shell.tsx", "web.shell.chrome.searchAppsTitle",
   "system/surface/workspace/components/web/shell.tsx", "event.key.toLowerCase() === 'k'"],
  ["system/surface/workspace/components/store/presentation/template.html", "<kbd>/</kbd>",
   "system/surface/workspace/components/store/presentation/app.js", "e.key==='/'"],
  // "depois em Ajustes" help promises: locale/time-zone, local protection
  // and account connection all have a real Settings destination.
  ["system/surface/ui/first-run.mjs", "Você pode mudar tudo isso depois em Ajustes.",
   "system/surface/ui/settings-overview-controls.mjs", "\"regional.locale\""],
  ["system/surface/ui/first-run.mjs", "configure a proteção agora ou depois em Ajustes.",
   "system/surface/ui/settings-overview-controls.mjs", "assertLocalSessionPort(localSession)"],
];

test("every announced shortcut and help destination has a live backing owner", () => {
  for (const [file, needle, backingFile, backingNeedle] of ANNOUNCED) {
    assert.ok(read(file).includes(needle), `announcement missing: ${file} ${needle}`);
    assert.ok(
      read(backingFile).includes(backingNeedle),
      `announced help without backing owner: ${needle} -> ${backingFile}`,
    );
  }
});

test("first run never invites voice setup while voice input is unavailable", () => {
  const firstRun = read("system/surface/ui/first-run.mjs");
  const catalog = read("system/services/i18n/first-run.mjs");
  // The Spaces describe control honestly labels voice unavailable and the
  // mount options carry no voice port, so no copy may invite speaking.
  assert.ok(firstRun.includes("Entrada por voz ainda não está disponível"));
  for (const source of [firstRun, catalog]) {
    assert.ok(!source.includes("configurar falando"), "voice setup invitation returned");
    assert.ok(!source.includes("ordax-first-run-voice-hint"), "voice hint returned");
  }
  assert.ok(!read("system/surface/ui/first-run.css").includes("voice-hint"));
});
