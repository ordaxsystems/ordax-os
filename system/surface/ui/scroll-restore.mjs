// Presentation-only scroll continuity for a repainted window body.
// The view owner keeps navigation, data and focus; this owner only decides
// what happens to the deliberate scroll position across a repaint.
//
// A repaint rebuilds the slot inside the persistent scrollable window body.
// Without an explicit capture/restore the position is whatever the browser
// clamps to while the content is replaced: opening a short detail from deep
// in a long list clamps toward the top, and returning then focuses the card
// with preventScroll while the view sits at the top -- focus off-screen and
// the user's place lost. Arrival at a different view is not decided here;
// the section-navigation owner owns that landing.

export function captureScrollPosition(element) {
  if (!element) return null;
  return Object.freeze({
    scrollTop: Number.isFinite(element.scrollTop) ? element.scrollTop : 0,
    scrollLeft: Number.isFinite(element.scrollLeft) ? element.scrollLeft : 0,
  });
}

export function restoreScrollPosition(element, position) {
  if (!element || !position) return false;
  element.scrollTop = position.scrollTop;
  element.scrollLeft = position.scrollLeft;
  return true;
}

// Places are { view, detailId } snapshots of what was painted before and
// what is being painted now. Returns one decision:
// - "restore": same place repainted; put the captured position back.
// - "save-list": list -> detail in the same view; save the captured list
//   position and land the detail at the top.
// - "restore-list": detail -> list in the same view; put the saved list
//   position back so the refocused card is on screen.
// - "leave": first paint or a different view; another owner decides.
export function scrollRestoreDecision(previousPlace, nextPlace, captured, savedList) {
  if (!previousPlace || !nextPlace || previousPlace.view !== nextPlace.view) {
    return Object.freeze({ action: "leave", position: null });
  }
  if (previousPlace.detailId === nextPlace.detailId) {
    return Object.freeze({ action: "restore", position: captured });
  }
  if (previousPlace.detailId === null && nextPlace.detailId !== null) {
    return Object.freeze({ action: "save-list", position: captured });
  }
  if (previousPlace.detailId !== null && nextPlace.detailId === null) {
    return savedList
      ? Object.freeze({ action: "restore-list", position: savedList })
      : Object.freeze({ action: "leave", position: null });
  }
  // Detail -> a different detail in the same view lands at the top without
  // overwriting the saved list position.
  return Object.freeze({ action: "save-list", position: savedList });
}
