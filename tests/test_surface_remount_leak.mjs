// Remount-leak trap: every owner that registers a listener, interval or
// ResizeObserver in the Surface must release it on destroy/dispose, and every
// React effect that acquires a resource must return a cleanup. The runtime
// proof (mount/destroy 20x per owner, counting live listeners, timers,
// observers, subscriptions and nodes) is recorded in the sweep delivery;
// this executable inventory keeps new owners honest.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { resolve, dirname, join, relative } from "node:path";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const surface = join(root, "system/surface");

function sources(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...sources(path));
    else if (/\.(mjs|js|tsx)$/.test(entry.name)) out.push(path);
  }
  return out;
}

const count = (source, pattern) => (source.match(pattern) || []).length;

test("listener, interval and observer registrations are released by their owner", () => {
  const offenders = [];
  for (const file of sources(surface)) {
    const source = readFileSync(file, "utf8");
    const name = relative(root, file);
    const adds = count(source, /addEventListener\(/g);
    const removes = count(source, /removeEventListener\(/g);
    // AbortSignal-scoped listeners are released by abort(), not by removal:
    // both `signal: controller.signal` and the `{ signal }` shorthand.
    const signalScoped = count(source, /signal:\s*[\w.]+\.signal\s*(?=[,}])/g)
      + count(source, /[{,]\s*signal\s*(?=[,}])/g);
    // One-shot listeners release themselves when they fire.
    const onceScoped = count(source, /once:\s*true/g);
    // Listeners on nodes the owner itself creates and discards with its
    // subtree are collected with the node; they cannot outlive a remount.
    // Exact counts: a new registration in these files still trips the trap.
    const localNodeListeners = {
      "system/surface/ui/accessibility-controls.mjs": 1,
      "system/surface/ui/bluetooth-controls.mjs": 2,
      "system/surface/ui/first-run.mjs": 1,
      "system/surface/ui/owner-media-controls.mjs": 2,
      "system/surface/ui/settings-overview-controls.mjs": 3,
    }[name] ?? 0;
    if (adds > removes + signalScoped + onceScoped + localNodeListeners) {
      offenders.push(`${name}: ${adds} addEventListener vs ${removes} removeEventListener`);
    }
    const intervals = count(source, /setInterval\(/g);
    const clears = count(source, /clearInterval\(/g);
    if (intervals > clears) {
      offenders.push(`${name}: ${intervals} setInterval vs ${clears} clearInterval`);
    }
    const observers = count(source, /new (?:[\w.]+\.)?ResizeObserver\(/g);
    const disconnects = count(source, /\.disconnect\(/g);
    if (observers > disconnects) {
      offenders.push(`${name}: ${observers} ResizeObserver vs ${disconnects} disconnect`);
    }
  }
  assert.deepEqual(offenders, []);
});

test("React effects that acquire a resource return a cleanup", () => {
  const offenders = [];
  for (const file of sources(join(surface, "workspace")).filter((f) => f.endsWith(".tsx"))) {
    const source = readFileSync(file, "utf8");
    let index = 0;
    while ((index = source.indexOf("useEffect(", index)) >= 0) {
      let depth = 0;
      let end = index + "useEffect".length;
      for (; end < source.length; end += 1) {
        if (source[end] === "(") depth += 1;
        else if (source[end] === ")") {
          depth -= 1;
          if (depth === 0) break;
        }
      }
      const body = source.slice(index, end + 1);
      index = end + 1;
      const acquires = /addEventListener|setInterval|setTimeout|ResizeObserver|subscribe\(|requestAnimationFrame/.test(body);
      if (!acquires) continue;
      const cleans = /return\s*\(\)\s*=>|return\s+\w|removeEventListener|clearInterval|clearTimeout|disconnect|unsubscribe|abort|cancelAnimationFrame/.test(body);
      if (!cleans) offenders.push(`${relative(root, file)}: effect acquires without cleanup`);
    }
  }
  assert.deepEqual(offenders, []);
});
