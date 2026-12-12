// One asset-failure rule for Surface images rendered as markup strings.
// A failed decorative image (empty alt) is hidden and its asset host is
// marked, so CSS can restore the non-image fallback (art, gradient, label)
// instead of leaving a broken-image glyph over a suppressed fallback.
// A failed informative image stays in place: its alt text is the fallback.
export function markFailedAssetImage(image) {
  if (!image || image.dataset.assetState === 'failed') return false;
  image.dataset.assetState = 'failed';
  const host = image.closest?.('[data-asset-host]');
  if (host) host.dataset.assetState = 'failed';
  if (!image.getAttribute('alt')) image.hidden = true;
  return true;
}

function scanAssetImages(root) {
  for (const image of root.querySelectorAll?.('img') ?? []) {
    // Already failed before the watcher attached (cached 404, bad decode).
    if (image.complete && image.naturalWidth === 0 && image.getAttribute('src'))
      markFailedAssetImage(image);
  }
}

/** Watch a render root for image failures, including re-rendered markup.
 * Error events do not bubble, so listen in the capture phase. Returns a
 * disposer; callers also get `scan` to re-check after each render. */
export function watchAssetImages(root) {
  const onError = (event) => {
    if (event.target?.tagName === 'IMG') markFailedAssetImage(event.target);
  };
  root.addEventListener('error', onError, true);
  scanAssetImages(root);
  return Object.freeze({
    scan: () => scanAssetImages(root),
    destroy: () => root.removeEventListener('error', onError, true),
  });
}
