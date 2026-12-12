import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

function surfaceFiles(dir) {
  return readdirSync(join(root, dir)).flatMap((name) => {
    const path = join(dir, name);
    return statSync(join(root, path)).isDirectory()
      ? surfaceFiles(path)
      : /\.(mjs|js|tsx|ts|jsx)$/.test(name) ? [path] : [];
  });
}

test("inventory: one mounted range, no number input, one discrete zoom stepper", () => {
  const files = [...surfaceFiles("system/surface/ui"), ...surfaceFiles("system/surface/workspace")];
  const text = files.map((path) => read(path)).join("\n");
  assert.equal((text.match(/\.type = "range"/g) ?? []).length, 1);
  assert.equal((text.match(/type\s*=\s*["']number["']/g) ?? []).length, 0);
  assert.equal((text.match(/aria-label=\{t\('web\.aura\.document\.zoom(?:Out|In)'\)\}/g) ?? []).length, 2);
});

test("zoom stepper names group, bounds and step in constants", () => {
  const source = read("system/surface/workspace/components/intelligence/results.tsx");
  assert.match(source, /const ZOOM_MIN = 50;/);
  assert.match(source, /const ZOOM_MAX = 200;/);
  assert.match(source, /const ZOOM_STEP = 25;/);
  assert.match(source, /role="group" aria-label=\{t\('web\.aura\.document\.zoom\.aria'\)\}/);
  assert.doesNotMatch(source, /Math\.max\(50, z - 25\)|Math\.min\(200, z \+ 25\)/);
});

test("zoom value is a live output the buttons describe", () => {
  const source = read("system/surface/workspace/components/intelligence/results.tsx");
  assert.match(source, /<output id=\{zoomValueId\} aria-live="polite" aria-label=\{t\('web\.aura\.document\.zoomValue', \{ zoom: zoomText \}\)\}>/);
  assert.equal((source.match(/aria-describedby=\{zoomValueId\}/g) ?? []).length, 2);
});

test("zoom limit is aria-disabled with the limit named, never silent or focus-dropping", () => {
  const source = read("system/surface/workspace/components/intelligence/results.tsx");
  assert.match(source, /aria-disabled=\{atZoomMin\} title=\{atZoomMin \? t\('web\.aura\.document\.zoomMin'/);
  assert.match(source, /aria-disabled=\{atZoomMax\} title=\{atZoomMax \? t\('web\.aura\.document\.zoomMax'/);
  assert.match(source, /if \(!atZoomMin\) setZoom/);
  assert.match(source, /if \(!atZoomMax\) setZoom/);
  assert.match(read("system/surface/README.md"), /## Number step rule/);
});
