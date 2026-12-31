import { createNativeBrowserDownload } from "../../adapters/native/browser-download.mjs";
import { createNativeBrowserFavoritesStore } from "../../adapters/native/browser-favorites.mjs";
import { createNativeBrowserHistoryStore } from "../../adapters/native/browser-history.mjs";
import { createNativeBrowserPageFind } from "../../adapters/native/browser-page-find.mjs";
import { createNativeBrowserPageSelection } from "../../adapters/native/browser-page-selection.mjs";
import { createNativeBrowserSearchPreferencesStore } from "../../adapters/native/browser-search-preferences.mjs";
import { defineExternalFirstPartyApp } from "../../apps/external-app-definition.mjs";
import { createAppRuntimeCatalog } from "../../apps/runtime-catalog.mjs";
import { createWindowsPrograms } from "../../adapters/native/owner-tools.mjs";
import { createDocumentDesk } from "./owner-document-view.mjs";
import { createFileOpener, createOwnerDevWindows } from "./owner-dev-windows.mjs";

const INDEX_URL = "/__ordax/native/dev-apps";
const RETRY_MS = 20000;
// The host may receive newer apps while this screen is open.
const REFRESH_MS = 30000;
const WATCH_MS = 1000;
const SLOT = "internet-browser";
// Files says "Visualizar texto"; here the same button opens any file.
const openingTexts = (open, noApp) => ({
  "files.action.previewText": open, "files.preview.invalidUtf8": noApp, "files.preview.tooLarge": noApp,
});
const OPENING_TEXTS = Object.freeze({
  source: openingTexts("Abrir", "Ainda não há aplicativo para abrir este arquivo."),
  english: openingTexts("Open", "There is no app for this file yet."),
});
const EVENTS = ["click", "keyup", "ordax:quick-panel-open", "ordax:quick-panel-close"];

// Menus and panels are at least 200 pixels wide, so this grid meets them all.
function isUncovered(documentObject, { x, y, width, height }) {
  const steps = (start, size) => {
    const count = Math.max(2, Math.ceil(size / 150));
    return Array.from({ length: count + 1 }, (_, index) => start + 6 + (index * (size - 12)) / count);
  };
  return steps(y, height).every((top) => steps(x, width).every((left) =>
    documentObject.elementFromPoint(left, top)?.closest?.("[data-browser-viewport]")));
}

/** Reports true when the page's place, or what covers it, changed since last asked. */
export function createViewportWatch(documentObject, findViewport) {
  let last = "";
  return () => {
    const rect = findViewport()?.getBoundingClientRect();
    if (!rect) return false;
    const place = { x: rect.left, y: rect.top, width: rect.width, height: rect.height };
    const now = [...Object.values(place).map(Math.round), isUncovered(documentObject, place)].join();
    if (now === last) return false;
    last = now;
    return true;
  };
}

/** The same browser session, but a page never paints over what covers it. */
export function createCoveredBrowserSession(session, documentObject) {
  return Object.freeze({
    ...session,
    setViewport(viewport) {
      return session.setViewport(viewport.visible && !isUncovered(documentObject, viewport)
        ? { visible: false, x: 0, y: 0, width: 0, height: 0 } : viewport);
    },
  });
}

/** The apps' pinned SDK still knows reading and changing projects as one port. */
export const createProjectsPort = (projects, projectMutations) => (
  projects && projectMutations ? Object.freeze({ ...projectMutations, ...projects }) : null);

/** The browser services the host already owns, handed to the Internet app. */
export function createInternetContext(windowRef, {
  browserSession, projects, projectMutations, projectReferences, ...ports
}) {
  const editable = createProjectsPort(projects, projectMutations);
  return {
    ...ports,
    browserSession: createCoveredBrowserSession(browserSession, windowRef.document),
    projects: editable,
    projectReferences: editable ? projectReferences : null,
    createPageSelectionPort: () => createNativeBrowserPageSelection(windowRef),
    createPageFindPort: () => createNativeBrowserPageFind(windowRef),
    createDownloadPort: () => createNativeBrowserDownload(windowRef),
    createFavoritesStore: () => createNativeBrowserFavoritesStore(windowRef),
    createHistoryStore: () => createNativeBrowserHistoryStore(windowRef),
    createSearchPreferencesStore: () => createNativeBrowserSearchPreferencesStore(windowRef),
    enableShortcuts: true,
  };
}

/** Each app brings its own texts; anything else is still the Surface's. */
export function withAppMessages(localization, { source = {}, english = {} }) {
  return Object.freeze({
    ...localization,
    translate(id, params) {
      const own = localization.getLocale().toLowerCase().startsWith("en") ? english[id] ?? source[id] : source[id];
      return own === undefined ? localization.translate(id, params)
        : own.replace(/\{(\w+)\}/g, (match, name) => String(params?.[name] ?? match));
    },
  });
}

/**
 * Owner Development only: the host serves this index solely in that profile.
 * Apps run from an exact ordax-apps commit instead of a signed slot, in the
 * Surface realm, exactly like the bundled apps did before they moved out.
 */
export function mountOwnerDevApps({
  windowRef, root, surface, appActivation, recentFiles, contextFor, onReady, onError,
}) {
  let destroyed = false;
  let timer = null;
  const mounted = [];
  let apps = [];

  const poke = () => windowRef.requestAnimationFrame(() => {
    if (!destroyed) windowRef.dispatchEvent(new windowRef.Event("resize"));
  });

  // The page is a native view: it stays where it was last told to be. Slow
  // machines still move the layout long after the click that opened the app.
  const viewportMoved = createViewportWatch(root.ownerDocument, () => root.querySelector("[data-browser-viewport]"));
  let watch = null;

  const has = (appId) => apps.some((app) => app.id === appId);
  const textsFor = async ({ base, texts }) => {
    if (!texts) return surface.localization;
    const module = await import(new URL(`${base}src/i18n/messages.mjs`, windowRef.location.origin).href);
    const pack = (suffix) => Object.entries(module).find(([name]) => name.endsWith(suffix))?.[1] ?? {};
    return withAppMessages(surface.localization, {
      source: { ...pack("_SOURCE_MESSAGES"), ...OPENING_TEXTS.source },
      english: { ...pack("_ENGLISH_MESSAGES"), ...OPENING_TEXTS.english },
    });
  };
  const documents = createDocumentDesk({ appActivation, surface, programs: createWindowsPrograms(windowRef) });
  const opener = createFileOpener({
    appActivation, recentFiles, isAppAvailable: has, documents, onError: (error) => onError("recent-files", error),
  });
  const windows = createOwnerDevWindows({
    windowRef, root, surface, appActivation, opener, documents, textsFor,
    onError(appId, error, { failed = false } = {}) {
      onError(appId, error);
      if (!failed || destroyed) return;
      // The simple window takes over from an app that did not start.
      apps = apps.filter((app) => app.id !== appId);
      onReady();
      root.querySelector(`[data-owner-tool="${appId}"]`)?.click();
    },
  });
  const releaseWindows = surface.subscribeRender(() => windows.sync());

  // The app draws inside its own named slot, which the catalog names after it.
  const provideSlot = () => {
    const panel = root.querySelector('[data-window-id="internet"] [data-app-extension="internet"]');
    if (!panel || panel.querySelector(`:scope > [data-app-extension="${SLOT}"]`)) return;
    const slot = root.ownerDocument.createElement("div");
    slot.className = "ordax-app-extension";
    slot.dataset.appExtension = SLOT;
    panel.replaceChildren(slot);
  };

  const onRender = () => {
    provideSlot();
    for (const [tool, appId] of [["browser", "internet"], ["files", "files"]]) {
      const button = has(appId) ? root.querySelector(`[data-owner-tool="${tool}"]`) : null;
      if (button) button.dataset.active = String(surface.getActiveAppId() === appId);
    }
  };

  const mountInternet = async (entry, context) => {
    const module = await import(new URL(`${entry.base}src/runtime.mjs`, windowRef.location.origin).href);
    const localization = await textsFor(entry);
    const release = surface.subscribeRender(onRender);
    const runtime = await module.componentRuntime.mount({
      root, ...context, surfaceLifecycle: Object.freeze({ ...surface, localization }),
    });
    mounted.push({ destroy() { runtime.destroy(); release?.(); } });
    for (const name of EVENTS) root.addEventListener(name, poke, true);
    watch = windowRef.setInterval(() => {
      if (surface.getActiveAppId() === "internet" && viewportMoved()) poke();
    }, WATCH_MS);
  };

  const seen = new Set();
  let commit = null;
  const load = async () => {
    const response = await windowRef.fetch(INDEX_URL, { cache: "no-store", credentials: "same-origin" });
    if (response.status === 404) return null;
    if (!response.ok) return false;
    const index = await response.json();
    commit ??= index.commit;
    if (index.commit !== commit) {
      // Newer apps are in place: load them at the first quiet moment.
      if (surface.getActiveAppId() === null && !root.querySelector(".ordax-ask-input")?.value) windowRef.location.reload();
      return false;
    }
    let added = false;
    for (const entry of index.apps) {
      if (destroyed) return null;
      if (seen.has(entry.id)) continue;
      seen.add(entry.id);
      try {
        const context = contextFor(entry.id);
        if (context === null) continue;
        const app = defineExternalFirstPartyApp(entry.component, entry.presentation);
        if (entry.id === "internet") await mountInternet(entry, context);
        else windows.add({ ...entry, context });
        if (entry.associations) opener.learn(entry.associations);
        apps = [...apps, app];
        added = true;
      } catch (error) {
        onError(entry.id, error);
      }
    }
    if (!destroyed && added) {
      onReady();
      onRender();
    }
    return index.ready === true;
  };
  const attempt = async () => {
    if (destroyed) return;
    let settled = false;
    try { settled = await load(); } catch (error) { onError("index", error); }
    if (settled !== null && !destroyed) timer = windowRef.setTimeout(attempt, settled ? REFRESH_MS : RETRY_MS);
  };
  void attempt();

  return Object.freeze({
    /** Adds the development apps to whatever the signed catalog holds. */
    extend(catalog) {
      if (apps.length === 0) return catalog;
      const ids = new Set(apps.map((app) => app.id));
      const others = catalog.list().filter((app) => !ids.has(app.id));
      return createAppRuntimeCatalog({
        builtIns: others.filter((app) => !app.presentation),
        external: [...others.filter((app) => app.presentation), ...apps],
      });
    },
    has,
    openFile: opener.open,
    destroy() {
      destroyed = true;
      releaseWindows?.();
      windows.destroy();
      if (timer !== null) windowRef.clearTimeout(timer);
      if (watch !== null) windowRef.clearInterval(watch);
      for (const name of EVENTS) root.removeEventListener(name, poke, true);
      for (const runtime of mounted) runtime.destroy();
    },
  });
}
