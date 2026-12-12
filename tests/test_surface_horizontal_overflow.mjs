import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

function cssFiles(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return cssFiles(path);
    return entry.name.endsWith(".css") ? [path] : [];
  });
}

const surfaceCss = [
  ...cssFiles(join(root, "system/surface/ui")),
  ...cssFiles(join(root, "system/surface/workspace")),
];

// An auto-fit/auto-fill track floor wider than its container forces the grid
// (and the page) wider than a narrow window: the floor must be capped at the
// container width, the pattern the rest of the Surface already uses.
test("auto-fit/auto-fill track floors are capped at the container width", () => {
  const offenders = [];
  for (const file of surfaceCss) {
    const css = readFileSync(file, "utf8").replace(/\/\*.*?\*\//gs, "");
    for (const match of css.matchAll(
      /repeat\(\s*auto-(?:fit|fill)\s*,\s*minmax\(\s*(?!min\(\s*100%)([\d.]+(?:px|rem|em))\s*,/g,
    )) {
      offenders.push(`${relative(root, file)}: minmax(${match[1]}, ...)`);
    }
  }
  assert.deepEqual(
    offenders,
    [],
    `uncapped auto-fit/auto-fill floors overflow narrow containers:\n${offenders.join("\n")}`,
  );
});
