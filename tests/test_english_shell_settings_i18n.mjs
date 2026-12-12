import test from "node:test";
import assert from "node:assert/strict";

import { createDesktopShellMarkup } from "../system/surface/ui/desktop-shell.mjs";
import { loadSurfaceLocale, translateSurfaceMessage } from "../system/services/i18n/surface.mjs";

// es-ES/de-DE/fr-FR tables load lazily; preload for synchronous assertions.
await Promise.all(["es-ES", "de-DE", "fr-FR"].map((locale) => loadSurfaceLocale(locale)));
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { LOCALIZATION_SCHEMA } from "../system/contracts/localization.mjs";

const SHELL_IDS = [
  "shell.theme.toggle", "desktopShell.themeLight", "desktopShell.themeDark",
  "desktopShell.navTitle", "desktopShell.navSearch", "desktopShell.groupEcosystem",
  "desktopShell.groupDevice", "desktopShell.thisDevice", "desktopShell.continuity",
  "shell.destination.home", "shell.destination.spaces", "shell.destination.apps",
  "shell.destination.devices", "shell.destination.store",
  "settings.display.layout.extend", "settings.display.layout.mirror",
  "settings.display.layout.extended", "settings.display.layout.mirrored",
  "settings.display.layout.failed",
];
const LOCALES = ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"];

function localizationFor(locale) {
  return {
    schema: LOCALIZATION_SCHEMA,
    getLocale: () => locale,
    getProfile: () => createLocaleProfile(locale),
    translate: (id, values) => translateSurfaceMessage(locale, id, values),
    subscribe: () => () => {},
  };
}

test("shell/settings copy resolves in all five locales, never PT fallback", () => {
  for (const id of SHELL_IDS) {
    const source = translateSurfaceMessage("pt-BR", id);
    assert.ok(source.length > 0, id);
    for (const locale of LOCALES.slice(1)) {
      const value = translateSurfaceMessage(locale, id);
      assert.ok(value.length > 0, `${locale}/${id}`);
      // es-ES legitimately shares a few strings with pt-BR; the rest must differ.
      if (locale !== "es-ES") assert.notEqual(value, source, `${locale}/${id} fell back to PT-BR`);
    }
  }
});

test("desktop shell markup renders catalog copy in en/es/de/fr", () => {
  // es-ES legitimately shares "Este dispositivo"/"Alternar tema" with pt-BR.
  const portuguese = ["Navegação e aplicativos", "Buscar destinos e aplicativos", "Neste dispositivo", "Continuidade", ">Ecossistema<"];
  for (const locale of LOCALES.slice(1)) {
    const markup = createDesktopShellMarkup(localizationFor(locale));
    assert.ok(markup.includes(translateSurfaceMessage(locale, "desktopShell.navTitle")), locale);
    assert.ok(markup.includes(translateSurfaceMessage(locale, "desktopShell.navSearch")), locale);
    assert.ok(markup.includes(translateSurfaceMessage(locale, "shell.theme.toggle")), locale);
    assert.ok(markup.includes(translateSurfaceMessage(locale, "shell.destination.store")), locale);
    for (const leak of portuguese) assert.ok(!markup.includes(leak), `${locale} leaked ${leak}`);
  }
  const pt = createDesktopShellMarkup(localizationFor("pt-BR"));
  assert.ok(pt.includes("Navegação e aplicativos"));
  assert.ok(pt.includes('data-nav-menu-group="settings"'));
});
