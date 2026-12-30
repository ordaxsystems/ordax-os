// Presentation-only navigation for the Account, Settings and System views.
// Section authority, data ownership and focus remain with each host.
const NAV_SELECTOR = ".ordax-section-navigation";
const ACTIVE_SELECTOR = '.ordax-section-navigation-item[aria-current="page"]';

export function captureSectionNavigationScroll(slot) {
  const rail = slot?.querySelector?.(NAV_SELECTOR);
  return rail && Number.isFinite(rail.scrollLeft) ? rail.scrollLeft : null;
}

export function restoreSectionNavigationScroll(slot, previousScrollLeft, sameSection) {
  const rail = slot?.querySelector?.(NAV_SELECTOR);
  if (!rail) return;
  if (sameSection && Number.isFinite(previousScrollLeft)) {
    // An ordinary data refresh must not reset the user's deliberate scroll.
    rail.scrollLeft = previousScrollLeft;
    return;
  }
  const active = rail.querySelector(ACTIVE_SELECTOR);
  if (!active || rail.clientWidth <= 0 || rail.scrollWidth <= rail.clientWidth) return;
  const bounds = rail.getBoundingClientRect();
  const item = active.getBoundingClientRect();
  if (![bounds.left, bounds.right, item.left, item.right].every(Number.isFinite)) return;
  // Only move the inner rail; scrollIntoView might also move the window body.
  const inset = 8;
  let offset = 0;
  if (item.left < bounds.left + inset) offset = item.left - bounds.left - inset;
  else if (item.right > bounds.right - inset) offset = item.right - bounds.right + inset;
  if (offset !== 0) {
    const maxScroll = rail.scrollWidth - rail.clientWidth;
    rail.scrollLeft = Math.max(0, Math.min(maxScroll, rail.scrollLeft + offset));
  }
}

/** Refocus the active section if a previously focused action was revoked.
 *  The current view still owns navigation, eligibility and action lifecycle. */
export function restoreSectionFocusFallback(slot, priorFocus, target) {
  if (!priorFocus || (target && !target.disabled && !target.hidden
      && !target.closest?.("[hidden]"))) return false;
  const active = slot?.querySelector?.(ACTIVE_SELECTOR);
  if (!active || active.disabled || active.hidden || active.closest?.("[hidden]")) return false;
  active.focus({ preventScroll: true });
  return true;
}

/**
 * One skeleton for Settings, System, Account and Store: the sections on the
 * left, one title and the content on the right. Each app only says what it has.
 * items: { id, label, active }; dataKey names the attribute its clicks read.
 * Returns { page, content }: the app appends its sections to content.
 */
export function createSectionPage(documentObject, { name, navigationLabel, items, dataKey, title, subtitle = "", status = null }) {
  const make = (tag, className, text) => {
    const element = documentObject.createElement(tag);
    element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  };
  const page = make("div", `ordax-section-page ordax-${name}-view`);
  const navigation = make("nav", "ordax-section-navigation");
  navigation.setAttribute("aria-label", navigationLabel);
  for (const item of items) {
    const button = make("button", "ordax-section-navigation-item", item.label);
    button.type = "button";
    button.dataset[dataKey] = item.id;
    button.dataset.active = String(item.active);
    button.setAttribute("aria-current", item.active ? "page" : "false");
    navigation.append(button);
  }
  const content = make("div", "ordax-section-page-content");
  const header = make("header", "ordax-section-page-header");
  const copy = make("div", "");
  copy.append(make("h3", "ordax-section-page-title", title));
  if (subtitle) copy.append(make("p", "ordax-section-page-subtitle", subtitle));
  header.append(copy);
  if (status) header.append(status);
  content.append(header);
  page.append(navigation, content);
  return { page, content };
}
