import test from 'node:test';
import assert from 'node:assert/strict';
import { execSync } from 'node:child_process';
import { readFileSync, existsSync, statSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { basename, dirname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';

// Dead-asset trap (dead-assets sweep, 2026-12-11): every static asset owned
// by the Surface (system/surface/ui + system/surface/workspace) must be
// reachable from a production reference — a composition entry, Surface code,
// or the site build/preview scripts — or be declared below with the reason it
// stays. A declared orphan that gains a loader must leave the list, so the
// declaration cannot go stale. References from tests/docs alone do not count
// as production use. Identical copies in site/public are deployment copies
// for the standalone public bundle and are out of scope here.
const root = fileURLToPath(new URL('..', import.meta.url));
process.chdir(root);

const DECLARED_ORPHANS = new Map([
  [
    'system/surface/workspace/styles.css',
    'Unwired sheet: no composition loads it. It carries the unmounted web/ ' +
      'shell, Intelligence .oi-* results and account-portal legacy rules, ' +
      'plus a second raw palette; loading it whole would create a second ' +
      'palette owner next to components/central/styles.css. Removal waits ' +
      'for the Intelligence route wiring to give .oi-* a loaded owner.',
  ],
]);

const ASSET_EXT = /\.(jpg|jpeg|png|svg|woff2|woff|ttf|otf|css|html|json|ico|webp|gif|avif)$/i;
const BINARY_EXT = /\.(jpg|jpeg|png|woff2|woff|ttf|otf|ico|webp|gif|avif|pdf|zip|gz|bin)$/i;
const tracked = execSync('git ls-files', { encoding: 'utf8' }).trim().split('\n');
const scope = tracked.filter(
  (f) => f.startsWith('system/surface/ui/') || f.startsWith('system/surface/workspace/'),
);
const assets = scope.filter((f) => ASSET_EXT.test(f));

// Production reference sources: everything except tests, docs and CI.
const isProduction = (f) =>
  !f.startsWith('tests/') && !f.includes('/tests/') && !f.endsWith('.test.cjs') &&
  !f.startsWith('docs/') && !f.startsWith('.github/');

const texts = new Map();
for (const f of tracked) {
  if (BINARY_EXT.test(f) || !isProduction(f)) continue;
  try {
    if (statSync(f).size > 3_000_000) continue;
    texts.set(f, readFileSync(f, 'utf8'));
  } catch { /* unreadable tracked path: not a reference source */ }
}

function resolveRef(from, ref) {
  const candidates = [];
  if (ref.startsWith('@/')) candidates.push(`system/surface/workspace/${ref.slice(2)}`);
  if (ref.startsWith('@ordax-brand/')) candidates.push(`system/surface/ui/brand/${ref.slice(13)}`);
  if (ref.startsWith('/')) candidates.push(ref.slice(1));
  candidates.push(normalize(join(dirname(from), ref)));
  const i = ref.indexOf('system/');
  if (i >= 0) candidates.push(ref.slice(i));
  return candidates.find((c) => existsSync(c)) || null;
}

const REF_RE = /['"(\s]([^'"()\s]+?\.(?:jpg|jpeg|png|svg|woff2|woff|ttf|css|html|ico|webp|gif|avif))(?:[?#][^'"()\s]*)?['")\s]/gi;
const inbound = new Map(assets.map((a) => [a, new Set()]));
const missing = [];
for (const [f, t] of texts) {
  for (const m of t.matchAll(REF_RE)) {
    const ref = m[1];
    if (/^(https?:|data:)/.test(ref)) continue;
    const resolved = resolveRef(f, ref);
    if (resolved && inbound.has(resolved)) inbound.get(resolved).add(f);
    else if (!resolved && scope.includes(f) && ref.includes('/')) missing.push(`${f} -> ${ref}`);
  }
}

test('every Surface asset has a production reference or a declared orphan reason', () => {
  assert.ok(assets.length >= 40, `asset inventory looks truncated: ${assets.length}`);
  const undeclared = assets.filter(
    (a) => inbound.get(a).size === 0 && !DECLARED_ORPHANS.has(a),
  );
  assert.deepEqual(
    undeclared,
    [],
    'Surface assets with no production reference (remove them or declare why they stay):\n' +
      undeclared.map((a) => `${a} (${statSync(a).size} bytes, basename ${basename(a)})`).join('\n'),
  );
});

test('declared orphan assets are still unwired, so the declaration cannot go stale', () => {
  for (const [asset, reason] of DECLARED_ORPHANS) {
    assert.ok(existsSync(asset), `declared orphan no longer exists, drop the declaration: ${asset}`);
    assert.ok(reason.length > 40, `declared orphan needs a real reason: ${asset}`);
    assert.deepEqual(
      [...inbound.get(asset)],
      [],
      `${asset} gained a production loader; remove it from DECLARED_ORPHANS`,
    );
  }
});

test('no two Surface assets carry identical content', () => {
  const byHash = new Map();
  for (const a of assets) {
    const hash = createHash('sha256').update(readFileSync(a)).digest('hex');
    assert.ok(!byHash.has(hash), `duplicate asset content: ${byHash.get(hash)} == ${a}`);
    byHash.set(hash, a);
  }
});

test('asset references from Surface code resolve to real files', () => {
  assert.deepEqual(missing, [], `unresolved asset references:\n${missing.join('\n')}`);
});
