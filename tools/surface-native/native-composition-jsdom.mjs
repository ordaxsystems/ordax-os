#!/usr/bin/env node
// jsdom proof for the Native composition wiring
// (system/composition/native/main.mjs): the same 17 required assertions
// as native-composition-browser-smoke.mjs (Chromium), executed against
// the real modules without needing a Chromium binary. This is the fast
// local/VM proof; the Chromium run in CI remains authoritative for
// layout-only behaviour jsdom cannot see (zero rects, no paint).
//
// Fixture truth (each point was a real failure before it was named):
// - The composition requires the canonical loopback Surface origin
//   (component-slot-origin.mjs): http://127.0.0.1:<port>. about:blank
//   and http://localhost both fail composition with a TypeError before
//   the shell mounts. No host-bridge attribute is set, so this is the
//   USB path, exactly like the Chromium fixture.
// - jsdom has no window.fetch. Node's fetch is provided, resolving
//   relative URLs against the loopback origin (browser semantics) and
//   translating AbortSignals across realms (a jsdom signal is rejected
//   by Node's fetch, and a Node signal is rejected by jsdom's
//   addEventListener, so product code must see jsdom's AbortController
//   while fetch receives a linked Node signal). Nothing listens on the
//   loopback port, so every Native endpoint fails fast and the ports
//   take their documented in-memory/null fallbacks.
// - Stylesheets are derived from system/composition/native/index.html
//   (eager + deferred preloads, in order) plus the conditional
//   first-run.css, pre-inserted under its canonical id so
//   loadStylesheetOnce resolves from the document instead of fetching.
// - First Run mounts its overlay on document.body, outside #ordax-root,
//   and the space switcher / notification tray mount in the deferred
//   screens pass after first paint. The proof therefore polls for the
//   mounted selectors instead of asserting them the instant the boot
//   screen leaves "loading".
//
// Usage: node tools/surface-native/native-composition-jsdom.mjs
//        [--viewport=WxH]  (default: 1280x800 and 390x844, one child
//        process each so module state never leaks between viewports)
import {spawnSync} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const NodeAbortController = globalThis.AbortController;
const NodeAbortSignal = globalThis.AbortSignal;
const nodeFetch = globalThis.fetch.bind(globalThis);
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const LOOPBACK_ORIGIN = 'http://127.0.0.1:17641';
const VIEWPORTS = [
  {width: 1280, height: 800},
  {width: 390, height: 844},
];

function stylesheetPaths() {
  const html = readFileSync(join(ROOT, 'system/composition/native/index.html'), 'utf8');
  const paths = [...html.matchAll(/href="([^"]+\.css)"/g)].map((match) =>
    resolve(ROOT, 'system/composition/native', match[1]));
  // first-run.css loads conditionally via lazy-screens.mjs only while
  // the receipt is pending; this proof mounts the wizard, so include it.
  const firstRun = join(ROOT, 'system/surface/ui/first-run.css');
  if (!paths.includes(firstRun)) paths.push(firstRun);
  return paths;
}

async function runViewport({width, height}) {
  let JSDOM;
  try {
    ({JSDOM} = await import('jsdom'));
  } catch {
    throw new Error('jsdom is not installed; run `npm ci` at the repository root first');
  }
  const dom = new JSDOM(
    '<!doctype html><html lang="pt-BR"><head></head><body>'
    + '<div id="ordax-boot-screen" class="ordax-boot-screen" data-state="loading"'
    + ' role="status" aria-live="polite"><div class="ordax-boot-screen-card">'
    + '<span class="ordax-boot-mark" aria-hidden="true"></span>'
    + '<strong class="ordax-boot-wordmark">OrdaX</strong>'
    + '<span class="ordax-boot-spinner" aria-hidden="true"></span>'
    + '<span class="ordax-boot-status" data-ordax-boot-status>OrdaX</span>'
    + '<span class="ordax-boot-progress" aria-hidden="true"></span></div></div>'
    + '<div id="ordax-root" data-meridian></div></body></html>',
    {url: `${LOOPBACK_ORIGIN}/`, pretendToBeVisual: true},
  );
  const {window} = dom;
  Object.defineProperty(window, 'innerWidth', {value: width, configurable: true});
  Object.defineProperty(window, 'innerHeight', {value: height, configurable: true});

  // jsdom gaps the product legitimately uses in a real browser.
  // matchMedia evaluates width/height against the viewport; preference
  // queries answer the Chromium smoke defaults (light, full motion,
  // fine pointer, hover capable).
  window.matchMedia = (query) => ({
    matches: query.split(',').some((part) => part.trim().split(/\s+and\s+/).every((clause) => {
      const size = clause.match(/\((min|max)-(width|height):\s*([0-9.]+)px\)/);
      if (size) {
        const value = size[2] === 'width' ? width : height;
        return size[1] === 'min' ? value >= Number(size[3]) : value <= Number(size[3]);
      }
      if (/prefers-reduced-motion|prefers-color-scheme:\s*dark|pointer:\s*coarse|hover:\s*none/.test(clause)) {
        return false;
      }
      return true;
    })),
    media: query,
    onchange: null,
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
    dispatchEvent() { return false; },
  });
  window.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} };
  window.IntersectionObserver ??= class {
    observe() {} unobserve() {} disconnect() {} takeRecords() { return []; }
  };
  window.scrollTo ??= () => {};
  window.CSS ??= {supports: () => false};
  window.CSS.supports ??= () => false;
  window.CSS.escape ??= (value) => String(value).replace(/[^a-zA-Z0-9_-]/g, '\\$&');
  window.HTMLElement.prototype.scrollIntoView ??= function () {};
  window.HTMLElement.prototype.setPointerCapture ??= function () {};
  window.HTMLElement.prototype.releasePointerCapture ??= function () {};
  window.PointerEvent ??= window.MouseEvent;
  window.BroadcastChannel ??= class {
    postMessage() {} close() {} addEventListener() {} removeEventListener() {}
  };
  window.fetch = (input, init) => {
    let {signal} = init ?? {};
    if (signal && !(signal instanceof NodeAbortSignal)) {
      const controller = new NodeAbortController();
      if (signal.aborted) controller.abort(signal.reason);
      else signal.addEventListener?.('abort', () => controller.abort(signal.reason), {once: true});
      init = {...init, signal: controller.signal};
      signal = controller.signal;
    }
    const url = typeof input === 'string' ? new URL(input, window.location.href) : input;
    return nodeFetch(url, init);
  };

  // Real cascade, in index order. Asset URLs are neutralized: jsdom
  // must not fetch, and fonts/masks do not change these assertions.
  for (const path of stylesheetPaths()) {
    const style = window.document.createElement('style');
    if (path.endsWith('first-run.css')) style.id = 'ordax-first-run-stylesheet';
    style.textContent = readFileSync(path, 'utf8').replace(/url\([^)]*\)/g, 'url("data:,")');
    window.document.head.append(style);
  }

  const globals = [
    'document', 'navigator', 'location', 'history', 'localStorage', 'sessionStorage',
    'HTMLElement', 'HTMLInputElement', 'HTMLButtonElement', 'Element', 'Node', 'Event',
    'CustomEvent', 'KeyboardEvent', 'MouseEvent', 'PointerEvent', 'FocusEvent',
    'InputEvent', 'MutationObserver', 'getComputedStyle', 'requestAnimationFrame',
    'cancelAnimationFrame', 'matchMedia', 'ResizeObserver', 'IntersectionObserver',
    'BroadcastChannel', 'CSS', 'DOMParser', 'XMLSerializer', 'NodeFilter',
    'DocumentFragment', 'Text', 'Comment', 'SVGElement', 'HTMLCanvasElement',
    'Image', 'File', 'Blob', 'FileReader', 'FormData', 'innerWidth', 'innerHeight',
    'devicePixelRatio', 'scrollTo', 'AbortController', 'AbortSignal', 'EventTarget',
    'MessageEvent', 'Storage', 'HTMLAnchorElement', 'HTMLSelectElement',
    'HTMLTextAreaElement', 'HTMLFormElement', 'HTMLImageElement', 'HTMLLinkElement',
    'HTMLStyleElement', 'HTMLScriptElement', 'HTMLTemplateElement', 'HTMLDialogElement',
    'Range', 'Selection', 'DOMTokenList', 'CSSStyleDeclaration', 'MediaQueryList',
  ];
  for (const name of globals) {
    if (window[name] !== undefined) {
      Object.defineProperty(globalThis, name, {value: window[name], configurable: true, writable: true});
    }
  }
  globalThis.window = window;
  globalThis.self = window;

  const errors = [];
  window.addEventListener('error', (event) => {
    if (errors.length < 10) errors.push(String(event.error?.stack || event.message));
  });
  window.addEventListener('unhandledrejection', (event) => {
    if (errors.length < 10) {
      errors.push('unhandledrejection: ' + String(event.reason?.stack || event.reason));
    }
  });
  process.on('unhandledRejection', (reason) => {
    if (errors.length < 10) errors.push('unhandledrejection: ' + String(reason?.stack || reason));
  });

  await import(pathToFileURL(join(ROOT, 'system/composition/native/main.mjs')).href);
  const bootEl = window.document.getElementById('ordax-boot-screen');
  const root = window.document.querySelector('#ordax-root');
  const mounted = () => bootEl.dataset.state !== 'loading'
    && root.querySelector('[data-space-switcher-toggle]')
    && root.querySelector('[data-notification-tray]')
    && root.querySelector('[data-quick-panel="notifications"]')
    && window.document.querySelector('.ordax-first-run');
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline && !mounted()) {
    await new Promise((resolvePromise) => setTimeout(resolvePromise, 100));
  }

  const result = {};
  result.compositionSettled = bootEl.dataset.state !== 'loading';
  result.compositionDidNotFail = !bootEl.dataset.errorName && bootEl.dataset.state !== 'error';
  result.bootScreenReady = bootEl.dataset.state === 'ready';
  result.shellMounted = Boolean(root.querySelector('[data-workspace]'));
  result.shellVisible = Boolean(root.querySelector('[data-ordax-shell]'));
  result.spaceSwitcherMounted = Boolean(root.querySelector('[data-space-switcher-toggle]'));
  result.sidebarAccountMounted = Boolean(root.querySelector('[data-sidebar-account-open]'));
  result.notificationTrayMounted = Boolean(root.querySelector('[data-notification-tray]'));
  result.notificationPanelMounted = Boolean(root.querySelector('[data-quick-panel="notifications"]'));
  result.updateControlsMounted = Boolean(root.querySelector('[data-update-open-system]'));
  result.powerSlotPresent = Boolean(root.querySelector('[data-power-slot]'));
  result.homeStatusMounted = Boolean(root.querySelector('.ordax-home-status'));
  result.homePanelMounted = Boolean(root.querySelector('.ordax-home-panel'));
  result.homeSpaceCardMounted = Boolean(root.querySelector('.ordax-home-current-space'));
  // The wizard overlay is appended to document.body, outside the root.
  result.firstRunMounted = Boolean(window.document.querySelector('.ordax-first-run'));
  result.noUncaughtErrors = errors.length === 0;
  result.diagnostics = {
    bootState: bootEl.dataset.state,
    errorName: bootEl.dataset.errorName || null,
    errorSource: bootEl.dataset.errorSource || null,
    capturedErrors: errors.slice(0, 5),
    powerTogglePresent: Boolean(root.querySelector('[data-power-toggle]')),
    homeContinuationPresent: Boolean(root.querySelector('[data-home-continuation]')),
    homePendingPresent: Boolean(root.querySelector('[data-home-pending]')),
  };

  window.dispatchEvent(new window.Event('pagehide'));
  result.disposeWithoutError = root.querySelector('[data-workspace]') === null
    && root.children.length === 0
    && errors.length === 0;

  const required = [
    'compositionSettled', 'compositionDidNotFail', 'bootScreenReady',
    'shellMounted', 'shellVisible', 'spaceSwitcherMounted',
    'sidebarAccountMounted', 'notificationTrayMounted',
    'notificationPanelMounted', 'updateControlsMounted',
    'powerSlotPresent', 'homeStatusMounted', 'homePanelMounted',
    'homeSpaceCardMounted', 'firstRunMounted', 'noUncaughtErrors',
    'disposeWithoutError',
  ];
  result.requiredAssertions = Object.fromEntries(required.map((name) => [name, Boolean(result[name])]));
  result.allCoreAssertions = Object.values(result.requiredAssertions).every(Boolean);
  result.assertionCount = required.length;

  console.log(`NATIVE_COMPOSITION_JSDOM_ASSERTIONS=${result.assertionCount}`);
  if (!result.allCoreAssertions) {
    throw new Error(`Native composition jsdom assertions failed: ${JSON.stringify(result, null, 2)}`);
  }
  console.log(`NATIVE_COMPOSITION_JSDOM_VIEWPORT=PASS ${width}x${height}`);
}

const viewportArg = process.argv.find((arg) => arg.startsWith('--viewport='));
if (viewportArg) {
  const [width, height] = viewportArg.slice('--viewport='.length).split('x').map(Number);
  if (!width || !height) throw new Error(`invalid --viewport: ${viewportArg}`);
  await runViewport({width, height});
} else {
  for (const {width, height} of VIEWPORTS) {
    const child = spawnSync(
      process.execPath,
      [fileURLToPath(import.meta.url), `--viewport=${width}x${height}`],
      {cwd: ROOT, stdio: 'inherit'},
    );
    if (child.status !== 0) process.exit(child.status ?? 1);
  }
  console.log('NATIVE_COMPOSITION_JSDOM_PROOF=PASS');
}
