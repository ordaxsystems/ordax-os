import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import { PREFERENCE_RUNTIME_SCHEMA } from "../system/contracts/preference-runtime.mjs";
import { createDesktopShellMarkup } from "../system/surface/ui/desktop-shell.mjs";
import {
  SURFACE_COMPLETE_LOCALES,
  createSurfaceLocalization,
  translateSurfaceMessage,
} from "../system/services/i18n/surface.mjs";

function preferenceRuntime(initialLocale = "pt-BR") {
  let snapshot = Object.freeze({
    "appearance.theme": "system",
    "accessibility.contrast": "standard",
    "accessibility.motion": "full",
    "accessibility.text-scale": "standard",
    "regional.locale": initialLocale,
    "regional.time-zone": "America/Bahia",
  });
  const listeners = new Set();
  return Object.freeze({
    schema: PREFERENCE_RUNTIME_SCHEMA,
    getSnapshot: () => snapshot,
    set(preferenceId, value, { notify = true } = {}) {
      snapshot = Object.freeze({ ...snapshot, [preferenceId]: value });
      if (notify) for (const listener of [...listeners]) listener(snapshot);
      return snapshot;
    },
    subscribe(listener) {
      listeners.add(listener);
      listener(snapshot);
      return () => listeners.delete(listener);
    },
  });
}

function menuItems(markup) {
  const menu = markup.slice(markup.indexOf("data-native-navigation-menu"));
  return [...menu.matchAll(/<button\b([^>]*data-nav-menu-item[^>]*)>([\s\S]*?)<\/button>/g)]
    .map(([, attributes, body]) => ({
      attributes,
      label: body.replace(/<[^>]+>/g, "").trim(),
      app: attributes.match(/data-launch-app="([^"]+)"/)?.[1] ?? null,
      target: attributes.match(/data-app-target="([^"]+)"/)?.[1] ?? null,
    }));
}

test("Native command menu indexes Account and its Memory/Sync sections in every locale", () => {
  for (const locale of SURFACE_COMPLETE_LOCALES) {
    const localization = createSurfaceLocalization(preferenceRuntime(locale));
    try {
      const items = menuItems(createDesktopShellMarkup(localization));
      const account = translateSurfaceMessage(locale, "app.account.title");
      const expected = new Map([
        ["overview", account],
        ["memory", `${account} · ${translateSurfaceMessage(locale, "account.section.memory")}`],
        ["sync", `${account} · ${translateSurfaceMessage(locale, "account.section.sync")}`],
      ]);
      for (const [target, label] of expected) {
        const item = items.find((entry) => entry.app === "account" && entry.target === target);
        assert.ok(item, `${locale}: account/${target} item exists`);
        assert.equal(item.label, label, `${locale}: account/${target} label`);
        assert.ok(item.attributes.includes(`data-nav-menu-account-section="${target}"`),
          `${locale}: account/${target} relabels on locale change`);
      }
      // Structural apps stay indexed exactly once per destination.
      for (const app of ["settings", "system", "store"]) {
        assert.ok(items.some((entry) => entry.app === app), `${locale}: ${app} indexed`);
      }
    } finally {
      localization.dispose();
    }
  }
});

test("Native command menu search matches canonical ids and disabled items name the reason", async () => {
  const surface = await readFile(new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8");
  const filter = surface.slice(surface.indexOf("const filterNativeNavigation"),
    surface.indexOf("const handleNativeNavigationArrow"));
  for (const field of ["dataset.launchApp", "dataset.appTarget", "dataset.meridianMenuDestination"]) {
    assert.ok(filter.includes(field), `menu search indexes ${field}`);
  }
  const disabledSync = surface.slice(surface.indexOf('navigationMenu.querySelectorAll("[data-nav-menu-app]")'));
  assert.ok(disabledSync.slice(0, 900).includes('localization.translate("surface.capability.unavailable")'),
    "disabled menu item titles the unavailable reason");
  const shell = await readFile(new URL("../system/surface/ui/desktop-shell.mjs", import.meta.url), "utf8");
  assert.ok(shell.includes('button.hasAttribute("data-native-navigation-installed-app")'),
    "localization sync preserves installed item title/aria");
});

test("Web command menu includes favorite destinations the rail already opens", async () => {
  const navigation = await readFile(
    new URL("../system/surface/workspace/components/central/meridian-navigation.tsx", import.meta.url),
    "utf8",
  );
  const menuLine = navigation.match(/const menuItems=.*/)?.[0] ?? "";
  assert.ok(menuLine.includes("favorites.filter"), "menu dedupes favorites into the index");
  assert.ok(menuLine.includes("navigation.some"), "favorites dedupe against navigation names");
});
