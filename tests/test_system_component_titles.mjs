import assert from "node:assert/strict";
import test from "node:test";

import { listSystemComponents } from "../system/apps/component-catalog.mjs";
import { translateSurfaceMessage,
  loadSurfaceLocale,
} from "../system/services/i18n/surface.mjs";

// es-ES/de-DE/fr-FR tables load lazily (see surface-locale-tables.mjs);
// preload them so synchronous translation assertions see real tables.
await Promise.all(["es-ES", "de-DE", "fr-FR"].map((locale) => loadSurfaceLocale(locale)));

import { COMPONENT_TITLE_MESSAGE_IDS } from "../system/surface/ui/system-overview-controls.mjs";

// The System window renders each component's title through
// COMPONENT_TITLE_MESSAGE_IDS and falls back to the raw manifest title
// (pt-BR) for any id missing from the map. Every live component id must
// therefore have an entry whose key resolves in all five locales.
test("every live system component has a localized title", () => {
  const components = listSystemComponents();
  assert.ok(components.length > 0, "system component list cannot be empty");
  for (const component of components) {
    const messageId = COMPONENT_TITLE_MESSAGE_IDS[component.id];
    assert.ok(
      typeof messageId === "string" && messageId.length > 0,
      `${component.id} needs a title message id (raw fallback would render ${JSON.stringify(component.title)})`,
    );
    for (const locale of ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"]) {
      const translated = translateSurfaceMessage(locale, messageId);
      assert.ok(
        typeof translated === "string" && translated.trim().length > 0,
        `${component.id}/${locale} title resolves`,
      );
    }
  }
});

test("the Store component title resolves to the localized Store name", () => {
  assert.equal(COMPONENT_TITLE_MESSAGE_IDS.store, "app.store.title");
  assert.equal(translateSurfaceMessage("pt-BR", "app.store.title"), "Loja");
  assert.equal(translateSurfaceMessage("en-US", "app.store.title"), "Store");
  assert.equal(translateSurfaceMessage("es-ES", "app.store.title"), "Tienda");
  assert.equal(translateSurfaceMessage("de-DE", "app.store.title"), "Store");
  assert.equal(translateSurfaceMessage("fr-FR", "app.store.title"), "Boutique");
});
