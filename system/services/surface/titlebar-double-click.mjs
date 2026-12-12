// Shared owner for titlebar double-click-to-maximize in both hosts.
//
// A browser `dblclick` only proves two presses landed on the same element;
// it does not prove either press was a click. A press that dragged the
// window still produces `click` on release (pointer capture keeps the
// titlebar as target), so drag-then-click and click-then-drag both arrive
// here as a double-click and must not toggle maximize. Only the primary
// button may maximize: other buttons belong to context menus and chords.
//
// Hosts record every titlebar press outcome (moved or not) in order; the
// guard accepts a double-click only when the last two recorded presses
// were unmoved presses on the same window.
export function createTitlebarDoubleClickGuard() {
  const presses = [];
  return Object.freeze({
    recordPress(windowKey, moved) {
      presses.push({ windowKey, moved: moved === true });
      if (presses.length > 2) presses.shift();
    },
    accepts(windowKey, button) {
      if (button !== 0) return false;
      // No recorded presses: the window could not be dragged (maximized,
      // compact or narrow workspace), so nothing contradicts a click.
      if (presses.length === 0) return true;
      return presses.length === 2
        && presses.every((press) => press.windowKey === windowKey && !press.moved);
    },
  });
}
