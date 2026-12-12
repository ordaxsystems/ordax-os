import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, pattern) {
  const found = [];
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) found.push(...walk(path, pattern));
    else if (pattern.test(entry)) found.push(path);
  }
  return found;
}

const uiFiles = walk(join(root, "system/surface/ui"), /\.(mjs|js|html)$/);
const workspaceFiles = walk(
  join(root, "system/surface/workspace"),
  /\.(mjs|js|tsx|html)$/,
);

// lucide-react before 1.0 does not hide icons from assistive technology by
// default, and this tree pins ^0.575.0. Every icon here is decorative: the
// control or adjacent text carries the name (icon-only buttons already have
// aria-labels), so each usage must opt out explicitly, as AppIcon does.
test("every lucide icon usage is hidden from assistive technology", () => {
  const missing = [];
  let total = 0;
  for (const file of workspaceFiles.filter((path) => path.endsWith(".tsx"))) {
    const source = readFileSync(file, "utf8");
    const imported = source.match(
      /import\s*\{([^}]+)\}\s*from\s*['"]lucide-react['"]/s,
    );
    const names = new Set(["Icon", "DestinationIcon"]);
    if (imported) {
      for (const part of imported[1].split(",")) {
        const name = part.trim().split(/\s+as\s+/).pop();
        if (/^[A-Z]/.test(name) && name !== "LucideIcon") names.add(name);
      }
    }
    for (const name of names) {
      for (const match of source.matchAll(
        new RegExp(`<${name}\\b([^>]*?)/>`, "g"),
      )) {
        total += 1;
        if (!/aria-hidden|aria-label/.test(match[1])) {
          missing.push(`${relative(root, file)}: <${name}${match[1]}/>`);
        }
      }
    }
    for (const match of source.matchAll(/<(\w+\.icon)\b([^>]*?)\/>/g)) {
      total += 1;
      if (!/aria-hidden|aria-label/.test(match[2])) {
        missing.push(`${relative(root, file)}: <${match[1]}${match[2]}/>`);
      }
    }
  }
  assert.ok(total > 200, `expected the lucide inventory, saw ${total}`);
  assert.deepEqual(missing, []);
});

test("inline svg glyphs in the native ui are decorative or named", () => {
  const missing = [];
  for (const file of [...uiFiles, ...workspaceFiles]) {
    const source = readFileSync(file, "utf8");
    for (const match of source.matchAll(/<svg\b([^>]*)>/g)) {
      if (!/aria-hidden|role=|aria-label/.test(match[1])) {
        missing.push(`${relative(root, file)}: ${match[0].slice(0, 80)}`);
      }
    }
    for (const match of source.matchAll(/<img\b([^>]*)>/g)) {
      if (!/\balt=/.test(match[1])) {
        missing.push(`${relative(root, file)}: img without alt`);
      }
    }
  }
  assert.deepEqual(missing, []);
});
