import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import { PREFERENCE_RUNTIME_SCHEMA } from "../system/contracts/preference-runtime.mjs";
import { createDesktopShellMarkup } from "../system/surface/ui/desktop-shell.mjs";
import { nativeHomeInstalledApps } from "../system/surface/ui/application-presentations.mjs";
import {
  SURFACE_COMPLETE_LOCALES,
  createSurfaceLocalization,
  translateSurfaceMessage,
} from "../system/services/i18n/surface.mjs";

function preferenceRuntime(initialLocale = "pt-BR") {
  const snapshot = Object.freeze({
    "appearance.theme": "system",
    "accessibility.contrast": "standard",
    "accessibility.motion": "full",
    "accessibility.text-scale": "standard",
    "regional.locale": initialLocale,
    "regional.time-zone": "America/Bahia",
  });
  return Object.freeze({
    schema: PREFERENCE_RUNTIME_SCHEMA,
    getSnapshot: () => snapshot,
    set() {},
    subscribe: () => () => {},
  });
}

function homeMarkup(locale = "pt-BR") {
  const localization = createSurfaceLocalization(preferenceRuntime(locale));
  try {
    return createDesktopShellMarkup(localization);
  } finally {
    localization.dispose();
  }
}

test("Home action grid renders the add tile the installed-apps projection anchors on", () => {
  for (const locale of SURFACE_COMPLETE_LOCALES) {
    const markup = homeMarkup(locale);
    const grid = markup.slice(
      markup.indexOf("ordax-home-action-grid"),
      markup.indexOf("ordax-home-aside"),
    );
    const anchors = [...grid.matchAll(/<button\b([^>]*ordax-home-add-app[^>]*)>([\s\S]*?)<\/button>/g)];
    assert.equal(anchors.length, 1, `${locale}: exactly one add tile in the Home grid`);
    assert.match(anchors[0][1], /data-launcher-toggle/, `${locale}: add tile opens the launcher`);
    const label = translateSurfaceMessage(locale, "home.apps.add");
    assert.ok(anchors[0][2].includes(`data-home-copy="home.apps.add">${label}<`), `${locale}: visible add label`);
    assert.ok(anchors[0][1].includes(`aria-label="${label}"`), `${locale}: accessible add name`);
  }
});

test("installed Home tiles project from the catalog and anchor before the add tile", async () => {
  const installedApp = (id) => ({
    id,
    title: id,
    monogram: "N",
    component: { kind: "app", releaseMode: "component-slot" },
    panels: [{ kind: "extension", extensionId: id }],
  });
  const apps = ["assistant", "notes-x", "draw-x", "mail-x", "maps-x", "extra-x"].map(installedApp);
  const catalog = {
    list: () => apps,
    get: (id) => apps.find((app) => app.id === id) ?? null,
    isAvailable: () => true,
  };
  assert.deepEqual(
    nativeHomeInstalledApps(catalog, []).map((app) => app.id),
    ["notes-x", "draw-x", "mail-x", "maps-x"],
    "assistant keeps its dedicated tile and the projection caps at four",
  );
  const surface = await readFile(new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8");
  const render = surface.slice(
    surface.indexOf("const renderHomeInstalledApps"),
    surface.indexOf("const renderNativeNavigationInstalledApps"),
  );
  assert.match(render, /querySelector\("\.ordax-home-add-app"\)/, "render anchors on the add tile");
  assert.match(render, /addAppButton\.before\(button\)/, "installed tiles land before the add tile");
  assert.match(render, /addAppButton\.focus\(/, "removing the focused tile rescues focus to the add tile");
});

test("every visible Home card button carries an action and status rows keep their destinations", () => {
  const markup = homeMarkup();
  const panel = markup.slice(
    markup.indexOf("ordax-home-panel"),
    markup.indexOf("ordax-desktop-shortcuts"),
  );
  const buttons = [...panel.matchAll(/<button\b([^>]*)>/g)].map((match) => match[1]);
  assert.ok(buttons.length > 20, "Home panel inventory is not empty");
  for (const attributes of buttons) {
    if (/\bhidden\b/.test(attributes)) continue;
    // A destination this host cannot open stays visible only as a disabled,
    // explicitly unavailable card; it must never look actionable.
    if (/\bdisabled\b/.test(attributes)) {
      assert.match(attributes, /data-destination-unavailable/, `disabled Home card not labelled unavailable: ${attributes}`);
      assert.match(attributes, /aria-disabled="true"/, `disabled Home card without aria-disabled: ${attributes}`);
      continue;
    }
    assert.match(
      attributes,
      /data-(?:launch-app|launcher-toggle|quick-panel-toggle|navigation-menu-toggle|home-status-toggle)/,
      `Home card without an action: ${attributes}`,
    );
  }
  assert.deepEqual(
    [...panel.matchAll(/data-home-status-value="([^"]+)"/g)].map((match) => match[1]),
    ["internet", "account", "sync", "storage", "updates"],
    "status card rows",
  );
  assert.deepEqual(
    [...panel.matchAll(/class="ordax-home-destination"[^>]*data-meridian-destination="([^"]+)"/g)]
      .map((match) => match[1]),
    ["spaces", "devices", "store"],
    "explore destination cards",
  );
});
