import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';

const smoke = await readFile(new URL('../tools/surface-native/native-composition-browser-smoke.mjs', import.meta.url), 'utf8');
const chromium = await readFile(new URL('../tools/browser-proof/chromium.mjs', import.meta.url), 'utf8');

// The composition proof is one monolithic awaitPromise Runtime.evaluate
// whose in-page settle poll alone may run up to 30s — exactly the CDP
// per-command default. The CDP contract in chromium.mjs is that such long
// scenarios pass an explicit larger timeoutMs instead of dying on the 30s
// default as an unnamed generic timeout at the boundary.
test('composition smoke passes an explicit long timeout to its proof evaluate', () => {
  assert.match(chromium, /CDP_COMMAND_TIMEOUT_MS = 30_000/);
  assert.match(smoke, /const COMPOSITION_PROOF_TIMEOUT_MS = 240_000;/);
  assert.match(smoke, /\{timeoutMs: COMPOSITION_PROOF_TIMEOUT_MS\}/);
});

// runBrowser connects as soon as the DevTools HTTP endpoint answers, which
// can precede the about:blank document reaching "complete". The driver
// defines waitForPageReady for exactly this; it must actually be awaited
// before the proof evaluate, not left as dead code.
test('composition smoke waits for the blank document before evaluating the proof', () => {
  const readyAt = smoke.indexOf('await waitForPageReady(client);');
  const proofAt = smoke.indexOf('await evaluateProof(client, buildProofExpression');
  assert.notEqual(readyAt, -1, 'waitForPageReady is never awaited');
  assert.notEqual(proofAt, -1, 'proof evaluate call not found');
  assert.ok(readyAt < proofAt, 'page-ready wait must precede the proof evaluate');
});
