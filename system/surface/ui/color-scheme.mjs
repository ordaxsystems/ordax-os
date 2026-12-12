// Single owner of the document color scheme.
//
// The theme attributes on the Surface root only reach descendants of that
// root. Native controls, scrollbars, the overscroll canvas and overlays
// appended to <body> (boot screen, first-run, local-session lock, dialogs)
// follow the scheme of the document element instead, so the resolved
// appearance must be projected there too. Web already projected it inline;
// Native never did, which left a dark Surface with a light document scheme:
// light scrollbars and light native controls around a dark workspace.
//
// Canvas colors mirror --md-canvas in meridian.tokens.css (light/dark) and
// are pinned to that sheet by test_surface_dark_scheme.mjs.
export const DOCUMENT_CANVAS_COLORS = Object.freeze({
  light: "#f4f2ed",
  dark: "#202824",
});

const SCHEME_ATTRIBUTES = ["data-theme", "data-ordax-theme", "data-ordax-palette"];

export function createDocumentColorSchemeOwner(documentElement) {
  if (!documentElement || typeof documentElement.setAttribute !== "function") {
    throw new TypeError("Document color scheme owner requires the document element");
  }
  const documentObject = documentElement.ownerDocument;
  const originalAttributes = SCHEME_ATTRIBUTES.map((name) => [
    name,
    documentElement.getAttribute(name),
  ]);
  const originalColorScheme = documentElement.style?.colorScheme ?? "";
  // Hosts paint the critical canvas inline on <html> before first paint;
  // the owner must project the resolved canvas over it (and restore the
  // original), or a dark appearance keeps the inline light background.
  const originalBackground = documentElement.style?.background ?? "";
  let themeColorMeta = documentObject?.querySelector?.('meta[name="theme-color"]') ?? null;
  const createdThemeColorMeta = themeColorMeta === null;
  const originalThemeColor = themeColorMeta?.getAttribute("content") ?? null;
  let restored = false;

  return Object.freeze({
    apply(appearance) {
      const scheme = appearance?.scheme === "dark" ? "dark" : "light";
      const colorTheme = typeof appearance?.colorTheme === "string" && appearance.colorTheme
        ? appearance.colorTheme
        : scheme;
      const attributes = {
        "data-theme": colorTheme,
        "data-ordax-theme": scheme,
        "data-ordax-palette": colorTheme === "native" ? "native" : "standard",
      };
      for (const [name, value] of Object.entries(attributes)) {
        if (documentElement.getAttribute(name) !== value) {
          documentElement.setAttribute(name, value);
        }
      }
      if (documentElement.style && documentElement.style.colorScheme !== scheme) {
        documentElement.style.colorScheme = scheme;
      }
      if (!themeColorMeta && documentObject?.head && documentObject.createElement) {
        themeColorMeta = documentObject.createElement("meta");
        themeColorMeta.setAttribute("name", "theme-color");
        documentObject.head.append(themeColorMeta);
      }
      const canvas = DOCUMENT_CANVAS_COLORS[scheme];
      if (documentElement.style && documentElement.style.background !== canvas) {
        documentElement.style.background = canvas;
      }
      if (themeColorMeta && themeColorMeta.getAttribute("content") !== canvas) {
        themeColorMeta.setAttribute("content", canvas);
      }
      restored = false;
    },
    restore() {
      if (restored) return;
      restored = true;
      for (const [name, value] of originalAttributes) {
        if (value === null) documentElement.removeAttribute(name);
        else documentElement.setAttribute(name, value);
      }
      if (documentElement.style) {
        documentElement.style.colorScheme = originalColorScheme;
        documentElement.style.background = originalBackground;
      }
      if (themeColorMeta) {
        if (createdThemeColorMeta) {
          themeColorMeta.remove();
          themeColorMeta = null;
        } else if (originalThemeColor === null) {
          themeColorMeta.removeAttribute("content");
        } else {
          themeColorMeta.setAttribute("content", originalThemeColor);
        }
      }
    },
  });
}
