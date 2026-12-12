#!/usr/bin/env node
import {readFile} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {dirname,isAbsolute,join,normalize,relative,resolve,sep} from 'node:path';
import {pathToFileURL} from 'node:url';
import {nativeStylesheetPaths} from '../browser-proof/native-stylesheets.mjs';
import {runBrowser, sleep} from '../browser-proof/chromium.mjs';
export const ROOT_MODULES = ['tools/surface-native/browser-smoke-proof.mjs', 'system/surface/ui/surface.mjs', 'system/surface/ui/settings-overview-controls.mjs', 'system/surface/ui/system-overview-controls.mjs', 'system/surface/ui/notification-center-controls.mjs', 'system/surface/ui/system-tray-quick-panels.mjs', 'system/surface/ui/home-continuation.mjs', 'system/services/notifications/runtime.mjs', 'system/services/apps/activation.mjs', 'system/apps/runtime-catalog.mjs', 'system/apps/external-app-definition.mjs'];
const STATIC_IMPORT_RE = /\b(?:import|export)\s+(?:[^;]*?\s+from\s*)?["']([^"']+)["']/g;
const DYNAMIC_IMPORT_RE = /\bimport\(\s*["']([^"']+)["']\s*\)/g;
const ASSET_HREF_RE = /\bnew\s+URL\(\s*["']([^"']+)["']\s*,\s*import\.meta\.url\s*\)\.href/g;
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
  // Derived from system/composition/native/index.html (eager + deferred
  // preload sheets, in order): a hardcoded copy drifted to 16 of the 30
  // sheets the composition actually loads, so the proof exercised a
  // cascade the product never ships.
  const cssFiles = await nativeStylesheetPaths(bundleDir);
  return (await Promise.all(cssFiles.map(async (path) => {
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

    const { runBrowserSmokeProof } = await import(urls['tools/surface-native/browser-smoke-proof.mjs']);
    const result = await runBrowserSmokeProof(urls);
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

// The shell scenario is one monolithic awaitPromise evaluate with 100+
// assertions per viewport. The CDP client's documented contract is that
// such long scenarios pass an explicit larger timeoutMs instead of dying
// on the 30s per-command default as an unnamed generic timeout (the
// first-run smoke passes 240_000 the same way).
const SHELL_PROOF_TIMEOUT_MS = 240_000;

async function evaluateProof(client, expression, label) {
  const evaluation = await client.send('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
    userGesture: true,
  }, {timeoutMs: SHELL_PROOF_TIMEOUT_MS});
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


async function main() {
bundleDirGlobal = resolve('.');
const modules = await collectModules(bundleDirGlobal);
const assetUrls = await loadComponentAssetUrls(bundleDirGlobal);
const styles = await loadStyles(bundleDirGlobal);
try {
  for (const viewport of [{width:1280,height:800},{width:390,height:844},{width:320,height:568},{width:844,height:390}]) {
    await runBrowser(async client => {
      await client.send('Emulation.setDeviceMetricsOverride', {...viewport,deviceScaleFactor:1,mobile:false});
      // runBrowser connects as soon as the DevTools HTTP endpoint answers,
      // which can precede the about:blank document reaching "complete".
      // Wait for the document before evaluating the proof into it.
      await waitForPageReady(client);
      await evaluateProof(client, buildProofExpression(modules, styles, assetUrls), 'Native shared shell');
    });
    console.log('NATIVE_SHARED_SHELL_VIEWPORT=PASS ' + viewport.width + 'x' + viewport.height);
  }
  console.log('NATIVE_SHARED_SHELL_PROOF=PASS');
} catch (error) { console.error(error); process.exitCode = 1; }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  await main();
}
