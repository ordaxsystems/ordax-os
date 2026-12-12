import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { attachTextareaGrow, growTextarea } from "../system/surface/ui/textarea-grow.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFile(resolve(ROOT, path), "utf8");

// 1. The growth owner sizes to content (border included) and follows input.
{
  const listeners = new Map();
  const el = {
    style: {},
    scrollHeight: 200,
    offsetHeight: 98,
    clientHeight: 96,
    addEventListener: (type, fn) => listeners.set(type, fn),
    removeEventListener: (type) => listeners.delete(type),
  };
  const detach = attachTextareaGrow(el);
  assert.equal(el.style.height, "202px");
  el.scrollHeight = 60;
  listeners.get("input")();
  assert.equal(el.style.height, "62px");
  detach();
  assert.equal(listeners.has("input"), false);
  assert.throws(() => growTextarea(null), TypeError);
}

// 2. Memory create/edit textareas grow and are capped by their stylesheet.
{
  const controls = await read("system/surface/ui/memory-review-controls.mjs");
  assert.equal((controls.match(/attachTextareaGrow\(/g) ?? []).length, 2);
  const css = await read("system/surface/ui/account.css");
  for (const sel of [".ordax-memory-review-create textarea", ".ordax-memory-review-content-label textarea"]) {
    const blocks = [...css.matchAll(new RegExp(sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + " \\{([^}]*)\\}", "g"))].map((m) => m[1]);
    const joined = blocks.join("\n");
    assert.match(joined, /max-height: min\(320px, 50dvh\)/, sel);
    assert.match(joined, /overflow-y: auto/, sel);
    assert.match(joined, /overscroll-behavior: contain/, sel);
  }
}

// 3. The Intelligence composer grows to its declared max-height, then scrolls.
{
  const surface = await read("system/surface/workspace/components/intelligence/surface.tsx");
  assert.match(surface, /el\.style\.height = 'auto'; el\.style\.height = `\$\{el\.scrollHeight\}px`/);
  assert.match(surface, /\}, \[state\.draft\]\);/);
  const css = await read("system/surface/workspace/styles.css");
  const composer = css.match(/\.oi-composer textarea\{resize:none[^}]*\}/)?.[0] ?? "";
  assert.match(composer, /max-height:120px/);
  assert.match(composer, /overflow-y:auto/);
  assert.match(composer, /overscroll-behavior:contain/);
}

// 4. Journey fields are capped too, and the rule is documented.
{
  const css = await read("system/surface/ui/journeys/styles.css");
  assert.match(css, /\.md-journey-field textarea\{resize:vertical;max-height:min\(320px,50dvh\);overflow-y:auto;overscroll-behavior:contain\}/);
  const readme = await read("system/surface/README.md");
  assert.match(readme, /## Textarea rule/);
}

console.log("SURFACE_TEXTAREA=PASS");
