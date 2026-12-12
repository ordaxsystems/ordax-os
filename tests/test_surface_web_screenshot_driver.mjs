import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';

const smoke = await readFile(new URL('../tools/surface-web/browser-smoke.mjs', import.meta.url), 'utf8');
const store = await readFile(new URL('../tools/surface-web/checks/store-shared-browser.mjs', import.meta.url), 'utf8');
const chromium = await readFile(new URL('../tools/browser-proof/chromium.mjs', import.meta.url), 'utf8');

// Every Page.captureScreenshot in the Web proof drivers was sent with no
// timeoutMs, inheriting the CDP per-command default of 30s. A capture is a
// compositor wait for a stable frame, not bounded CPU work: on a loaded
// runner it dies as an unnamed "DevTools command timed out after 30000ms:
// Page.captureScreenshot" and takes the whole proof with it. The CDP
// contract in chromium.mjs is that such long operations pass an explicit
// larger timeoutMs instead of raising the shared default.
test('screenshot sends carry an explicit long timeout in both Web drivers', () => {
  assert.match(chromium, /CDP_COMMAND_TIMEOUT_MS = 30_000/);
  assert.match(smoke, /const SCREENSHOT_TIMEOUT_MS=240_000;/);
  assert.match(store, /const SCREENSHOT_TIMEOUT_MS=240_000;/);
  for (const [name, source] of [['web smoke', smoke], ['store shared', store]]) {
    const sends = source.match(/client\.send\('Page\.captureScreenshot'[^\n]*/g) ?? [];
    assert.ok(sends.length > 0, `${name} still captures screenshots`);
    for (const send of sends) {
      assert.match(send, /\{timeoutMs:SCREENSHOT_TIMEOUT_MS\}/, `${name}: every captureScreenshot send passes the explicit timeout`);
    }
  }
});

// In the Web smoke the capture funnels through one screenshot() helper, so
// no call site can drift back to the bare send: exactly one raw
// captureScreenshot send exists (inside the helper) and every evidence
// capture goes through the helper.
test('web smoke routes every evidence capture through the timed helper', () => {
  const rawSends = smoke.match(/client\.send\('Page\.captureScreenshot'/g) ?? [];
  assert.equal(rawSends.length, 1, 'exactly one raw captureScreenshot send (the screenshot helper)');
  const calls = smoke.match(/await screenshot\(/g) ?? [];
  assert.equal(calls.length, 5, 'all five evidence captures use the helper');
  assert.match(smoke, /captureBeyondViewport:false\}\);?\s*$/m);
});
