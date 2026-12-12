/**
 * Order dock windows by their stable placement ordinal. Window arrays are
 * z-ordered, so focusing or minimizing reshuffles them; the dock must keep
 * the position each window earned when it opened. Windows without an
 * ordinal yet keep their relative order after the ordered ones.
 * @template T
 * @param {readonly T[]} windows
 * @param {(windowState: T) => number | undefined} ordinalOf
 * @returns {T[]}
 */
export function orderDockWindows(windows, ordinalOf) {
  const rank = (windowState) => {
    const ordinal = ordinalOf(windowState);
    return Number.isFinite(ordinal) ? ordinal : Number.MAX_SAFE_INTEGER;
  };
  return [...windows].sort((left, right) => rank(left) - rank(right));
}

/**
 * Pick the window a pinned dock button represents for one app: the active
 * window when it belongs to the app, otherwise the earliest by placement
 * ordinal. Taking the first window in z-order made a pinned app with two
 * windows show the minimized one's state and toggle it instead of the
 * active window the user is looking at.
 * @template T
 * @param {readonly T[]} windows
 * @param {string} appId
 * @param {string | null | undefined} activeWindowId
 * @returns {T | null}
 */
export function selectDockWindowForApp(windows, appId, activeWindowId) {
  const own = windows.filter((windowState) => windowState.appId === appId);
  if (own.length === 0) return null;
  return own.find((windowState) => windowState.id === activeWindowId && !windowState.minimized)
    ?? orderDockWindows(own, (windowState) => windowState.placementOrdinal)[0];
}

/**
 * Move keyboard focus through a host-owned dock without activating an app.
 * The host supplies its dock container and optional horizontal reveal logic.
 * @param {any} event
 * @param {Element | null} container
 * @param {string} selector
 * @param {(item: HTMLElement) => void} [reveal]
 */
export function moveDockFocus(event, container, selector, reveal) {
  if (!container || event.altKey || event.ctrlKey || event.metaKey
    || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return false;

  const items = [...container.querySelectorAll(selector)].filter((item) => (
    !item.disabled && !item.hidden && item.getClientRects().length > 0
  ));
  const current = event.target?.closest?.(selector);
  const index = items.indexOf(current);
  if (index < 0 || items.length === 0) return false;

  const nextIndex = event.key === "Home" ? 0
    : event.key === "End" ? items.length - 1
      : (index + (event.key === "ArrowRight" ? 1 : -1) + items.length) % items.length;
  event.preventDefault();
  const next = items[nextIndex];
  next.focus({ preventScroll: true });
  if (reveal) reveal(next);
  else next.scrollIntoView({ block: "nearest", inline: "nearest" });
  return true;
}

/**
 * Let a desktop wheel scroll an overflowing horizontal dock. Trackpads keep
 * their native horizontal delta; vertical mouse wheels are mapped to the
 * dock only while it can consume movement, so the page can still scroll at
 * either edge. Ctrl/Meta wheel is pinch zoom and is never consumed, and
 * sub-pixel precision deltas accumulate in the dock instead of chaining.
 * @param {any} event
 * @param {HTMLElement | null} dock
 */
export function scrollDockFromWheel(event, dock) {
  if (!dock || event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return false;
  if (!Number.isFinite(dock.scrollWidth) || !Number.isFinite(dock.clientWidth)
    || !Number.isFinite(dock.scrollLeft)) return false;
  const maxScroll = Math.max(0, dock.scrollWidth - dock.clientWidth);
  if (maxScroll <= 1) return false;

  const deltaX = Number.isFinite(event.deltaX) ? event.deltaX : 0;
  const deltaY = Number.isFinite(event.deltaY) ? event.deltaY : 0;
  // A substantial horizontal component pointing against the vertical one is
  // an explicit horizontal gesture; the dominant-axis mapping must not roll
  // the dock the other way. Same-sign diagonals keep the dominant axis.
  const horizontalIntent = deltaX !== 0 && deltaY !== 0
    && Math.sign(deltaX) !== Math.sign(deltaY)
    && Math.abs(deltaX) >= Math.abs(deltaY) / 4;
  const delta = horizontalIntent || Math.abs(deltaX) > Math.abs(deltaY) ? deltaX : deltaY;
  if (delta === 0) return false;
  const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? dock.clientWidth : 1;
  const current = dock.scrollLeft;
  const next = Math.min(maxScroll, Math.max(0, current + delta * unit));
  // Precision wheels and trackpads report sub-pixel deltas. Consume any
  // movement the dock can still make so it accumulates here instead of
  // chaining to the page behind the dock; only a dock already at the edge
  // in the requested direction lets the event through.
  if (next === current) return false;

  event.preventDefault();
  dock.scrollLeft = next;
  return true;
}

/**
 * Move focus spatially through desktop shortcuts without opening an app.
 * The DOM layout is authoritative, so columns can adapt to each host's canvas.
 * @param {any} event
 * @param {Element | null} container
 * @param {string} selector
 */
export function moveDesktopShortcutFocus(event, container, selector) {
  if (!container || event.altKey || event.ctrlKey || event.metaKey
    || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return false;

  const items = [...container.querySelectorAll(selector)].filter((item) => (
    !item.disabled && !item.hidden && item.getClientRects().length > 0
  ));
  const current = event.target?.closest?.(selector);
  const index = items.indexOf(current);
  if (index < 0 || items.length === 0) return false;

  let next;
  if (event.key === "Home") next = items[0];
  else if (event.key === "End") next = items[items.length - 1];
  else {
    const bounds = current.getBoundingClientRect();
    const centerX = bounds.left + bounds.width / 2;
    const centerY = bounds.top + bounds.height / 2;
    const directions = {
      ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
    };
    const [directionX, directionY] = directions[event.key];
    const candidates = items.filter((item) => item !== current).map((item) => {
      const rect = item.getBoundingClientRect();
      const deltaX = rect.left + rect.width / 2 - centerX;
      const deltaY = rect.top + rect.height / 2 - centerY;
      const primary = deltaX * directionX + deltaY * directionY;
      const perpendicular = Math.abs(deltaX * directionY - deltaY * directionX);
      return { item, primary, perpendicular };
    }).filter((candidate) => candidate.primary > 0)
      .sort((left, right) => (left.primary + left.perpendicular * 1.5)
        - (right.primary + right.perpendicular * 1.5));
    next = candidates[0]?.item;
  }

  if (!next) return false;
  event.preventDefault();
  next.focus({ preventScroll: true });
  next.scrollIntoView({ block: "nearest", inline: "nearest" });
  return true;
}
