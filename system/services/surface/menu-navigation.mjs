/**
 * Vertical menu keyboard navigation, shared by every Native menu owner.
 * Arrow keys wrap, Home/End jump to the edges, and disabled or hidden
 * items never receive focus. Activation stays with the item itself.
 */
export function menuItems(container, selector) {
  if (!container) return [];
  return [...container.querySelectorAll(selector)].filter((item) => (
    !item.disabled && !item.hidden && !item.closest?.("[hidden]")
  ));
}

/**
 * Focus the first ("first") or last ("last") enabled menu item.
 * Returns true when an item took focus.
 */
export function focusMenuEdge(container, selector, edge = "first") {
  const items = menuItems(container, selector);
  const item = edge === "last" ? items.at(-1) : items[0];
  if (!item) return false;
  item.focus({ preventScroll: true });
  item.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  return true;
}

/**
 * Move focus inside an open menu for ArrowDown/ArrowUp/Home/End.
 * Returns true when the key was consumed.
 */
export function moveMenuFocus(event, container, selector) {
  if (!container || event.altKey || event.ctrlKey || event.metaKey
    || !["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return false;
  const items = menuItems(container, selector);
  if (items.length === 0) return false;
  const current = event.target?.closest?.(selector) ?? null;
  const index = items.indexOf(current);
  if (index < 0) return false;
  const nextIndex = event.key === "Home" ? 0
    : event.key === "End" ? items.length - 1
      : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
  event.preventDefault();
  items[nextIndex].focus({ preventScroll: true });
  items[nextIndex].scrollIntoView?.({ block: "nearest", inline: "nearest" });
  return true;
}
