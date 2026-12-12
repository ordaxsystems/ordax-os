import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => readFileSync(path.join(root, rel), "utf8");

function surfaceFiles(dir = "system/surface") {
  const out = [];
  for (const entry of readdirSync(path.join(root, dir), { withFileTypes: true })) {
    const rel = `${dir}/${entry.name}`;
    if (entry.isDirectory()) out.push(...surfaceFiles(rel));
    else if (/\.(mjs|js|ts|tsx|css)$/.test(entry.name)) out.push(rel);
  }
  return out;
}

test("every owner sheet carries the range slider policy", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /input\[type="range"\] \{[^}]*accent-color: var\(--ordax-accent\)/);
  assert.match(tokens, /input\[type="range"\] \{[^}]*min-height: 1\.5rem/);
  assert.match(tokens, /input\[type="range"\]:disabled \{[^}]*cursor: not-allowed/);
  assert.match(tokens, /input\[type="range"\]:focus-visible \{[^}]*outline: 2px solid var\(--ordax-focus\)/);
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\] input\[type="range"\]\{[^}]*accent-color:var\(--md-accent\)[^}]*min-height:1\.5rem[^}]*cursor:pointer\}/);
  assert.match(meridian, /\[data-meridian\] input\[type="range"\]:disabled\{cursor:not-allowed\}/);
  assert.match(meridian, /\[data-meridian\] input\[type="range"\]:focus-visible\{outline:2px solid var\(--md-focus\)/);
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /input\[type="range"\]\{accent-color:var\(--md-accent\);min-height:1\.5rem;cursor:pointer\}/);
  assert.match(store, /input\[type="range"\]:disabled\{cursor:not-allowed\}/);
});

test("inventory: the only mounted range input is the audio volume slider", () => {
  const creators = surfaceFiles().filter((rel) => !rel.endsWith(".css") &&
    /\.type = "range"|type="range"|type='range'/.test(read(rel)));
  assert.deepEqual(creators, ["system/surface/ui/audio-output-controls.mjs"]);
});

test("volume slider pins a stable name and announces percent values", () => {
  const src = read("system/surface/ui/audio-output-controls.mjs");
  assert.match(src, /volumeInput\.setAttribute\("aria-label", translate\("settings\.audio\.host\.volume"\)\)/);
  // initial, render (host readback) and live input all keep valuetext in sync
  assert.equal((src.match(/setAttribute\("aria-valuetext"/g) ?? []).length, 3);
  // Integrated formatter localizes the percent (e.g. fr-FR "62 %").
  assert.match(src, /aria-valuetext", formatVolume\(0\)\)/);
  assert.match(src, /aria-valuetext", formatVolume\(shownVolume\)\)/);
  assert.match(src, /aria-valuetext", formatVolume\(value\)\)/);
});

test("README declares the range slider rule", () => {
  assert.match(read("system/surface/README.md"), /## Range slider rule/);
});
