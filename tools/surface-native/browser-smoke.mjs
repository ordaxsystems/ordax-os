#!/usr/bin/env node
import {readFile} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {dirname,isAbsolute,join,normalize,relative,resolve,sep} from 'node:path';
import {runBrowser, sleep} from '../browser-proof/chromium.mjs';
const ROOT_MODULES = ['system/surface/ui/surface.mjs', 'system/surface/ui/settings-overview-controls.mjs', 'system/surface/ui/system-overview-controls.mjs', 'system/surface/ui/notification-center-controls.mjs', 'system/surface/ui/system-tray-quick-panels.mjs', 'system/surface/ui/home-continuation.mjs', 'system/services/notifications/runtime.mjs', 'system/services/apps/activation.mjs', 'system/apps/runtime-catalog.mjs', 'system/apps/external-app-definition.mjs'];
const STATIC_IMPORT_RE = /\b(?:import|export)\s+(?:[^;]*?\s+from\s*)?["']([^"']+)["']/g;
const DYNAMIC_IMPORT_RE = /\bimport\(\s*["']([^"']+)["']\s*\)/g;
const ASSET_HREF_RE = /\bnew\s+URL\(\s*["']([^"']+)["']\s*,\s*import\.meta\.url\s*\)\.href/g;
const CSS_FILES = [
  'system/surface/ui/tokens.css',
  'system/surface/ui/color-palettes.css',
  'system/surface/ui/surface.css',
  'system/surface/ui/notification-center.css',
  'system/surface/ui/boot-screen.css',
  'system/surface/ui/workspace-areas.css',
  'system/surface/ui/system.css',
  'system/surface/ui/account.css',
  'system/surface/ui/space-switcher.css',
  'system/surface/ui/settings.css',
  'system/surface/ui/store.css',
  'system/surface/ui/identity.css',
  'system/surface/ui/sidebar-hints.css',
  'system/surface/ui/sidebar-layout.css',
  'system/surface/ui/brand/symbol.css',
  // Last, as in system/composition/native/index.html: the Central
  // concept wins the cascade over identity.css.
  'system/surface/ui/central.css',
];
const COMPONENT_ASSET_FILES = Object.freeze({});

function assertInside(root, candidate) {
  const rel = relative(root, candidate);
  if (rel === '..' || rel.startsWith(`..${sep}`) || isAbsolute(rel)) {
    throw new Error(`bundle dependency escapes bundle root: ${candidate}`);
  }
}

function resolveModule(bundleDir, sourcePath, specifier) {
  if (!specifier.startsWith('.')) {
    throw new Error(`browser smoke only accepts relative local ESM dependencies: ${sourcePath} -> ${specifier}`);
  }
  const candidate = normalize(join(dirname(sourcePath), specifier)).replaceAll('\\', '/');
  const absolute = resolve(bundleDir, candidate);
  assertInside(bundleDir, absolute);
  if (!existsSync(absolute)) {
    throw new Error(`missing browser smoke dependency: ${candidate}`);
  }
  return candidate;
}

function moduleSpecifiers(source) {
  const values = new Set();
  for (const match of source.matchAll(STATIC_IMPORT_RE)) values.add(match[1]);
  for (const match of source.matchAll(DYNAMIC_IMPORT_RE)) values.add(match[1]);
  return [...values];
}

function moduleKey(path, namespace = 'shell') {
  return `ordax-module/${namespace}/${path.split('/').map(encodeURIComponent).join('/')}`;
}

function rewriteModule(source, sourcePath, bundleDir, namespace = 'shell', assetUrls = {}) {
  const rewrite = (full, specifier) => {
    const dependency = resolveModule(bundleDir, sourcePath, specifier);
    return full.replace(specifier, moduleKey(dependency, namespace));
  };
  const rewriteAssetHref = (_full, specifier) => {
    const dependency = resolveModule(bundleDir, sourcePath, specifier);
    const assetUrl = assetUrls[dependency];
    if (!assetUrl) {
      throw new Error(`browser smoke asset is not registered: ${sourcePath} -> ${dependency}`);
    }
    return JSON.stringify(assetUrl);
  };
  return source
    .replace(STATIC_IMPORT_RE, rewrite)
    .replace(DYNAMIC_IMPORT_RE, rewrite)
    .replace(ASSET_HREF_RE, rewriteAssetHref);
}

async function collectModules(bundleDir) {
  const pending = [...ROOT_MODULES];
  const sources = new Map();
  while (pending.length > 0) {
    const path = pending.pop();
    if (sources.has(path)) continue;
    const source = await readFile(join(bundleDir, path), 'utf8');
    sources.set(path, source);
    for (const specifier of moduleSpecifiers(source)) {
      pending.push(resolveModule(bundleDir, path, specifier));
    }
  }
  return sources;
}

async function loadComponentAssetUrls(bundleDir) {
  const entries = await Promise.all(
    Object.entries(COMPONENT_ASSET_FILES).map(async ([path, mediaType]) => {
      const bytes = await readFile(join(bundleDir, path));
      return [path, `data:${mediaType};base64,${bytes.toString('base64')}`];
    }),
  );
  return Object.freeze(Object.fromEntries(entries));
}

// The proof injects CSS into about:blank. Resolve bundled assets locally so
// masks and fonts exercise the same offline resources as the compositions.
async function loadStyles(bundleDir) {
  return (await Promise.all(CSS_FILES.map(async (path) => {
    let css = await readFile(join(bundleDir, path), 'utf8');
    const urls = [...css.matchAll(/url\(\s*["']?([^"'\s)]+)["']?\s*\)/g)];
    for (const match of urls) {
      const asset = resolveModule(bundleDir, path, match[1]);
      const mediaType = asset.endsWith('.svg') ? 'image/svg+xml'
        : asset.endsWith('.woff2') ? 'font/woff2'
        : asset.endsWith('.png') ? 'image/png'
        : asset.endsWith('.jpg') || asset.endsWith('.jpeg') ? 'image/jpeg' : null;
      if (!mediaType) throw new Error(`unsupported local CSS asset: ${asset}`);
      const bytes = await readFile(join(bundleDir, asset));
      css = css.replace(match[0], `url("data:${mediaType};base64,${bytes.toString('base64')}")`);
    }
    return css;
  }))).join('\n');
}

// Keep raster URLs short in the about:blank fixture, while decoding the exact
// offline bundle bytes. CSS variable substitution need not carry megabytes of
// base64 inside a declaration. The private proof page owns the Blob lifetime.
function injectedStylesExpression(styles) {
  return `(() => {
    const localRasterUrls = new Map();
    return (${JSON.stringify(styles)}).replace(/url\\("data:image\\/(png|jpeg);base64,([^\"]+)"\\)/g, (_, subtype, encoded) => {
      if (!localRasterUrls.has(encoded)) {
        const bytes = Uint8Array.from(atob(encoded), (character) => character.charCodeAt(0));
        localRasterUrls.set(encoded, URL.createObjectURL(new Blob([bytes], { type: 'image/' + subtype })));
      }
      return 'url("' + localRasterUrls.get(encoded) + '")';
    });
  })()`;
}

function buildProofExpression(moduleSources, styles, assetUrls) {
  const namespace = 'shell';
  const rewritten = Object.fromEntries(
    [...moduleSources.entries()].map(([path, source]) => [
      path,
      rewriteModule(source, path, bundleDirGlobal, namespace, assetUrls),
    ]),
  );
  const moduleKeys = Object.fromEntries(
    [...moduleSources.keys()].map((path) => [path, moduleKey(path, namespace)]),
  );
  return `(async () => {
    const sources = ${JSON.stringify(rewritten)};
    const keys = ${JSON.stringify(moduleKeys)};
    document.open();
    document.write('<!doctype html><html><head></head><body><div id="ordax-proof-root"></div></body></html>');
    document.close();
    const style = document.createElement('style');
    style.textContent = ${injectedStylesExpression(styles)};
    document.head.append(style);

    const urls = Object.create(null);
    for (const [path, source] of Object.entries(sources)) {
      urls[path] = URL.createObjectURL(new Blob([source], { type: 'text/javascript' }));
    }
    const imports = Object.create(null);
    for (const [path, key] of Object.entries(keys)) imports[key] = urls[path];
    const importMap = document.createElement('script');
    importMap.type = 'importmap';
    importMap.textContent = JSON.stringify({ imports });
    document.head.append(importMap);

    const { mountSurface } = await import(urls[${JSON.stringify('system/surface/ui/surface.mjs')}]);
    let snapshot = { capabilityIds: [], connectivity: 'offline' };
    const listeners = new Set();
    const host = {
      schema: 'ordax.surface-host/1',
      getSnapshot() { return snapshot; },
      subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); },
      emit(next) { snapshot = next; for (const listener of [...listeners]) listener(snapshot); },
    };
    const savedWorkspaces = [];
    const workspaceStore = {
      schema: 'ordax.workspace-store/2',
      // Faithful store: a saved record is the record load() returns, like
      // the real native/web adapters. Returning null forever would model a
      // store that silently drops every save.
      load() { return savedWorkspaces.at(-1) ?? null; },
      save(value) { savedWorkspaces.push(value); },
    };
    const root = document.querySelector('#ordax-proof-root');
    const surface = mountSurface(root, host, null, workspaceStore);
    const result = {};
    result.shellMounted = Boolean(root.querySelector('[data-workspace]'));
    result.launcherApps = root.querySelectorAll('[data-launch-app]').length;
    const shell = root.querySelector('[data-ordax-shell]');
    const globalHeader = () => root.querySelector('.ordax-native-header, .meridian-system-header');
    const headerlessGrid = () => getComputedStyle(root.querySelector('[data-workspace]')).gridRowStart === '1'
      && getComputedStyle(root.querySelector('.ordax-statusbar')).gridRowStart === '2';
    result.globalHeaderRemovedOnCentralHome = globalHeader() === null && headerlessGrid();

    root.querySelector('[data-launcher-toggle]').click();
    const settingsLaunch = root.querySelector('[data-launch-app="settings"]');
    result.settingsLaunchPresent = Boolean(settingsLaunch);
    settingsLaunch.click();
    result.centralAppHasNoGlobalHeader = globalHeader() === null && headerlessGrid();
    const presentationToggle = root.querySelector('[data-presentation-toggle]');
    presentationToggle.click();
    result.desktopPresentationHasNoGlobalHeader = shell.dataset.view === 'desktop'
      && globalHeader() === null && headerlessGrid();
    presentationToggle.click();
    result.centralAppStillHasNoGlobalHeader = shell.dataset.view === 'central'
      && globalHeader() === null && headerlessGrid();

    const windowBefore = root.querySelector('[data-window-id="settings"]');
    const slotBefore = windowBefore?.querySelector('[data-app-extension="settings-overview"]');
    const bodyBefore = windowBefore?.querySelector('.ordax-window-body');
    result.settingsWindowCreated = Boolean(windowBefore && slotBefore && bodyBefore);

    bodyBefore.style.height = '120px';
    bodyBefore.style.maxHeight = '120px';
    const input = document.createElement('input');
    input.dataset.proofDraft = '';
    input.value = 'rascunho-nao-persistido';
    const spacer = document.createElement('div');
    spacer.style.height = '1200px';
    spacer.textContent = 'proof spacer';
    slotBefore.append(input, spacer);
    bodyBefore.scrollTop = 90;
    input.focus({ preventScroll: true });
    const scrollBefore = bodyBefore.scrollTop;
    result.focusBeforeSnapshot = document.activeElement === input;
    result.scrollBeforeSnapshot = scrollBefore;

    host.emit({ capabilityIds: [], connectivity: 'online' });
    const windowAfterSnapshot = root.querySelector('[data-window-id="settings"]');
    const slotAfterSnapshot = windowAfterSnapshot?.querySelector('[data-app-extension="settings-overview"]');
    const bodyAfterSnapshot = windowAfterSnapshot?.querySelector('.ordax-window-body');
    result.sameWindowAfterSnapshot = windowAfterSnapshot === windowBefore;
    result.sameSlotAfterSnapshot = slotAfterSnapshot === slotBefore;
    result.sameInputAfterSnapshot = slotAfterSnapshot?.querySelector('[data-proof-draft]') === input;
    result.focusAfterSnapshot = document.activeElement === input;
    result.scrollPreservedAfterSnapshot = bodyAfterSnapshot?.scrollTop === scrollBefore;
    result.draftPreservedAfterSnapshot = input.value === 'rascunho-nao-persistido';

    surface.preferences.set('appearance.theme', 'dark');
    const windowAfterPreference = root.querySelector('[data-window-id="settings"]');
    result.sameWindowAfterPreference = windowAfterPreference === windowBefore;
    result.sameInputAfterPreference = windowAfterPreference?.querySelector('[data-proof-draft]') === input;
    result.focusAfterPreference = document.activeElement === input;
    result.scrollPreservedAfterPreference = windowAfterPreference?.querySelector('.ordax-window-body')?.scrollTop === scrollBefore;

    // Locale re-render of the mounted shell (the #2712 equivalent for the
    // shell): switching regional.locale must translate the rail/home
    // labels in place, without remounting. The nodes are captured first so
    // the checks prove the SAME nodes are re-rendered, then the locale is
    // restored so the later pt-BR assertions below keep passing.
    const homeNavLabel = root.querySelector('[data-home-nav-label]');
    const dockLauncher = root.querySelector('.ordax-dock-launcher');
    const homeActionsTitle = root.querySelector('#ordax-home-actions-title');
    result.shellStartsInPortuguese = homeNavLabel?.textContent === 'Visão geral'
      && dockLauncher?.getAttribute('aria-label') === 'Abrir aplicativo…'
      && homeActionsTitle?.textContent === 'Acesso rápido'
      && surface.localization.getLocale() === 'pt-BR';
    surface.preferences.set('regional.locale', 'en-US');
    result.shellTranslatesOnLocaleSwitch = homeNavLabel === root.querySelector('[data-home-nav-label]')
      && dockLauncher === root.querySelector('.ordax-dock-launcher')
      && homeActionsTitle === root.querySelector('#ordax-home-actions-title')
      && homeNavLabel?.textContent === 'Overview'
      && dockLauncher?.getAttribute('aria-label') === 'Open application…'
      && homeActionsTitle?.textContent === 'Quick access'
      && surface.localization.getLocale() === 'en-US'
      && document.documentElement.lang === 'en-US';
    surface.preferences.set('regional.locale', 'pt-BR');
    result.shellTranslatesBackOnLocaleSwitch = homeNavLabel?.textContent === 'Visão geral'
      && dockLauncher?.getAttribute('aria-label') === 'Abrir aplicativo…'
      && homeActionsTitle?.textContent === 'Acesso rápido'
      && surface.localization.getLocale() === 'pt-BR'
      && document.documentElement.lang === 'pt-BR';

    const minimize = windowBefore.querySelector('[data-window-action="minimize"]');
    minimize.click();
    result.savedAfterMinimize = savedWorkspaces.at(-1)?.areas?.[0]?.windows?.find((item) => item.id === 'settings')?.minimized === true;
    result.sameWindowWhileMinimized = root.querySelector('[data-window-id="settings"]') === windowBefore;
    result.windowHiddenWhenMinimized = windowBefore.hidden === true;
    result.minimizedDatasetAfterClick = windowBefore.dataset.minimized === 'true';
    result.dockOffersRestore = root.querySelector('[data-open-window="settings"]')?.getAttribute('aria-label') === 'Restaurar Ajustes';
    result.draftPreservedWhileMinimized = input.value === 'rascunho-nao-persistido';
    result.focusMovedToWorkspaceOnMinimize = document.activeElement === root.querySelector('[data-workspace]');

    root.querySelector('[data-open-window="settings"]').click();
    result.sameWindowAfterRestore = root.querySelector('[data-window-id="settings"]') === windowBefore;
    result.windowVisibleAfterRestore = windowBefore.hidden === false;
    result.sameInputAfterRestore = windowBefore.querySelector('[data-proof-draft]') === input;
    result.draftPreservedAfterRestore = input.value === 'rascunho-nao-persistido';
    result.scrollPreservedAfterRestore = bodyBefore.scrollTop === scrollBefore;
    result.maximizedDatasetAfterRestore = windowBefore.dataset.maximized === 'true';

    const maximize = windowBefore.querySelector('[data-window-action="maximize"]');
    maximize.click();
    result.sameWindowAfterUnmaximize = root.querySelector('[data-window-id="settings"]') === windowBefore;
    result.maximizedDatasetAfterUnmaximize = windowBefore.dataset.maximized === 'false';
    maximize.click();
    result.sameWindowAfterRemaximize = root.querySelector('[data-window-id="settings"]') === windowBefore;
    result.maximizedDatasetAfterRemaximize = windowBefore.dataset.maximized === 'true';

    root.querySelector('[data-launcher-toggle]').click();
    const systemLaunchBefore = root.querySelector('[data-launcher] [data-launch-app="system"]');
    systemLaunchBefore.focus({ preventScroll: true });
    result.launcherFocusBeforeSnapshot = document.activeElement === systemLaunchBefore;
    host.emit({ capabilityIds: [], connectivity: 'offline' });
    const systemLaunchAfter = root.querySelector('[data-launcher] [data-launch-app="system"]');
    result.sameLauncherNodeAfterSnapshot = systemLaunchAfter === systemLaunchBefore;
    result.launcherFocusPreserved = document.activeElement === systemLaunchBefore;

    windowBefore.querySelector('[data-window-action="close"]').click();
    result.windowRemovedAfterClose = root.querySelector('[data-window-id="settings"]') === null;
    result.dockRemovedAfterClose = root.querySelector('[data-open-window="settings"]') === null;
    result.focusMovedToWorkspaceOnClose = document.activeElement === root.querySelector('[data-workspace]');
    result.centralHomeStillHasNoGlobalHeaderAfterClose = globalHeader() === null && headerlessGrid();

    // Workspace areas: open the area menu, create a third area, switch
    // between areas (a window belongs to its area and leaves the DOM in
    // the other one), Escape and outside click close the menu with focus
    // restored. Runs here because the Settings window is closed at this
    // point, so launching it proves a fresh window in the new area.
    // CORRECTION (lane5-27, 09/12/2026): the fresh workspace record
    // already ships TWO areas (area-1, area-2, nextAreaOrdinal 3 —
    // system/contracts/workspace-store.mjs createDefaultWorkspaceRecord),
    // so the first create makes area-3, not area-2. The original block
    // asserted 1 button at menu open and a second area after create;
    // both are false against the real product (proved live under jsdom
    // with the real modules: mount renders "Área 01" + "Área 02").
    const areaMenuEl = () => root.querySelector('[data-native-area-menu]');
    const areaToggleEl = () => root.querySelector('[data-area-menu-toggle]');
    const areaButtons = () => [...root.querySelectorAll('[data-area-id]')];
    const areaCreateEl = () => root.querySelector('[data-area-create]');
    const areaKickerEl = () => root.querySelector('[data-area-kicker]');
    const currentAreaEl = () => root.querySelector('[data-current-area]');

    areaToggleEl().click();
    result.areaMenuOpensWithToggle = areaMenuEl().hidden === false
      && areaToggleEl().getAttribute('aria-expanded') === 'true'
      && areaButtons().length === 2
      && areaButtons()[0].getAttribute('aria-current') === 'true'
      && areaButtons()[0].textContent === 'Área 01'
      && areaButtons()[1].textContent === 'Área 02'
      && Boolean(areaCreateEl());

    areaCreateEl().click();
    const thirdAreaId = areaButtons()[2]?.dataset.areaId;
    result.areaCreateAddsThirdArea = areaMenuEl().hidden === true
      && areaButtons().length === 3
      && areaButtons()[2].getAttribute('aria-current') === 'true'
      && areaButtons()[0].getAttribute('aria-current') === 'false'
      && areaButtons()[2].querySelector('.ordax-area-dot') !== null
      && areaKickerEl().textContent === 'Área 03'
      && currentAreaEl().textContent === 'Área 03'
      && document.activeElement === root.querySelector('[data-workspace]');

    root.querySelector('[data-launch-app="settings"]').click();
    const areaSettingsWindow = root.querySelector('[data-window-id="settings"]');
    result.areaWindowOpensInThirdArea = Boolean(areaSettingsWindow)
      && areaSettingsWindow.dataset.windowAreaId === thirdAreaId;

    areaToggleEl().click();
    areaButtons()[0].click();
    result.areaWindowHiddenInOtherArea = root.querySelector('[data-window-id="settings"]') === null
      && areaKickerEl().textContent === 'Área 01'
      && currentAreaEl().textContent === 'Área 01'
      && areaButtons()[0].getAttribute('aria-current') === 'true';

    areaToggleEl().click();
    areaButtons()[2].click();
    result.areaWindowReturnsInItsArea = root.querySelector('[data-window-id="settings"]') !== null
      && areaKickerEl().textContent === 'Área 03';

    areaToggleEl().click();
    areaToggleEl().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    result.areaMenuEscapeRestoresFocus = areaMenuEl().hidden === true
      && areaToggleEl().getAttribute('aria-expanded') === 'false'
      && document.activeElement === areaToggleEl();

    areaToggleEl().click();
    root.querySelector('[data-workspace]').click();
    result.areaMenuClosesOnOutsideClick = areaMenuEl().hidden === true
      && areaToggleEl().getAttribute('aria-expanded') === 'false';

    root.querySelector('[data-window-id="settings"]')?.querySelector('[data-window-action="close"]')?.click();
    result.areaCleanupClosesWindow = root.querySelector('[data-window-id="settings"]') === null;

    const storeLaunch = root.querySelector('[data-dock-pinned-app="store"]');
    result.storeLaunchPresent = Boolean(storeLaunch);
    storeLaunch?.click();
    const storeWindow = root.querySelector('[data-window-id="store"]');
    result.storeOpensWithoutGlobalHeader = Boolean(storeWindow) && globalHeader() === null && headerlessGrid();
    storeWindow?.querySelector('[data-window-action="close"]')?.click();
    result.storeWindowClosesCleanly = root.querySelector('[data-window-id="store"]') === null;

    // Native navigation menu (Ctrl+K): open by keyboard and by toggle,
    // filter by group, arrow-key navigation, Enter launches the first
    // result, Escape and the close button restore focus, and the launcher
    // and the menu are never open together.
    // CORRECTION (lane5-28, 09/12/2026): the filter before ArrowDown /
    // Enter was '' — with an empty query the first visible result is
    // "Início", so Enter closed the menu and went to Central with NO
    // window, and navMenuEnterLaunchesFirstResult (which asserts a
    // Settings window) was false; the cleanup check then passed
    // vacuously. The filter is 'ajus acessib' now (every Settings section is
    // prefixed 'Ajustes ·', so 'ajus' alone matches them all), so the
    // first result IS Ajustes and Enter really opens its window (proved live under
    // jsdom with the real modules).
    const navMenuEl = () => root.querySelector('[data-native-navigation-menu]');
    const navQueryEl = () => root.querySelector('[data-native-navigation-query]');
    const navToggleEl = () => root.querySelector('.ordax-home-search[data-navigation-menu-toggle]');
    const navLauncherEl = () => root.querySelector('[data-launcher]');
    const visibleNavItems = () => [...root.querySelectorAll('[data-nav-menu-item]')]
      .filter((button) => !button.hidden && !button.disabled && !button.closest('[data-nav-menu-group]')?.hidden);
    const dispatchNavKey = (target, key, extra = {}) => target.dispatchEvent(
      new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...extra }),
    );
    const navTick = () => new Promise((resolve) => setTimeout(resolve, 0));
    const navWorkspace = root.querySelector('[data-workspace]');

    navWorkspace.focus({ preventScroll: true });
    dispatchNavKey(navWorkspace, 'k', { ctrlKey: true });
    await navTick();
    result.navMenuOpensWithCtrlK = navMenuEl().hidden === false
      && navToggleEl().getAttribute('aria-expanded') === 'true'
      && document.activeElement === navQueryEl();

    navQueryEl().value = 'ajus acessib';
    navQueryEl().dispatchEvent(new Event('input', { bubbles: true }));
    result.navMenuFiltersToOneItem = visibleNavItems().length === 1
      && visibleNavItems()[0].dataset.launchApp === 'settings'
      && [...root.querySelectorAll('[data-nav-menu-group]')].filter((group) => !group.hidden).length === 1
      && root.querySelector('[data-native-navigation-empty]').hidden === true;

    navQueryEl().value = 'zzz';
    navQueryEl().dispatchEvent(new Event('input', { bubbles: true }));
    result.navMenuEmptyQueryShowsEmptyState = visibleNavItems().length === 0
      && [...root.querySelectorAll('[data-nav-menu-group]')].every((group) => group.hidden)
      && root.querySelector('[data-native-navigation-empty]').hidden === false
      && root.querySelector('[data-native-navigation-empty]').textContent === 'Nenhum destino ou aplicativo encontrado.';

    navQueryEl().value = 'ajus acessib';
    navQueryEl().dispatchEvent(new Event('input', { bubbles: true }));
    dispatchNavKey(navQueryEl(), 'ArrowDown');
    result.navMenuArrowDownFocusesFirstResult = document.activeElement === visibleNavItems()[0];
    dispatchNavKey(navQueryEl(), 'Enter');
    const navSettingsWindow = root.querySelector('[data-window-id="settings"]');
    result.navMenuEnterLaunchesFirstResult = Boolean(navSettingsWindow)
      && navMenuEl().hidden === true
      && navToggleEl().getAttribute('aria-expanded') === 'false';

    navToggleEl().click();
    await navTick();
    dispatchNavKey(navQueryEl(), 'ArrowUp');
    const navLastItem = document.activeElement;
    result.navMenuArrowUpFocusesLastResult = navLastItem?.matches?.('[data-nav-menu-item]')
      && !navLastItem.hidden && navLastItem !== visibleNavItems()[0];
    dispatchNavKey(navLastItem, 'ArrowDown');
    result.navMenuArrowDownWrapsToQuery = document.activeElement === navQueryEl();

    dispatchNavKey(navQueryEl(), 'Escape');
    result.navMenuEscapeRestoresFocus = navMenuEl().hidden === true
      && navToggleEl().getAttribute('aria-expanded') === 'false'
      && document.activeElement === navToggleEl();

    root.querySelector('[data-launcher-toggle]').click();
    const launcherOpenBeforeCtrlK = navLauncherEl().hidden === false;
    dispatchNavKey(navWorkspace, 'k', { ctrlKey: true });
    await navTick();
    result.navMenuClosesLauncherOnCtrlK = launcherOpenBeforeCtrlK
      && navLauncherEl().hidden === true
      && navMenuEl().hidden === false;

    root.querySelector('[data-native-navigation-home]').click();
    result.navMenuHomeGoesCentral = navMenuEl().hidden === true
      && shell.dataset.view === 'central'
      && document.activeElement === navWorkspace;

    navToggleEl().click();
    await navTick();
    root.querySelector('[data-navigation-menu-close]').click();
    result.navMenuCloseButtonRestoresFocus = navMenuEl().hidden === true
      && navToggleEl().getAttribute('aria-expanded') === 'false'
      && document.activeElement === navToggleEl();

    navSettingsWindow?.querySelector('[data-window-action="close"]')?.click();
    result.navMenuCleanupClosesLaunchedWindow = root.querySelector('[data-window-id="settings"]') === null;

    // Exercise the actual mounted Settings and System owners, not a synthetic
    // visibility helper: snapshots arriving while minimized must not rebuild
    // their retained DOM, and the existing Surface render callback must flush
    // the newest state when the same window is restored.
    const { mountSettingsOverviewControls } = await import(urls['system/surface/ui/settings-overview-controls.mjs']);
    const { mountSystemOverviewControls } = await import(urls['system/surface/ui/system-overview-controls.mjs']);
    root.querySelector('[data-launch-app="settings"]').click();
    const settingsProofWindow = root.querySelector('[data-window-id="settings"]');
    const settingsProofControls = mountSettingsOverviewControls(root, host, surface.preferences, surface);
    const settingsProofSlot = settingsProofWindow.querySelector('[data-app-extension="settings-overview"]');
    const settingsProofView = settingsProofSlot.firstElementChild;
    result.settingsRealOwnerInitiallyPainted = Boolean(settingsProofView);
    settingsProofWindow.querySelector('[data-window-action="minimize"]').click();
    host.emit({ capabilityIds: [], connectivity: 'online' });
    result.settingsHiddenHostUpdateSkipsRepaint = settingsProofSlot.firstElementChild === settingsProofView;
    root.querySelector('[data-open-window="settings"]').click();
    result.settingsFocusFlushesPendingRepaint = settingsProofSlot.firstElementChild !== settingsProofView
      && settingsProofSlot.dataset.settingsActiveSection === 'appearance';
    settingsProofControls.destroy();
    settingsProofWindow.querySelector('[data-window-action="close"]').click();

    root.querySelector('[data-launch-app="system"]').click();
    const systemProofWindow = root.querySelector('[data-window-id="system"]');
    const systemProofControls = mountSystemOverviewControls(root, host, null, null, surface);
    const systemProofSlot = systemProofWindow.querySelector('[data-app-extension="system-overview"]');
    const systemProofView = systemProofSlot.firstElementChild;
    result.systemRealOwnerInitiallyPainted = Boolean(systemProofView);
    systemProofWindow.querySelector('[data-window-action="minimize"]').click();
    host.emit({ capabilityIds: [], connectivity: 'offline' });
    result.systemHiddenHostUpdateSkipsRepaint = systemProofSlot.firstElementChild === systemProofView;
    root.querySelector('[data-open-window="system"]').click();
    result.systemFocusFlushesPendingRepaint = systemProofSlot.firstElementChild !== systemProofView
      && systemProofSlot.dataset.systemActiveSection === 'overview';
    systemProofControls.destroy();
    systemProofWindow.querySelector('[data-window-action="close"]').click();

    const { createNotificationsRuntime } = await import(urls['system/services/notifications/runtime.mjs']);
    const { mountNotificationCenterControls } = await import(urls['system/surface/ui/notification-center-controls.mjs']);
    const { mountSystemTrayQuickPanels } = await import(urls['system/surface/ui/system-tray-quick-panels.mjs']);
    const notifications = createNotificationsRuntime();
    const destinations = [];
    let rejectDestination = false;
    const activation = { schema: 'ordax.app-activation/1', subscribe: () => () => {}, publish(value) {
      if (rejectDestination) throw new Error('fixture unavailable destination');
      destinations.push(value);
    } };
    const center = mountNotificationCenterControls(root, notifications, activation, surface);
    const panels = mountSystemTrayQuickPanels(root);
    const first = notifications.publish({ sourceId: 'system-updates', level: 'info', title: '<script>untrusted</script>', message: 'Read me', destination: { appId: 'system', target: 'updates' } });
    const second = notifications.publish({ sourceId: 'system-updates', level: 'warning', title: 'Second', message: 'Keep unread' });
    const tray = root.querySelector('[data-notification-tray]');
    tray.click();
    result.notificationsOpeningKeepsUnread = notifications.getSnapshot().unreadCount === 2;
    const notificationPanel = root.querySelector('[data-quick-panel="notifications"]');
    const panelBounds = notificationPanel.getBoundingClientRect();
    result.notificationsFitViewport = panelBounds.left >= 0 && panelBounds.top >= 0
      && panelBounds.right <= innerWidth + 1 && panelBounds.bottom <= innerHeight + 1
      && notificationPanel.scrollWidth <= notificationPanel.clientWidth + 1;
    if (!result.notificationsFitViewport) result.notificationsFitViewportDetails = {
      viewport: { width: innerWidth, height: innerHeight },
      panel: { left: panelBounds.left, top: panelBounds.top, right: panelBounds.right, bottom: panelBounds.bottom,
        width: panelBounds.width, height: panelBounds.height, scrollWidth: notificationPanel.scrollWidth,
        clientWidth: notificationPanel.clientWidth },
      overflowingChildren: [...notificationPanel.children].map(child => ({
        className: child.className, scrollWidth: child.scrollWidth, clientWidth: child.clientWidth,
        bounds: (() => { const rect = child.getBoundingClientRect(); return { left: rect.left, right: rect.right, width: rect.width }; })(),
      })).filter(child => child.scrollWidth > child.clientWidth + 1),
    };
    const notificationList = root.querySelector('.ordax-notification-scroll');
    result.notificationsNoHorizontalOverflow = notificationList.scrollWidth <= notificationList.clientWidth + 1;

    result.notificationsNoHtmlExecution = root.querySelector('[data-notification-title]').textContent === 'Second'
      && !root.querySelector('[data-notification-list] script');
    const unreadFilter = root.querySelector('[data-notification-filter="unread"]');
    unreadFilter.click();
    const read = root.querySelector('[data-notification-mark-read]');
    read.focus(); read.click();
    result.notificationsIndividualRead = notifications.getSnapshot().unreadCount === 1
      && root.querySelectorAll('[data-notification-id]').length === 1;
    result.notificationsFocusSurvivesRemoval = root.contains(document.activeElement) && document.activeElement !== document.body;
    root.querySelector('[data-notification-do-not-disturb]').click();
    result.notificationsDndPreservesHistory = notifications.getSnapshot().entries.length === 2
      && notifications.getSnapshot().doNotDisturb && tray.querySelector('[data-notification-unread-count]').hidden;
    root.querySelector('[data-notification-filter="all"]').click();
    root.querySelector('[data-notification-clear-read]').click();
    result.notificationsClearOnlyRead = notifications.getSnapshot().entries.length === 1
      && notifications.getSnapshot().entries[0].id === first.id;
    rejectDestination = true;
    root.querySelector('[data-notification-open]').click();
    result.notificationsFailureKeepsUnread = notifications.getSnapshot().unreadCount === 1
      && !root.querySelector('.ordax-notification-error').hidden;
    rejectDestination = false;
    root.querySelector('[data-notification-open]').click();
    result.notificationsDestinationUsesPort = destinations.length === 1 && destinations[0].target === 'updates'
      && notifications.getSnapshot().unreadCount === 0;
    center.destroy(); panels.destroy();
    notifications.publish({ sourceId: 'system-updates', level: 'info', title: 'After destroy', message: 'No UI listener' });
    result.notificationsCleanup = !root.querySelector('[data-notification-center]') && !root.querySelector('[data-notification-tray]');

    // Home continuation click-through (Lane 5 G9 follow-up, after the
    // direct-child anchor fix): mount the real continuation section in a
    // fresh shell and click the project item. Files is an external
    // first-party app (ordaxsystems/ordax-apps) outside the default
    // catalog, so the fresh shell gets the signed-slot-shaped catalog
    // entry plus the real activation channel, exactly as composition
    // supplies them; without the catalog entry the click is correctly
    // dropped and no window opens.
    const { mountHomeContinuation } = await import(urls['system/surface/ui/home-continuation.mjs']);
    const { createAppActivationChannel } = await import(urls['system/services/apps/activation.mjs']);
    const { createAppRuntimeCatalog } = await import(urls['system/apps/runtime-catalog.mjs']);
    const { defineExternalFirstPartyApp } = await import(urls['system/apps/external-app-definition.mjs']);
    const homeContinuationCatalog = createAppRuntimeCatalog({
      external: [defineExternalFirstPartyApp(
        {
          id: 'files', title: 'Arquivos', kind: 'app', version: '0.1.0',
          releaseMode: 'component-slot', criticality: 'optional',
          failureDomain: 'app', restartScope: 'component', healthMode: 'runtime',
          owner: 'ordaxsystems/ordax-apps', dependencies: [],
        },
        {
          schema: 'ordax.app-presentation-manifest/1', appId: 'files',
          appVersion: '0.1.0', authority: 'none', sourceLocale: 'pt-BR',
          description: 'Arquivos verificados.', monogram: 'AR', singleton: true,
          translations: { 'en-US': { title: 'Files', description: 'Verified files.' } },
        },
      )],
    });
    const homeContinuationRoot = document.createElement('div');
    document.body.append(homeContinuationRoot);
    const homeContinuationSurface = mountSurface(
      homeContinuationRoot, host, null, workspaceStore,
      createAppActivationChannel(), homeContinuationCatalog,
    );
    const homeContinuationMount = mountHomeContinuation(homeContinuationRoot, {
      projects: {
        schema: 'ordax.project-catalog/1',
        getSnapshot: () => ({
          persistence: 'device',
          projects: [{
            id: 'project-1', name: 'OrdaX OS', path: '/Projetos/ordax-os',
            createdAt: 1764300000000, lastOpenedAt: 1796800000000, lastFilePath: null,
          }],
        }),
        subscribe: () => () => {},
      },
      recentFiles: {
        schema: 'ordax.recent-files/1',
        getSnapshot: () => ({ persistence: 'device', entries: [] }),
        subscribe: () => () => {},
        recordOpened: () => {}, remove: () => {}, clear: () => {}, relocate: () => {},
      },
      surfaceLifecycle: homeContinuationSurface,
    });
    const homeContinuationSection = homeContinuationRoot.querySelector('[data-home-continuation]');
    const homeContinuationItem = homeContinuationSection
      ?.querySelector('[data-home-continuation-key="project:project-1"]');
    homeContinuationItem?.click();
    result.homeContinuationClickOpensFilesWithTarget = Boolean(homeContinuationSection)
      && homeContinuationSection.parentElement === homeContinuationRoot.querySelector('.ordax-home-panel')
      && homeContinuationItem?.dataset.launchApp === 'files'
      && homeContinuationItem?.dataset.appTarget === '/Projetos/ordax-os'
      && homeContinuationRoot.querySelector('[data-window-id="files"]') !== null
      && homeContinuationSurface.getAppTarget('files') === '/Projetos/ordax-os';
    homeContinuationMount.dispose();
    homeContinuationSurface.destroy();
    homeContinuationRoot.remove();

    const required = [
      'shellMounted', 'settingsLaunchPresent', 'settingsWindowCreated', 'focusBeforeSnapshot',
      'globalHeaderRemovedOnCentralHome', 'centralAppHasNoGlobalHeader',
      'desktopPresentationHasNoGlobalHeader', 'centralAppStillHasNoGlobalHeader',
      'centralHomeStillHasNoGlobalHeaderAfterClose', 'storeLaunchPresent',
      'storeOpensWithoutGlobalHeader', 'storeWindowClosesCleanly',
      'areaMenuOpensWithToggle', 'areaCreateAddsThirdArea',
      'areaWindowOpensInThirdArea', 'areaWindowHiddenInOtherArea',
      'areaWindowReturnsInItsArea', 'areaMenuEscapeRestoresFocus',
      'areaMenuClosesOnOutsideClick', 'areaCleanupClosesWindow',
      'settingsRealOwnerInitiallyPainted', 'settingsHiddenHostUpdateSkipsRepaint',
      'settingsFocusFlushesPendingRepaint', 'systemRealOwnerInitiallyPainted',
      'systemHiddenHostUpdateSkipsRepaint', 'systemFocusFlushesPendingRepaint',
      'sameWindowAfterSnapshot', 'sameSlotAfterSnapshot', 'sameInputAfterSnapshot',
      'focusAfterSnapshot', 'scrollPreservedAfterSnapshot', 'draftPreservedAfterSnapshot',
      'sameWindowAfterPreference', 'sameInputAfterPreference', 'focusAfterPreference',
      'scrollPreservedAfterPreference', 'shellStartsInPortuguese',
      'shellTranslatesOnLocaleSwitch', 'shellTranslatesBackOnLocaleSwitch',
      'savedAfterMinimize', 'sameWindowWhileMinimized',
      'windowHiddenWhenMinimized', 'minimizedDatasetAfterClick', 'dockOffersRestore',
      'draftPreservedWhileMinimized', 'focusMovedToWorkspaceOnMinimize', 'sameWindowAfterRestore',
      'windowVisibleAfterRestore', 'sameInputAfterRestore', 'draftPreservedAfterRestore',
      'scrollPreservedAfterRestore', 'maximizedDatasetAfterRestore', 'sameWindowAfterUnmaximize',
      'maximizedDatasetAfterUnmaximize', 'sameWindowAfterRemaximize', 'maximizedDatasetAfterRemaximize',
      'launcherFocusBeforeSnapshot', 'sameLauncherNodeAfterSnapshot', 'launcherFocusPreserved', 'windowRemovedAfterClose',
      'navMenuOpensWithCtrlK', 'navMenuFiltersToOneItem', 'navMenuEmptyQueryShowsEmptyState',
      'navMenuArrowDownFocusesFirstResult', 'navMenuEnterLaunchesFirstResult',
      'navMenuArrowUpFocusesLastResult', 'navMenuArrowDownWrapsToQuery',
      'navMenuEscapeRestoresFocus', 'navMenuClosesLauncherOnCtrlK', 'navMenuHomeGoesCentral',
      'navMenuCloseButtonRestoresFocus', 'navMenuCleanupClosesLaunchedWindow',
      'dockRemovedAfterClose', 'focusMovedToWorkspaceOnClose',
      'notificationsOpeningKeepsUnread', 'notificationsNoHtmlExecution', 'notificationsIndividualRead',
      'notificationsFitViewport', 'notificationsNoHorizontalOverflow',
      'notificationsFocusSurvivesRemoval', 'notificationsDndPreservesHistory', 'notificationsClearOnlyRead',
      'notificationsFailureKeepsUnread', 'notificationsDestinationUsesPort', 'notificationsCleanup',
      'homeContinuationClickOpensFilesWithTarget',
    ];
    result.requiredAssertions = Object.fromEntries(required.map((name) => [name, Boolean(result[name])]));
    result.allCoreAssertions = result.launcherApps >= 4 && Object.values(result.requiredAssertions).every(Boolean);

    surface.destroy();
    for (const url of Object.values(urls)) URL.revokeObjectURL(url);
    return result;
  })()`;
}

async function waitForPageReady(client, timeoutMs = 5_000) {
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
  while (Date.now() < deadline) {
    try {
      const evaluation = await client.send('Runtime.evaluate', {
        expression: 'document.readyState',
        returnByValue: true,
      });
      if (evaluation.result?.value === 'complete') return;
    } catch (error) {
      lastError = error;
    }
    await sleep(25);
  }
  throw new Error(`timed out waiting for blank browser document: ${lastError?.message ?? 'not ready'}`);
}

async function evaluateProof(client, expression, label) {
  const evaluation = await client.send('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
    userGesture: true,
  });
  if (evaluation.exceptionDetails) {
    const detail = evaluation.exceptionDetails.exception?.description
      ?? evaluation.exceptionDetails.exception?.value
      ?? evaluation.exceptionDetails.text
      ?? 'unknown exception';
    throw new Error(`${label} browser proof threw: ${detail}`);
  }
  const result = evaluation.result?.value;
  if (!result || result.allCoreAssertions !== true) {
    throw new Error(`${label} browser assertions failed: ${JSON.stringify(result, null, 2)}`);
  }
  return result;
}

let bundleDirGlobal = null;


bundleDirGlobal = resolve('.');
const modules = await collectModules(bundleDirGlobal);
const assetUrls = await loadComponentAssetUrls(bundleDirGlobal);
const styles = await loadStyles(bundleDirGlobal);
try {
  for (const viewport of [{width:1280,height:800},{width:390,height:844},{width:320,height:568},{width:844,height:390}]) {
    await runBrowser(async client => {
      await client.send('Emulation.setDeviceMetricsOverride', {...viewport,deviceScaleFactor:1,mobile:false});
      await evaluateProof(client, buildProofExpression(modules, styles, assetUrls), 'Native shared shell');
    });
    console.log('NATIVE_SHARED_SHELL_VIEWPORT=PASS ' + viewport.width + 'x' + viewport.height);
  }
  console.log('NATIVE_SHARED_SHELL_PROOF=PASS');
} catch (error) { console.error(error); process.exitCode = 1; }
