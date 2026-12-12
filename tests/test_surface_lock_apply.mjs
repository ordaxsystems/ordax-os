import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

function walk(dir) {
  return readdirSync(new URL(`../${dir}`, import.meta.url), { withFileTypes: true })
    .flatMap((entry) => {
      const path = join(dir, entry.name);
      return entry.isDirectory() ? walk(path) : [path];
    })
    .filter((path) => statSync(new URL(`../${path}`, import.meta.url)).isFile());
}

test("lock shields the whole document, not only the Surface root", () => {
  const lock = read("system/surface/ui/local-session-lock.mjs");
  // First Run, boot and portal content are body siblings of the root.
  assert.match(lock, /for \(const child of documentObject\.body\?\.children \?\? \[\]\) shieldElement\(child\)/);
  assert.match(lock, /element\.inert = true/);
  assert.match(lock, /element\.setAttribute\("aria-hidden", "true"\)/);
  // Siblings mounted after locking are shielded too, and prior state returns.
  assert.match(lock, /new Observer\(\(records\) => \{/);
  assert.match(lock, /for \(const node of record\.addedNodes\) shieldElement\(node\)/);
  assert.match(lock, /element\.inert = previous\.inert/);
  assert.match(lock, /shieldObserver\?\.disconnect\(\)/);
});

test("lock overlay sits above First Run and boot layers", () => {
  const zIndex = (css) => Number(css.match(/z-index:\s*(\d+)/)[1]);
  const lock = zIndex(read("system/surface/ui/local-session-lock.css"));
  const firstRun = zIndex(read("system/surface/ui/first-run.css"));
  const boot = zIndex(read("system/surface/ui/boot-screen.css"));
  assert.ok(lock > firstRun, `lock ${lock} must cover first-run ${firstRun}`);
  assert.ok(lock > boot, `lock ${lock} must cover boot ${boot}`);
});

test("no automatic-lock timeout is promised without an owner", () => {
  const sources = [...walk("system/surface/ui"), ...walk("system/surface/workspace")]
    .filter((path) => /\.(mjs|ts|tsx)$/.test(path))
    .map((path) => [path, read(path)]);
  const promises = sources.filter(([, text]) =>
    /auto-?lock|lockAfter|lockTimeout|idleLock/i.test(text));
  assert.deepEqual(promises.map(([path]) => path), []);
  const catalog = walk("system/services/i18n/catalog")
    .map((path) => read(path)).join("\n");
  assert.doesNotMatch(catalog, /settings\.security\.[^"]*(?:timeout|auto)/i);
});
