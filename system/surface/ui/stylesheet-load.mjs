// Stylesheet load owner: a <link rel="stylesheet"> that fails (missing file
// after an update skew, host I/O error) otherwise leaves the Surface mounted
// unstyled or half-styled with no named failure — hidden controls surface,
// overlays stop covering, and every var(--ordax-*) without a fallback
// resolves to nothing. Compositions that load sheets by link must settle
// them through here before mounting: each failed sheet is retried once in
// its original cascade position, and a sheet that still fails is reported
// by href so the caller can fail closed instead of presenting lying
// controls. Bundler-imported sheets (Web composition) fail at build time
// and need no runtime owner.

function retryStylesheet(documentObject, link, timeoutMs) {
  return new Promise((resolve) => {
    const replacement = documentObject.createElement("link");
    replacement.rel = "stylesheet";
    replacement.href = link.href;
    if (link.media) replacement.media = link.media;
    let settled = false;
    const finish = (loaded) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      link.removeEventListener("load", onOriginalLoad);
      if (loaded) link.remove();
      else replacement.remove();
      resolve(loaded);
    };
    // The original may merely have been pending when inspected; whichever
    // copy loads first wins and the other is dropped, preserving order.
    const onOriginalLoad = () => {
      replacement.remove();
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        resolve(true);
      }
    };
    const timer = setTimeout(() => finish(false), timeoutMs);
    link.addEventListener("load", onOriginalLoad, { once: true });
    replacement.addEventListener("load", () => finish(true), { once: true });
    replacement.addEventListener("error", () => finish(false), { once: true });
    link.after(replacement);
  });
}

/**
 * Settle every stylesheet link in the document.
 * @param {Document} documentObject
 * @param {{timeoutMs?: number}} [options]
 * @returns {Promise<Readonly<{loaded: readonly string[], failed: readonly string[]}>>}
 *   hrefs that are applied, and hrefs that failed even after one retry.
 */
export async function ensureStylesheetsLoaded(documentObject, { timeoutMs = 10000 } = {}) {
  if (!documentObject || typeof documentObject.querySelectorAll !== "function") {
    throw new TypeError("Stylesheet load owner requires a document");
  }
  const links = [...documentObject.querySelectorAll('link[rel~="stylesheet"]')]
    .filter((link) => !link.disabled && link.media !== "print");
  const settled = await Promise.all(links.map(async (link) => ({
    href: link.href,
    loaded: Boolean(link.sheet) || await retryStylesheet(documentObject, link, timeoutMs),
  })));
  const loaded = settled.filter((entry) => entry.loaded).map((entry) => entry.href);
  const failed = settled.filter((entry) => !entry.loaded).map((entry) => entry.href);
  return Object.freeze({ loaded: Object.freeze(loaded), failed: Object.freeze(failed) });
}
