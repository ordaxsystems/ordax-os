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

// Boot-only coverage: these three locales are translated here (and merged
// into surface.mjs's TABLES) so the boot screen matches the first-run
// wizard's language set. The rest of the Surface shell catalog still falls
// back to pt-BR for es-ES/de-DE/fr-FR until it gets the same treatment.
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
