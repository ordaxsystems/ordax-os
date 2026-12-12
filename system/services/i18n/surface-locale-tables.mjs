// Lazy locale tables for the Surface (es-ES, de-DE, fr-FR).
//
// The catalog under ./catalog/ totals ~933 KB across five locales, but only
// one locale is ever active and pt-BR (source) + en-US are the complete
// primary pair. Statically importing every *-locales module made the first
// paint parse ~588 KB of Spanish/German/French tables even for a pt-BR or
// en-US boot. This module is only reached through dynamic import() from
// surface.mjs when a lazy locale is actually selected, so the eager graph
// carries just the source and English tables. Composition and spread order
// below mirror the previous static TABLES exactly; catalog files remain the
// single source of truth for the strings.
//
// Residual: each *-locales catalog file still mixes the three languages, so
// selecting any one of them parses all three in the background (after first
// paint, with the source table as the interim fallback). Splitting those
// files per language is the next step if that background parse ever matters.

export const SURFACE_LAZY_LOCALES = Object.freeze(["es-ES", "de-DE", "fr-FR"]);

let tablesPromise = null;

/** Load (once) and return the frozen { locale: table } map for lazy locales. */
export function loadSurfaceLazyLocaleTables() {
  tablesPromise ??= (async () => {
    const catalogs = await Promise.all([
      import("./catalog/boot.mjs"),
      import("./catalog/shell-locales.mjs"),
      import("./catalog/settings-preference-locales.mjs"),
      import("./catalog/settings-section-locales.mjs"),
      import("./catalog/settings-host-locales.mjs"),
      import("./catalog/network-locales.mjs"),
      import("./catalog/notifications-locales.mjs"),
      import("./catalog/power-locales.mjs"),
      import("./catalog/store-locales.mjs"),
      import("./catalog/core-locales.mjs"),
      import("./catalog/system-overview-locales.mjs"),
      import("./catalog/system-updates-locales.mjs"),
      import("./catalog/system-components-recovery-locales.mjs"),
      import("./catalog/system-aux-locales.mjs"),
      import("./catalog/system-diagnostics-update-locales.mjs"),
      import("./catalog/system-diagnostics-actions-locales.mjs"),
      import("./catalog/system-diagnostics-status-locales.mjs"),
      import("./catalog/account-core-locales.mjs"),
      import("./catalog/account-memory-spaces-locales.mjs"),
      import("./catalog/account-profiles-card-locales.mjs"),
      import("./catalog/settings-operational-locales.mjs"),
      import("./catalog/home-locales.mjs"),
      import("./catalog/shell-preview-locales.mjs"),
      import("./catalog/meridian-system-fixture-locales.mjs"),
      import("./catalog/meridian-update-locales.mjs"),
      import("./catalog/meridian-recovery-locales.mjs"),
      import("./catalog/meridian-identity-locales.mjs"),
      import("./catalog/meridian-power-storage-locales.mjs"),
      import("./catalog/meridian-files-locales.mjs"),
      import("./catalog/meridian-store-profile-locales.mjs"),
      import("./catalog/meridian-space-locales.mjs"),
      import("./catalog/meridian-intelligence-locales.mjs"),
      import("./catalog/meridian-settings-locales.mjs"),
      import("./catalog/meridian-device-communication-locales.mjs"),
      import("./catalog/meridian-space-examples-locales.mjs"),
      import("./catalog/meridian-journey-view-locales.mjs"),
      import("./catalog/meridian-spaces-ui-locales.mjs"),
      import("./catalog/meridian-native-common-locales.mjs"),
      import("./catalog/owner-terminal-media-locales.mjs"),
      import("./catalog/owner-accessibility-bluetooth-locales.mjs"),
      import("./catalog/owner-devtools-apps-vault-locales.mjs"),
      import("./catalog/owner-system-panels-locales.mjs"),
      import("./catalog/web-desktop-home-locales.mjs"),
      import("./catalog/web-profile-launcher-locales.mjs"),
      import("./catalog/web-central-locales.mjs"),
      import("./catalog/web-home-spaces-locales.mjs"),
      import("./catalog/web-aura-locales.mjs"),
      import("./catalog/web-shell-locales.mjs"),
      import("./catalog/web-store-account-locales.mjs"),
    ]);
    const [catalog0, catalog1, catalog2, catalog3, catalog4, catalog5, catalog6, catalog7, catalog8, catalog9, catalog10, catalog11, catalog12, catalog13, catalog14, catalog15, catalog16, catalog17, catalog18, catalog19, catalog20, catalog21, catalog22, catalog23, catalog24, catalog25, catalog26, catalog27, catalog28, catalog29, catalog30, catalog31, catalog32, catalog33, catalog34, catalog35, catalog36, catalog37, catalog38, catalog39, catalog40, catalog41, catalog42, catalog43, catalog44, catalog45, catalog46, catalog47, catalog48] = catalogs;
    return Object.freeze({
      "es-ES": Object.freeze({ ...catalog0.SURFACE_BOOT_SPANISH_MESSAGES, ...catalog1.SURFACE_SHELL_SPANISH_MESSAGES, ...catalog2.SURFACE_SETTINGS_PREFERENCE_SPANISH_MESSAGES, ...catalog3.SURFACE_SETTINGS_SECTION_SPANISH_MESSAGES, ...catalog4.SURFACE_SETTINGS_HOST_SPANISH_MESSAGES, ...catalog5.SURFACE_NETWORK_SPANISH_MESSAGES, ...catalog6.SURFACE_NOTIFICATIONS_SPANISH_MESSAGES, ...catalog7.SURFACE_POWER_SPANISH_MESSAGES, ...catalog8.SURFACE_STORE_SPANISH_MESSAGES, ...catalog9.SURFACE_CORE_SPANISH_MESSAGES, ...catalog10.SURFACE_SYSTEM_OVERVIEW_SPANISH_MESSAGES, ...catalog11.SURFACE_SYSTEM_UPDATES_SPANISH_MESSAGES, ...catalog12.SURFACE_SYSTEM_COMPONENTS_RECOVERY_SPANISH_MESSAGES, ...catalog13.SURFACE_SYSTEM_AUX_SPANISH_MESSAGES, ...catalog14.SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_SPANISH_MESSAGES, ...catalog15.SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_SPANISH_MESSAGES, ...catalog16.SURFACE_SYSTEM_DIAGNOSTICS_STATUS_SPANISH_MESSAGES, ...catalog17.SURFACE_ACCOUNT_CORE_SPANISH_MESSAGES, ...catalog18.SURFACE_ACCOUNT_MEMORY_SPACES_SPANISH_MESSAGES, ...catalog19.SURFACE_ACCOUNT_PROFILES_CARD_SPANISH_MESSAGES, ...catalog20.SURFACE_SETTINGS_OPERATIONAL_SPANISH_MESSAGES, ...catalog21.SURFACE_HOME_SPANISH_MESSAGES, ...catalog22.SURFACE_SHELL_PREVIEW_SPANISH_MESSAGES, ...catalog23.SURFACE_MERIDIAN_SYSTEM_FIXTURE_SPANISH_MESSAGES, ...catalog24.SURFACE_MERIDIAN_UPDATE_SPANISH_MESSAGES, ...catalog25.SURFACE_MERIDIAN_RECOVERY_SPANISH_MESSAGES, ...catalog26.SURFACE_MERIDIAN_IDENTITY_SPANISH_MESSAGES, ...catalog27.SURFACE_MERIDIAN_POWER_STORAGE_SPANISH_MESSAGES, ...catalog28.SURFACE_MERIDIAN_FILES_SPANISH_MESSAGES, ...catalog29.SURFACE_MERIDIAN_STORE_PROFILE_SPANISH_MESSAGES, ...catalog30.SURFACE_MERIDIAN_SPACE_SPANISH_MESSAGES, ...catalog31.SURFACE_MERIDIAN_INTELLIGENCE_SPANISH_MESSAGES, ...catalog32.SURFACE_MERIDIAN_SETTINGS_SPANISH_MESSAGES, ...catalog33.SURFACE_MERIDIAN_DEVICE_COMMUNICATION_SPANISH_MESSAGES, ...catalog34.SURFACE_MERIDIAN_SPACE_EXAMPLES_SPANISH_MESSAGES, ...catalog35.SURFACE_MERIDIAN_JOURNEY_VIEW_SPANISH_MESSAGES, ...catalog36.SURFACE_MERIDIAN_SPACES_UI_SPANISH_MESSAGES, ...catalog37.SURFACE_MERIDIAN_NATIVE_COMMON_SPANISH_MESSAGES, ...catalog38.SURFACE_OWNER_TERMINAL_MEDIA_SPANISH_MESSAGES, ...catalog39.SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_SPANISH_MESSAGES, ...catalog40.SURFACE_OWNER_DEVTOOLS_APPS_VAULT_SPANISH_MESSAGES, ...catalog41.SURFACE_OWNER_SYSTEM_PANELS_SPANISH_MESSAGES, ...catalog42.WEB_DESKTOP_HOME_SPANISH_MESSAGES, ...catalog43.WEB_PROFILE_LAUNCHER_SPANISH_MESSAGES, ...catalog44.SURFACE_WEB_CENTRAL_SPANISH_MESSAGES, ...catalog45.SURFACE_WEB_HOME_SPACES_SPANISH_MESSAGES, ...catalog46.SURFACE_WEB_AURA_SPANISH_MESSAGES, ...catalog47.SURFACE_WEB_SHELL_SPANISH_MESSAGES, ...catalog48.SURFACE_WEB_STORE_ACCOUNT_SPANISH_MESSAGES }),
      "de-DE": Object.freeze({ ...catalog0.SURFACE_BOOT_GERMAN_MESSAGES, ...catalog1.SURFACE_SHELL_GERMAN_MESSAGES, ...catalog2.SURFACE_SETTINGS_PREFERENCE_GERMAN_MESSAGES, ...catalog3.SURFACE_SETTINGS_SECTION_GERMAN_MESSAGES, ...catalog4.SURFACE_SETTINGS_HOST_GERMAN_MESSAGES, ...catalog5.SURFACE_NETWORK_GERMAN_MESSAGES, ...catalog6.SURFACE_NOTIFICATIONS_GERMAN_MESSAGES, ...catalog7.SURFACE_POWER_GERMAN_MESSAGES, ...catalog8.SURFACE_STORE_GERMAN_MESSAGES, ...catalog9.SURFACE_CORE_GERMAN_MESSAGES, ...catalog10.SURFACE_SYSTEM_OVERVIEW_GERMAN_MESSAGES, ...catalog11.SURFACE_SYSTEM_UPDATES_GERMAN_MESSAGES, ...catalog12.SURFACE_SYSTEM_COMPONENTS_RECOVERY_GERMAN_MESSAGES, ...catalog13.SURFACE_SYSTEM_AUX_GERMAN_MESSAGES, ...catalog14.SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_GERMAN_MESSAGES, ...catalog15.SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_GERMAN_MESSAGES, ...catalog16.SURFACE_SYSTEM_DIAGNOSTICS_STATUS_GERMAN_MESSAGES, ...catalog17.SURFACE_ACCOUNT_CORE_GERMAN_MESSAGES, ...catalog18.SURFACE_ACCOUNT_MEMORY_SPACES_GERMAN_MESSAGES, ...catalog19.SURFACE_ACCOUNT_PROFILES_CARD_GERMAN_MESSAGES, ...catalog20.SURFACE_SETTINGS_OPERATIONAL_GERMAN_MESSAGES, ...catalog21.SURFACE_HOME_GERMAN_MESSAGES, ...catalog22.SURFACE_SHELL_PREVIEW_GERMAN_MESSAGES, ...catalog23.SURFACE_MERIDIAN_SYSTEM_FIXTURE_GERMAN_MESSAGES, ...catalog24.SURFACE_MERIDIAN_UPDATE_GERMAN_MESSAGES, ...catalog25.SURFACE_MERIDIAN_RECOVERY_GERMAN_MESSAGES, ...catalog26.SURFACE_MERIDIAN_IDENTITY_GERMAN_MESSAGES, ...catalog27.SURFACE_MERIDIAN_POWER_STORAGE_GERMAN_MESSAGES, ...catalog28.SURFACE_MERIDIAN_FILES_GERMAN_MESSAGES, ...catalog29.SURFACE_MERIDIAN_STORE_PROFILE_GERMAN_MESSAGES, ...catalog30.SURFACE_MERIDIAN_SPACE_GERMAN_MESSAGES, ...catalog31.SURFACE_MERIDIAN_INTELLIGENCE_GERMAN_MESSAGES, ...catalog32.SURFACE_MERIDIAN_SETTINGS_GERMAN_MESSAGES, ...catalog33.SURFACE_MERIDIAN_DEVICE_COMMUNICATION_GERMAN_MESSAGES, ...catalog34.SURFACE_MERIDIAN_SPACE_EXAMPLES_GERMAN_MESSAGES, ...catalog35.SURFACE_MERIDIAN_JOURNEY_VIEW_GERMAN_MESSAGES, ...catalog36.SURFACE_MERIDIAN_SPACES_UI_GERMAN_MESSAGES, ...catalog37.SURFACE_MERIDIAN_NATIVE_COMMON_GERMAN_MESSAGES, ...catalog38.SURFACE_OWNER_TERMINAL_MEDIA_GERMAN_MESSAGES, ...catalog39.SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_GERMAN_MESSAGES, ...catalog40.SURFACE_OWNER_DEVTOOLS_APPS_VAULT_GERMAN_MESSAGES, ...catalog41.SURFACE_OWNER_SYSTEM_PANELS_GERMAN_MESSAGES, ...catalog42.WEB_DESKTOP_HOME_GERMAN_MESSAGES, ...catalog43.WEB_PROFILE_LAUNCHER_GERMAN_MESSAGES, ...catalog44.SURFACE_WEB_CENTRAL_GERMAN_MESSAGES, ...catalog45.SURFACE_WEB_HOME_SPACES_GERMAN_MESSAGES, ...catalog46.SURFACE_WEB_AURA_GERMAN_MESSAGES, ...catalog47.SURFACE_WEB_SHELL_GERMAN_MESSAGES, ...catalog48.SURFACE_WEB_STORE_ACCOUNT_GERMAN_MESSAGES }),
      "fr-FR": Object.freeze({ ...catalog0.SURFACE_BOOT_FRENCH_MESSAGES, ...catalog1.SURFACE_SHELL_FRENCH_MESSAGES, ...catalog2.SURFACE_SETTINGS_PREFERENCE_FRENCH_MESSAGES, ...catalog3.SURFACE_SETTINGS_SECTION_FRENCH_MESSAGES, ...catalog4.SURFACE_SETTINGS_HOST_FRENCH_MESSAGES, ...catalog5.SURFACE_NETWORK_FRENCH_MESSAGES, ...catalog6.SURFACE_NOTIFICATIONS_FRENCH_MESSAGES, ...catalog7.SURFACE_POWER_FRENCH_MESSAGES, ...catalog8.SURFACE_STORE_FRENCH_MESSAGES, ...catalog9.SURFACE_CORE_FRENCH_MESSAGES, ...catalog10.SURFACE_SYSTEM_OVERVIEW_FRENCH_MESSAGES, ...catalog11.SURFACE_SYSTEM_UPDATES_FRENCH_MESSAGES, ...catalog12.SURFACE_SYSTEM_COMPONENTS_RECOVERY_FRENCH_MESSAGES, ...catalog13.SURFACE_SYSTEM_AUX_FRENCH_MESSAGES, ...catalog14.SURFACE_SYSTEM_DIAGNOSTICS_UPDATE_FRENCH_MESSAGES, ...catalog15.SURFACE_SYSTEM_DIAGNOSTICS_ACTIONS_FRENCH_MESSAGES, ...catalog16.SURFACE_SYSTEM_DIAGNOSTICS_STATUS_FRENCH_MESSAGES, ...catalog17.SURFACE_ACCOUNT_CORE_FRENCH_MESSAGES, ...catalog18.SURFACE_ACCOUNT_MEMORY_SPACES_FRENCH_MESSAGES, ...catalog19.SURFACE_ACCOUNT_PROFILES_CARD_FRENCH_MESSAGES, ...catalog20.SURFACE_SETTINGS_OPERATIONAL_FRENCH_MESSAGES, ...catalog21.SURFACE_HOME_FRENCH_MESSAGES, ...catalog22.SURFACE_SHELL_PREVIEW_FRENCH_MESSAGES, ...catalog23.SURFACE_MERIDIAN_SYSTEM_FIXTURE_FRENCH_MESSAGES, ...catalog24.SURFACE_MERIDIAN_UPDATE_FRENCH_MESSAGES, ...catalog25.SURFACE_MERIDIAN_RECOVERY_FRENCH_MESSAGES, ...catalog26.SURFACE_MERIDIAN_IDENTITY_FRENCH_MESSAGES, ...catalog27.SURFACE_MERIDIAN_POWER_STORAGE_FRENCH_MESSAGES, ...catalog28.SURFACE_MERIDIAN_FILES_FRENCH_MESSAGES, ...catalog29.SURFACE_MERIDIAN_STORE_PROFILE_FRENCH_MESSAGES, ...catalog30.SURFACE_MERIDIAN_SPACE_FRENCH_MESSAGES, ...catalog31.SURFACE_MERIDIAN_INTELLIGENCE_FRENCH_MESSAGES, ...catalog32.SURFACE_MERIDIAN_SETTINGS_FRENCH_MESSAGES, ...catalog33.SURFACE_MERIDIAN_DEVICE_COMMUNICATION_FRENCH_MESSAGES, ...catalog34.SURFACE_MERIDIAN_SPACE_EXAMPLES_FRENCH_MESSAGES, ...catalog35.SURFACE_MERIDIAN_JOURNEY_VIEW_FRENCH_MESSAGES, ...catalog36.SURFACE_MERIDIAN_SPACES_UI_FRENCH_MESSAGES, ...catalog37.SURFACE_MERIDIAN_NATIVE_COMMON_FRENCH_MESSAGES, ...catalog38.SURFACE_OWNER_TERMINAL_MEDIA_FRENCH_MESSAGES, ...catalog39.SURFACE_OWNER_ACCESSIBILITY_BLUETOOTH_FRENCH_MESSAGES, ...catalog40.SURFACE_OWNER_DEVTOOLS_APPS_VAULT_FRENCH_MESSAGES, ...catalog41.SURFACE_OWNER_SYSTEM_PANELS_FRENCH_MESSAGES, ...catalog42.WEB_DESKTOP_HOME_FRENCH_MESSAGES, ...catalog43.WEB_PROFILE_LAUNCHER_FRENCH_MESSAGES, ...catalog44.SURFACE_WEB_CENTRAL_FRENCH_MESSAGES, ...catalog45.SURFACE_WEB_HOME_SPACES_FRENCH_MESSAGES, ...catalog46.SURFACE_WEB_AURA_FRENCH_MESSAGES, ...catalog47.SURFACE_WEB_SHELL_FRENCH_MESSAGES, ...catalog48.SURFACE_WEB_STORE_ACCOUNT_FRENCH_MESSAGES }),
    });
  })();
  return tablesPromise;
}
