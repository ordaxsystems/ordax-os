import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

function cssFiles(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...cssFiles(path));
    else if (entry.name.endsWith(".css")) out.push(path);
  }
  return out;
}

// Minimal rule scanner: tracks @media/@container/@supports context so an
// !important can be classified by where it lives, not just that it exists.
function importantDeclarations(file) {
  const css = readFileSync(file, "utf8").replace(/\/\*[\s\S]*?\*\//g, " ");
  const found = [];
  const stack = [];
  let i = 0;
  while (i < css.length) {
    let j = i;
    let parens = 0;
    let quote = null;
    while (j < css.length) {
      const c = css[j];
      if (quote) { if (c === quote && css[j - 1] !== "\\") quote = null; }
      else if (c === '"' || c === "'") quote = c;
      else if (c === "(") parens++;
      else if (c === ")") parens--;
      else if (parens === 0 && (c === "{" || c === "}" || c === ";")) break;
      j++;
    }
    const prelude = css.slice(i, j).trim().replace(/\s+/g, " ");
    const term = css[j];
    if (term === ";" || term === undefined) { i = j + 1; continue; }
    if (term === "}") { stack.pop(); i = j + 1; continue; }
    if (/^@(media|supports|layer|container|scope)\b/.test(prelude)) {
      stack.push(prelude);
      i = j + 1;
      continue;
    }
    let k = j + 1;
    let depth = 1;
    quote = null;
    while (k < css.length && depth > 0) {
      const c = css[k];
      if (quote) { if (c === quote && css[k - 1] !== "\\") quote = null; }
      else if (c === '"' || c === "'") quote = c;
      else if (c === "{") depth++;
      else if (c === "}") depth--;
      k++;
    }
    const body = css.slice(j + 1, k - 1);
    for (const match of body.matchAll(/([a-zA-Z-]+|--[\w-]+)\s*:\s*([^;{}]*?)!important/g)) {
      found.push({
        file: relative(root, file),
        context: stack.join(" > "),
        selector: prelude,
        prop: match[1].toLowerCase(),
        value: match[2].trim(),
      });
    }
    i = k;
  }
  return found;
}

function allImportant() {
  return [
    ...cssFiles(join(root, "system/surface/ui")),
    ...cssFiles(join(root, "system/surface/workspace")),
  ].flatMap(importantDeclarations);
}

// Legitimate !important, each with the reason it cannot be scoped away:
// - reduced motion must beat every animation/transition declaration;
// - reduced transparency must beat every backdrop-filter declaration;
// - [hidden] must beat any display a component sets on the same element;
// - the compact sidebar container must beat theme sheets loaded after it;
// - the maximized window offset must beat the inline custom property the
//   window manager writes on the element;
// - the owner's accessibility overrides (high contrast, reduced motion
//   class, visually-hidden utility) must beat every component rule;
// - print must drop shell chrome and shadows regardless of screen rules;
// - the coarse-pointer 16px field floor (virtual keyboard rule) must beat
//   every component's smaller field size, and the deliberately larger
//   first-run security field re-asserts its size under the same query;
// - hiding a button of an owner app that leads nowhere on this device must
//   beat the display its own component sheet sets on it.
function isLegitimate(entry) {
  if (entry.context.includes("prefers-reduced-motion")) return true;
  if (entry.context.includes("prefers-reduced-transparency") &&
      entry.prop.endsWith("backdrop-filter") && entry.value === "none") return true;
  if (entry.context.includes("@media print")) return true;
  if (entry.selector.includes('data-ordax-motion="reduced"')) return true;
  // High-contrast focus ring (saved preference or system request) must beat
  // every component focus rule; only the outline may carry !important.
  if (entry.prop === "outline" && entry.selector.includes(":focus-visible") &&
      (entry.selector.includes('data-ordax-contrast="high"') ||
       entry.context.includes("prefers-contrast") || entry.context.includes("forced-colors"))) return true;
  if (entry.file === "system/surface/ui/accessibility.css" &&
      /\.ordax-(visually-hidden|high-contrast|reduce-motion)\b/.test(entry.selector)) return true;
  if (entry.prop === "display" && entry.value === "none" && entry.selector.includes("[hidden]")) return true;
  if (entry.file === "system/surface/ui/sidebar-layout.css" && entry.context.includes("@container sidebar-chrome")) return true;
  if (entry.file === "system/surface/ui/surface.css" && entry.prop === "--ordax-window-offset") return true;
  if (entry.file === "system/surface/ui/central.css" && entry.prop === "display" && entry.value === "none" &&
      entry.selector.startsWith(".ordax-owner-app ") && entry.selector.includes("[data-")) return true;
  if (entry.prop === "font-size" && entry.value === "max(16px, 1em)") return true;
  if (entry.prop === "font-size" && entry.value === "1.5rem" &&
      entry.context.includes("pointer: coarse") &&
      entry.selector.includes("ordax-first-run-security-panel")) return true;
  return false;
}

test("every !important in Surface CSS is in a declared legitimate category", () => {
  const offenders = allImportant().filter((entry) => !isLegitimate(entry));
  assert.deepEqual(
    offenders.map((e) => `${e.file} [${e.context || "base"}] ${e.selector} { ${e.prop}: ${e.value} !important }`),
    [],
  );
});

test("scoped owners win their cascade without !important", () => {
  const read = (rel) => readFileSync(join(root, rel), "utf8");
  const spaces = read("system/surface/ui/spaces/presentation/styles.css");
  assert.match(spaces, /\[data-meridian\] \.md-button \{/);
  assert.match(spaces, /\[data-meridian\] \.md-button--quiet:hover \{/);
  assert.doesNotMatch(spaces, /!important/);

  const settings = read("system/surface/ui/journeys/settings.css");
  assert.match(settings, /\.wm-settings :is\(\.wm-settings-note,\.wm-settings-status\)\{font-size:\.6875rem;/);
  assert.doesNotMatch(settings, /!important/);

  const meridian = read("system/surface/workspace/components/central/meridian.css");
  assert.match(meridian, /\.meridian-home \.meridian-agenda-action \{/);
  assert.match(meridian, /\.meridian-home \.meridian-task \{/);
  assert.match(meridian, /\.window-workspace \.meridian-navigation-menu \{left:calc\(var\(--workspace-rail\)/);
  assert.match(meridian, /\.meridian-taskbar-start>\.meridian-dock-search \{display:none;\}/);
  assert.match(meridian, /\.meridian-home-space-picker-body small\.meridian-home-space-picker-error \{color:var\(--md-danger\);\}/);

  const identity = read("system/surface/ui/identity.css");
  assert.match(identity, /\.ordax-store-preview small\.ordax-store-preview-warning \{color:var\(--md-danger\);/);

  const workspace = read("system/surface/workspace/styles.css");
  assert.match(workspace, /\.ordax-web-catalog-list li small\.ordax-web-catalog-blocked \{color:var\(--md-danger\);/);
});

test("journey consent accent is declared once, not duplicated", () => {
  const journeys = readFileSync(join(root, "system/surface/ui/journeys/styles.css"), "utf8");
  const declarations = journeys.match(/\.md-journey-consent input[^{]*\{[^}]*accent-color/g) ?? [];
  assert.equal(declarations.length, 1);
  assert.doesNotMatch(journeys, /!important/);
});
