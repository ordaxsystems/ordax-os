import { createSidebarMarkup, sidebarBrandMarkup } from "./sidebar-layout.mjs";
import { presentationDestination } from "../workspace/presentation.mjs";
import { projectSidebarAccount, sidebarProfileMarkup } from "./sidebar-account.mjs";
import { assertLocalizationPort } from "../../contracts/localization.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import {
  REGIONAL_LOCALE_PREFERENCE_ID,
  REGIONAL_TIME_ZONE_PREFERENCE_ID,
} from "../../services/preferences/regional.mjs";
import { listSurfaceShortcutAppIds } from "../../services/surface/shortcut-catalog.mjs";
import { SETTINGS_SECTIONS } from "../../services/surface/settings-sections.mjs";
import { MERIDIAN_RAIL_DESTINATIONS } from "../../services/surface/meridian-navigation.mjs";
import { getDesktopShortcutGlyphMarkup } from "../../services/surface/desktop-shortcut-glyphs.mjs";
import { resolveHomeScene } from "../../services/surface/home-scene.mjs";
import { createVisibilityPoll } from "../../services/surface/visibility-poll.mjs";
import { homeConceptSections } from "./home-concept.mjs";
import { translateSurfaceMessage } from "../../services/i18n/surface.mjs";

function syncControlAttribute(button, name, value) {
  if (typeof button.getAttribute !== "function" || button.getAttribute(name) !== value) {
    button.setAttribute(name, value);
  }
}

function syncControlTitle(button, value) {
  if (button.title !== value) button.title = value;
}

// Destination copy lives in the Surface catalog (all five locales); the
// Meridian service only owns structure/identity, never presentation copy.
const DESTINATION_MESSAGE_IDS = Object.freeze({
  home: "shell.destination.home",
  spaces: "shell.destination.spaces",
  apps: "shell.destination.apps",
  devices: "shell.destination.devices",
  store: "shell.destination.store",
});

function destinationLabel(destination, t) {
  const messageId = DESTINATION_MESSAGE_IDS[destination.key];
  return messageId ? t(messageId) : destination.name;
}

function navGroupLabel(group, t) {
  return t(group === "ecossistema" ? "desktopShell.groupEcosystem" : "desktopShell.groupDevice");
}

export function syncDesktopPresentationToggle(button, presentation, localization) {
  const destination = presentationDestination(presentation);
  const label = localization.translate(destination.labelId);
  syncControlAttribute(button, "aria-pressed", String(presentation === "desktop"));
  syncControlAttribute(button, "aria-label", label);
  syncControlTitle(button, label);
  if (button.dataset.presentationDestination !== destination.target) {
    button.querySelector(".ordax-rail-icon").innerHTML = destination.target === "desktop" ? ICONS.system : ICONS.presentation;
    button.dataset.presentationDestination = destination.target;
  }
}

export function syncDesktopThemeToggle(button, appearance, localization) {
  const nextScheme = appearance.scheme === "dark" ? "light" : "dark";
  const label = localization.translate(
    nextScheme === "light" ? "desktopShell.themeLight" : "desktopShell.themeDark",
  );
  syncControlAttribute(button, "aria-label", label);
  syncControlTitle(button, label);
  // Initial markup has no glyph; afterwards only real theme changes touch SVG.
  if (button.dataset.themeIconScheme !== appearance.scheme) {
    button.querySelector(".ordax-rail-icon").innerHTML = appearance.scheme === "dark" ? ICONS.sun : ICONS.moon;
    button.dataset.themeIconScheme = appearance.scheme;
  }
}

const SURFACE_LOCALE = "pt-BR";
const SURFACE_TIME_ZONE = "America/Bahia";
const CENTRAL_QUICK_ACCESS_APP_IDS = listSurfaceShortcutAppIds("central");
const DESKTOP_SHORTCUT_APP_IDS = listSurfaceShortcutAppIds("desktop");
const DOCK_PINNED_APP_IDS = listSurfaceShortcutAppIds("dock");
const NAVIGATION_MENU_APP_IDS = listSurfaceShortcutAppIds("navigation-menu");

const ICONS = Object.freeze({
  presentation: getDesktopShortcutGlyphMarkup("central"),
  home: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m3 10 9-7 9 7M5 9v11h5v-6h4v6h5V9"/></svg>`,
  files: getDesktopShortcutGlyphMarkup("files"),
  studio: getDesktopShortcutGlyphMarkup("studio"),
  settings: getDesktopShortcutGlyphMarkup("settings"),
  account: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4.5 21v-2.2A6.8 6.8 0 0 1 11.3 12h1.4a6.8 6.8 0 0 1 6.8 6.8V21z"/></svg>`,
  system: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="13" rx="1.5"/><path d="M8 21h8M12 17v4"/></svg>`,
  search: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/></svg>`,
  folder: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 6.5h6l2 2h9v10.5a1.5 1.5 0 0 1-1.5 1.5h-14A1.5 1.5 0 0 1 3.5 19z"/></svg>`,
  arrow: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M14 7l5 5-5 5"/></svg>`,
  more: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/></svg>`,
  networkWifi: `<svg class="ordax-network-symbol ordax-network-symbol-wifi" viewBox="0 0 24 24" aria-hidden="true"><path class="ordax-wifi-arc ordax-wifi-arc-outer" d="M4 9.5a12 12 0 0 1 16 0"/><path class="ordax-wifi-arc ordax-wifi-arc-middle" d="M7 13a7.5 7.5 0 0 1 10 0"/><path class="ordax-wifi-arc ordax-wifi-arc-inner" d="M10 16.4a3 3 0 0 1 4 0"/><circle class="ordax-wifi-dot" cx="12" cy="19" r="1"/></svg>`,
  networkEthernet: `<svg class="ordax-network-symbol ordax-network-symbol-ethernet" viewBox="0 0 24 24" aria-hidden="true"><rect x="4.5" y="5" width="15" height="10" rx="1.5"/><path d="M8 15v4M16 15v4M8 19h8"/><path d="M9 9h6"/></svg>`,
  networkOther: `<svg class="ordax-network-symbol ordax-network-symbol-other" viewBox="0 0 24 24" aria-hidden="true"><circle cx="6" cy="12" r="2"/><circle cx="18" cy="7" r="2"/><circle cx="18" cy="17" r="2"/><path d="M8 11l8-3M8 13l8 3"/></svg>`,
  battery: `<svg class="ordax-battery-symbol" viewBox="0 0 28 16" aria-hidden="true"><rect x="1.5" y="2" width="22" height="12" rx="2"/><path d="M25 6h1.5v4H25"/><rect class="ordax-battery-segment ordax-battery-segment-1" x="4" y="4.5" width="3.5" height="7" rx="0.8"/><rect class="ordax-battery-segment ordax-battery-segment-2" x="8.5" y="4.5" width="3.5" height="7" rx="0.8"/><rect class="ordax-battery-segment ordax-battery-segment-3" x="13" y="4.5" width="3.5" height="7" rx="0.8"/><rect class="ordax-battery-segment ordax-battery-segment-4" x="17.5" y="4.5" width="3.5" height="7" rx="0.8"/><path class="ordax-battery-bolt" d="m14.7 1.8-4 6.1h3l-1 6.3 4.5-7h-3z"/></svg>`,
  volume: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path class="ordax-volume-wave-near" d="M15 9.2a4 4 0 0 1 0 5.6"/><path class="ordax-volume-wave-far" d="M17.6 6.6a7.6 7.6 0 0 1 0 10.8"/><path class="ordax-volume-off" d="m15.5 9.5 5 5m0-5-5 5"/></svg>`,
  clock: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3.2 2"/></svg>`,
  sidebarClose: `<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/><path d="m16 15-3-3 3-3"/>`,
  sidebarOpen: `<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/><path d="m14 9 3 3-3 3"/>`,
  aura: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 2 1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8z"/><path d="m19 15 .9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/></svg>`,
  spaces: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7.5h18v12H3z"/><path d="M3 10.5h18M7 4h10M8 14h3m2 0h3"/></svg>`,
  apps: getDesktopShortcutGlyphMarkup("apps"),
  internet: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>`,
  add: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>`,
  profiles: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="6" width="18" height="15" rx="2"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 11h18M10 11v2h4v-2"/></svg>`,
  devices: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="4" width="14" height="12" rx="1.5"/><path d="M7 20h5m-2.5-4v4"/><rect x="18" y="7" width="4" height="12" rx="1"/></svg>`,
  store: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 10v10h16V10M3 10l2-6h14l2 6"/><path d="M3 10a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0M10 20v-6h4v6"/></svg>`,
  notes: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3.5h9l3.5 3.5v13.5H6zM9 10h6M9 13.5h6M9 17h3.5"/></svg>`,
  photos: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="m4 17 5-4.5 3.5 3 3-2.5 4.5 4"/></svg>`,
  forge: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="5.5" r="2.3"/><circle cx="5.5" cy="17" r="2.3"/><circle cx="18.5" cy="17" r="2.3"/><path d="M10.8 7.5 6.7 15M13.2 7.5l4.1 7.5M8 17h8"/></svg>`,
  calculator: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="3" width="14" height="18" rx="2.5"/><path d="M8 7h8M8.5 12h.01M12 12h.01M15.5 12h.01M8.5 16.5h.01M12 16.5h.01M15.5 16.5h.01"/></svg>`,
  "image-viewer": `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="m4 17 5-4.5 3.5 3 3-2.5 4.5 4"/></svg>`,
  "pdf-viewer": `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3.5h9l3.5 3.5v13.5H6zM15 3.5V7h3.5M9 12h6M9 15.5h6"/></svg>`,
  "text-viewer": `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3.5h12v17H6zM9 8h6M9 12h6M9 16h4"/></svg>`,
  "media-player": `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="m10 8.5 5.5 3.5-5.5 3.5z"/></svg>`,
  look: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/></svg>`,
  sun: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></svg>`,
  moon: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.2 15.4A8.5 8.5 0 0 1 8.6 3.8 8.6 8.6 0 1 0 20.2 15.4z"/></svg>`,
});

// The shell owns the sole Native icon catalog. Running windows and the Home
// reuse its glyphs rather than referencing a private module constant.
export function getNativeAppGlyphMarkup(appId) {
  return typeof appId === "string" && Object.hasOwn(ICONS, appId) ? ICONS[appId] : "";
}

export function syncDesktopSidebarToggle(button, expanded, localization) {
  const label = localization.translate(expanded ? "shell.sidebar.collapse" : "shell.sidebar.expand");
  const expandedValue = String(expanded);
  // The initial SVG agrees with its authored aria-expanded="true". The
  // expansion state is the existing source for icon changes, not a new cache.
  if (typeof button.getAttribute !== "function" || button.getAttribute("aria-expanded") !== expandedValue) {
    button.querySelector("svg").innerHTML = expanded ? ICONS.sidebarClose : ICONS.sidebarOpen;
  }
  syncControlAttribute(button, "aria-expanded", expandedValue);
  syncControlAttribute(button, "aria-label", label);
  syncControlTitle(button, label);
}

function railButton(appId, label, icon, t, className = "ordax-rail-button") {
  return `
    <button type="button" class="${className}" data-sidebar-app="${appId}" data-launch-app="${appId}" title="${label}" aria-label="${t("surface.launcher.open", { app: label })}">
      <span class="ordax-rail-icon">${icon}</span>
      <span>${label}</span>
    </button>`;
}

function desktopAppShortcut(appId, t) {
  const label = t(`app.${appId}.title`);
  return `<button type="button" class="ordax-desktop-shortcut" data-sidebar-app="${appId}" data-desktop-app="${appId}" data-launch-app="${appId}" title="${label}" aria-label="${t("surface.launcher.open", { app: label })}"><span class="ordax-rail-icon" aria-hidden="true">${ICONS[appId]}</span><span>${label}</span></button>`;
}

function spaceLink(messageId, target, t) {
  const label = t(messageId);
  return `
    <button
      type="button"
      class="ordax-space-link"
      data-launch-app="files"
      data-app-target="${target}"
      data-requires-capability="filesystem.user-space"
      aria-label="${t("surface.launcher.open", { app: label })}"
    >
      <span class="ordax-space-icon">${ICONS.folder}</span>
      <span>${label}</span>
      <span class="ordax-space-arrow">${ICONS.arrow}</span>
    </button>`;
}

// Aura belongs to the external app; system navigation excludes an uninstalled app.
const MERIDIAN_NATIVE_NAVIGATION = MERIDIAN_RAIL_DESTINATIONS.filter(item => item.key !== "intelligence");

// Every target here must resolve to a real destination: account targets are
// ACCOUNT_SECTIONS ids (overview/spaces/memory/sync) or the profiles alias
// the account owner maps into spaces. Devices has no account section and no
// host device data on Native, so it must never carry a launch target; it is
// rendered disabled with the unavailable reason instead of falling through
// to the account overview. The Web shell owns its honest devices page.
const MERIDIAN_NATIVE_DESTINATION_TARGETS = Object.freeze({
  spaces: { appId: "account", target: "spaces" },
  profiles: { appId: "account", target: "profiles" },
  store: { appId: "store" },
});

const MERIDIAN_NATIVE_UNAVAILABLE_DESTINATIONS = new Set(["devices"]);

function unavailableDestinationLabel(label, t) {
  return `${label} — ${t("surface.capability.unavailable")}`;
}

function homeDestinationCards(localization, t) {
  return MERIDIAN_RAIL_DESTINATIONS.filter(destination =>
    ["spaces", "profiles", "devices", "store"].includes(destination.key),
  ).map(destination => {
    const label = destinationLabel(destination, t);
    if (MERIDIAN_NATIVE_UNAVAILABLE_DESTINATIONS.has(destination.key)) {
      const reason = t("surface.capability.unavailable");
      const unavailableLabel = unavailableDestinationLabel(label, t);
      return `<button type="button" class="ordax-home-destination" data-meridian-destination="${destination.key}" data-destination-unavailable disabled aria-disabled="true" aria-label="${unavailableLabel}" title="${unavailableLabel}">
      <span class="ordax-rail-icon" aria-hidden="true">${ICONS[destination.glyph]}</span>
      <span class="ordax-home-destination-copy"><strong data-home-destination-label>${label}</strong><small data-home-destination-unavailable>${reason}</small></span>
    </button>`;
    }
    const target = MERIDIAN_NATIVE_DESTINATION_TARGETS[destination.key];
    const descriptionId = `shell.home.explore.${destination.key}`;
    return `<button type="button" class="ordax-home-destination" data-sidebar-app="${target.appId}" data-launch-app="${target.appId}" data-meridian-destination="${destination.key}"${target.target ? ` data-app-target="${target.target}"` : ""}>
      <span class="ordax-rail-icon" aria-hidden="true">${ICONS[destination.glyph]}</span>
      <span class="ordax-home-destination-copy"><strong data-home-destination-label>${label}</strong><small data-home-copy="${descriptionId}">${t(descriptionId)}</small></span>
      <span class="ordax-home-destination-arrow" aria-hidden="true">${ICONS.arrow}</span>
    </button>`;
  }).join("");
}

function meridianDestinationButton(destination, localization, t, groupLabel = "") {
  const label = destinationLabel(destination, t);
  if (destination.key === "apps") {
    return `<div class="meridian-nav-destination" data-meridian-destination-group="${destination.group}">${groupLabel}<button type="button" class="os-nav-item meridian-application-launcher" data-launcher-toggle data-meridian-application-launcher data-meridian-destination="${destination.key}" aria-label="${label}" title="${label}"><span class="ordax-rail-icon">${ICONS.apps}</span><span>${label}</span></button></div>`;
  }
  if (MERIDIAN_NATIVE_UNAVAILABLE_DESTINATIONS.has(destination.key)) {
    const unavailableLabel = unavailableDestinationLabel(label, t);
    return `<div class="meridian-nav-destination" data-meridian-destination-group="${destination.group}">${groupLabel}<button type="button" class="ordax-rail-button os-nav-item" data-meridian-destination="${destination.key}" data-destination-unavailable disabled aria-disabled="true" aria-label="${unavailableLabel}" title="${unavailableLabel}"><span class="ordax-rail-icon">${ICONS[destination.glyph]}</span><span>${label}</span></button></div>`;
  }
  const target = MERIDIAN_NATIVE_DESTINATION_TARGETS[destination.key];
  if (!target) return "";
  const appTarget = target.target ? ` data-app-target="${target.target}"` : "";
  return `<div class="meridian-nav-destination" data-meridian-destination-group="${destination.group}">${groupLabel}<button type="button" class="ordax-rail-button os-nav-item" data-sidebar-app="${target.appId}" data-launch-app="${target.appId}" data-meridian-destination="${destination.key}"${appTarget} aria-label="${label}" title="${label}"><span class="ordax-rail-icon">${ICONS[destination.glyph]}</span><span>${label}</span></button></div>`;
}

function meridianNavigation(localization, t) {
  const destinations = MERIDIAN_NATIVE_NAVIGATION.filter(item => item.key !== "home");
  const primary = destinations.filter(item => item.group === "principal").map(item => meridianDestinationButton(item, localization, t)).join("");
  const ecosystem = destinations.filter(item => item.group === "ecossistema" && item.key === "store").map((item, index) => meridianDestinationButton(
    item,
    localization,
    t,
    index === 0 ? `<p class="meridian-nav-label" data-nav-group-label="ecossistema">${t("desktopShell.groupEcosystem")}</p>` : "",
  )).join("");
  const systemLabel = t("app.system.title");
  const deviceManagement = `<div class="meridian-nav-destination" data-meridian-destination-group="dispositivo"><p class="meridian-nav-label" data-nav-group-label="dispositivo">${t("desktopShell.groupDevice")}</p><button type="button" class="ordax-rail-button os-nav-item" data-sidebar-app="system" data-launch-app="system" title="${systemLabel}" aria-label="${t("surface.launcher.open", { app: systemLabel })}"><span class="ordax-rail-icon">${ICONS.system}</span><span>${systemLabel}</span></button></div>`;
  return `<div class="meridian-native-nav-group" data-nav-group="principal">${primary}</div><div class="meridian-native-nav-group" data-nav-group="ecossistema">${ecosystem}</div><div class="meridian-native-nav-group" data-nav-group="dispositivo">${deviceManagement}</div><button type="button" class="ordax-rail-button os-nav-item meridian-nav-more" data-navigation-menu-toggle data-nav-menu-more aria-controls="ordax-native-navigation" aria-expanded="false" aria-haspopup="dialog" hidden><span class="ordax-rail-icon">${ICONS.more}</span><span>${t("shell.sidebar.more")}</span></button>`;
}

function meridianNavigationMenu(localization, t) {
  const destinationButton = destination => {
    const label = destinationLabel(destination, t);
    if (destination.key === "home") return `<button type="button" class="meridian-menu-item" data-nav-menu-item data-meridian-menu-destination="${destination.key}" data-native-navigation-home><span class="ordax-rail-icon">${ICONS.home}</span><span>${label}</span></button>`;
    if (destination.key === "apps") return `<button type="button" class="meridian-menu-item" data-nav-menu-item data-meridian-menu-destination="${destination.key}" data-launcher-toggle><span class="ordax-rail-icon">${ICONS.apps}</span><span>${label}</span></button>`;
    if (MERIDIAN_NATIVE_UNAVAILABLE_DESTINATIONS.has(destination.key)) {
      const unavailableLabel = unavailableDestinationLabel(label, t);
      return `<button type="button" class="meridian-menu-item" data-nav-menu-item data-meridian-menu-destination="${destination.key}" data-destination-unavailable disabled aria-disabled="true" aria-label="${unavailableLabel}" title="${unavailableLabel}"><span class="ordax-rail-icon">${ICONS[destination.glyph]}</span><span>${label}</span></button>`;
    }
    const target = MERIDIAN_NATIVE_DESTINATION_TARGETS[destination.key];
    if (!target) return "";
    return `<button type="button" class="meridian-menu-item" data-nav-menu-item data-meridian-menu-destination="${destination.key}" data-launch-app="${target.appId}" data-nav-menu-app="${target.appId}"${target.target ? ` data-app-target="${target.target}"` : ""}><span class="ordax-rail-icon">${ICONS[destination.glyph]}</span><span>${label}</span></button>`;
  };
  const principal = MERIDIAN_NATIVE_NAVIGATION.filter(item => item.key === "home" || item.group === "principal").map(destinationButton).join("");
  // The structural Account app and its Memory/Sync sections are principal
  // destinations reachable from the dock, rail and session strip; the command
  // menu must find them by name too, like the Web menu's account items.
  const accountLabel = t("app.account.title");
  const accountItems = [
    { target: "overview", label: accountLabel },
    { target: "memory", label: `${accountLabel} · ${t("account.section.memory")}` },
    { target: "sync", label: `${accountLabel} · ${t("account.section.sync")}` },
  ].map(item => `<button type="button" class="meridian-menu-item" data-nav-menu-item data-launch-app="account" data-app-target="${item.target}" data-nav-menu-app="account" data-nav-menu-account-section="${item.target}"><span class="ordax-rail-icon">${ICONS.account}</span><span>${item.label}</span></button>`).join("");
  const ecosystem = MERIDIAN_NATIVE_NAVIGATION.filter(item => item.group === "ecossistema").map(destinationButton).join("") + accountItems;
  const deviceApps = NAVIGATION_MENU_APP_IDS.map(id => `<button type="button" class="meridian-menu-item" data-nav-menu-item data-launch-app="${id}" data-nav-menu-app="${id}" data-nav-search="${t(`app.${id}.description`)}"><span class="ordax-rail-icon">${ICONS[id]}</span><span>${t(`app.${id}.title`)}</span></button>`).join("")    + `<button type="button" class="meridian-menu-item" data-nav-menu-item data-launch-app="system" data-app-target="updates" data-nav-menu-app="system"><span class="ordax-rail-icon">${ICONS.system}</span><span>${t("system.updateShortcut.label")}</span></button>`;
  // Every canonical Settings section is a searchable destination that opens
  // Settings on that section; the section list has one owner shared with the
  // Settings view, so search can never miss a section that exists.
  const settingsSections = SETTINGS_SECTIONS.map(section => `<button type="button" class="meridian-menu-item" data-nav-menu-item data-launch-app="settings" data-nav-menu-app="settings" data-app-target="${section.id}" data-nav-menu-settings-section="${section.id}"><span class="ordax-rail-icon">${ICONS.settings}</span><span>${t("app.settings.title")} · ${t(section.messageId)}</span></button>`).join("");
  return `<section id="ordax-native-navigation" class="meridian-navigation-menu ordax-native-navigation-menu" data-native-navigation-menu role="dialog" aria-modal="false" aria-labelledby="ordax-native-navigation-title" hidden><header class="ordax-native-navigation-heading"><div><p class="ordax-section-kicker">MERIDIAN</p><h2 id="ordax-native-navigation-title">${t("desktopShell.navTitle")}</h2></div><button type="button" class="ordax-quick-close" data-navigation-menu-close aria-label="${t("shell.quick.dateTimeClose")}">×</button></header><label class="ordax-native-navigation-search" role="search" aria-label="${t("desktopShell.navSearch")}"><span class="ordax-command-icon">${ICONS.search}</span><input type="search" data-native-navigation-query data-meridian-navigation-query placeholder="${t("desktopShell.navSearch")}" aria-label="${t("desktopShell.navSearch")}" autocomplete="off"></label><div class="ordax-native-navigation-list"><div data-nav-menu-group="principal">${principal}</div><div data-nav-menu-group="ecossistema"><p class="meridian-nav-label" data-nav-menu-group-label="ecossistema">${t("desktopShell.groupEcosystem")}</p>${ecosystem}</div><div data-nav-menu-group="dispositivo"><p class="meridian-nav-label" data-nav-menu-group-label="dispositivo">${t("desktopShell.groupDevice")}</p>${deviceApps}<div data-native-navigation-installed-apps></div></div><div data-nav-menu-group="settings"><p class="meridian-nav-label" data-nav-menu-group-label="settings">${t("app.settings.title")}</p>${settingsSections}</div><p class="ordax-native-navigation-empty" data-native-navigation-empty role="status" aria-live="polite" aria-atomic="true" hidden></p></div></section>`;
}

export function createDesktopShellMarkup(localization) {
  const localizationPort = assertLocalizationPort(localization);
  const t = localizationPort.translate;
  const concept = homeConceptSections(t, ICONS);
  return `
    <div class="ordax-shell meridian-workspace meridian-native-workspace" data-ordax-shell data-meridian-native data-view="central">
      ${createSidebarMarkup({ id: "ordax-native-sidebar", label: t("shell.rail.aria"), content: {
        brand: `<button type="button" class="meridian-brand-home" data-show-desktop aria-label="OrdaX OS" title="OrdaX OS">${sidebarBrandMarkup()}</button>`,
        home: `<div class="meridian-native-home-nav"><div class="ordax-space-switcher-slot" data-space-switcher-slot></div><div class="meridian-native-area-control"><button type="button" class="ordax-rail-button os-nav-item meridian-native-area-trigger" data-area-menu-toggle aria-controls="ordax-native-area-menu" aria-expanded="false" aria-haspopup="dialog" aria-label="${t("shell.areas.aria")}" title="${t("shell.areas.aria")}"><span class="ordax-rail-icon">${ICONS.presentation}</span><span data-current-area>${t("surface.area.label", { ordinal: "01" })}</span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button><div id="ordax-native-area-menu" class="meridian-native-area-menu" data-native-area-menu role="dialog" aria-modal="false" aria-label="${t("shell.areas.aria")}" hidden><div class="ordax-area-switcher" data-area-switcher role="group" aria-label="${t("shell.areas.aria")}"></div></div></div><button type="button" class="ordax-rail-button os-nav-item meridian-home-destination" data-show-desktop title="${t("shell.home.title")}"><span class="ordax-rail-icon">${ICONS.home}</span><span data-home-nav-label>${t("shell.home.title")}</span></button></div>`,
        navigation: meridianNavigation(localization, t),
        account: `<div class="meridian-rail-context"><i aria-hidden="true"></i><span><span data-native-context-title>${t("desktopShell.thisDevice")}</span><small data-native-context-subtitle>${t("meridian.native.workspace")}</small></span></div><div class="meridian-rail-utilities"><button type="button" data-native-rail-continuity data-launch-app="account" data-app-target="sync" aria-label="${t("desktopShell.continuity")}" title="${t("desktopShell.continuity")}">${ICONS.clock}</button><span class="meridian-rail-notification-slot" data-sidebar-notification-slot></span><span class="meridian-rail-update-slot" data-update-slot></span><button type="button" data-launch-app="settings" aria-label="${t("app.settings.title")}" title="${t("app.settings.title")}">${ICONS.settings}</button></div>${sidebarProfileMarkup(projectSidebarAccount({ state: "unavailable" }, false, t), true)}`,
        auxiliary: `<div class="ordax-power-slot" data-power-slot></div><button type="button" class="sidebar-collapse ordax-sidebar-toggle" data-sidebar-toggle aria-controls="ordax-native-sidebar" aria-expanded="true" aria-label="${t("shell.sidebar.collapse")}" title="${t("shell.sidebar.collapse")}"><svg viewBox="0 0 24 24" aria-hidden="true">${ICONS.sidebarClose}</svg></button>`,
      } })}

      <main class="ordax-workspace" tabindex="-1" data-workspace>
        <section class="ordax-desktop">
          <div class="ordax-home-panel" data-central-presentation>
            <div class="ordax-home-intro">
              <div class="ordax-home-intro-heading"><p class="ordax-home-date" data-ordax-home-date></p><p class="ordax-area-kicker" data-area-kicker>${t("surface.area.label", { ordinal: "01" })}</p><p class="ordax-home-clock"><time data-ordax-home-clock>--:--</time></p><h1 id="surface-home-title" class="ordax-home-title" data-home-greeting>${t("shell.home.greeting.morning")}</h1></div>
              <button type="button" class="ordax-home-search" data-navigation-menu-toggle aria-controls="ordax-native-navigation" aria-expanded="false" aria-haspopup="dialog" aria-keyshortcuts="Control+K" title="${t("shell.home.preview.search")}"><span class="ordax-rail-icon" aria-hidden="true">${ICONS.search}</span><span data-home-copy="shell.home.preview.search">${t("shell.home.preview.search")}</span><kbd>Ctrl K</kbd></button>
              <p class="ordax-home-tagline" data-home-tagline>${t("shell.home.tagline")}</p>
            </div>
            <section class="ordax-home-actions" aria-labelledby="ordax-home-actions-title">
              <div class="ordax-home-section-heading"><h2 id="ordax-home-actions-title" data-home-copy="home.quick.title">${t("home.quick.title")}</h2><button type="button" data-launcher-toggle><span data-home-copy="home.apps.openAll">${t("home.apps.openAll")}</span> ↗</button></div>
              <div class="ordax-home-action-grid">
                ${CENTRAL_QUICK_ACCESS_APP_IDS.map((id) => railButton(id, t(`app.${id}.title`), ICONS[id], t, "ordax-home-action")).join("")}
                <button type="button" class="ordax-home-action" data-native-home-assistant hidden disabled><span class="ordax-rail-icon" aria-hidden="true">${ICONS.aura}</span><span data-native-home-assistant-label></span></button>
                <button type="button" class="ordax-home-action" data-launcher-toggle><span class="ordax-rail-icon" aria-hidden="true">${ICONS.apps}</span><span data-home-copy="home.quick.apps">${t("home.quick.apps")}</span></button>
                <button type="button" class="ordax-home-action ordax-home-add-app" data-launcher-toggle aria-label="${t("home.apps.add")}" title="${t("home.apps.add")}"><span class="ordax-rail-icon" aria-hidden="true">${ICONS.add}</span><span data-home-copy="home.apps.add">${t("home.apps.add")}</span></button>
                <button type="button" class="ordax-home-action" data-launch-app="account" data-app-target="spaces"><span class="ordax-rail-icon" aria-hidden="true">${ICONS.spaces}</span><span data-home-copy="home.quick.spaces">${t("home.quick.spaces")}</span></button>
                <button type="button" class="ordax-home-action" data-launch-app="system"><span class="ordax-rail-icon" aria-hidden="true">${ICONS.system}</span><span data-home-copy="home.quick.system">${t("home.quick.system")}</span></button>
                <button type="button" class="ordax-home-action" data-quick-panel-toggle="network" aria-controls="ordax-quick-network" aria-expanded="false"><span class="ordax-rail-icon" aria-hidden="true">${ICONS.networkWifi}</span><span data-home-copy="home.quick.network">${t("home.quick.network")}</span></button>
              </div>
            </section>
            <aside class="ordax-home-aside" data-home-aside aria-label="${t("shell.home.session.aria")}">
              <section class="ordax-home-running ordax-home-widget" data-home-running-windows aria-labelledby="ordax-home-running-title" hidden>
                <div class="ordax-home-section-heading"><h2 id="ordax-home-running-title" data-home-copy="home.windows.title">${t("home.windows.title")}</h2></div>
                <div class="ordax-home-running-list" data-home-running-list></div>
              </section>
              ${concept.status}
              ${concept.currentSpace}
            </aside>
            <section class="ordax-home-explore" aria-labelledby="ordax-home-explore-title">
              <div class="ordax-home-section-heading"><h2 id="ordax-home-explore-title" data-home-copy="shell.home.explore.title">${t("shell.home.explore.title")}</h2><p data-home-copy="shell.home.explore.description">${t("shell.home.explore.description")}</p></div>
              <div class="ordax-home-destination-grid">${homeDestinationCards(localization, t)}</div>
            </section>
            <div class="meridian-session-strip" role="group" aria-label="${t("shell.home.session.aria")}">
              <span><span class="ordax-rail-icon">${ICONS.system}</span><span data-native-session-label>${t("shell.home.session.native")}</span></span>
              <button type="button" data-launch-app="account"><span class="ordax-rail-icon">${ICONS.account}</span><span data-native-session-account>${t("shell.home.session.account")}</span></button>
              <button type="button" data-launch-app="store"><span class="ordax-rail-icon">${ICONS.store}</span><span data-native-session-store>${t("shell.home.session.store")}</span></button>
              <button type="button" data-launch-app="system"><span class="ordax-rail-icon" aria-hidden="true">${ICONS.system}</span><span data-home-copy="shell.home.system">${t("shell.home.system")}</span></button>
              <button type="button" data-launch-app="settings"><span data-native-session-pending>${t("shell.home.session.pending")}</span></button>
            </div>
            <section class="ordax-space" aria-labelledby="ordax-space-title">
              <h2 id="ordax-space-title" class="ordax-section-kicker">${t("shell.space.title")}</h2>
              ${spaceLink("shell.space.documents", "/Documentos", t)}
              ${spaceLink("shell.space.images", "/Imagens", t)}
              ${spaceLink("shell.space.downloads", "/Downloads", t)}
            </section>
          </div>

          <section class="ordax-desktop-shortcuts" data-desktop-presentation aria-label="${t("shell.presentation.shortcuts")}" hidden>
            <button type="button" class="ordax-desktop-shortcut" data-desktop-app="central" data-desktop-action="central" data-show-desktop title="${t("shell.presentation.centralTitle")}" aria-label="${t("shell.presentation.central")}"><span class="ordax-rail-icon" aria-hidden="true">${ICONS.presentation}</span><span data-central-shortcut-label>${t("shell.presentation.centralTitle")}</span></button>
            ${DESKTOP_SHORTCUT_APP_IDS.map(id => desktopAppShortcut(id, t)).join("")}
            <button type="button" class="ordax-desktop-shortcut" data-desktop-app="apps" data-desktop-action="launcher" data-launcher-toggle title="${t("shell.desktop.appsShortcut")}" aria-label="${t("shell.desktop.appsShortcut")}"><span class="ordax-rail-icon" aria-hidden="true">${ICONS.apps}</span><span>${t("shell.desktop.appsShortcut")}</span></button>
          </section>
        </section>

        <div class="ordax-window-layer" data-window-layer></div>
      </main>

      <div id="ordax-launcher" class="ordax-launcher" data-launcher hidden>
        <div class="ordax-launcher-panel" role="dialog" aria-modal="false" aria-label="${t("shell.launcher.dialog")}">
          <label class="ordax-launcher-search" role="search" aria-label="${t("shell.launcher.search")}">
            <span class="ordax-command-icon">${ICONS.search}</span>
            <input type="search" data-launcher-query autocomplete="off" spellcheck="false" placeholder="${t("shell.launcher.search")}" aria-label="${t("shell.launcher.search")}">
            <kbd>Esc</kbd>
          </label>
          <div class="ordax-launcher-grid" data-app-launcher></div>
          <div class="ordax-store-preview ordax-launcher-store-preview" data-native-store-catalog-preview="launcher" role="status" aria-live="polite"></div>
        </div>
      </div>

      ${meridianNavigationMenu(localization, t)}

      <div class="ordax-dock ordax-statusbar meridian-taskbar" role="group" aria-label="${t("shell.statusbar.aria")}">
        <div class="meridian-taskbar-start"><button type="button" class="ordax-presentation-toggle" data-presentation-toggle data-presentation-destination="desktop" aria-pressed="false" aria-label="${t("shell.presentation.desktop")}" title="${t("shell.presentation.desktop")}"><span class="ordax-rail-icon">${ICONS.system}</span></button></div>
        <div class="meridian-native-dock"><div class="ordax-dock-shortcuts meridian-dock-shortcuts" role="group" aria-label="${t("shell.home.quickAccess")}">
          ${DOCK_PINNED_APP_IDS.map((id) => `<button type="button" class="ordax-dock-shortcut" data-launch-app="${id}" data-dock-pinned-app="${id}" title="${t(`app.${id}.title`)}" aria-label="${t("surface.launcher.open", { app: t(`app.${id}.title`) })}"><span class="ordax-rail-icon">${ICONS[id]}</span><span>${t(`app.${id}.title`)}</span></button>`).join("")}
        </div><div class="ordax-running-apps meridian-dock" data-running-apps role="group" aria-label="${t("shell.runningApps.aria")}"></div><span class="meridian-dock-divider" aria-hidden="true"></span><button type="button" class="ordax-dock-shortcut ordax-dock-launcher" data-launcher-toggle aria-label="${t("shell.launcher.command")}" title="${t("shell.launcher.command")}"><span class="ordax-rail-icon">${ICONS.apps}</span></button></div>
        <div class="meridian-taskbar-end"><button type="button" class="ordax-native-theme-toggle" data-native-theme-toggle aria-label="${t("shell.theme.toggle")}" title="${t("shell.theme.toggle")}"><span class="ordax-rail-icon"></span></button><div class="ordax-system-tray meridian-taskbar-system-tray" role="group" aria-label="${t("shell.systemStatus.aria")}">
          <button type="button" class="ordax-tray-item ordax-tray-network" data-connectivity-tray data-quick-panel-toggle="network" aria-expanded="false" aria-controls="ordax-quick-network" aria-label="${t("shell.network.quickOpen")}"><span class="ordax-tray-icon ordax-tray-network-icon" data-connectivity-icon data-state="unknown" data-network-kind="unknown" data-signal-level="0" aria-hidden="true">${ICONS.networkWifi}${ICONS.networkEthernet}${ICONS.networkOther}</span><span class="ordax-tray-label" data-connectivity-label>${t("surface.connectivity.unknown")}</span></button>
          <button type="button" class="ordax-tray-item ordax-tray-battery" data-battery-tray data-quick-panel-toggle="battery" aria-expanded="false" aria-controls="ordax-quick-battery" aria-label="${t("shell.battery.quickOpen")}" hidden><span class="ordax-tray-icon ordax-tray-battery-icon" data-battery-icon data-battery-level="0" data-charging="false" aria-hidden="true">${ICONS.battery}</span><span class="ordax-tray-label" data-battery-label>--%</span></button>
          <button type="button" class="ordax-tray-item ordax-tray-audio" data-quick-panel-toggle="audio" aria-expanded="false" aria-controls="ordax-quick-audio" aria-label="${t("shell.audio.quickOpen")}" hidden><span class="ordax-tray-icon ordax-tray-audio-icon" data-audio-icon data-volume-level="high" aria-hidden="true">${ICONS.volume}</span></button>
          <button type="button" class="ordax-tray-item ordax-tray-clock" data-quick-panel-toggle="datetime" aria-expanded="false" aria-controls="ordax-quick-datetime" aria-label="${t("shell.datetime.quickOpen")}"><span class="ordax-tray-icon" aria-hidden="true">${ICONS.clock}</span><time data-ordax-tray-clock>--:--</time></button>
        </div></div>
      </div>

      <div class="ordax-quick-panel-layer" data-quick-panel-layer>
        <section id="ordax-quick-network" class="ordax-quick-panel" data-quick-panel="network" role="dialog" aria-modal="false" aria-labelledby="ordax-quick-network-title" hidden>
          <header class="ordax-quick-panel-header">
            <div>
              <span class="ordax-quick-kicker">${t("shell.quick.access")}</span>
              <h2 id="ordax-quick-network-title">Wi-Fi</h2>
            </div>
            <button type="button" class="ordax-quick-close" data-quick-panel-close aria-label="${t("shell.quick.wifiClose")}">×</button>
          </header>
          <div class="ordax-quick-panel-content" data-quick-network-content>
            <p class="ordax-quick-empty">${t("shell.quick.wifiReading")}</p>
          </div>
        </section>

        <section id="ordax-quick-battery" class="ordax-quick-panel ordax-quick-panel-battery" data-quick-panel="battery" role="dialog" aria-modal="false" aria-labelledby="ordax-quick-battery-title" hidden>
          <header class="ordax-quick-panel-header">
            <div>
              <span class="ordax-quick-kicker">${t("shell.quick.energy")}</span>
              <h2 id="ordax-quick-battery-title">${t("shell.quick.battery")}</h2>
            </div>
            <button type="button" class="ordax-quick-close" data-quick-panel-close aria-label="${t("shell.quick.batteryClose")}">×</button>
          </header>
          <div class="ordax-quick-battery-status" data-quick-battery-content>
            <strong data-quick-battery-percent>--%</strong>
            <span data-quick-battery-state>${t("shell.quick.batteryReading")}</span>
          </div>
          <div class="ordax-quick-battery-power">
            <span data-ordax-power-source-label>${t("shell.quick.powerSource")}</span>
            <strong data-quick-battery-power>${t("shell.quick.checking")}</strong>
          </div>
          <div class="ordax-quick-battery-power" data-quick-battery-remaining-row hidden>
            <span>${t("power.quick.timeRemaining")}</span>
            <strong data-quick-battery-remaining></strong>
          </div>
          <div class="ordax-quick-battery-power" data-quick-battery-temperature-row hidden>
            <span>${t("power.quick.temperature")}</span>
            <strong data-quick-battery-temperature></strong>
          </div>
        </section>

        <section id="ordax-quick-audio" class="ordax-quick-panel ordax-quick-panel-audio" data-quick-panel="audio" role="dialog" aria-modal="false" aria-labelledby="ordax-quick-audio-title" hidden>
          <header class="ordax-quick-panel-header">
            <div>
              <span class="ordax-quick-kicker">${t("shell.quick.audioKicker")}</span>
              <h2 id="ordax-quick-audio-title">${t("shell.quick.audio")}</h2>
            </div>
            <button type="button" class="ordax-quick-close" data-quick-panel-close aria-label="${t("shell.quick.audioClose")}">×</button>
          </header>
          <div class="ordax-quick-battery-status">
            <strong data-quick-audio-percent>--%</strong>
            <span data-quick-audio-output></span>
          </div>
          <input type="range" class="ordax-quick-audio-slider" min="0" max="100" step="1" value="0" data-quick-audio-slider data-quick-panel-autofocus aria-label="${t("shell.quick.audio")}" />
          <button type="button" class="ordax-quick-audio-mute" data-quick-audio-mute>${t("shell.quick.audioMute")}</button>
        </section>

        <section id="ordax-quick-datetime" class="ordax-quick-panel ordax-quick-panel-datetime" data-quick-panel="datetime" role="dialog" aria-modal="false" aria-labelledby="ordax-quick-datetime-title" hidden>
          <header class="ordax-quick-panel-header">
            <div>
              <span class="ordax-quick-kicker">${t("shell.quick.dateTime")}</span>
              <h2 id="ordax-quick-datetime-title"><time data-ordax-quick-clock>--:--</time></h2>
            </div>
            <button type="button" class="ordax-quick-close" data-quick-panel-close aria-label="${t("shell.quick.dateTimeClose")}">×</button>
          </header>
          <p class="ordax-quick-date" data-ordax-quick-date>${t("shell.home.loadingDate")}</p>
          <div class="ordax-quick-timezone">
            <span data-ordax-timezone-label>${t("shell.quick.timeZone")}</span>
            <strong data-ordax-timezone>${SURFACE_TIME_ZONE}</strong>
          </div>
        </section>
      </div>
    </div>
  `;
}

export function syncDesktopShellLocalization(root, localization) {
  const localizationPort = assertLocalizationPort(localization);
  const t = localizationPort.translate;
  const setText = (node, value) => {
    if (node && node.textContent !== value) node.textContent = value;
  };
  const setAttr = (node, name, value) => {
    if (node && node.getAttribute(name) !== value) node.setAttribute(name, value);
  };
  const setTitle = (node, value) => {
    if (node && node.title !== value) node.title = value;
  };
  // Read the latest translated copy on every update, without rewriting
  // identical text/ARIA/title values on every workspace or host render.
  const text = (selector, messageId) => setText(root.querySelector(selector), t(messageId));
  const aria = (selector, messageId) => setAttr(root.querySelector(selector), "aria-label", t(messageId));

  aria(".ordax-rail", "shell.rail.aria");
  for (const button of root.querySelectorAll("[data-sidebar-app]")) {
    const appId = button.dataset.sidebarApp;
    if (!appId || button.hasAttribute("data-sidebar-account-open") || button.hasAttribute("data-meridian-destination")) continue;
    const label = t(`app.${appId}.title`);
    setAttr(button, "title", label);
    const labelNode = button.querySelector("span:last-child");
    setText(labelNode, label);
    setAttr(button, "aria-label", t("surface.launcher.open", { app: label }));
  }
  text("[data-home-nav-label]", "shell.home.title");
  setAttr(root.querySelector(".meridian-home-destination"), "title", t("shell.home.title"));
  const nativeContextTitle = root.querySelector("[data-native-context-title]");
  const nativeContextSubtitle = root.querySelector("[data-native-context-subtitle]");
  setText(nativeContextTitle, t("desktopShell.thisDevice"));
  setText(nativeContextSubtitle, t("meridian.native.workspace"));
  const continuityButton = root.querySelector("[data-native-rail-continuity]");
  if (continuityButton) {
    setAttr(continuityButton, "aria-label", t("desktopShell.continuity"));
    setTitle(continuityButton, t("desktopShell.continuity"));
  }
  text("[data-central-shortcut-label]", "shell.presentation.centralTitle");
  aria('[data-desktop-action="central"]', "shell.presentation.central");
  setAttr(root.querySelector('[data-desktop-action="central"]'), "title", t("shell.presentation.centralTitle"));
  text('[data-desktop-action="launcher"] span:last-child', "shell.desktop.appsShortcut");
  aria('[data-desktop-action="launcher"]', "shell.launcher.command");
  setAttr(root.querySelector('[data-desktop-action="launcher"]'), "title", t("shell.desktop.appsShortcut"));
  setAttr(root.querySelector("[data-desktop-presentation]"), "aria-label", t("shell.presentation.shortcuts"));
  const greetingNode = root.querySelector("[data-home-greeting]");
  if (greetingNode) setText(greetingNode, t(greetingNode.dataset.homeGreeting || "shell.home.greeting.morning"));
  for (const node of root.querySelectorAll("[data-home-copy]")) setText(node, t(node.dataset.homeCopy));
  setAttr(root.querySelector(".ordax-home-search"), "title", t("shell.home.preview.search"));
  text("[data-home-tagline]", "shell.home.tagline");
  text("#ordax-home-actions-title", "home.quick.title");
  aria(".meridian-session-strip", "shell.home.session.aria");
  text("[data-native-session-label]", "shell.home.session.native");
  text("[data-native-session-account]", "shell.home.session.account");
  text("[data-native-session-store]", "shell.home.session.store");
  text("[data-native-session-pending]", "shell.home.session.pending");
  for (const button of root.querySelectorAll("[data-launcher-toggle]")) {
    if (button.hasAttribute("data-meridian-search")) continue;
    if (button.hasAttribute("data-meridian-application-launcher")) {
      const destination = MERIDIAN_RAIL_DESTINATIONS.find(item => item.key === button.dataset.meridianDestination);
      if (destination) {
        const label = destinationLabel(destination, t);
        setAttr(button, "aria-label", label);
        setTitle(button, label);
        const labelNode = button.querySelector("span:nth-child(2)");
        setText(labelNode, label);
      }
      continue;
    }
    const more = button.hasAttribute("data-launcher-more");
    // The Home add tile opens the same launcher, but its visible name is the
    // add action; the generic launcher label would rename it away from it.
    const label = button.classList?.contains("ordax-home-add-app")
      ? t("home.apps.add")
      : t(more ? "shell.sidebar.more" : "shell.launcher.command");
    setAttr(button, "aria-label", label);
    setAttr(button, "title", label);
    setAttr(button, "aria-controls", "ordax-launcher");
    if (more) setText(button.querySelector("span:last-child"), label);
  }
  text("#ordax-space-title", "shell.space.title");
  const spaceMessages = new Map([
    ["/Documentos", "shell.space.documents"],
    ["/Imagens", "shell.space.images"],
    ["/Downloads", "shell.space.downloads"],
  ]);
  for (const [target, messageId] of spaceMessages) {
    const button = root.querySelector(`[data-app-target="${target}"]`);
    const label = t(messageId);
    const labelNode = button?.querySelector("span:nth-child(2)");
    setText(labelNode, label);
    setAttr(button, "aria-label", t("surface.launcher.open", { app: label }));
  }

  aria("[data-launcher] .ordax-launcher-panel", "shell.launcher.dialog");
  const launcherQuery = root.querySelector("[data-launcher-query]");
  if (launcherQuery) {
    const placeholder = t("shell.launcher.search");
    if (launcherQuery.placeholder !== placeholder) launcherQuery.placeholder = placeholder;
    setAttr(launcherQuery, "aria-label", t("shell.launcher.search"));
  }
  aria(".ordax-statusbar", "shell.statusbar.aria");
  aria("[data-area-switcher]", "shell.areas.aria");
  aria("[data-area-menu-toggle]", "shell.areas.aria");
  const areaMenuToggle = root.querySelector("[data-area-menu-toggle]");
  setTitle(areaMenuToggle, t("shell.areas.aria"));
  aria("[data-running-apps]", "shell.runningApps.aria");
  aria(".ordax-system-tray", "shell.systemStatus.aria");
  // The live network label and accessible name are owned by Surface/Native
  // status and must never be reset during a localization-only shell refresh.
  aria("[data-battery-tray]", "shell.battery.quickOpen");
  // The clock owner sets the datetime tray accessible name from the live
  // time and time zone; a localization-only refresh must not reset it.
  text('[data-quick-panel="network"] .ordax-quick-kicker', "shell.quick.access");
  aria('[data-quick-panel="network"] [data-quick-panel-close]', "shell.quick.wifiClose");
  text('[data-quick-panel="battery"] .ordax-quick-kicker', "shell.quick.energy");
  text("#ordax-quick-battery-title", "shell.quick.battery");
  aria('[data-quick-panel="battery"] [data-quick-panel-close]', "shell.quick.batteryClose");
  text("[data-ordax-power-source-label]", "shell.quick.powerSource");
  aria('[data-quick-panel-toggle="audio"]', "shell.audio.quickOpen");
  text('[data-quick-panel="audio"] .ordax-quick-kicker', "shell.quick.audioKicker");
  text("#ordax-quick-audio-title", "shell.quick.audio");
  aria('[data-quick-panel="audio"] [data-quick-panel-close]', "shell.quick.audioClose");
  aria("[data-quick-audio-slider]", "shell.quick.audio");
  text('[data-quick-panel="datetime"] .ordax-quick-kicker', "shell.quick.dateTime");
  aria('[data-quick-panel="datetime"] [data-quick-panel-close]', "shell.quick.dateTimeClose");
  text("[data-ordax-timezone-label]", "shell.quick.timeZone");

  for (const button of root.querySelectorAll("[data-meridian-destination]")) {
    const destination = MERIDIAN_RAIL_DESTINATIONS.find(item => item.key === button.dataset.meridianDestination);
    if (!destination) continue;
    const label = destinationLabel(destination, t);
    const unavailable = button.hasAttribute("data-destination-unavailable");
    const accessibleLabel = unavailable ? unavailableDestinationLabel(label, t) : label;
    setTitle(button, accessibleLabel);
    setAttr(button, "aria-label", accessibleLabel);
    const labelNode = button.querySelector("[data-home-destination-label]") ?? button.querySelector("span:nth-child(2)");
    setText(labelNode, label);
    if (unavailable) setText(button.querySelector("[data-home-destination-unavailable]"), t("surface.capability.unavailable"));
  }
  for (const label of root.querySelectorAll("[data-nav-group-label]")) {
    setText(label, navGroupLabel(label.dataset.navGroupLabel, t));
  }
  for (const button of root.querySelectorAll("[data-meridian-menu-destination]")) {
    const destination = MERIDIAN_RAIL_DESTINATIONS.find(item => item.key === button.dataset.meridianMenuDestination);
    if (!destination) continue;
    const label = destinationLabel(destination, t);
    const accessibleLabel = button.hasAttribute("data-destination-unavailable")
      ? unavailableDestinationLabel(label, t)
      : label;
    const labelNode = button.querySelector("span:nth-child(2)");
    setText(labelNode, label);
    setTitle(button, accessibleLabel);
    setAttr(button, "aria-label", accessibleLabel);
  }
  for (const button of root.querySelectorAll("[data-nav-menu-app]")) {
    if (button.hasAttribute("data-meridian-menu-destination")) continue;
    // Installed component-slot items and section destinations own their
    // label/search projection; only plain first-party app items relabel here.
    if (button.hasAttribute("data-native-navigation-installed-app")
      || button.dataset.navMenuSettingsSection || button.dataset.navMenuAccountSection) continue;
    const appId = button.dataset.navMenuApp;
    const label = button.dataset.appTarget === "updates" ? t("system.updateShortcut.label") : t(`app.${appId}.title`);
    if (button.dataset.appTarget !== "updates") setAttr(button, "data-nav-search", t(`app.${appId}.description`));    const labelNode = button.querySelector("span:nth-child(2)");
    setText(labelNode, label);
    setTitle(button, label);
    setAttr(button, "aria-label", label);
  }
  for (const label of root.querySelectorAll("[data-nav-menu-group-label]")) {
    setText(label, label.dataset.navMenuGroupLabel === "settings"
      ? t("app.settings.title")
      : navGroupLabel(label.dataset.navMenuGroupLabel, t));
  }
  const navigationQuery = root.querySelector("[data-meridian-navigation-query]");
  if (navigationQuery) {
    const placeholder = t("desktopShell.navSearch");
    if (navigationQuery.placeholder !== placeholder) navigationQuery.placeholder = placeholder;
    if (navigationQuery.getAttribute("aria-label") !== placeholder) {
      navigationQuery.setAttribute("aria-label", placeholder);
    }
  }
}

function regionalSettings(snapshot = {}) {
  return {
    locale: snapshot[REGIONAL_LOCALE_PREFERENCE_ID] ?? SURFACE_LOCALE,
    timeZone: snapshot[REGIONAL_TIME_ZONE_PREFERENCE_ID] ?? SURFACE_TIME_ZONE,
  };
}

export function mountDesktopClock(
  root,
  preferenceRuntime = null,
  localization = null,
  clock = globalThis,
) {
  const preferencePort = preferenceRuntime === null
    ? null
    : assertPreferenceRuntimePort(preferenceRuntime);
  const localizationPort = localization === null ? null : assertLocalizationPort(localization);
  const trayTimeNode = root.querySelector("[data-ordax-tray-clock]");
  const trayClockButton = root.querySelector('[data-quick-panel-toggle="datetime"]');
  const quickTimeNode = root.querySelector("[data-ordax-quick-clock]");
  const quickDateNode = root.querySelector("[data-ordax-quick-date]");
  const timeZoneNode = root.querySelector("[data-ordax-timezone]");
  const greetingNode = root.querySelector("[data-home-greeting]");
  // The Central hero shows the same verified clock as the tray, in its own size.
  const homeTimeNode = root.querySelector("[data-ordax-home-clock]");
  const homeDateNode = root.querySelector("[data-ordax-home-date]");
  if (!trayTimeNode || !quickTimeNode || !quickDateNode || !timeZoneNode) {
    throw new Error("OrdaX desktop clock requires navigation and quick date/time nodes");
  }

  // Cache ICU formatters per active regional preference rather than allocating
  // two new formatters on every clock tick.
  let formattingKey = null;
  let formattingLocale = SURFACE_LOCALE;
  let formattingTimeZone = SURFACE_TIME_ZONE;
  let timeFormatter = null;
  let dateFormatter = null;
  let homeDateFormatter = null;
  const render = () => {
    let { locale, timeZone } = regionalSettings(preferencePort?.getSnapshot() ?? {});
    const nextKey = JSON.stringify([locale, timeZone]);
    if (nextKey !== formattingKey) {
      // A legacy/corrupt regional preference (unknown locale or time zone)
      // must degrade the tray clock to the defaults, never throw out of
      // render: the throw killed the minute poll and, on first mount, the
      // whole Surface mount that follows the clock.
      const buildFormatters = (candidateLocale, candidateTimeZone) => [
        new Intl.DateTimeFormat(candidateLocale, {
          timeZone: candidateTimeZone, hour: "2-digit", minute: "2-digit", hour12: false,
        }),
        new Intl.DateTimeFormat(candidateLocale, {
          timeZone: candidateTimeZone, weekday: "long", day: "2-digit", month: "long", year: "numeric",
        }),
        new Intl.DateTimeFormat(candidateLocale, {
          timeZone: candidateTimeZone, weekday: "long", day: "numeric", month: "long",
        }),
      ];
      try {
        [timeFormatter, dateFormatter, homeDateFormatter] = buildFormatters(locale, timeZone);
      } catch {
        locale = SURFACE_LOCALE;
        timeZone = SURFACE_TIME_ZONE;
        [timeFormatter, dateFormatter, homeDateFormatter] = buildFormatters(locale, timeZone);
      }
      formattingKey = nextKey;
      formattingLocale = locale;
      formattingTimeZone = timeZone;
    } else {
      locale = formattingLocale;
      timeZone = formattingTimeZone;
    }
    const now = new Date();
    const { greetingId } = resolveHomeScene(now, timeZone);
    if (greetingNode) {
      greetingNode.dataset.homeGreeting = greetingId;
      greetingNode.textContent = localizationPort?.translate(greetingId)
        ?? translateSurfaceMessage(SURFACE_LOCALE, greetingId);
    }
    const formattedTime = timeFormatter.format(now);
    trayTimeNode.textContent = formattedTime;
    quickTimeNode.textContent = formattedTime;
    if (homeTimeNode) {
      homeTimeNode.textContent = formattedTime;
      homeTimeNode.setAttribute("datetime", now.toISOString());
    }
    if (homeDateNode) homeDateNode.textContent = homeDateFormatter.format(now);
    quickDateNode.textContent = dateFormatter.format(now);
    timeZoneNode.textContent = timeZone;
    const isoNow = now.toISOString();
    trayTimeNode.setAttribute("datetime", isoNow);
    quickTimeNode.setAttribute("datetime", isoNow);
    const timeZoneTitle = localizationPort
      ? localizationPort.translate("shell.clock.timeZone", { timeZone })
      : timeZone;
    (trayClockButton ?? trayTimeNode).title = timeZoneTitle;
    if (trayClockButton) {
      // aria-label overrides the visible time for assistive tech; carry the
      // same live time and hover time zone in the accessible name.
      const quickOpen = localizationPort
        ? localizationPort.translate("shell.datetime.quickOpen")
        : translateSurfaceMessage(SURFACE_LOCALE, "shell.datetime.quickOpen");
      trayClockButton.ariaLabel = `${formattedTime}. ${timeZoneTitle}. ${quickOpen}`;
    }
  };

  const unsubscribe = preferencePort?.subscribe(render) ?? null;
  const unsubscribeLocalization = localizationPort?.subscribe(render) ?? null;
  // The clock recomputes from the absolute time on return, so hiding only
  // stops the wakeups; it never accumulates missed ticks.
  // Wake just past the next minute boundary so the HH:MM display flips with
  // the real minute; a free-running interval mounted at an arbitrary second
  // would show the old minute for up to a whole interval after it turns.
  const poll = createVisibilityPoll({
    documentObject: root.ownerDocument,
    nextDelayMs: () => 60_000 - (Date.now() % 60_000) + 25,
    task: render,
    // Partial clock ports (setInterval-only embedders) must not crash the
    // tray: emulate the one-shot minute wakeup on their interval timer,
    // and only fall back to host timers when they inject nothing usable.
    setTimeoutFn: typeof clock.setTimeout === "function"
      ? clock.setTimeout.bind(clock)
      : typeof clock.setInterval === "function"
        ? (fn, ms) => {
          const id = clock.setInterval(() => { clock.clearInterval?.(id); fn(); }, ms);
          return id;
        }
        : globalThis.setTimeout.bind(globalThis),
    clearTimeoutFn: typeof clock.clearTimeout === "function"
      ? clock.clearTimeout.bind(clock)
      : typeof clock.clearInterval === "function"
        ? clock.clearInterval.bind(clock)
        : globalThis.clearTimeout.bind(globalThis),
  });
  return Object.freeze({
    destroy() {
      unsubscribe?.();
      unsubscribeLocalization?.();
      poll.destroy();
    },
  });
}
