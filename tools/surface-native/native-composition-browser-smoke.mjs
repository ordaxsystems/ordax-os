#!/usr/bin/env node
// Live Chromium proof for the Native composition wiring
// (system/composition/native/main.mjs), the part of the Surface no test
// executed before: the composition builds every port, mounts the shared
// shell and every eager control, then tears everything down on pagehide.
//
// Fixture truth (read from the source, not assumed):
// - about:blank has no host bridge (hasNativeHostBridge needs http://
//   127.0.0.1 + the bridge attribute), so windowsDesktopHost is false:
//   the composition takes the USB path, no 15s desktop deadline, no
//   "Windows local session unavailable" throw.
// - Fetch-based Native ports fall back to in-memory state or null when
//   the loopback endpoints are unreachable; mountPowerControls is a
//   no-op when powerActions is null, so the power TOGGLE is not asserted
//   here — only the shell slot that would hold it.
// - Home continuation/pending render their sections only when there is
//   data to show, so only the canonical home panel they require is
//   asserted, not the data sections themselves.
// - Settings/System/Account overview controls render into window slots
//   and only paint when their window opens; their mounts are proven by
//   "no composition failure" here and by opening the windows in a later
//   task (audit lacuna 17).
// - The first-run store starts uncompleted, so the first-run wizard
//   mounts on top of the shell; that leg is asserted, not skipped.
// - The composition exposes no handle: the proof polls the boot screen
//   (data-state leaves "loading" only when start() settles) and triggers
//   teardown by dispatching the pagehide event the composition listens
//   for. Uncaught errors and unhandled rejections are trapped before the
//   import and asserted empty.
// - One module in the closure loads a bundled asset through
//   new URL(..., import.meta.url).href (ordax-symbol.png); it is
//   registered in COMPONENT_ASSET_FILES so the module rewrite succeeds.
// - The Chromium smoke cannot run in this VM (no Chromium binary); the
//   PR CI run (surface-web-candidate.yml, web-client job) is the proof.
import {readFile} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {dirname,isAbsolute,join,normalize,relative,resolve,sep} from 'node:path';
import {runBrowser, sleep} from '../browser-proof/chromium.mjs';
const ROOT_MODULES = ['system/composition/native/main.mjs'];
const STATIC_IMPORT_RE = /\b(?:import|export)\s+(?:[^;]*?\s+from\s*)?["']([^"']+)["']/g;
const DYNAMIC_IMPORT_RE = /\bimport\(\s*["']([^"']+)["']\s*\)/g;
const ASSET_HREF_RE = /\bnew\s+URL\(\s*["']([^"']+)["']\s*,\s*import\.meta\.url\s*\)\.href/g;
// Same 23 stylesheets, in the same order as
// system/composition/native/index.html (the shared shell smoke loads 17).
const CSS_FILES = [
  'system/surface/ui/tokens.css',
  'system/surface/ui/color-palettes.css',
  'system/surface/ui/surface.css',
  'system/surface/ui/notification-center.css',
  'system/surface/ui/boot-screen.css',
  'system/surface/ui/first-run.css',
  'system/surface/ui/local-session-lock.css',
  'system/surface/ui/workspace-areas.css',
  'system/surface/ui/system.css',
  'system/surface/ui/account.css',
  'system/surface/ui/space-switcher.css',
  'system/surface/ui/settings.css',
  'system/surface/ui/store.css',
  'system/surface/ui/store-experience.css',
  'system/surface/ui/identity.css',
  'system/surface/ui/sidebar-hints.css',
  'system/surface/ui/sidebar-layout.css',
  'system/surface/ui/brand/symbol.css',
  'system/surface/ui/meridian.tokens.css',
  'system/surface/ui/meridian.css',
  'system/surface/ui/journeys/styles.css',
  'system/surface/ui/journeys/settings.css',
  'system/surface/ui/central.css',
];
const COMPONENT_ASSET_FILES = Object.freeze({
  'system/surface/ui/brand/ordax-symbol.png': 'image/png',
});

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

function moduleKey(path, namespace = 'composition') {
  return `ordax-module/${namespace}/${path.split('/').map(encodeURIComponent).join('/')}`;
}

function rewriteModule(source, sourcePath, bundleDir, namespace = 'composition', assetUrls = {}) {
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
  const namespace = 'composition';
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
    document.write('<!doctype html><html lang="pt-BR"><head></head><body><div id="ordax-boot-screen" class="ordax-boot-screen" data-state="loading" role="status" aria-live="polite"><div class="ordax-boot-screen-card"><span class="ordax-boot-mark" aria-hidden="true"></span><strong class="ordax-boot-wordmark">OrdaX</strong><span class="ordax-boot-spinner" aria-hidden="true"></span><span class="ordax-boot-status" data-ordax-boot-status>OrdaX</span><span class="ordax-boot-progress" aria-hidden="true"></span></div></div><div id="ordax-root" data-meridian></div></body></html>');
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

    window.__ordaxCompositionErrors = [];
    window.addEventListener('error', (event) => {
      if (window.__ordaxCompositionErrors.length < 10) {
        window.__ordaxCompositionErrors.push(String((event && event.message) || 'error'));
      }
    });
    window.addEventListener('unhandledrejection', (event) => {
      if (window.__ordaxCompositionErrors.length < 10) {
        const reason = event && event.reason;
        window.__ordaxCompositionErrors.push('unhandledrejection: ' + String(reason && reason.message ? reason.message : reason));
      }
    });

    await import(urls[${JSON.stringify('system/composition/native/main.mjs')}]);
    const bootEl = document.getElementById('ordax-boot-screen');
    const root = document.querySelector('#ordax-root');
    const deadline = Date.now() + 30000;
    while (Date.now() < deadline && bootEl.dataset.state === 'loading') {
      await new Promise((resolve) => setTimeout(resolve, 100));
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
    result.firstRunMounted = Boolean(root.querySelector('.ordax-first-run'));
    result.noUncaughtErrors = window.__ordaxCompositionErrors.length === 0;

    const required = [
      'compositionSettled', 'compositionDidNotFail', 'bootScreenReady',
      'shellMounted', 'shellVisible', 'spaceSwitcherMounted',
      'sidebarAccountMounted', 'notificationTrayMounted',
      'notificationPanelMounted', 'updateControlsMounted',
      'powerSlotPresent', 'homeStatusMounted', 'homePanelMounted',
      'homeSpaceCardMounted', 'firstRunMounted', 'noUncaughtErrors',
    ];
    result.diagnostics = {
      bootState: bootEl.dataset.state,
      errorName: bootEl.dataset.errorName || null,
      errorSource: bootEl.dataset.errorSource || null,
      capturedErrors: window.__ordaxCompositionErrors.slice(0, 5),
      powerTogglePresent: Boolean(root.querySelector('[data-power-toggle]')),
      homeContinuationPresent: Boolean(root.querySelector('[data-home-continuation]')),
      homePendingPresent: Boolean(root.querySelector('[data-home-pending]')),
    };

    window.dispatchEvent(new Event('pagehide'));
    result.disposeWithoutError = root.querySelector('[data-workspace]') === null
      && root.children.length === 0
      && window.__ordaxCompositionErrors.length === 0;
    required.push('disposeWithoutError');
    result.requiredAssertions = Object.fromEntries(required.map((name) => [name, Boolean(result[name])]));
    result.allCoreAssertions = Object.values(result.requiredAssertions).every(Boolean);
    result.assertionCount = required.length;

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
  for (const viewport of [{width:1280,height:800},{width:390,height:844}]) {
    await runBrowser(async client => {
      await client.send('Emulation.setDeviceMetricsOverride', {...viewport,deviceScaleFactor:1,mobile:false});
      const result = await evaluateProof(client, buildProofExpression(modules, styles, assetUrls), 'Native composition');
      console.log('NATIVE_COMPOSITION_ASSERTIONS=' + result.assertionCount);
    });
    console.log('NATIVE_COMPOSITION_VIEWPORT=PASS ' + viewport.width + 'x' + viewport.height);
  }
  console.log('NATIVE_COMPOSITION_PROOF=PASS');
} catch (error) { console.error(error); process.exitCode = 1; }