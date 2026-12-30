import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import { PREFERENCE_RUNTIME_SCHEMA } from "../system/contracts/preference-runtime.mjs";
import { createDesktopShellMarkup } from "../system/surface/ui/desktop-shell.mjs";
import { getDesktopShortcutGlyphMarkup } from "../system/services/surface/desktop-shortcut-glyphs.mjs";
import {
  SURFACE_COMPLETE_LOCALES,
  SURFACE_ENGLISH_TARGET_LOCALE,
  SURFACE_SOURCE_LOCALE,
  createSurfaceLocalization,
  surfaceCatalogCoverage,
  translateSurfaceMessage,
  loadSurfaceLocale,
} from "../system/services/i18n/surface.mjs";

// es-ES/de-DE/fr-FR tables load lazily (see surface-locale-tables.mjs);
// preload them so synchronous translation assertions see real tables.
await Promise.all(["es-ES", "de-DE", "fr-FR"].map((locale) => loadSurfaceLocale(locale)));

import {
  SURFACE_SHELL_SPANISH_MESSAGES,
  SURFACE_SHELL_GERMAN_MESSAGES,
  SURFACE_SHELL_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/shell-locales.mjs";
import {
  SURFACE_SETTINGS_PREFERENCE_SPANISH_MESSAGES,
  SURFACE_SETTINGS_PREFERENCE_GERMAN_MESSAGES,
  SURFACE_SETTINGS_PREFERENCE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/settings-preference-locales.mjs";
import {
  SURFACE_SETTINGS_SECTION_SPANISH_MESSAGES,
  SURFACE_SETTINGS_SECTION_GERMAN_MESSAGES,
  SURFACE_SETTINGS_SECTION_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/settings-section-locales.mjs";
import {
  SURFACE_SETTINGS_HOST_SPANISH_MESSAGES,
  SURFACE_SETTINGS_HOST_GERMAN_MESSAGES,
  SURFACE_SETTINGS_HOST_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/settings-host-locales.mjs";
import {
  SURFACE_NETWORK_SPANISH_MESSAGES,
  SURFACE_NETWORK_GERMAN_MESSAGES,
  SURFACE_NETWORK_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/network-locales.mjs";
import {
  SURFACE_NOTIFICATIONS_SPANISH_MESSAGES,
  SURFACE_NOTIFICATIONS_GERMAN_MESSAGES,
  SURFACE_NOTIFICATIONS_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/notifications-locales.mjs";
import {
  SURFACE_POWER_SPANISH_MESSAGES,
  SURFACE_POWER_GERMAN_MESSAGES,
  SURFACE_POWER_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/power-locales.mjs";
import {
  SURFACE_STORE_SPANISH_MESSAGES,
  SURFACE_STORE_GERMAN_MESSAGES,
  SURFACE_STORE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/store-locales.mjs";
import {
  SURFACE_CORE_SPANISH_MESSAGES,
  SURFACE_CORE_GERMAN_MESSAGES,
  SURFACE_CORE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/core-locales.mjs";
import {
  SURFACE_SYSTEM_OVERVIEW_SPANISH_MESSAGES,
  SURFACE_SYSTEM_OVERVIEW_GERMAN_MESSAGES,
  SURFACE_SYSTEM_OVERVIEW_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/system-overview-locales.mjs";
import {
  SURFACE_SYSTEM_UPDATES_SPANISH_MESSAGES,
  SURFACE_SYSTEM_UPDATES_GERMAN_MESSAGES,
  SURFACE_SYSTEM_UPDATES_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/system-updates-locales.mjs";
import {
  SURFACE_SYSTEM_COMPONENTS_RECOVERY_SPANISH_MESSAGES,
  SURFACE_SYSTEM_COMPONENTS_RECOVERY_GERMAN_MESSAGES,
  SURFACE_SYSTEM_COMPONENTS_RECOVERY_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/system-components-recovery-locales.mjs";
import {
  SURFACE_SYSTEM_AUX_SPANISH_MESSAGES,
  SURFACE_SYSTEM_AUX_GERMAN_MESSAGES,
  SURFACE_SYSTEM_AUX_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/system-aux-locales.mjs";
import {
  SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_SPANISH_MESSAGES,
  SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_GERMAN_MESSAGES,
  SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/system-diagnostics-update-locales.mjs";
import {
  SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_SPANISH_MESSAGES,
  SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_GERMAN_MESSAGES,
  SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/system-diagnostics-actions-locales.mjs";
import {
  SURFACE_SYSTEM_DIAGNOSTICS_STATUS_SPANISH_MESSAGES,
  SURFACE_SYSTEM_DIAGNOSTICS_STATUS_GERMAN_MESSAGES,
  SURFACE_SYSTEM_DIAGNOSTICS_STATUS_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/system-diagnostics-status-locales.mjs";
import {
  SURFACE_ACCOUNT_CORE_SPANISH_MESSAGES,
  SURFACE_ACCOUNT_CORE_GERMAN_MESSAGES,
  SURFACE_ACCOUNT_CORE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/account-core-locales.mjs";
import {
  SURFACE_ACCOUNT_MEMORY_SPACES_SPANISH_MESSAGES,
  SURFACE_ACCOUNT_MEMORY_SPACES_GERMAN_MESSAGES,
  SURFACE_ACCOUNT_MEMORY_SPACES_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/account-memory-spaces-locales.mjs";
import {
  SURFACE_ACCOUNT_PROFILES_CARD_SPANISH_MESSAGES,
  SURFACE_ACCOUNT_PROFILES_CARD_GERMAN_MESSAGES,
  SURFACE_ACCOUNT_PROFILES_CARD_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/account-profiles-card-locales.mjs";
import {
  SURFACE_SETTINGS_OPERATIONAL_SPANISH_MESSAGES,
  SURFACE_SETTINGS_OPERATIONAL_GERMAN_MESSAGES,
  SURFACE_SETTINGS_OPERATIONAL_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/settings-operational-locales.mjs";
import {
  SURFACE_HOME_SPANISH_MESSAGES,
  SURFACE_HOME_GERMAN_MESSAGES,
  SURFACE_HOME_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/home-locales.mjs";
import {
  SURFACE_SHELL_PREVIEW_SPANISH_MESSAGES,
  SURFACE_SHELL_PREVIEW_GERMAN_MESSAGES,
  SURFACE_SHELL_PREVIEW_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/shell-preview-locales.mjs";
import {
  SURFACE_MERIDIAN_SYSTEM_FIXTURE_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_SYSTEM_FIXTURE_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_SYSTEM_FIXTURE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-system-fixture-locales.mjs";
import {
  SURFACE_MERIDIAN_UPDATE_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_UPDATE_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_UPDATE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-update-locales.mjs";
import {
  SURFACE_MERIDIAN_RECOVERY_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_RECOVERY_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_RECOVERY_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-recovery-locales.mjs";
import {
  SURFACE_MERIDIAN_IDENTITY_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_IDENTITY_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_IDENTITY_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-identity-locales.mjs";
import {
  SURFACE_MERIDIAN_POWER_STORAGE_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_POWER_STORAGE_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_POWER_STORAGE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-power-storage-locales.mjs";
import {
  SURFACE_MERIDIAN_FILES_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_FILES_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_FILES_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-files-locales.mjs";
import {
  SURFACE_MERIDIAN_STORE_PROFILE_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_STORE_PROFILE_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_STORE_PROFILE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-store-profile-locales.mjs";
import {
  SURFACE_MERIDIAN_SPACE_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_SPACE_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_SPACE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-space-locales.mjs";
import {
  SURFACE_MERIDIAN_INTELLIGENCE_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_INTELLIGENCE_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_INTELLIGENCE_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-intelligence-locales.mjs";
import {
  SURFACE_MERIDIAN_SETTINGS_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_SETTINGS_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_SETTINGS_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-settings-locales.mjs";
import {
  SURFACE_MERIDIAN_DEVICE_COMMUNICATION_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_DEVICE_COMMUNICATION_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_DEVICE_COMMUNICATION_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-device-communication-locales.mjs";
import {
  SURFACE_MERIDIAN_SPACE_EXAMPLES_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_SPACE_EXAMPLES_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_SPACE_EXAMPLES_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-space-examples-locales.mjs";
import {
  SURFACE_MERIDIAN_JOURNEY_VIEW_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_JOURNEY_VIEW_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_JOURNEY_VIEW_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-journey-view-locales.mjs";
import {
  SURFACE_MERIDIAN_SPACES_UI_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_SPACES_UI_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_SPACES_UI_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-spaces-ui-locales.mjs";
import {
  SURFACE_MERIDIAN_NATIVE_COMMON_SPANISH_MESSAGES,
  SURFACE_MERIDIAN_NATIVE_COMMON_GERMAN_MESSAGES,
  SURFACE_MERIDIAN_NATIVE_COMMON_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/meridian-native-common-locales.mjs";
import {
  SURFACE_OWNER_SYSTEM_PANELS_SPANISH_MESSAGES,
  SURFACE_OWNER_SYSTEM_PANELS_GERMAN_MESSAGES,
  SURFACE_OWNER_SYSTEM_PANELS_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/owner-system-panels-locales.mjs";
import {
  WEB_DESKTOP_HOME_SPANISH_MESSAGES,
  WEB_DESKTOP_HOME_GERMAN_MESSAGES,
  WEB_DESKTOP_HOME_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/web-desktop-home-locales.mjs";
import {
  WEB_PROFILE_LAUNCHER_SPANISH_MESSAGES,
  WEB_PROFILE_LAUNCHER_GERMAN_MESSAGES,
  WEB_PROFILE_LAUNCHER_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/web-profile-launcher-locales.mjs";
import {
  SURFACE_WEB_CENTRAL_SPANISH_MESSAGES,
  SURFACE_WEB_CENTRAL_GERMAN_MESSAGES,
  SURFACE_WEB_CENTRAL_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/web-central-locales.mjs";
import {
  SURFACE_WEB_HOME_SPACES_SPANISH_MESSAGES,
  SURFACE_WEB_HOME_SPACES_GERMAN_MESSAGES,
  SURFACE_WEB_HOME_SPACES_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/web-home-spaces-locales.mjs";
import {
  SURFACE_WEB_AURA_SPANISH_MESSAGES,
  SURFACE_WEB_AURA_GERMAN_MESSAGES,
  SURFACE_WEB_AURA_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/web-aura-locales.mjs";
import {
  SURFACE_WEB_SHELL_SPANISH_MESSAGES,
  SURFACE_WEB_SHELL_GERMAN_MESSAGES,
  SURFACE_WEB_SHELL_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/web-shell-locales.mjs";
import {
  SURFACE_WEB_STORE_ACCOUNT_SPANISH_MESSAGES,
  SURFACE_WEB_STORE_ACCOUNT_GERMAN_MESSAGES,
  SURFACE_WEB_STORE_ACCOUNT_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/web-store-account-locales.mjs";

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
    getSnapshot() {
      return snapshot;
    },
    set(preferenceId, value, { notify = true } = {}) {
      snapshot = Object.freeze({ ...snapshot, [preferenceId]: value });
      if (notify) {
        for (const listener of [...listeners]) listener(snapshot);
      }
      return snapshot;
    },
    subscribe(listener) {
      listeners.add(listener);
      listener(snapshot);
      return () => listeners.delete(listener);
    },
  });
}

test("Surface localization reads the live regional locale synchronously", () => {
  const preferences = preferenceRuntime();
  const localization = createSurfaceLocalization(preferences);

  assert.equal(localization.getLocale(), "pt-BR");
  assert.deepEqual(localization.getProfile(), {
    schema: "ordax.locale-profile/1",
    locale: "pt-BR",
    language: "pt",
    script: "Latn",
    region: "BR",
    direction: "ltr",
  });
  assert.equal(localization.translate("app.files.title"), "Arquivos");

  preferences.set("regional.locale", "en-US", { notify: false });
  assert.equal(localization.getLocale(), "en-US");
  assert.equal(localization.getProfile().direction, "ltr");
  assert.equal(localization.translate("app.files.title"), "Files");
  assert.equal(
    localization.translate("surface.window.close", { app: "Files" }),
    "Close Files",
  );

  localization.dispose();
});

test("localization subscribers observe preference changes without owning another locale state", () => {
  const preferences = preferenceRuntime();
  const localization = createSurfaceLocalization(preferences);
  const observed = [];
  const unsubscribe = localization.subscribe((locale) => observed.push(locale));

  preferences.set("regional.locale", "en-US");
  preferences.set("regional.locale", "en-US");
  preferences.set("regional.locale", "es-ES");

  assert.deepEqual(observed, ["pt-BR", "en-US", "es-ES"]);
  assert.equal(localization.getLocale(), "es-ES");
  assert.equal(
    localization.translate("surface.launcher.empty"),
    "No se han encontrado aplicaciones.",
  );

  unsubscribe();
  localization.dispose();
});

test("catalog coverage reports exact translation separately from launch-complete locale policy", () => {
  assert.equal(SURFACE_SOURCE_LOCALE, "pt-BR");
  assert.equal(SURFACE_ENGLISH_TARGET_LOCALE, "en-US");
  assert.deepEqual(SURFACE_COMPLETE_LOCALES, ["pt-BR", "en-US"]);
  assert.equal(surfaceCatalogCoverage("pt-BR").complete, true);
  assert.equal(surfaceCatalogCoverage("en-US").complete, true);
  for (const locale of SURFACE_COMPLETE_LOCALES) assert.equal(surfaceCatalogCoverage(locale).complete, true);
  for (const locale of ["es-ES", "de-DE", "fr-FR"]) {
    const coverage = surfaceCatalogCoverage(locale);
    assert.equal(coverage.complete, true, `${locale} has exact catalog coverage`);
    assert.equal(coverage.translated, 4238, `${locale} includes every Surface and Meridian message`);
    assert.equal(coverage.total, 4238, `${locale} matches the canonical message set`);
  }
});

test("reviewed shell, settings, network, notifications, power, Store, Meridian and core translations preserve canonical ids and interpolation contracts", () => {
  const packs = {
    "es-ES": { ...SURFACE_SHELL_SPANISH_MESSAGES, ...SURFACE_SETTINGS_PREFERENCE_SPANISH_MESSAGES, ...SURFACE_SETTINGS_SECTION_SPANISH_MESSAGES, ...SURFACE_SETTINGS_HOST_SPANISH_MESSAGES, ...SURFACE_NETWORK_SPANISH_MESSAGES, ...SURFACE_NOTIFICATIONS_SPANISH_MESSAGES, ...SURFACE_POWER_SPANISH_MESSAGES, ...SURFACE_STORE_SPANISH_MESSAGES, ...SURFACE_CORE_SPANISH_MESSAGES, ...SURFACE_SYSTEM_OVERVIEW_SPANISH_MESSAGES, ...SURFACE_SYSTEM_UPDATES_SPANISH_MESSAGES, ...SURFACE_SYSTEM_COMPONENTS_RECOVERY_SPANISH_MESSAGES, ...SURFACE_SYSTEM_AUX_SPANISH_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_SPANISH_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_SPANISH_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_STATUS_SPANISH_MESSAGES, ...SURFACE_ACCOUNT_CORE_SPANISH_MESSAGES, ...SURFACE_ACCOUNT_MEMORY_SPACES_SPANISH_MESSAGES, ...SURFACE_ACCOUNT_PROFILES_CARD_SPANISH_MESSAGES, ...SURFACE_SETTINGS_OPERATIONAL_SPANISH_MESSAGES, ...SURFACE_HOME_SPANISH_MESSAGES, ...SURFACE_SHELL_PREVIEW_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_SYSTEM_FIXTURE_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_UPDATE_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_RECOVERY_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_IDENTITY_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_POWER_STORAGE_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_FILES_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_STORE_PROFILE_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_SPACE_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_INTELLIGENCE_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_SETTINGS_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_DEVICE_COMMUNICATION_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_SPACE_EXAMPLES_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_JOURNEY_VIEW_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_SPACES_UI_SPANISH_MESSAGES, ...SURFACE_MERIDIAN_NATIVE_COMMON_SPANISH_MESSAGES, ...SURFACE_OWNER_SYSTEM_PANELS_SPANISH_MESSAGES, ...WEB_DESKTOP_HOME_SPANISH_MESSAGES, ...WEB_PROFILE_LAUNCHER_SPANISH_MESSAGES, ...SURFACE_WEB_CENTRAL_SPANISH_MESSAGES, ...SURFACE_WEB_HOME_SPACES_SPANISH_MESSAGES, ...SURFACE_WEB_AURA_SPANISH_MESSAGES, ...SURFACE_WEB_SHELL_SPANISH_MESSAGES, ...SURFACE_WEB_STORE_ACCOUNT_SPANISH_MESSAGES },
    "de-DE": { ...SURFACE_SHELL_GERMAN_MESSAGES, ...SURFACE_SETTINGS_PREFERENCE_GERMAN_MESSAGES, ...SURFACE_SETTINGS_SECTION_GERMAN_MESSAGES, ...SURFACE_SETTINGS_HOST_GERMAN_MESSAGES, ...SURFACE_NETWORK_GERMAN_MESSAGES, ...SURFACE_NOTIFICATIONS_GERMAN_MESSAGES, ...SURFACE_POWER_GERMAN_MESSAGES, ...SURFACE_STORE_GERMAN_MESSAGES, ...SURFACE_CORE_GERMAN_MESSAGES, ...SURFACE_SYSTEM_OVERVIEW_GERMAN_MESSAGES, ...SURFACE_SYSTEM_UPDATES_GERMAN_MESSAGES, ...SURFACE_SYSTEM_COMPONENTS_RECOVERY_GERMAN_MESSAGES, ...SURFACE_SYSTEM_AUX_GERMAN_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_GERMAN_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_GERMAN_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_STATUS_GERMAN_MESSAGES, ...SURFACE_ACCOUNT_CORE_GERMAN_MESSAGES, ...SURFACE_ACCOUNT_MEMORY_SPACES_GERMAN_MESSAGES, ...SURFACE_ACCOUNT_PROFILES_CARD_GERMAN_MESSAGES, ...SURFACE_SETTINGS_OPERATIONAL_GERMAN_MESSAGES, ...SURFACE_HOME_GERMAN_MESSAGES, ...SURFACE_SHELL_PREVIEW_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_SYSTEM_FIXTURE_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_UPDATE_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_RECOVERY_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_IDENTITY_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_POWER_STORAGE_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_FILES_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_STORE_PROFILE_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_SPACE_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_INTELLIGENCE_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_SETTINGS_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_DEVICE_COMMUNICATION_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_SPACE_EXAMPLES_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_JOURNEY_VIEW_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_SPACES_UI_GERMAN_MESSAGES, ...SURFACE_MERIDIAN_NATIVE_COMMON_GERMAN_MESSAGES, ...SURFACE_OWNER_SYSTEM_PANELS_GERMAN_MESSAGES, ...WEB_DESKTOP_HOME_GERMAN_MESSAGES, ...WEB_PROFILE_LAUNCHER_GERMAN_MESSAGES, ...SURFACE_WEB_CENTRAL_GERMAN_MESSAGES, ...SURFACE_WEB_HOME_SPACES_GERMAN_MESSAGES, ...SURFACE_WEB_AURA_GERMAN_MESSAGES, ...SURFACE_WEB_SHELL_GERMAN_MESSAGES, ...SURFACE_WEB_STORE_ACCOUNT_GERMAN_MESSAGES },
    "fr-FR": { ...SURFACE_SHELL_FRENCH_MESSAGES, ...SURFACE_SETTINGS_PREFERENCE_FRENCH_MESSAGES, ...SURFACE_SETTINGS_SECTION_FRENCH_MESSAGES, ...SURFACE_SETTINGS_HOST_FRENCH_MESSAGES, ...SURFACE_NETWORK_FRENCH_MESSAGES, ...SURFACE_NOTIFICATIONS_FRENCH_MESSAGES, ...SURFACE_POWER_FRENCH_MESSAGES, ...SURFACE_STORE_FRENCH_MESSAGES, ...SURFACE_CORE_FRENCH_MESSAGES, ...SURFACE_SYSTEM_OVERVIEW_FRENCH_MESSAGES, ...SURFACE_SYSTEM_UPDATES_FRENCH_MESSAGES, ...SURFACE_SYSTEM_COMPONENTS_RECOVERY_FRENCH_MESSAGES, ...SURFACE_SYSTEM_AUX_FRENCH_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_FRENCH_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_FRENCH_MESSAGES, ...SURFACE_SYSTEM_DIAGNOSTICS_STATUS_FRENCH_MESSAGES, ...SURFACE_ACCOUNT_CORE_FRENCH_MESSAGES, ...SURFACE_ACCOUNT_MEMORY_SPACES_FRENCH_MESSAGES, ...SURFACE_ACCOUNT_PROFILES_CARD_FRENCH_MESSAGES, ...SURFACE_SETTINGS_OPERATIONAL_FRENCH_MESSAGES, ...SURFACE_HOME_FRENCH_MESSAGES, ...SURFACE_SHELL_PREVIEW_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_SYSTEM_FIXTURE_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_UPDATE_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_RECOVERY_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_IDENTITY_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_POWER_STORAGE_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_FILES_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_STORE_PROFILE_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_SPACE_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_INTELLIGENCE_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_SETTINGS_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_DEVICE_COMMUNICATION_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_SPACE_EXAMPLES_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_JOURNEY_VIEW_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_SPACES_UI_FRENCH_MESSAGES, ...SURFACE_MERIDIAN_NATIVE_COMMON_FRENCH_MESSAGES, ...SURFACE_OWNER_SYSTEM_PANELS_FRENCH_MESSAGES, ...WEB_DESKTOP_HOME_FRENCH_MESSAGES, ...WEB_PROFILE_LAUNCHER_FRENCH_MESSAGES, ...SURFACE_WEB_CENTRAL_FRENCH_MESSAGES, ...SURFACE_WEB_HOME_SPACES_FRENCH_MESSAGES, ...SURFACE_WEB_AURA_FRENCH_MESSAGES, ...SURFACE_WEB_SHELL_FRENCH_MESSAGES, ...SURFACE_WEB_STORE_ACCOUNT_FRENCH_MESSAGES },
  };
  for (const [locale, messages] of Object.entries(packs)) {
    assert.equal(Object.keys(messages).length, 3816, `${locale} reviewed Surface pack size`);
    for (const [messageId, translated] of Object.entries(messages)) {
      assert.ok(translated.trim(), `${locale}/${messageId} is non-empty`);
      const source = translateSurfaceMessage("pt-BR", messageId);
      const placeholders = (value) => [...value.matchAll(/\\{([A-Za-z0-9_]+)\\}/g)]
        .map((match) => match[1]).sort();
      assert.deepEqual(placeholders(translated), placeholders(source), `${locale}/${messageId} placeholders`);
      assert.equal(translateSurfaceMessage(locale, messageId), translated, `${locale}/${messageId} resolves`);
    }
    assert.equal(surfaceCatalogCoverage(locale).complete, true, `${locale} has full translation coverage`);
  }
});

test("representative shared Surface translations are exact in every locale, not merely non-empty", () => {
  // Same mutation class as the Meridian residue: coverage/non-empty/
  // placeholder checks let a garbage translation ("Xyzzy plover") pass.
  // Pin exact copy for representative shell, settings, network,
  // notifications, Store, account, Home and sidebar messages per locale.
  const expected =
  {
   "en-US": {
    "shell.sidebar.more": "More destinations",
    "settings.navigation.aria": "Settings sections",
    "network.time.unknown": "unknown time",
    "notifications.level.info": "Information",
    "store.presentation.planned": "Store · planned features",
    "account.eyebrow": "Account",
    "home.quick.title": "Quick access",
    "sidebar.account.unavailable": "Account not connected",
    "home.continuation.projectAction": "Continue project {name}"
   },
   "es-ES": {
    "shell.sidebar.more": "Más destinos",
    "settings.navigation.aria": "Secciones de Ajustes",
    "network.time.unknown": "hora desconocida",
    "notifications.level.info": "Información",
    "store.presentation.planned": "Tienda · recursos planificados",
    "account.eyebrow": "Cuenta",
    "home.quick.title": "Acceso rápido",
    "sidebar.account.unavailable": "Cuenta no conectada",
    "home.continuation.projectAction": "Continuar proyecto {name}"
   },
   "de-DE": {
    "shell.sidebar.more": "Weitere Ziele",
    "settings.navigation.aria": "Einstellungsbereiche",
    "network.time.unknown": "unbekannte Uhrzeit",
    "notifications.level.info": "Information",
    "store.presentation.planned": "Store · geplante Funktionen",
    "account.eyebrow": "Konto",
    "home.quick.title": "Schnellzugriff",
    "sidebar.account.unavailable": "Konto nicht verbunden",
    "home.continuation.projectAction": "Projekt {name} fortsetzen"
   },
   "fr-FR": {
    "shell.sidebar.more": "Autres destinations",
    "settings.navigation.aria": "Sections des paramètres",
    "network.time.unknown": "heure inconnue",
    "notifications.level.info": "Information",
    "store.presentation.planned": "Boutique · fonctionnalités prévues",
    "account.eyebrow": "Compte",
    "home.quick.title": "Accès rapide",
    "sidebar.account.unavailable": "Compte non connecté",
    "home.continuation.projectAction": "Continuer le projet {name}"
   }
  };
  for (const [locale, messages] of Object.entries(expected)) {
    for (const [messageId, translation] of Object.entries(messages)) {
      assert.equal(
        translateSurfaceMessage(locale, messageId),
        translation,
        `${locale}/${messageId}`,
      );
    }
  }
});

test("desktop shell is born in English when regional locale is English", () => {
  const localization = createSurfaceLocalization(preferenceRuntime("en-US"));
  const markup = createDesktopShellMarkup(localization);
  assert.match(markup, /aria-label="Main applications"/);
  assert.match(markup, /data-launch-app="settings"/);
  assert.ok(markup.includes("Main applications"));
  assert.match(markup, /placeholder="Search applications"/);
  assert.match(markup, />Area 01</);
  assert.match(markup, />Connectivity unknown</);
  assert.doesNotMatch(
    markup,
    /Aplicativos principais|>Arquivos<|>Seus arquivos<|Conectividade desconhecida/,
  );
  localization.dispose();
});

test("desktop shell renders the reviewed core chrome in Spanish, German and French", () => {
  const cases = {
    "es-ES": ["Aplicaciones principales", "Vista general"],
    "de-DE": ["Hauptanwendungen", "Übersicht"],
    "fr-FR": ["Applications principales", "Vue d’ensemble"],
  };
  for (const [locale, [railLabel, homeTitle]] of Object.entries(cases)) {
    const localization = createSurfaceLocalization(preferenceRuntime(locale));
    try {
      const markup = createDesktopShellMarkup(localization);
      assert.ok(markup.includes(`aria-label="${railLabel}"`), `${locale} rail label`);
      assert.ok(markup.includes(homeTitle), `${locale} home title`);
    } finally {
      localization.dispose();
    }
  }
});

for (const locale of SURFACE_COMPLETE_LOCALES) {
  test(`desktop shell renders usable launch destinations and one profile in ${locale}`, () => {
    const localization = createSurfaceLocalization(preferenceRuntime(locale));
    try {
      const markup = createDesktopShellMarkup(localization);
      const buttons = [...markup.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)];
      for (const appId of ["central", "apps", "settings"]) {
        const shortcut = buttons.find(([, attributes]) => attributes.includes(`data-desktop-app="${appId}"`));
        assert.ok(shortcut, `Desktop shortcut ${appId} is present in ${locale}`);
        assert.ok(shortcut[2].includes(getDesktopShortcutGlyphMarkup(appId)), `${appId} uses its canonical Meridian glyph`);
      }
      const brandButtons = buttons.filter(([, attributes]) =>
        attributes.includes('class="meridian-brand-home"'),
      );
      assert.equal(brandButtons.length, 1, "The single sidebar wordmark returns to the OrdaX home screen");
      const [, brand] = brandButtons[0];
      assert.ok(brand.includes('data-show-desktop'));
      assert.ok(brand.includes('aria-label="OrdaX OS"'));
      const railExcluded = ["settings"];
      const expectedMenuApps = [...railExcluded, "system"];
      const navigation = buttons.filter(([, attributes]) =>
        attributes.includes('class="ordax-rail-button os-nav-item"') &&
        railExcluded.some(id => attributes.includes(`data-sidebar-app="${id}"`)),
      );
      assert.equal(navigation.length, 0, "Device-only apps stay out of the Web-equivalent sidebar");
      const deviceMenuApps = buttons.filter(([, attributes]) =>
        attributes.includes('class="meridian-menu-item"') &&
        !attributes.includes('data-app-target="updates"') &&
        !attributes.includes('data-meridian-menu-destination="devices"') &&
        !attributes.includes('data-nav-menu-settings-section=') &&
        expectedMenuApps.some(id => attributes.includes(`data-nav-menu-app="${id}"`)),
      );
      assert.equal(deviceMenuApps.length, expectedMenuApps.length, "Device apps remain available in the destinations menu");
      assert.equal(buttons.filter(([, attributes]) =>
        attributes.includes('class="meridian-menu-item"') &&
        attributes.includes('data-app-target="updates"'),
      ).length, 1, "System updates remain a separate destination-menu shortcut");
      const systemRail = buttons.filter(([, attributes]) => attributes.includes('data-sidebar-app="system"'));
      assert.equal(systemRail.length, 1, "System remains available in the global rail as the control panel");
      assert.ok(!buttons.some(([, attributes]) => attributes.includes('data-launch-app="internet"')), "Internet stays absent until its portable component is verified");
      assert.ok(!buttons.some(([, attributes]) => attributes.includes('data-launch-app="assistant"')), "Assistant remains unavailable during the remove-first migration gate");
      for (const id of expectedMenuApps) {
        const matches = deviceMenuApps.filter(([, attributes]) => attributes.includes(`data-nav-menu-app="${id}"`));
        assert.equal(matches.length, 1, `One destination-menu entry for ${id}`);
        const [, attributes, content] = matches[0];
        const title = localization.translate(`app.${id}.title`);
        assert.ok(attributes.includes(`data-launch-app="${id}"`));
        assert.ok(content.includes(`<span>${title}</span>`));
        assert.ok(content.includes('<svg'), "The destination menu retains a visible icon");
      }
      const account = buttons.filter(([, attributes]) => attributes.includes('data-launch-app="account"'));
      const profileLaunchers = buttons.filter(([, attributes]) => attributes.includes('data-sidebar-account-open'));
      assert.equal(profileLaunchers.length, 1, "Account has a single profile launcher");
      const [, profile] = profileLaunchers[0];
      assert.ok(profile.includes('data-sidebar-account-open'));
      assert.ok(profile.includes('data-app-target="overview"'));
      assert.ok(profile.includes(`aria-label="${localization.translate("sidebar.account.open")}"`));
      assert.ok(account.length >= 2, "Spaces and professional profiles use the existing Account service");
      assert.ok(!markup.includes('ordax-native-header'));
      assert.ok(markup.includes('data-area-switcher'));
      assert.ok(markup.includes('data-update-slot'));
      assert.ok(markup.includes('class="ordax-dock ordax-statusbar meridian-taskbar"'));
      assert.ok(markup.includes('data-connectivity-tray'));
      assert.ok(markup.includes('data-ordax-tray-clock'));
    } finally {
      localization.dispose();
    }
  });
}

test("missing locale table falls back by language, then to source text", () => {
  // Exact tables win, in any case/separator spelling.
  assert.equal(translateSurfaceMessage("en-US", "shell.home.title"), "Overview");
  assert.equal(translateSurfaceMessage("EN-US", "shell.home.title"), "Overview");
  assert.equal(translateSurfaceMessage("en_US", "shell.home.title"), "Overview");
  // Language-only and regional variants resolve to that language's
  // table instead of silently rendering the Portuguese source.
  assert.equal(translateSurfaceMessage("en", "shell.home.title"), "Overview");
  assert.equal(translateSurfaceMessage("en-GB", "shell.home.title"), "Overview");
  assert.equal(translateSurfaceMessage("es", "shell.home.title"), "Vista general");
  assert.equal(translateSurfaceMessage("es-MX", "shell.home.title"), "Vista general");
  assert.equal(translateSurfaceMessage("de-AT", "shell.home.title"),
    translateSurfaceMessage("de-DE", "shell.home.title"));
  assert.equal(translateSurfaceMessage("fr-CA", "shell.home.title"),
    translateSurfaceMessage("fr-FR", "shell.home.title"));
  assert.equal(translateSurfaceMessage("pt", "shell.home.title"), "Visão geral");
  assert.equal(translateSurfaceMessage("pt-PT", "shell.home.title"), "Visão geral");
  // A locale with no table at all (or none given) falls back to the
  // source text for a known id: never blank, never the raw id.
  for (const locale of ["xx-YY", "ja-JP", "", undefined, null]) {
    assert.equal(
      translateSurfaceMessage(locale, "shell.home.title"),
      "Visão geral",
      `${String(locale)} falls back to source`,
    );
  }
  // Interpolation still applies on the fallback path.
  assert.equal(
    translateSurfaceMessage("ja-JP", "surface.window.close", { app: "Files" }),
    translateSurfaceMessage("pt-BR", "surface.window.close", { app: "Files" }),
  );
});

test("plural one/many copy renders 0, 1 and 2 correctly in every locale", () => {
  const expected = {
    "pt-BR": ["0 notificações não lidas", "1 notificação não lida", "2 notificações não lidas"],
    "en-US": ["0 unread notifications", "1 unread notification", "2 unread notifications"],
    "es-ES": ["0 notificaciones sin leer", "1 notificación sin leer", "2 notificaciones sin leer"],
    "de-DE": ["0 ungelesene Benachrichtigungen", "1 ungelesene Benachrichtigung", "2 ungelesene Benachrichtigungen"],
    "fr-FR": ["0 notifications non lues", "1 notification non lue", "2 notifications non lues"],
  };
  for (const [locale, copy] of Object.entries(expected)) {
    // Selectors pick .one only for exactly 1 (its copy hardcodes "1");
    // 0 and 2 render through .many with the real count interpolated.
    assert.equal(
      translateSurfaceMessage(locale, "home.pending.notifications.title.many", { count: 0 }),
      copy[0], `${locale} count 0`);
    assert.equal(
      translateSurfaceMessage(locale, "home.pending.notifications.title.one"),
      copy[1], `${locale} count 1`);
    assert.equal(
      translateSurfaceMessage(locale, "home.pending.notifications.title.many", { count: 2 }),
      copy[2], `${locale} count 2`);
  }
});

test("unknown Surface message ids fail closed", () => {
  const localization = createSurfaceLocalization(preferenceRuntime("en-US"));
  assert.throws(
    () => localization.translate("surface.missing.message"),
    /Unknown Surface localization message/,
  );
  localization.dispose();
});

test("Surface translation uses the canonical interpolation boundary without legacy coercion", async () => {
  const localization = createSurfaceLocalization(preferenceRuntime("en-US"));
  assert.equal(
    localization.translate("home.pending.notifications.title.many", { count: 2 }),
    "2 unread notifications",
  );
  assert.equal(
    localization.translate("surface.window.close", { app: " Files " }),
    "Close  Files ",
  );
  assert.equal(
    localization.translate("surface.window.close"),
    "Close {app}",
  );
  for (const app of [true, { name: "Files" }, [], Number.NaN, Infinity, 5n]) {
    assert.throws(
      () => localization.translate("surface.window.close", { app }),
      /must be text or a finite number/,
    );
  }
  const inherited = Object.create({ app: "unsafe" });
  assert.equal(localization.translate("surface.window.close", inherited), "Close {app}");
  localization.dispose();

  const owner = await readFile(
    new URL("../system/services/i18n/surface.mjs", import.meta.url),
    "utf8",
  );
  assert.match(owner, /import \{ interpolateLocalizationMessage \} from "\.\/interpolation\.mjs";/);
  assert.match(owner, /return interpolateLocalizationMessage\(translated, values\);/);
  assert.doesNotMatch(owner, /function interpolate\s*\(/);
  assert.doesNotMatch(owner, /String\(value\)/);
});

test("shared Surface is wired to localization instead of hardcoded locale rendering", async () => {
  const surface = await readFile(
    new URL("../system/surface/ui/surface.mjs", import.meta.url),
    "utf8",
  );
  const shell = await readFile(
    new URL("../system/surface/ui/desktop-shell.mjs", import.meta.url),
    "utf8",
  );

  assert.match(surface, /createSurfaceLocalization\(preferences\)/);
  assert.match(surface, /createDesktopShellMarkup\(localization\)/);
  assert.match(surface, /localization,/);
  assert.match(surface, /syncDocumentLocaleProfile\(documentElement, localization\)/);
  assert.match(surface, /syncDesktopShellLocalization\(root, localization\)/);
  assert.doesNotMatch(surface, /toLocaleLowerCase\("pt-BR"\)/);
  assert.match(shell, /syncDesktopShellLocalization/);
  assert.match(shell, /shell\.launcher\.search/);
  assert.match(shell, /surface\.launcher\.open/);
});

test("thin Web boot catalog remains identical to the full localization owner", async () => {
  const {
    SURFACE_BOOT_SOURCE_MESSAGES,
    SURFACE_BOOT_ENGLISH_MESSAGES,
    SURFACE_BOOT_SPANISH_MESSAGES,
    SURFACE_BOOT_GERMAN_MESSAGES,
    SURFACE_BOOT_FRENCH_MESSAGES,
  } = await import("../system/services/i18n/catalog/boot.mjs");
  const { translateSurfaceMessage } = await import("../system/services/i18n/surface.mjs");
  const bootLocales = {
    "en-US": SURFACE_BOOT_ENGLISH_MESSAGES,
    "es-ES": SURFACE_BOOT_SPANISH_MESSAGES,
    "de-DE": SURFACE_BOOT_GERMAN_MESSAGES,
    "fr-FR": SURFACE_BOOT_FRENCH_MESSAGES,
  };
  assert.ok(Object.isFrozen(SURFACE_BOOT_SOURCE_MESSAGES));
  for (const [locale, catalog] of Object.entries(bootLocales)) {
    assert.deepEqual(Object.keys(catalog), Object.keys(SURFACE_BOOT_SOURCE_MESSAGES), `${locale} boot catalog has every boot message`);
  }
  for (const [id, message] of Object.entries(SURFACE_BOOT_SOURCE_MESSAGES)) {
    assert.equal(translateSurfaceMessage("pt-BR", id), message);
    for (const [locale, catalog] of Object.entries(bootLocales)) {
      assert.equal(translateSurfaceMessage(locale, id), catalog[id], `${locale} boot screen is localized`);
    }
  }
  // The thin boot catalog remains the owner of boot copy; Meridian scenario
  // labels resolve from the complete regional localization pack.
  for (const [locale, expectedTitle, expectedMeridianAll] of [
    ["es-ES", "Vista general", "Todos"],
    ["de-DE", "Übersicht", "Alle"],
    ["fr-FR", "Vue d’ensemble", "Tous"],
  ]) {
    assert.equal(translateSurfaceMessage(locale, "shell.home.title"), expectedTitle);
    assert.equal(
      translateSurfaceMessage(locale, "meridian.text.0804"),
      expectedMeridianAll,
      `${locale} resolves Meridian copy from its locale pack`,
    );
  }
  const main = await readFile(new URL("../system/composition/web/main.tsx", import.meta.url), "utf8");
  // Boot copy still has one canonical owner (catalog/boot.mjs, merged into
  // the Surface catalog above); the Web composition resolves it through
  // translateSurfaceMessage with the saved locale instead of rendering the
  // pt-BR source table. The full catalog is already in this composition
  // graph via preferences-context, so this adds no eager catalog import.
  assert.ok(main.includes("services/i18n/surface.mjs"));
  assert.ok(main.includes("translateSurfaceMessage(currentLocale()"));
  assert.ok(!main.includes("SURFACE_BOOT_SOURCE_MESSAGES"), "Boot text must follow the saved locale, not the source table");
  const bootSource = await readFile(new URL("../system/services/i18n/catalog/boot.mjs", import.meta.url), "utf8");
  assert.doesNotMatch(bootSource, /^import\s/m, "Boot catalog is data only");
});

// One message id, one owner: catalog modules are merged by spread, so the
// same id defined with different text in two modules silently resolves to
// whichever module spreads last (this hid the display-layout action labels
// behind status sentences, and left the Spanish label in Portuguese).
test("no catalog message id is defined with conflicting text", async () => {
  const { readdir } = await import("node:fs/promises");
  const { pathToFileURL } = await import("node:url");
  const catalogDir = new URL("../system/services/i18n/catalog/", import.meta.url);
  const seen = new Map();
  const conflicts = [];
  for (const file of (await readdir(catalogDir)).filter((name) => name.endsWith(".mjs")).sort()) {
    const module = await import(pathToFileURL(new URL(file, catalogDir).pathname));
    for (const [exportName, table] of Object.entries(module)) {
      const match = exportName.match(/_(SOURCE|ENGLISH|SPANISH|GERMAN|FRENCH)_MESSAGES$/);
      if (!match || typeof table !== "object" || table === null) continue;
      for (const [messageId, text] of Object.entries(table)) {
        const key = `${match[1]}:${messageId}`;
        const previous = seen.get(key);
        if (previous && previous.text !== text) {
          conflicts.push(`${key} in ${previous.file} and ${file}`);
        } else if (!previous) {
          seen.set(key, { text, file });
        }
      }
    }
  }
  assert.deepEqual(conflicts, []);
  // The display-layout buttons keep their action labels in every locale;
  // the status sentences live under .extended/.mirrored.
  const labels = {
    "pt-BR": ["Monitores lado a lado", "Espelhar monitores"],
    "en-US": ["Monitors side by side", "Mirror monitors"],
    "es-ES": ["Monitores lado a lado", "Duplicar monitores"],
    "de-DE": ["Monitore nebeneinander", "Monitore spiegeln"],
    "fr-FR": ["Moniteurs côte à côte", "Dupliquer les moniteurs"],
  };
  for (const [locale, [extend, mirror]] of Object.entries(labels)) {
    assert.equal(translateSurfaceMessage(locale, "settings.display.layout.extend"), extend, locale);
    assert.equal(translateSurfaceMessage(locale, "settings.display.layout.mirror"), mirror, locale);
  }
});
