#!/usr/bin/env node
// jsdom runner for the Native shared-shell browser proof: the exact
// same proof body the Chromium smoke injects
// (browser-smoke-proof.mjs, 91 result fields / 86 required assertions),
// executed against the real modules and the real stylesheet cascade
// derived from system/composition/native/index.html, without needing a
// Chromium binary. This is the fast local/VM proof; the Chromium run
// in CI remains authoritative for layout-only assertions (notification
// panel bounds, headerless grid rows, scroll preservation), which pass
// vacuously under jsdom (zero rects, stored scrollTop).
//
// Usage: node tools/surface-native/browser-smoke-jsdom.mjs [--viewport WxH]
// Without --viewport it runs the four Chromium viewports, one child
// process each so module state never leaks between viewports.
import {spawnSync} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {nativeStylesheetPaths} from '../browser-proof/native-stylesheets.mjs';
import {ROOT_MODULES} from './browser-smoke.mjs';
import {runBrowserSmokeProof} from './browser-smoke-proof.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const VIEWPORTS = [
  {width: 1280, height: 800},
  {width: 390, height: 844},
  {width: 320, height: 568},
  {width: 844, height: 390},
];

async function runViewport({width, height}) {
  let JSDOM;
  try {
    ({JSDOM} = await import('jsdom'));
  } catch {
    throw new Error('jsdom is not installed; run `npm ci` at the repository root first');
  }
  const dom = new JSDOM(
    '<!doctype html><html><head></head><body><div id="ordax-proof-root"></div></body></html>',
    {url: 'http://localhost/', pretendToBeVisual: true},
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

  // Real cascade, in index order. Asset URLs are neutralized: jsdom
  // must not fetch, and fonts/masks do not change these assertions.
  for (const path of await nativeStylesheetPaths(ROOT)) {
    const style = window.document.createElement('style');
    style.textContent = readFileSync(join(ROOT, path), 'utf8')
      .replace(/url\([^)]*\)/g, 'url("data:,")');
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
    'devicePixelRatio', 'scrollTo',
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
    errors.push(String(event.error?.stack || event.message));
  });

  const urls = Object.fromEntries(
    ROOT_MODULES.map((path) => [path, pathToFileURL(join(ROOT, path)).href]),
  );
  const result = await runBrowserSmokeProof(urls);
  const required = result.requiredAssertions ?? {};
  const failed = Object.entries(required).filter(([, ok]) => !ok).map(([name]) => name);
  const summary = {
    viewport: `${width}x${height}`,
    launcherApps: result.launcherApps,
    requiredPass: Object.values(required).filter(Boolean).length,
    requiredTotal: Object.keys(required).length,
    failed,
    errors: errors.slice(0, 10),
  };
  console.log(`NATIVE_SHARED_SHELL_JSDOM ${JSON.stringify(summary)}`);
  if (result.allCoreAssertions !== true || errors.length > 0) {
    throw new Error(`jsdom browser assertions failed: ${JSON.stringify(result, null, 2)}`);
  }
  console.log(`NATIVE_SHARED_SHELL_JSDOM_VIEWPORT=PASS ${width}x${height}`);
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
  console.log('NATIVE_SHARED_SHELL_JSDOM_PROOF=PASS');
}
