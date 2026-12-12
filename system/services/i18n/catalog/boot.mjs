// Canonical boot messages: shared by the full Surface catalog and the thin Web entry.
// Data only so first paint does not pull unrelated application catalogs.
export const SURFACE_BOOT_SOURCE_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Carregando superfície…",
  "surface.boot.splash.findingSystem": "Procurando o sistema no pendrive...",
  "surface.boot.splash.preparingSystem": "Preparando o sistema...",
  "surface.boot.splash.checkingGraphics": "Verificando o ambiente gráfico...",
  "surface.boot.splash.openingDesktop": "Abrindo a área de trabalho...",
  "surface.boot.loadingApps": "Carregando aplicativos…",
  "surface.boot.failed": "Não foi possível iniciar a interface",
});

export const SURFACE_BOOT_ENGLISH_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Loading Surface…",
  "surface.boot.splash.findingSystem": "Looking for the system on the USB drive...",
  "surface.boot.splash.preparingSystem": "Preparing the system...",
  "surface.boot.splash.checkingGraphics": "Checking the graphics environment...",
  "surface.boot.splash.openingDesktop": "Opening the desktop...",
  "surface.boot.loadingApps": "Loading applications…",
  "surface.boot.failed": "The interface could not be started",
});

// These three boot messages stay in a thin catalog for the Web entry's first
// paint. The full Surface owner merges them with the reviewed active-shell
// translations from catalog/shell-locales.mjs. Remaining catalog messages,
// including unreviewed Meridian demonstration copy, still fall back to pt-BR.
export const SURFACE_BOOT_SPANISH_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Cargando superficie…",
  "surface.boot.splash.findingSystem": "Buscando el sistema en la memoria USB...",
  "surface.boot.splash.preparingSystem": "Preparando el sistema...",
  "surface.boot.splash.checkingGraphics": "Comprobando el entorno gráfico...",
  "surface.boot.splash.openingDesktop": "Abriendo el escritorio...",
  "surface.boot.loadingApps": "Cargando aplicaciones…",
  "surface.boot.failed": "No fue posible iniciar la interfaz",
});

export const SURFACE_BOOT_GERMAN_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Oberfläche wird geladen…",
  "surface.boot.splash.findingSystem": "System auf dem USB-Stick wird gesucht...",
  "surface.boot.splash.preparingSystem": "System wird vorbereitet...",
  "surface.boot.splash.checkingGraphics": "Grafik-Umgebung wird geprüft...",
  "surface.boot.splash.openingDesktop": "Desktop wird geöffnet...",
  "surface.boot.loadingApps": "Anwendungen werden geladen…",
  "surface.boot.failed": "Die Oberfläche konnte nicht gestartet werden",
});

export const SURFACE_BOOT_FRENCH_MESSAGES = Object.freeze({
  "surface.boot.loadingSurface": "Chargement de la surface…",
  "surface.boot.splash.findingSystem": "Recherche du système sur la clé USB...",
  "surface.boot.splash.preparingSystem": "Préparation du système...",
  "surface.boot.splash.checkingGraphics": "Vérification de l’environnement graphique...",
  "surface.boot.splash.openingDesktop": "Ouverture du bureau...",
  "surface.boot.loadingApps": "Chargement des applications…",
  "surface.boot.failed": "Impossible de démarrer l'interface",
});
