import { LOOKS } from "../../services/preferences/look.mjs";
import { SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID } from "../../services/notifications/catalog.mjs";

const svg = (body) => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
const GLYPHS = Object.freeze({
  internet: svg('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c5 5 5 12 0 17M12 3.5c-5 5-5 12 0 17"/>'),
  files: svg('<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>'),
  notes: svg('<path d="M6 3.5h9l3.5 3.5v13.5H6zM9 10h6M9 13.5h6M9 17h3.5"/>'),
  photos: svg('<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="m4 17 5-4.5 3.5 3 3-2.5 4.5 4"/>'),
  forge: svg('<circle cx="12" cy="5.5" r="2.3"/><circle cx="5.5" cy="17" r="2.3"/><circle cx="18.5" cy="17" r="2.3"/><path d="M10.8 7.5 6.7 15M13.2 7.5l4.1 7.5M8 17h8"/>'),
  apps: svg('<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>'),
  look: svg('<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/>'),
});
const MAX_NOTICES = 3;

/**
 * The Central around one ring: the owner asks, and the apps are one shelf.
 * It only moves and dresses what the shell already mounted, so "classic" is
 * the same screen as before. actions: { ask, openPhotos, openForge (or null) }.
 * look: { get, set, subscribe }; notifications: the Surface port;
 * lastPage(): the title of the page left open, or null.
 */
export function mountRingLook(root, { copy, look, actions, notifications = null, lastPage = () => null } = {}) {
  const documentObject = root.ownerDocument;
  const shell = root.querySelector("[data-ordax-shell]");
  const intro = shell?.querySelector(".ordax-home-intro");
  const bar = shell?.querySelector(".ordax-statusbar");
  const shelf = bar?.querySelector(".ordax-dock-shortcuts");
  const aside = shell?.querySelector("[data-home-aside]");
  if (!intro || !shelf || !aside) return null;
  const events = new AbortController();
  const node = (tag, className, properties = {}) => Object.assign(documentObject.createElement(tag), { className, ...properties });
  const button = (className, label, run) => {
    const made = node("button", className, { type: "button", title: label });
    made.setAttribute("aria-label", label);
    made.addEventListener("click", run, { signal: events.signal });
    return made;
  };
  const made = [];
  const keep = (item) => { made.push(item); return item; };
  const field = () => root.querySelector(".ordax-ask-input");
  const goHome = () => {
    root.querySelector("[data-show-desktop]")?.click();
    field()?.focus();
  };

  // The ring shows what the assistant is doing; it is not another button.
  const ring = keep(node("div", "ordax-ring"));
  ring.setAttribute("aria-hidden", "true");
  intro.prepend(ring);
  const small = keep(button("ordax-ring-button", copy.ask, goHome));
  small.innerHTML = '<span class="ordax-ring" aria-hidden="true"></span>';
  bar.querySelector(".meridian-taskbar-start").prepend(small);

  // One shelf. The Surface keeps every data-dock-pinned-app: open, active, absent.
  const place = (label, glyph, order) => {
    const item = keep(node("button", "ordax-dock-shortcut", { type: "button", title: label }));
    item.setAttribute("aria-label", label);
    item.dataset.shelf = glyph;
    item.style.order = order;
    const icon = node("span", "ordax-rail-icon", { innerHTML: GLYPHS[glyph] });
    item.append(icon, node("span", "", { textContent: label }));
    shelf.append(item);
    return item;
  };
  for (const [id, order] of [["internet", 1], ["files", 2], ["notes", 3]]) {
    const item = place(copy[id], id, order);
    item.dataset.launchApp = id;
    item.dataset.dockPinnedApp = id;
    item.hidden = root.querySelector(`[data-app-launcher] [data-launch-app="${id}"]`) === null;
  }
  place(copy.photos, "photos", 4).addEventListener("click", actions.openPhotos, { signal: events.signal });
  if (actions.openForge) place(copy.forge, "forge", 5).addEventListener("click", actions.openForge, { signal: events.signal });

  place(copy.apps, "apps", 9).dataset.launcherToggle = "";

  // The remote access window has no app in the launcher and left the shelf.
  const more = keep(node("div", "ordax-ring-more"));
  more.append(Object.assign(button("", copy.remote, () => {
    root.querySelector('[data-owner-tool="remote-access"]')?.click();
    if (root.querySelector("[data-launcher]")?.hidden === false) root.querySelector('[data-shelf="apps"]')?.click();
  }), { textContent: copy.remote }));
  root.querySelector(".ordax-launcher-panel")?.append(more);

  // Three things to do now, in the owner's words.
  const chips = keep(node("div", "ordax-ring-chips"));
  intro.append(chips);
  const chip = (label, run) => chips.append(Object.assign(button("ordax-ring-chip", label, run), { textContent: label }));
  const renderChips = () => {
    const page = lastPage();
    chips.replaceChildren();
    if (page) chip(copy.resume(page), () => root.querySelector('.ordax-dock-shortcuts [data-shelf="internet"]')?.click());
    chip(copy.note, () => {
      const input = field();
      if (!input) return;
      input.value = copy.noteStart;
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    });
    chip(copy.status, () => actions.ask(copy.status));
    if (!page) chip(copy.video, () => actions.ask(copy.video));
  };

  // "Agora": unread notices.
  const now = keep(node("section", "ordax-ring-now", { hidden: true }));
  const title = node("h2", "", { textContent: copy.now, id: "ordax-ring-now-title" });
  now.setAttribute("aria-labelledby", title.id);
  const notices = node("div", "ordax-ring-notices");
  now.append(title, notices);
  aside.prepend(now);
  const renderNow = () => {
    let unread = [];
    try { unread = notifications?.getSnapshot().entries.filter((entry) => !entry.read && entry.sourceId !== SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID) ?? []; } catch { /* the centre says it better */ }
    now.hidden = unread.length === 0;
    notices.replaceChildren(...unread.slice(0, MAX_NOTICES).map((entry) => {
      const item = button("ordax-ring-notice", `${entry.title}. ${entry.message ?? ""}`, () => bellSlot?.querySelector("button")?.click());
      item.append(node("strong", "", { textContent: entry.title }), node("small", "", { textContent: entry.message ?? "" }));
      return item;
    }));
  };

  // What lived only in the sidebar moves to the top line and to the tray.
  const top = keep(node("div", "ordax-ring-top"));
  const brand = node("span", "ordax-ring-brand", { textContent: "OrdaX" });
  const menu = node("div", "ordax-ring-looks", { hidden: true });
  menu.setAttribute("role", "group");
  menu.setAttribute("aria-label", copy.looks);
  const opener = button("ordax-ring-look-button", copy.changeLook, () => {
    menu.hidden = !menu.hidden;
    opener.setAttribute("aria-expanded", String(!menu.hidden));
  });
  opener.innerHTML = GLYPHS.look;
  opener.setAttribute("aria-expanded", "false");
  for (const choice of LOOKS) {
    const item = button("", choice.label, () => { look.set(choice.value); opener.click(); });
    item.textContent = choice.label;
    item.dataset.look = choice.value;
    menu.append(item);
  }
  const spaceHome = node("div", "ordax-ring-space");
  top.append(brand, spaceHome);
  shell.append(top);
  const switcher = keep(node("div", "ordax-ring-switcher"));
  switcher.append(opener, menu);
  const tray = bar.querySelector(".meridian-taskbar-end");
  tray.prepend(switcher);

  const slot = (selector) => shell.querySelector(selector);
  const bellSlot = slot("[data-sidebar-notification-slot]");
  const moves = [
    [slot("[data-space-switcher-slot]"), (item) => spaceHome.append(item)],
    [slot("[data-update-slot]"), (item) => tray.prepend(item)],
    [bellSlot, (item) => tray.prepend(item)],
    [slot("[data-power-slot]"), (item) => tray.append(item)],
  ].filter(([item]) => item);
  const homes = new Map(moves.map(([item]) => [item, documentObject.createComment("")]));
  for (const [item, mark] of homes) item.before(mark);

  let current = null;
  const apply = () => {
    const chosen = look.get();
    for (const item of menu.querySelectorAll("button")) item.setAttribute("aria-pressed", String(item.dataset.look === chosen));
    if (chosen === current) return;
    const ringed = chosen !== "classic";
    if (ringed) for (const [item, move] of moves) move(item);
    else for (const [item, mark] of homes) mark.after(item);
    if (ringed) shell.dataset.look = "ring";
    else delete shell.dataset.look;
    shell.dataset.backdrop = chosen === "ring-photo" ? "photo" : "light";
    current = chosen;
  };
  // Home, or an app in front: the shelf and the tray follow.
  const layer = shell.querySelector("[data-window-layer]");
  const scene = () => {
    const app = [...layer.children].some((item) => !item.hidden && item.dataset.minimized !== "true")
      || shell.querySelector("[data-central-presentation]").hidden;
    const next = app ? "app" : "home";
    if (shell.dataset.scene !== next) shell.dataset.scene = next;
  };
  const Observer = documentObject.defaultView.MutationObserver;
  const watch = new Observer(scene);
  watch.observe(layer, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "data-minimized"] });
  watch.observe(shell.querySelector("[data-central-presentation]"), { attributes: true, attributeFilter: ["hidden"] });
  scene();
  apply();
  renderChips();
  renderNow();
  const unsubscribeLook = look.subscribe(apply);
  const unsubscribeNotices = notifications?.subscribe(renderNow);
  documentObject.addEventListener("pointerdown", (event) => {
    if (!menu.hidden && !switcher.contains(event.target)) opener.click();
  }, { signal: events.signal });
  root.addEventListener("click", (event) => {
    if (event.target.closest?.("[data-show-desktop]")) renderChips();
  }, { signal: events.signal });

  return Object.freeze({
    destroy() {
      unsubscribeLook();
      unsubscribeNotices?.();
      watch.disconnect();
      events.abort();
      for (const [item, mark] of homes) mark.replaceWith(item);
      for (const item of made) item.remove();
      delete shell.dataset.look;
      delete shell.dataset.backdrop;
      delete shell.dataset.scene;
    },
  });
}
