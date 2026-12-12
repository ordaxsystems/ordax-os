import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const surface = path.join(root, "system/surface");

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return walk(full);
    return /\.(mjs|js|tsx|ts|jsx)$/.test(entry.name) ? [full] : [];
  });
}

const sources = walk(surface).map((file) => ({
  file: path.relative(root, file),
  text: fs.readFileSync(file, "utf8"),
}));
const tables = sources.filter(({ text }) => /<table[\s>]/.test(text));

test("every data table has a caption and scoped headers", () => {
  assert.ok(tables.length >= 2, "inventory finds the mounted tables");
  for (const { file, text } of tables) {
    const tableCount = (text.match(/<table[\s>]/g) || []).length;
    const captionCount = (text.match(/<caption[\s>]/g) || []).length;
    assert.ok(captionCount >= tableCount, `${file}: table without caption`);
    for (const header of text.match(/<th\b[^>]*>/g) || []) {
      assert.match(header, /scope="(col|row)"/, `${file}: unscoped ${header}`);
    }
  }
});

test("the wide compare table scrolls in a focusable labelled region", () => {
  const app = sources.find(({ file }) => file.endsWith("store/presentation/app.js"));
  assert.match(app.text, /class="compare-wrap" tabindex="0" role="region" aria-label="[^"]+"/);
});

test("compare keeps header context sticky and numeric columns end-aligned", () => {
  const storeCss = fs.readFileSync(
    path.join(surface, "workspace/components/store/presentation/styles.css"),
    "utf8",
  );
  assert.match(storeCss, /\.compare thead th\{[^}]*position:sticky;[^}]*top:0;/);
  assert.match(storeCss, /\.compare th:first-child\{[^}]*position:sticky;[^}]*inset-inline-start:0;/);
  const workspaceCss = fs.readFileSync(path.join(surface, "workspace/styles.css"), "utf8");
  assert.match(workspaceCss, /\.oi-table td:nth-child\(n\+2\)\{text-align:end;font-variant-numeric:tabular-nums\}/);
});

test("the table rule is documented in the Surface README", () => {
  const readme = fs.readFileSync(path.join(surface, "README.md"), "utf8");
  assert.match(readme, /## Table rule/);
  assert.match(readme, /scope="col"`\/`scope="row"`/);
});
