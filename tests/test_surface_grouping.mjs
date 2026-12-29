import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

// Every mounted choice set: container class -> label expression that must
// name its role="group" in the owning file.
const GROUPS = [
  ["system/surface/ui/first-run.mjs", "ordax-first-run-security-methods", '"Como desbloquear"'],
  ["system/surface/ui/first-run.mjs", "ordax-first-run-network-list", '"Redes Wi-Fi"'],
  ["system/surface/ui/network-quick-panel.mjs", "ordax-quick-network-list", '"Wi-Fi"'],
  ["system/surface/ui/memory-review-controls.mjs", "ordax-memory-review-owners", "copy.ownerGroup"],
  ["system/surface/ui/surface.mjs", "ordax-preference-choices", "aria-label\", title"],
];

test("native choice sets are named groups", () => {
  for (const [file, cls, label] of GROUPS) {
    const source = read(file);
    const at = Math.max(source.indexOf(`"div", "${cls}"`), source.indexOf(`element("div", "${cls}"`));
    assert.ok(at >= 0, `${cls} exists in ${file}`);
    // Wide enough for the settings if/else that upgrades the theme
    // choice to a radiogroup while other choice sets stay plain groups.
    const window = source.slice(at, at + 720);
    assert.match(window, /setAttribute\("role", "group"\)/, `${cls} is a group`);
    assert.ok(window.includes(label), `${cls} group is named by ${label}`);
  }
});

test("choice sets of a page are named groups, by construction", () => {
  const kit = read("system/surface/ui/page-kit.mjs");
  assert.match(kit, /const choices = \(label, items/);
  assert.match(kit, /element\.setAttribute\("aria-label", label\)/);
  const settings = read("system/surface/ui/settings-overview-controls.mjs");
  assert.match(settings, /kit\.choices\(title, buttons/);
  assert.match(settings, /kit\.choices\(t\("settings\.keyboard\.title"\), buttons\)/);
  assert.match(settings, /kit\.group\("Wi-Fi", rows/);
});

test("preference-choice group label follows the panel title on repaint", () => {
  const source = read("system/surface/ui/surface.mjs");
  assert.match(source, /syncAttribute\(choices, "aria-label", panelCopy\(localization, app, index, "title"\)\)/);
});

test("react segmented toggles are named groups", () => {
  assert.match(read("system/surface/workspace/components/intelligence/results.tsx"),
    /className="oi-seg" role="group" aria-label=/);
  const web = read("system/surface/workspace/components/web/app-content.tsx");
  assert.match(web, /<div role="group" aria-label=\{t\('web\.shell\.files\.viewGroup'\)\}>/);
  // The group covers only the two layout toggles, not the Novo action.
  assert.ok(web.indexOf("web.shell.files.viewGroup") < web.indexOf("web.shell.files.viewGrid"));
  assert.ok(web.indexOf("</div><Button disabled") > web.indexOf("web.shell.files.viewList"));
});

test("memory owner group copy exists in all five locales and is required", () => {
  const catalog = read("system/services/i18n/catalog/account.mjs")
    + read("system/services/i18n/catalog/account-memory-spaces-locales.mjs");
  assert.equal(catalog.split('"account.memory.review.ownerGroup"').length - 1, 5);
  assert.match(read("system/surface/ui/memory-review-controls.mjs"), /"ownerGroup",/);
  assert.match(read("system/surface/ui/account-overview-controls.mjs"),
    /ownerGroup: t\("account\.memory\.review\.ownerGroup"\)/);
});
