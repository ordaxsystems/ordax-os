import { assertLocalizationPort } from "../../contracts/localization.mjs";
import { assertAppActivationPort } from "../../contracts/app-activation.mjs";
import {
  assertNotificationsPort,
  validateNotificationsSnapshot,
} from "../../contracts/notifications.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { createLocaleFormatting } from "../../services/i18n/formatting.mjs";
import { notificationSourceLabel } from "../../services/notifications/catalog.mjs";
import { notificationPresentationCopy } from "../../services/notifications/presentation.mjs";
import { resolveRegionalTimeZone } from "../../services/preferences/regional.mjs";

function requireHost(root, selector, label) {
  const element = root.querySelector(selector);
  if (!(element instanceof HTMLElement)) {
    throw new Error(`Notification center requires ${label}`);
  }
  return element;
}

function ensureNotificationMarkup(root, translate) {
  if (root.querySelector("[data-notification-tray], [data-quick-panel='notifications']")) {
    throw new Error("Notification center is already mounted");
  }
  const documentRef = root.ownerDocument;
  const trayHost = requireHost(root, "[data-sidebar-notification-slot]", "sidebar notification host");
  const panelHost = requireHost(root, "[data-quick-panel-layer]", "quick-panel layer");

  const tray = documentRef.createElement("button");
  tray.type = "button";
  tray.className = "ordax-tray-item ordax-tray-notifications";
  tray.dataset.notificationTray = "";
  tray.dataset.quickPanelToggle = "notifications";
  tray.setAttribute("aria-expanded", "false");
  tray.setAttribute("aria-controls", "ordax-quick-notifications");
  tray.setAttribute("aria-label", translate("notifications.tray.none"));

  const icon = documentRef.createElement("span");
  icon.className = "ordax-tray-icon ordax-notification-bell";
  icon.setAttribute("aria-hidden", "true");
  const bellShape = documentRef.createElement("span");
  bellShape.className = "ordax-notification-bell-shape";
  icon.append(bellShape);

  const badge = documentRef.createElement("span");
  badge.className = "ordax-notification-badge";
  badge.dataset.notificationUnreadCount = "";
  badge.setAttribute("aria-hidden", "true");
  badge.hidden = true;
  tray.append(icon, badge);
  trayHost.replaceChildren(tray);

  const panel = documentRef.createElement("section");
  panel.id = "ordax-quick-notifications";
  panel.className = "ordax-quick-panel ordax-quick-panel-notifications";
  panel.dataset.quickPanel = "notifications";
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-modal", "false");
  panel.setAttribute("aria-labelledby", "ordax-quick-notifications-title");
  panel.hidden = true;

  const header = documentRef.createElement("header");
  header.className = "ordax-quick-panel-header";
  const headingWrap = documentRef.createElement("div");
  const kicker = documentRef.createElement("span");
  kicker.className = "ordax-quick-kicker";
  const heading = documentRef.createElement("h2");
  heading.id = "ordax-quick-notifications-title";
  headingWrap.append(kicker, heading);
  const close = documentRef.createElement("button");
  close.type = "button";
  close.className = "ordax-quick-close";
  close.dataset.quickPanelClose = "";
  close.textContent = "×";
  header.append(headingWrap, close);

  const content = documentRef.createElement("div");
  content.dataset.notificationContent = "";
  panel.append(header, content);
  panelHost.prepend(panel);
  return Object.freeze({ tray, badge, panel, kicker, heading, close, content,
    remove() { panel.remove(); tray.remove(); },
  });
}

// One presentation consumes an optional authorized port; absence never creates a feed.
function createViewMarkup(root) {
  const documentRef = root.ownerDocument;
  const create = (tag, className, attribute = null) => {
    const node = documentRef.createElement(tag);
    node.className = className;
    if (attribute) node.setAttribute(attribute, "");
    return node;
  };
  const button = (attribute) => {
    const node = create("button", "ordax-notification-action", attribute);
    node.type = "button";
    return node;
  };
  const view = create("section", "ordax-notification-center", "data-notification-center");
  const summary = create("div", "ordax-notification-summary");
  const status = create("p", "ordax-notification-status", "data-notification-status");
  status.setAttribute("role", "status");
  const doNotDisturb = button("data-notification-do-not-disturb");
  doNotDisturb.setAttribute("aria-pressed", "false");
  summary.append(status, doNotDisturb);
  const filters = create("div", "ordax-notification-filters");
  filters.setAttribute("role", "group");
  const all = button("data-notification-filter");
  all.dataset.notificationFilter = "all";
  const unread = button("data-notification-filter");
  unread.dataset.notificationFilter = "unread";
  filters.append(all, unread);
  const scroll = create("div", "ordax-notification-scroll");
  const empty = create("p", "ordax-notification-empty", "data-notification-empty");
  const list = create("div", "ordax-notification-list", "data-notification-list");
  const error = create("p", "ordax-notification-error");
  error.setAttribute("role", "alert");
  error.hidden = true;
  scroll.append(empty, list);
  const footer = create("footer", "ordax-notification-footer");
  const actions = create("div", "ordax-notification-footer-actions");
  const markAllRead = button("data-notification-mark-all-read");
  const clearRead = button("data-notification-clear-read");
  actions.append(markAllRead, clearRead);
  const persistence = create("p", "ordax-notification-persistence", "data-notification-persistence");
  footer.append(actions, persistence);
  // Arrival announcements live outside the panel content: a new entry must
  // reach assistive tech even while the panel is closed, without stealing
  // focus. Two persistent regions keep urgency proportional to the level.
  const announcePolite = create("p", "ordax-notification-announcement", "data-notification-announce-polite");
  announcePolite.setAttribute("role", "status");
  announcePolite.setAttribute("aria-live", "polite");
  announcePolite.setAttribute("aria-atomic", "true");
  const announceAssertive = create("p", "ordax-notification-announcement", "data-notification-announce-assertive");
  announceAssertive.setAttribute("role", "alert");
  announceAssertive.setAttribute("aria-live", "assertive");
  announceAssertive.setAttribute("aria-atomic", "true");
  view.append(summary, filters, scroll, error, footer, announcePolite, announceAssertive);
  root.append(view);
  return { view, filters, all, unread, status, list, empty, error, persistence, actions, announcePolite, announceAssertive,
    doNotDisturb, markAllRead, clearRead };
}

function buildEntryNode(documentRef, entry) {
  const article = documentRef.createElement("article");
  article.className = "ordax-notification-entry";
  article.dataset.notificationId = entry.id;

  const header = documentRef.createElement("div");
  header.className = "ordax-notification-entry-header";
  const source = documentRef.createElement("span");
  source.dataset.notificationSource = "";
  source.className = "ordax-notification-source";
  const time = documentRef.createElement("time");
  time.dataset.notificationTime = "";
  time.className = "ordax-notification-time";
  const level = documentRef.createElement("span");
  level.className = "ordax-notification-level";
  level.dataset.notificationLevel = "";
  header.append(source, level, time);

  const title = documentRef.createElement("strong");
  title.dataset.notificationTitle = "";
  title.className = "ordax-notification-title";
  const message = documentRef.createElement("p");
  message.dataset.notificationMessage = "";
  message.className = "ordax-notification-message";

  const actions = documentRef.createElement("div");
  actions.className = "ordax-notification-actions";
  const open = documentRef.createElement("button");
  open.type = "button";
  open.className = "ordax-notification-action";
  open.dataset.notificationOpen = entry.id;
  const dismiss = documentRef.createElement("button");
  dismiss.type = "button";
  dismiss.className = "ordax-notification-action";
  dismiss.dataset.notificationDismiss = entry.id;
  const markRead = documentRef.createElement("button");
  markRead.type = "button";
  markRead.className = "ordax-notification-action";
  markRead.dataset.notificationMarkRead = entry.id;
  actions.append(open, markRead, dismiss);
  article.append(header, title, message, actions);
  return article;
}

function syncTimestamp(time, value, formatting, timeZone, translate) {
  const date = new Date(value);
  if (!Number.isSafeInteger(value) || value < 0 || Number.isNaN(date.getTime())) {
    time.removeAttribute("datetime");
    time.textContent = translate("notifications.time.unavailable");
    return;
  }
  time.dateTime = date.toISOString();
  time.textContent = formatting.formatDate(date, {
    timeZone,
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function updateEntryNode(node, entry, localization, formatting, timeZone) {
  const t = localization.translate;
  node.dataset.level = entry.level;
  node.dataset.read = String(entry.read);
  const source = node.querySelector("[data-notification-source]");
  const time = node.querySelector("[data-notification-time]");
  const title = node.querySelector("[data-notification-title]");
  const message = node.querySelector("[data-notification-message]");
  const open = node.querySelector("[data-notification-open]");
  const dismiss = node.querySelector("[data-notification-dismiss]");
  const markRead = node.querySelector("[data-notification-mark-read]");
  const copy = notificationPresentationCopy(entry, localization);
  source.textContent = notificationSourceLabel(entry.sourceId, t);
  node.querySelector("[data-notification-level]").textContent = t(`notifications.level.${entry.level}`);
  syncTimestamp(time, entry.createdAt, formatting, timeZone, t);
  title.textContent = copy.title;
  message.textContent = copy.message;
  open.textContent = t("notifications.action.open");
  dismiss.textContent = t("notifications.action.dismiss");
  dismiss.setAttribute("aria-label", t("notifications.action.dismissItem", { title: copy.title }));
  markRead.hidden = entry.read;
  markRead.textContent = t("notifications.action.markRead");
  markRead.setAttribute("aria-label", t("notifications.action.markReadItem", { title: copy.title }));
  if (entry.destination) {
    open.hidden = false;
    open.dataset.notificationOpen = entry.id;
    open.setAttribute(
      "aria-label",
      t("notifications.action.openDestination", { title: copy.title }),
    );
  } else {
    open.hidden = true;
    open.removeAttribute("aria-label");
  }
}

/**
 * An action only counts as done when the re-read snapshot reached the state
 * the user asked for, scoped to the entries that existed before the click:
 * a host that silently keeps the old state (clear/mark/DND no-op) must read
 * as a named failure, never as success. Entries that arrive during the
 * action do not fail it.
 */
export function notificationActionReachedEndState(before, action, after) {
  if (!before || !after || !action) return false;
  const afterById = new Map(after.entries.map(entry => [entry.id, entry]));
  switch (action.kind) {
    case "do-not-disturb":
      return after.doNotDisturb === action.value;
    case "mark-all-read":
      return before.entries.every(entry => entry.read || afterById.get(entry.id)?.read !== false);
    case "clear-read":
      return before.entries.every(entry => !entry.read || !afterById.has(entry.id));
    case "dismiss":
      return !afterById.has(action.id);
    case "mark-read":
      return afterById.get(action.id)?.read !== false;
    default:
      return false;
  }
}

function trayAriaLabel(snapshot, translate) {
  const unread = snapshot.unreadCount;
  if (snapshot.doNotDisturb) {
    if (unread === 0) return translate("notifications.tray.dnd.none");
    if (unread === 1) return translate("notifications.tray.dnd.one");
    return translate("notifications.tray.dnd.many", { count: unread });
  }
  if (unread === 0) return translate("notifications.tray.none");
  if (unread === 1) return translate("notifications.tray.unread.one");
  return translate("notifications.tray.unread.many", { count: unread });
}

/**
 * @param {Element} root
 * @param {ReturnType<typeof assertNotificationsPort> | null} notifications
 * @param {ReturnType<typeof assertAppActivationPort> | null} appActivation
 * @param {{ preferences: ReturnType<typeof assertPreferenceRuntimePort>, localization: ReturnType<typeof assertLocalizationPort>, tray?: HTMLElement | null }} options
 */
export function mountNotificationCenterView(
  root,
  notifications,
  appActivation,
  { preferences: preferencePort, localization: localizationPort, tray = null },
) {
  if (!(root instanceof Element)) throw new TypeError("Notification view requires an Element");
  if (root.querySelector("[data-notification-center]")) throw new Error("Notification view already mounted");
  const center = notifications === null ? null : assertNotificationsPort(notifications);
  const activation = appActivation === null ? null : assertAppActivationPort(appActivation);
  const preferences = assertPreferenceRuntimePort(preferencePort);
  const localization = assertLocalizationPort(localizationPort);
  const formatting = createLocaleFormatting(localization);
  const t = localization.translate;
  const markup = createViewMarkup(root);
  const { view, list, empty, persistence, doNotDisturb, markAllRead, clearRead } = markup;
  const entryNodes = new Map();
  let snapshot = null;
  let knownEntryIds = null;
  let filter = "all";
  let destroyed = false;
  let observedTimeZone = resolveRegionalTimeZone(preferences.getSnapshot());

  const render = () => {
    if (destroyed) return;
    // Event payloads are only signals: an older notification event must not
    // restore entries or destinations already removed by the OS port. The
    // re-read snapshot is validated before it paints: the contract derives
    // unreadCount from the entries, so a forged count never reaches the
    // badge, and an invalid snapshot reads as unavailable instead of
    // crashing the render or freezing the last count as current.
    try {
      snapshot = center ? validateNotificationsSnapshot(center.getSnapshot()) : null;
    } catch {
      snapshot = null;
    }
    const available = center !== null && snapshot !== null;
    const entries = snapshot?.entries ?? [];
    // Announce only arrivals after the first snapshot: re-renders, locale
    // switches, filters and read/dismiss actions stay silent, and Do Not
    // Disturb suppresses the announcement like it suppresses the badge.
    // Arrivals during Do Not Disturb are recorded as known, so lifting it
    // does not replay a backlog.
    if (knownEntryIds !== null && snapshot && !snapshot.doNotDisturb) {
      const fresh = entries.filter(entry => !entry.read && !knownEntryIds.has(entry.id));
      if (fresh.length > 0) {
        const latest = fresh[0];
        const urgent = fresh.some(entry => entry.level === "warning" || entry.level === "error");
        const region = urgent ? markup.announceAssertive : markup.announcePolite;
        const title = notificationPresentationCopy(latest, localization).title;
        const text = fresh.length === 1
          ? t("notifications.announcement.one", { level: t(`notifications.level.${latest.level}`), title })
          : t("notifications.announcement.many", { count: fresh.length, title });
        // Clear first so an identical repeated title still announces.
        region.textContent = "";
        queueMicrotask(() => { if (!destroyed) region.textContent = text; });
      }
    }
    knownEntryIds = new Set(entries.map(entry => entry.id));
    const unread = snapshot?.unreadCount ?? 0;
    const visible = entries.filter(entry => filter !== "unread" || !entry.read);
    const visibleIds = new Set(visible.map(entry => entry.id));
    const focused = root.ownerDocument.activeElement;
    const focusedEntry = focused?.closest("[data-notification-id]");
    const recoverFocus = view.contains(focusedEntry) && !visibleIds.has(focusedEntry.dataset.notificationId);
    for (const [id, node] of entryNodes) {
      if (visibleIds.has(id)) continue;
      node.remove(); entryNodes.delete(id);
    }
    let previousNode = null;
    for (const entry of visible) {
      let node = entryNodes.get(entry.id);
      if (!node) {
        node = buildEntryNode(root.ownerDocument, entry);
        entryNodes.set(entry.id, node);
      }
      updateEntryNode(node, entry, localization, formatting, observedTimeZone);
      node.querySelector("[data-notification-open]").disabled = activation === null;
      const expectedBefore = previousNode === null ? list.firstElementChild : previousNode.nextElementSibling;
      if (node !== expectedBefore) list.insertBefore(node, expectedBefore);
      previousNode = node;
    }
    view.dataset.availability = available ? "available" : "unavailable";
    markup.filters.hidden = !available;
    markup.actions.hidden = !available;
    doNotDisturb.hidden = !available;
    markup.status.textContent = !available
      ? t("notifications.center.unavailable")
      : t(snapshot.doNotDisturb ? "notifications.center.dnd" : "notifications.center.summary", { count: unread });
    markup.filters.setAttribute("aria-label", t("notifications.filter.label"));
    markup.all.textContent = t("notifications.filter.all", { count: entries.length });
    markup.unread.textContent = t("notifications.filter.unread", { count: unread });
    for (const button of [markup.all, markup.unread]) {
      button.setAttribute("aria-pressed", String(button.dataset.notificationFilter === filter));
      button.disabled = !available;
    }
    empty.hidden = visible.length !== 0;
    empty.textContent = t(!available ? "notifications.center.unavailableDetail"
      : filter === "unread" ? "notifications.center.emptyUnread" : "notifications.center.empty");
    doNotDisturb.disabled = !available;
    doNotDisturb.setAttribute("aria-pressed", String(snapshot?.doNotDisturb ?? false));
    doNotDisturb.textContent = t(snapshot?.doNotDisturb ? "notifications.dnd.disable" : "notifications.dnd.enable");
    markAllRead.textContent = t("notifications.action.markAllRead");
    clearRead.textContent = t("notifications.action.clearRead");
    markAllRead.disabled = !available || unread === 0;
    clearRead.disabled = !available || !entries.some(entry => entry.read);
    persistence.textContent = snapshot === null ? t("notifications.persistence.unavailable")
      : `${t(snapshot.persistence === "device" ? "notifications.persistence.history.device" : "notifications.persistence.history.session")} · ${t(snapshot.policyPersistence === "device" ? "notifications.persistence.policy.device" : "notifications.persistence.policy.session")}`;
    if (tray) {
      const attentionVisible = unread > 0 && !snapshot?.doNotDisturb;
      const badge = tray.querySelector("[data-notification-unread-count]");
      badge.hidden = !attentionVisible;
      badge.textContent = unread > 99 ? "99+" : String(unread);
      tray.dataset.unread = String(attentionVisible);
      tray.dataset.doNotDisturb = String(snapshot?.doNotDisturb ?? false);
      tray.setAttribute("title", t("sidebar.notifications"));
      tray.setAttribute("aria-label", snapshot ? trayAriaLabel(snapshot, t) : t("notifications.center.unavailable"));
    }
    // Explicit actions keep keyboard focus when a filtered or dismissed row disappears.
    if (recoverFocus || (view.contains(focused) && (focused.hidden || focused.disabled))) {
      (list.querySelector("button:not([hidden]):not(:disabled)") ?? markup[filter === "unread" ? "unread" : "all"]).focus();
    }
  };

  const onClick = (event) => {
    const target = event.target instanceof Element ? event.target : null;
    const filterButton = target?.closest("[data-notification-filter]");
    if (filterButton && view.contains(filterButton) && center) {
      filter = filterButton.dataset.notificationFilter;
      render(); return;
    }
    if (!center) return;
    const button = target?.closest("button");
    if (!button || !view.contains(button) || button.disabled) return;
    markup.error.hidden = true;
    try {
      // Reconcile the clicked row against the live OS snapshot before acting.
      // A stale destination, dismissed row or now-disabled action is inert.
      render();
      if (!view.contains(button) || button.hidden || button.disabled || !snapshot) return;
      const before = snapshot;
      let action = null;
      let closePanel = false;
      if (button.hasAttribute("data-notification-do-not-disturb")) {
        action = { kind: "do-not-disturb", value: !before.doNotDisturb };
        center.setDoNotDisturb(action.value);
      } else if (button.hasAttribute("data-notification-mark-all-read")) {
        action = { kind: "mark-all-read" };
        center.markAllRead();
      } else if (button.hasAttribute("data-notification-clear-read")) {
        action = { kind: "clear-read" };
        center.clearRead();
      } else if (button.hasAttribute("data-notification-dismiss")) {
        action = { kind: "dismiss", id: button.dataset.notificationDismiss };
        center.dismiss(action.id);
      } else if (button.hasAttribute("data-notification-mark-read")) {
        action = { kind: "mark-read", id: button.dataset.notificationMarkRead };
        center.markRead(action.id);
      } else if (button.hasAttribute("data-notification-open") && activation) {
        const entry = before.entries.find(candidate => candidate.id === button.dataset.notificationOpen);
        if (!entry?.destination) return;
        activation.publish(entry.destination);
        action = { kind: "mark-read", id: entry.id };
        center.markRead(entry.id);
        closePanel = true;
      }
      if (!action) return;
      // A resolved call is not proof: re-read and require the requested end
      // state, so a silent no-op names the failure and keeps the panel (and
      // the entry) instead of reading as cleared/read/silenced.
      render();
      if (!notificationActionReachedEndState(before, action, snapshot)) {
        throw new Error("Notification action did not reach its end state");
      }
      if (closePanel) {
        root.closest("[data-quick-panel]")?.querySelector("[data-quick-panel-close]")?.click();
      }
    } catch {
      markup.error.textContent = t("notifications.action.failed");
      markup.error.hidden = false;
    }
  };

  const unsubscribeNotifications = center?.subscribe(() => render());
  const unsubscribeLocalization = localization.subscribe(() => render());
  const unsubscribePreferences = preferences.subscribe(preferenceSnapshot => {
    const nextTimeZone = resolveRegionalTimeZone(preferenceSnapshot);
    if (nextTimeZone !== observedTimeZone) { observedTimeZone = nextTimeZone; render(); }
  });
  view.addEventListener("click", onClick);
  render();
  return Object.freeze({ refresh: render, destroy() {
    if (destroyed) return;
    destroyed = true;
    unsubscribeNotifications?.(); unsubscribeLocalization(); unsubscribePreferences();
    view.removeEventListener("click", onClick);
    entryNodes.clear(); view.remove();
  } });
}

export function mountNotificationCenterControls(root, notifications, appActivation, surfaceRuntime) {
  const center = notifications === null ? null : assertNotificationsPort(notifications);
  const activation = appActivation === null ? null : assertAppActivationPort(appActivation);
  const lifecycle = assertSurfaceRenderLifecycle(surfaceRuntime);
  const preferences = assertPreferenceRuntimePort(surfaceRuntime.preferences);
  const t = lifecycle.localization.translate;
  const markup = ensureNotificationMarkup(root, t);
  const syncCopy = () => {
    markup.kicker.textContent = t("notifications.center.kicker");
    markup.heading.textContent = t("notifications.center.title");
    markup.close.setAttribute("aria-label", t("notifications.center.close"));
  };
  const unsubscribeLocalization = lifecycle.localization.subscribe(syncCopy);
  const view = mountNotificationCenterView(markup.content, center, activation, {
    preferences, localization: lifecycle.localization, tray: markup.tray,
  });
  // ResizeObserver and the window resize event both fire per resize
  // frame; rewriting the same custom property invalidated style for the
  // next geometry read. Only a moved edge writes.
  let positionedEdge = null;
  const positionPanel = () => {
    const sidebar = root.querySelector(".ordax-product-sidebar");
    const edge = sidebar?.getBoundingClientRect().right ?? 0;
    if (edge === positionedEdge) return;
    positionedEdge = edge;
    markup.panel.style.setProperty("--notification-sidebar-edge", `${edge}px`);
  };
  const documentWindow = root.ownerDocument.defaultView;
  const sidebarObserver = documentWindow?.ResizeObserver ? new documentWindow.ResizeObserver(positionPanel) : null;
  const sidebar = root.querySelector(".ordax-product-sidebar");
  if (sidebar) sidebarObserver?.observe(sidebar);
  documentWindow?.addEventListener("resize", positionPanel);
  const onOpen = () => {
    positionPanel();
    // Opening is a fresh readout, like the network/battery panels: a host
    // change that arrived without a publish must not leave the badge, the
    // count or the list frozen at the last published snapshot.
    view.refresh();
  };
  markup.panel.addEventListener("ordax:quick-panel-open", onOpen);
  positionPanel();
  syncCopy();
  return Object.freeze({ destroy() {
    sidebarObserver?.disconnect();
    documentWindow?.removeEventListener("resize", positionPanel);
    markup.panel.removeEventListener("ordax:quick-panel-open", onOpen);
    view.destroy(); unsubscribeLocalization(); markup.remove();
  } });
}
