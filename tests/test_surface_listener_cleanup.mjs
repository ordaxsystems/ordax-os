import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { resolve, dirname, relative } from "node:path";

// Listener/interval leak sweep trap: every Surface module that registers on
// an external owner (port subscribe, DOM listener, interval, observer) must
// also carry the matching cleanup in the same module, so a future mount
// cannot silently leak across destroy/remount. Listeners on nodes the module
// itself removes are still paired explicitly in this codebase; keep it so.
const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const scanRoots = ["system/surface/ui", "system/surface/workspace"];
const extensions = new Set([".mjs", ".js", ".ts", ".tsx"]);

// Documented non-owners: registration is a passthrough or one-shot, the
// caller/lifecycle owns the release.
const exceptions = new Map([
  // subscribe() forwards to the source port; the returned unsubscribe is
  // owned by whoever subscribes through this adapter.
  ["system/surface/workspace/components/store/catalog-context.tsx", ["subscribe"]],
  // { once: true } abort listener removes itself when it fires.
  ["system/surface/workspace/lib/intelligence/abortable.mjs", ["addEventListener"]],
]);

function* walk(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = resolve(dir, entry.name);
    if (entry.isDirectory()) yield* walk(path);
    else if (extensions.has(entry.name.slice(entry.name.lastIndexOf(".")))) yield path;
  }
}

const rules = [
  {
    kind: "subscribe",
    registers: /\.subscribe\s*\(/,
    cleans: /unsubscribe|subscriptions|stops\.forEach|release\(\)/,
    cleanup: "an unsubscribe/release call",
  },
  {
    kind: "addEventListener",
    registers: /\.addEventListener\s*\(/,
    cleans: /removeEventListener|AbortController/,
    cleanup: "removeEventListener or an AbortController signal",
  },
  {
    kind: "setInterval",
    registers: /\bsetInterval\s*\(/,
    cleans: /clearInterval/,
    cleanup: "clearInterval",
  },
  {
    kind: "Observer",
    registers: /\b(?:ResizeObserver|MutationObserver|IntersectionObserver)\b/,
    cleans: /\.disconnect\s*\(/,
    cleanup: "observer.disconnect()",
  },
];

test("every Surface listener/interval registration has matching cleanup in its module", () => {
  const violations = [];
  let scanned = 0;
  for (const scanRoot of scanRoots) {
    for (const path of walk(resolve(root, scanRoot))) {
      scanned += 1;
      const rel = relative(root, path);
      const source = readFileSync(path, "utf8");
      for (const rule of rules) {
        if (exceptions.get(rel)?.includes(rule.kind)) continue;
        if (rule.registers.test(source) && !rule.cleans.test(source)) {
          violations.push(`${rel}: registers ${rule.kind} without ${rule.cleanup}`);
        }
      }
    }
  }
  assert.ok(scanned > 100, `expected a real Surface inventory, scanned ${scanned}`);
  assert.deepEqual(violations, []);
});
