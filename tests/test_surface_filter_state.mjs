import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

test("web apps page search trims, announces empty and can clear back to the full list", () => {
  const pages = read("system/surface/workspace/components/web/pages.tsx");
  assert.match(pages, /query\.trim\(\)\.toLocaleLowerCase/);
  assert.match(pages, /visibleApps\.length === 0/);
  assert.match(pages, /role="status">\{t\('webPages\.noResults'\)\}/);
  assert.match(pages, /onClick=\{\(\) => setQuery\(''\)\}>\{t\('webPages\.clearSearch'\)\}/);
});

test("store clear action resets every filter field, including model task", () => {
  const app = read("system/surface/workspace/components/store/presentation/app.js");
  const clear = app.match(/if\(act==='clear'\)\{[^}]+\}/)?.[0] ?? "";
  for (const field of ["ui.query=''", "ui.type='all'", "ui.category='all'", "ui.platform='all'", "ui.modelTask='all'"]) {
    assert.ok(clear.includes(field), `clear must reset ${field}`);
  }
});

test("memory review clears the query when the selected owner changes", () => {
  const viewModel = read("system/services/memory/review-view-model.mjs");
  assert.match(viewModel, /ownerKey !== observedOwnerKey/);
  assert.match(viewModel, /observedOwnerKey = ownerKey;\s+query = "";/);
});
