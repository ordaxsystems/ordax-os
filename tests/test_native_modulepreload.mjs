import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, relative, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../system");
const PAGE = resolve(ROOT, "composition/native/index.html");

function staticImports(file) {
  const source = readFileSync(file, "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  return [...source.matchAll(/^\s*(?:import|export)\s[^;]*?from\s*["'](\.[^"']+)["']|^\s*import\s*["'](\.[^"']+)["']/gm)]
    .map((match) => resolve(dirname(file), match[1] ?? match[2]));
}

test("every preloaded module exists and belongs to the page's static graph", () => {
  const html = readFileSync(PAGE, "utf8");
  const links = [...html.matchAll(/rel="modulepreload" href="([^"]+)"/g)]
    .map((match) => resolve(dirname(PAGE), match[1]));
  assert.ok(links.length > 100);
  assert.equal(new Set(links).size, links.length, "no module is listed twice");
  const reachable = new Set();
  const visit = (file) => {
    if (reachable.has(file) || !existsSync(file)) return;
    reachable.add(file);
    staticImports(file).forEach(visit);
  };
  for (const match of html.matchAll(/<script[^>]*type="module"[^>]*src="([^"?]+)/g)) {
    visit(resolve(dirname(PAGE), match[1]));
  }
  // A stale entry downloads a file the page never runs, or logs a 404.
  const stale = links.filter((file) => !reachable.has(file)).map((file) => relative(ROOT, file));
  assert.deepEqual(stale, []);
});
