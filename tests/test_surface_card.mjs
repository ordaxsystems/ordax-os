import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

const articleCards = [
  ["system/surface/ui/store.css", ".ordax-store-card"],
  ["system/surface/ui/spaces/presentation/styles.css", ".md-spaces-card"],
  ["system/surface/workspace/components/store/presentation/styles.css", ".product-card"],
];

test("article cards highlight on focus-within wherever they highlight on hover", () => {
  for (const [path, selector] of articleCards) {
    const css = read(path);
    assert.ok(
      !css.includes(`${selector}:hover`),
      `${selector} must not react to hover without keyboard parity in ${path}`,
    );
    assert.ok(
      css.includes(`${selector}:is(:hover`) && css.includes(":focus-within)"),
      `${selector} must pair hover with focus-within in ${path}`,
    );
  }
});

test("no heading is nested inside a card button", () => {
  const app = read("system/surface/workspace/components/store/presentation/app.js");
  assert.ok(!/<button[^>]*>(?:(?!<\/button>).)*<h[1-6][ >]/.test(app),
    "product card name must stay a heading outside the open button");
  assert.match(app, /<h3><button class="product-open"/);
});

test("card titles wrap long user names instead of clipping", () => {
  assert.match(read("system/surface/ui/spaces/presentation/styles.css"),
    /\.md-spaces-card h3\{[^}]*overflow-wrap:anywhere/);
  assert.match(read("system/surface/ui/account.css"),
    /\.ordax-account-card-value \{\n  display: block;\n  overflow-wrap: anywhere;/);
  assert.match(read("system/surface/workspace/components/store/presentation/styles.css"),
    /\.product-open\{[^}]*overflow-wrap:anywhere/);
});

test("card rule is documented in the Surface README", () => {
  assert.match(read("system/surface/README.md"), /## Card rule/);
});
