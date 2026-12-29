import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

// Label rule: the visible label is the accessible name, a name only exists
// where naming is allowed, and row text next to a toggle acts as its label.
const root = fileURLToPath(new URL("..", import.meta.url));
const files = [];
function walk(dir) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path);
    else if (/\.(mjs|js|tsx|ts|jsx|html)$/.test(entry)) files.push(path);
  }
}
walk(join(root, "system/surface/ui"));
walk(join(root, "system/surface/workspace"));
const read = (rel) => readFileSync(join(root, rel), "utf8");

// Naming is prohibited on generic elements: an aria-label on a div/span
// without a role is ignored by assistive technology. Two sites are owned
// by queued sweeps (avatar role="img", storage track made decorative) and
// are allowlisted until that queue lands.
const QUEUED_GENERIC_NAMES = [
  'className="avatar" aria-label={displayName}',
  'class="storage-track storage-unavailable" data-sidebar-storage aria-label=',
];

test("no aria-label or aria-labelledby sits on a generic element without a role", () => {
  const offenders = [];
  for (const file of files) {
    const text = readFileSync(file, "utf8");
    for (const match of text.matchAll(/<(div|span)\b[^>]{0,400}?>/g)) {
      const tag = match[0];
      if (!/aria-label(ledby)?\s*=/.test(tag)) continue;
      if (/\brole\s*=/.test(tag) || /aria-hidden/.test(tag)) continue;
      if (QUEUED_GENERIC_NAMES.some((known) => tag.includes(known))) continue;
      offenders.push(`${relative(root, file)}: ${tag.replace(/\s+/g, " ").slice(0, 160)}`);
    }
  }
  assert.deepEqual(offenders, []);
});

test("the desktop apps shortcut is named by its visible label in every locale", () => {
  const shell = read("system/surface/ui/desktop-shell.mjs");
  const shortcut = shell.match(/data-desktop-app="apps"[^>]*>[\s\S]{0,200}?<\/button>/)[0];
  const ariaKey = shortcut.match(/aria-label="\$\{t\("([^"]+)"\)\}"/)[1];
  const visibleKey = shortcut.match(/<span>\$\{t\("([^"]+)"\)\}<\/span>/)[1];
  assert.equal(ariaKey, visibleKey, "label-in-name: name must contain the visible text");
});

test("search fields are named, never by placeholder alone", () => {
  const shell = read("system/surface/ui/desktop-shell.mjs");
  const navSearch = shell.match(/<input type="search" data-native-navigation-query[^>]*>/)[0];
  assert.match(navSearch, /aria-label=/);
  const picker = read("system/surface/workspace/components/central/home-space-picker.tsx");
  assert.match(picker, /<label htmlFor=\{selectId\}>/);
  assert.doesNotMatch(picker, /<select[^>]*aria-label=/, "visible label names the select");
});

test("toggle row text acts as the label and verb-named actions are plain buttons", () => {
  const firstRun = read("system/surface/ui/first-run.mjs");
  assert.match(firstRun, /ordax-first-run-aura-row-copy-toggle/);
  assert.match(firstRun, /copy\.addEventListener\("click", \(\) => control\.click\(\)\)/);
  const settings = read("system/surface/ui/settings-overview-controls.mjs");
  assert.match(settings, /kit\.toggle\(\{ on: quiet, name: t\("settings\.notifications\.dnd\.title"\)/);
  assert.match(read("system/surface/ui/page-kit.mjs"), /const toggle = [\s\S]*?setAttribute\("aria-label", name\)/,
    "a switch is named by the setting");
  const connector = settings.slice(settings.indexOf("settingsConnectorToggle") - 400, settings.indexOf("settingsConnectorToggle") + 200);
  assert.doesNotMatch(connector, /role", "switch"|aria-checked/, "a switch is named by the setting, not by the verb");
});
