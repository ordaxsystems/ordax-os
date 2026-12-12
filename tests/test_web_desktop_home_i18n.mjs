import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { translateSurfaceMessage, loadSurfaceLocale } from "../system/services/i18n/surface.mjs";
await Promise.all(["es-ES","de-DE","fr-FR"].map((l) => loadSurfaceLocale(l)));
import {
  WEB_DESKTOP_HOME_SOURCE_MESSAGES,
  WEB_DESKTOP_HOME_ENGLISH_MESSAGES,
} from "../system/services/i18n/catalog/web-desktop-home.mjs";
import {
  WEB_DESKTOP_HOME_SPANISH_MESSAGES,
  WEB_DESKTOP_HOME_GERMAN_MESSAGES,
  WEB_DESKTOP_HOME_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/web-desktop-home-locales.mjs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const favorites = read("system/surface/workspace/components/central/favorite-shortcuts.tsx");
const home = read("system/surface/workspace/components/central/meridian-home.tsx");
const LOCALES = ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"];

test("web desktop home catalog is complete in all five locales", () => {
  const tables = [
    WEB_DESKTOP_HOME_SOURCE_MESSAGES,
    WEB_DESKTOP_HOME_ENGLISH_MESSAGES,
    WEB_DESKTOP_HOME_SPANISH_MESSAGES,
    WEB_DESKTOP_HOME_GERMAN_MESSAGES,
    WEB_DESKTOP_HOME_FRENCH_MESSAGES,
  ];
  const keys = Object.keys(tables[0]).sort();
  assert.ok(keys.length >= 56);
  for (const table of tables) assert.deepEqual(Object.keys(table).sort(), keys);
  // Every key resolves through the shared surface table, never falling
  // back to Portuguese outside pt-BR (except cognates like Internet).
  for (const key of keys) {
    LOCALES.forEach((locale, index) => {
      // Exact table value (with interpolation), proving no pt-BR fallback;
      // cognates like es "Editar" are legitimate translations.
      assert.equal(translateSurfaceMessage(locale, key, { status: "X" }),
        tables[index][key].replace("{status}", "X"), `${locale} ${key}`);
    });
  }
});

test("favorite-shortcuts and meridian-home follow the locale preference", () => {
  for (const source of [favorites, home]) {
    // Translator comes from the preferences composition (useWebPreferences
    // exposes locale + t bound to the regional locale preference).
    assert.match(source, /useWebPreferences/);
    assert.doesNotMatch(source, /SURFACE_SOURCE_LOCALE/);
  }
  // Date and greeting follow the chosen locale, not a hardcoded pt-BR.
  assert.match(home, /DateTimeFormat\(locale,\{timeZone,weekday:'long'/);
  assert.doesNotMatch(home, /DateTimeFormat\('pt-BR'/);
  assert.match(home, /const \{snapshot:preferences,t,locale\}=useWebPreferences\(\);/);
  // No accented display copy remains outside canonical onOpen targets.
  for (const line of home.split("\n")) {
    if (/[À-ÿ]/.test(line)) assert.match(line, /onOpen\(|target:/, line.trim());
  }
  assert.doesNotMatch(favorites, /[À-ÿ]/);
});

test("canonical window identity is unchanged by display localization", () => {
  // Favorites still open by canonical destination name; only the tile
  // label is localized.
  assert.match(favorites, /onOpen\(getWindowTitle\(item\.name\)\)/);
  assert.match(favorites, /favoriteName\(item\)/);
  for (const target of ["Espaços", "Dispositivos", "Loja", "Projetos", "Arquivos",
    "Atividades", "Minha conta", "Configurações"]) {
    assert.ok(home.includes(`onOpen('${target}')`)
      || home.includes(`target:'${target}'`), target);
  }
  // Persistence states keep distinct localized messages.
  const states = ["not-written", "pending", "saved", "session-only"]
    .map((state) => translateSurfaceMessage("en-US", `webFavorites.persistence.${state}`));
  assert.equal(new Set(states).size, 4);
});
