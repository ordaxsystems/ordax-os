// Owner accessibility: zoom, high contrast, reduced motion and a screen
// reader announcer. No account, no gate: settings apply immediately and
// persist locally. Labels are pt-BR inline like terminal-controls; full
// catalog i18n is a separate wave.
export const ACCESSIBILITY_STORAGE_KEY = "ordax.accessibility/1";
export const ZOOM_MIN = 0.8;
export const ZOOM_MAX = 2;
export const ZOOM_STEP = 0.1;

export function normalizeAccessibilitySettings(value) {
  const raw = value && typeof value === "object" ? value : {};
  const zoom = typeof raw.zoom === "number" && Number.isFinite(raw.zoom)
    ? Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(raw.zoom * 10) / 10))
    : 1;
  return Object.freeze({
    zoom,
    highContrast: raw.highContrast === true,
    reduceMotion: raw.reduceMotion === true,
    announce: raw.announce !== false,
  });
}

// Persistence mechanics live here, not in composition: callers load/save
// settings without knowing the storage handle or key. The storage
// parameter stays injectable for tests and non-DOM hosts.
export function loadAccessibilitySettings(storage = globalThis.localStorage) {
  try {
    return normalizeAccessibilitySettings(JSON.parse(storage?.getItem(ACCESSIBILITY_STORAGE_KEY) ?? "null"));
  } catch {
    return normalizeAccessibilitySettings(null);
  }
}

export function saveAccessibilitySettings(settings, storage = globalThis.localStorage) {
  const value = normalizeAccessibilitySettings(settings);
  try { storage?.setItem(ACCESSIBILITY_STORAGE_KEY, JSON.stringify(value)); } catch { /* fail-soft */ }
  return value;
}

export function applyAccessibilitySettings(root, settings) {
  const value = normalizeAccessibilitySettings(settings);
  if (!root) return value;
  root.style?.setProperty?.("--ordax-ui-zoom", String(value.zoom));
  if (root.style) root.style.fontSize = `${Math.round(value.zoom * 100)}%`;
  root.dataset.ordaxHighContrast = String(value.highContrast);
  root.dataset.ordaxReduceMotion = String(value.reduceMotion);
  root.classList?.toggle?.("ordax-high-contrast", value.highContrast);
  root.classList?.toggle?.("ordax-reduce-motion", value.reduceMotion);
  return value;
}

// Single polite+assertive announcer pair for screen readers. Reusing one
// live region avoids the duplicate aria-live defect fixed in the tray.
export function createAnnouncer(documentObject, parent) {
  const polite = documentObject.createElement("div");
  polite.setAttribute("role", "status");
  polite.setAttribute("aria-live", "polite");
  polite.setAttribute("aria-atomic", "true");
  polite.className = "ordax-visually-hidden";
  const assertive = documentObject.createElement("div");
  assertive.setAttribute("role", "alert");
  assertive.setAttribute("aria-live", "assertive");
  assertive.setAttribute("aria-atomic", "true");
  assertive.className = "ordax-visually-hidden";
  parent?.append?.(polite, assertive);
  return Object.freeze({
    announce(message, { urgent = false } = {}) {
      const target = urgent ? assertive : polite;
      // Clear first so repeating the same message is announced again.
      target.textContent = "";
      target.textContent = String(message ?? "");
    },
    destroy() { polite.remove?.(); assertive.remove?.(); },
  });
}

export function mountAccessibilityControls(container, {
  documentObject = container?.ownerDocument,
  storage = globalThis.localStorage,
  root = documentObject?.documentElement ?? null,
  announcer = null,
} = {}) {
  if (!container || !documentObject) throw new TypeError("Accessibility controls require a container and document");
  let settings = loadAccessibilitySettings(storage);
  const section = documentObject.createElement("section");
  section.className = "ordax-accessibility";
  const title = documentObject.createElement("h4");
  title.textContent = "Acessibilidade";
  const status = documentObject.createElement("p");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");

  const makeButton = (label, action) => {
    const button = documentObject.createElement("button");
    button.type = "button";
    button.className = "ordax-accessibility-action";
    button.textContent = label;
    button.addEventListener("click", () => update(action(settings)));
    return button;
  };
  const zoomOut = makeButton("Diminuir zoom (Ctrl −)", (s) => ({ ...s, zoom: s.zoom - ZOOM_STEP }));
  const zoomIn = makeButton("Aumentar zoom (Ctrl +)", (s) => ({ ...s, zoom: s.zoom + ZOOM_STEP }));
  const zoomReset = makeButton("Zoom 100% (Ctrl 0)", (s) => ({ ...s, zoom: 1 }));
  const contrast = makeButton("Alto contraste", (s) => ({ ...s, highContrast: !s.highContrast }));
  const motion = makeButton("Reduzir movimento", (s) => ({ ...s, reduceMotion: !s.reduceMotion }));
  const announceToggle = makeButton("Anúncios para leitor de tela", (s) => ({ ...s, announce: !s.announce }));

  function render() {
    status.textContent = `Zoom ${Math.round(settings.zoom * 100)}% · alto contraste ${settings.highContrast ? "ligado" : "desligado"} · movimento reduzido ${settings.reduceMotion ? "ligado" : "desligado"}`;
    contrast.setAttribute("aria-pressed", String(settings.highContrast));
    motion.setAttribute("aria-pressed", String(settings.reduceMotion));
    announceToggle.setAttribute("aria-pressed", String(settings.announce));
    zoomOut.disabled = settings.zoom <= ZOOM_MIN;
    zoomIn.disabled = settings.zoom >= ZOOM_MAX;
  }
  function update(next) {
    settings = normalizeAccessibilitySettings(next);
    applyAccessibilitySettings(root, settings);
    saveAccessibilitySettings(settings, storage);
    render();
    if (settings.announce) announcer?.announce(status.textContent);
  }
  const onKeyDown = (event) => {
    if (!event.ctrlKey && !event.metaKey) return;
    if (event.key === "+" || event.key === "=") { event.preventDefault?.(); update({ ...settings, zoom: settings.zoom + ZOOM_STEP }); }
    else if (event.key === "-") { event.preventDefault?.(); update({ ...settings, zoom: settings.zoom - ZOOM_STEP }); }
    else if (event.key === "0") { event.preventDefault?.(); update({ ...settings, zoom: 1 }); }
  };
  documentObject.addEventListener?.("keydown", onKeyDown);
  section.append(title, status, zoomOut, zoomIn, zoomReset, contrast, motion, announceToggle);
  container.replaceChildren(section);
  applyAccessibilitySettings(root, settings);
  render();
  return Object.freeze({
    element: section,
    get settings() { return settings; },
    update,
    destroy() {
      documentObject.removeEventListener?.("keydown", onKeyDown);
      if (container.contains?.(section)) container.replaceChildren();
    },
  });
}
