import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const read = (path) => readFile(new URL("../" + path, import.meta.url), "utf8");
const results = await read("system/surface/workspace/components/intelligence/results.tsx");
const gallery = results.slice(results.indexOf("function Gallery"), results.indexOf("const days"));

test("gallery announces the current item and its position once", () => {
  assert.match(gallery, /className="sr-only" role="status">\{photos\[i\]!\.alt\} — \{i \+ 1\}\/\{photos\.length\}/);
  assert.equal((gallery.match(/role="status"/g) || []).length, 1);
  assert.match(gallery, /oi-caption" aria-hidden="true">\{photos\[i\]!\.alt\} · \{i \+ 1\}\/\{photos\.length\}/);
});

test("every gallery label carries its position and current is never false", () => {
  assert.match(gallery, /aria-label=\{`Ver \$\{p\.alt\} \(\$\{k \+ 1\}\/\$\{photos\.length\}\)`\}/);
  assert.match(gallery, /aria-label=\{`Ampliar \$\{p\.alt\} \(\$\{k \+ 1\}\/\$\{photos\.length\}\)`\}/);
  assert.match(gallery, /aria-label=\{`\$\{photos\[zoom\]!\.alt\} \(\$\{zoom \+ 1\}\/\$\{photos\.length\}\)`\}/);
  assert.ok(!gallery.includes("aria-current={k === i}"), "aria-current=false must not render");
  assert.equal((gallery.match(/aria-current=\{k === i \? true : undefined\}/g) || []).length, 2);
});

test("arrow keys move through the gallery, mirrored in RTL, never under the lightbox", () => {
  assert.match(gallery, /aria-roledescription="carrossel"/);
  assert.match(gallery, /if \(zoom !== null \|\| e\.altKey \|\| e\.ctrlKey \|\| e\.metaKey\) return;/);
  assert.match(gallery, /e\.key === 'ArrowRight'.*go\(rtl \? -1 : 1\)/s);
  assert.match(gallery, /e\.key === 'ArrowLeft'.*go\(rtl \? 1 : -1\)/s);
  assert.match(gallery, /e\.key === 'Home'.*setI\(0\)/s);
  assert.match(gallery, /e\.key === 'End'.*setI\(photos\.length - 1\)/s);
});

test("the unmounted web carousel stays declared, not silently shipped", async () => {
  const shell = await read("system/surface/workspace/components/web/shell.tsx");
  assert.match(shell, /web-carousel-controls/);
  const readme = await read("system/surface/README.md");
  assert.match(readme, /## Carousel and gallery rule/);
  assert.match(readme, /compact-window carousel in `components\/web\/` is not mounted/);
});
