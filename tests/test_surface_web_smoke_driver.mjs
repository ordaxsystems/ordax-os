import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';

const smoke = await readFile(new URL('../tools/surface-web/browser-smoke.mjs', import.meta.url), 'utf8');
const chromium = await readFile(new URL('../tools/browser-proof/chromium.mjs', import.meta.url), 'utf8');

// Every Web proof step funnels through the driver's single evaluate(),
// which sends Runtime.evaluate with awaitPromise and no timeoutMs — so it
// inherits the CDP per-command default of 30s. But ready() uses that same
// funnel to await document.fonts.ready and the decode() of every visible
// image: resource-completion waits, not bounded CPU work. On a loaded
// runner they can exceed 30s and the whole smoke dies as an unnamed
// "DevTools command timed out after 30000ms: Runtime.evaluate", naming
// neither the step nor the viewport. The CDP contract in chromium.mjs is
// that such long scenarios pass an explicit larger timeoutMs (the
// first-run smoke passes 240_000) instead of raising the shared default.
test('web smoke passes an explicit long timeout to its evaluate funnel', () => {
  assert.match(chromium, /CDP_COMMAND_TIMEOUT_MS = 30_000/);
  assert.match(smoke, /const EVALUATE_TIMEOUT_MS=240_000;/);
  assert.match(smoke, /\{timeoutMs:EVALUATE_TIMEOUT_MS\}/);
});

// The fix only covers the proof if evaluate() stays the single
// Runtime.evaluate site: ready()'s long resource waits (fonts.ready and
// per-image decode) must flow through it, with no bypass send elsewhere.
test('web smoke routes every Runtime.evaluate through the timed funnel', () => {
  const sends = smoke.match(/client\.send\('Runtime\.evaluate'/g) ?? [];
  assert.equal(sends.length, 1, 'exactly one Runtime.evaluate send site (the evaluate helper)');
  assert.match(smoke, /document\.fonts\.ready\.then/);
  assert.match(smoke, /img=>img\.decode\(\)/);
});
