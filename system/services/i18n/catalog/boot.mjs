// Canonical boot messages: shared by the full Surface catalog and the thin Web entry.
// Data only so first paint does not pull unrelated application catalogs.
export const SURFACE_BOOT_SOURCE_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Carregando superfície…",
  "surface.boot.loadingApps": "Carregando aplicativos…",
  "surface.boot.failed": "Não foi possível iniciar a interface",
});

export const SURFACE_BOOT_ENGLISH_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Loading Surface…",
  "surface.boot.loadingApps": "Loading applications…",
  "surface.boot.failed": "The interface could not be started",
});

// These three boot messages stay in a thin catalog for the Web entry's first
// paint. The full Surface owner merges them with the reviewed active-shell
// translations from catalog/shell-locales.mjs. Remaining catalog messages,
// including unreviewed Meridian demonstration copy, still fall back to pt-BR.
export const SURFACE_BOOT_SPANISH_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Cargando superficie…",
  "surface.boot.loadingApps": "Cargando aplicaciones…",
  "surface.boot.failed": "No fue posible iniciar la interfaz",
});

export const SURFACE_BOOT_GERMAN_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Oberfläche wird geladen…",
  "surface.boot.loadingApps": "Anwendungen werden geladen…",
  "surface.boot.failed": "Die Oberfläche konnte nicht gestartet werden",
});

export const SURFACE_BOOT_FRENCH_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Chargement de la surface…",
  "surface.boot.loadingApps": "Chargement des applications…",
  "surface.boot.failed": "Impossible de démarrer l'interface",
});
