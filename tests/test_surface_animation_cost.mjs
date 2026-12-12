import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

// Animation-cost sweep: transitions/keyframes in the Surface sheets must stay
// on compositor properties (transform/opacity) or cheap paint (color), never
// animate layout, and never use `transition: all`. Layout transitions that
// remain are declared below with the reason each one is not a defect.
const root = fileURLToPath(new URL("..", import.meta.url));
const LAYOUT_PROPS = new Set([
  "width", "height", "min-width", "min-height", "max-width", "max-height",
  "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
  "margin-inline", "margin-block", "padding", "padding-top", "padding-right",
  "padding-bottom", "padding-left", "padding-inline", "padding-block",
  "top", "right", "bottom", "left", "inset", "inset-inline", "inset-block",
  "font-size", "line-height", "gap", "flex", "flex-basis",
]);
const COMPOSITOR_PROPS = new Set([
  "transform", "opacity", "rotate", "scale", "translate",
]);
// Declared layout transitions: selector -> reason it stays.
const LAYOUT_ALLOWLIST = new Map([
  // Legacy account-portal sidebar in the orphan workspace sheet: no mounted
  // component (dead-assets sweep), and the collapse reflow is the design if
  // it is ever revived.
  [".desktop-sidebar", "legacy account portal, no mounted component"],
  [".account-main", "legacy account portal, no mounted component"],
  // 5px progress bar: layout cost is the bar itself, and scaleX would squash
  // the gradient the width animation stretches.
  [".oi-progress b", "tiny progress bar, gradient fidelity"],
  // Document zoom: transform scale() does not resize the scroll area, so
  // marginRight/marginBottom compensate it inline. Animating margin keeps
  // the scroll box and the flex centering in sync with the visual scale;
  // snapping margin while transform animates would jump the sheet sideways.
  // One sheet, discrete zoom step, 200ms.
  [".oi-doc-sheet", "margin compensates zoom scale for scroll area/centering"],
]);

function cssFiles(dir) {
  const out = [];
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) out.push(...cssFiles(path));
    else if (entry.endsWith(".css")) out.push(path);
  }
  return out;
}

function sheets() {
  return [
    ...cssFiles(join(root, "system/surface/ui")),
    ...cssFiles(join(root, "system/surface/workspace")),
  ].sort().map((path) => ({
    file: relative(root, path),
    css: readFileSync(path, "utf8").replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, " ")),
  }));
}

function selectorBefore(css, index) {
  const open = css.lastIndexOf("{", index);
  if (open < 0) return "?";
  const prev = Math.max(css.lastIndexOf("}", open), css.lastIndexOf(";", open));
  return css.slice(prev + 1, open).trim().replace(/\s+/g, " ");
}

function transitionProps(value) {
  // Split on top-level commas (cubic-bezier/var contain commas in parens).
  const parts = [];
  let depth = 0, current = "";
  for (const ch of value) {
    if (ch === "(") depth++;
    if (ch === ")") depth--;
    if (ch === "," && depth === 0) { parts.push(current); current = ""; }
    else current += ch;
  }
  parts.push(current);
  return parts.map((part) => part.trim().split(/\s+/)[0]).filter(Boolean);
}

test("no transition animates layout or uses `all` outside the declared allowlist", () => {
  const offenders = [];
  for (const { file, css } of sheets()) {
    for (const match of css.matchAll(/(?<![-\w])transition\s*:\s*([^;{}]+)/g)) {
      const value = match[1].trim();
      if (/^none\b/.test(value)) continue;
      const selector = selectorBefore(css, match.index);
      for (const prop of transitionProps(value)) {
        if (prop === "all") offenders.push(`${file} [${selector}] transition: all`);
        else if (LAYOUT_PROPS.has(prop) && !LAYOUT_ALLOWLIST.has(selector)) {
          offenders.push(`${file} [${selector}] transition animates layout: ${prop}`);
        }
      }
    }
  }
  assert.deepEqual(offenders, []);
});

test("every @keyframes animates only compositor properties", () => {
  const offenders = [];
  for (const { file, css } of sheets()) {
    for (const match of css.matchAll(/@(?:-webkit-)?keyframes\s+([\w-]+)\s*\{/g)) {
      let depth = 1, i = match.index + match[0].length;
      const start = i;
      while (i < css.length && depth > 0) {
        if (css[i] === "{") depth++;
        else if (css[i] === "}") depth--;
        i++;
      }
      const body = css.slice(start, i - 1);
      for (const prop of body.matchAll(/(?<![-\w])([a-z-]+)\s*:/g)) {
        if (!COMPOSITOR_PROPS.has(prop[1])) {
          offenders.push(`${file} @keyframes ${match[1]} animates ${prop[1]}`);
        }
      }
    }
  }
  assert.deepEqual(offenders, []);
});

test("the window shadow is not transitioned (largest surface, every focus change)", () => {
  const offenders = [];
  for (const { file, css } of sheets()) {
    for (const match of css.matchAll(/(?<![-\w])transition\s*:\s*([^;{}]+)/g)) {
      const selector = selectorBefore(css, match.index);
      if (/(^|,)\s*\.ordax-window\s*$/.test(selector) && transitionProps(match[1]).includes("box-shadow")) {
        offenders.push(`${file} [${selector}] transitions box-shadow`);
      }
    }
  }
  assert.deepEqual(offenders, []);
});

test("will-change is never declared permanently", () => {
  const offenders = [];
  for (const { file, css } of sheets()) {
    for (const match of css.matchAll(/(?<![-\w])will-change\s*:\s*([^;{}]+)/g)) {
      offenders.push(`${file} [${selectorBefore(css, match.index)}] will-change: ${match[1].trim()}`);
    }
  }
  assert.deepEqual(offenders, []);
});
