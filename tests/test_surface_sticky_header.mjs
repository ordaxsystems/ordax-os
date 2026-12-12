import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");
const px = (css, pattern) => {
  const match = css.match(pattern);
  return match ? Number(match[1]) : null;
};

test("first-run phone scroller clears its sticky progress and fixed footer", () => {
  const css = read("system/surface/ui/first-run.css");
  const bar = px(css, /ordax-first-run-progress \{ position:sticky; top:0; height:(\d+)px/);
  assert.ok(bar, "sticky progress bar exists");
  const top = px(css, /overflow:auto; scroll-padding-top:(\d+)px/);
  const bottom = px(css, /scroll-padding-top:\d+px; scroll-padding-bottom:(\d+)px/);
  assert.ok(top >= bar + 4, `scroll-padding-top ${top} clears ${bar}px sticky bar`);
  // Fixed footer: 12px offset + 10px padding + 50px control + 10px padding.
  assert.ok(bottom >= 82 + 4, `scroll-padding-bottom ${bottom} clears fixed footer`);
});

test("first-run medium body clears its sticky footer", () => {
  const css = read("system/surface/ui/first-run.css");
  assert.match(css, /ordax-first-run-footer \{\s*\n\s*position:sticky; bottom:0/);
  const bottom = px(css, /overflow:auto; scroll-padding-bottom:(\d+)px/);
  // Sticky footer: 14px top padding + 50px control + 2px bottom padding.
  assert.ok(bottom >= 66 + 4, `scroll-padding-bottom ${bottom} clears sticky footer`);
});

test("store presentation clears its fixed queue bar at scroll end and on focus", () => {
  const css = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(css, /\.queue-bar\{\s*\n\s*position:fixed;\s*\n\s*right:30px;\s*\n\s*bottom:24px/);
  const scrollPadding = px(css, /html\{\s*\n\s*scroll-padding-bottom:(\d+)px/);
  const footerMargin = px(css, /\.page-footer\{[^}]*margin:0 48px (\d+)px/);
  // Queue bar: 24px offset + ~62px height.
  assert.ok(scrollPadding >= 86 + 4, `scroll-padding-bottom ${scrollPadding} clears queue bar`);
  assert.ok(footerMargin >= 86 + 4, `page-footer bottom margin ${footerMargin} scrolls clear`);
});

test("every sticky/fixed bar over scrolling content is inventoried", () => {
  const owners = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(root, dir), { withFileTypes: true })) {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) walk(path);
      else if (entry.name.endsWith(".css")) {
        const css = read(path);
        if (/position\s*:\s*(sticky|fixed)/.test(css)) owners.push(path);
      }
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  assert.deepEqual(owners.sort(), [
    "system/surface/ui/boot-screen.css",
    "system/surface/ui/first-run.css",
    "system/surface/ui/identity.css",
    "system/surface/ui/local-session-lock.css",
    "system/surface/ui/notification-center.css",
    "system/surface/ui/sidebar-hints.css",
    "system/surface/ui/surface.css",
    "system/surface/ui/tokens.css",
    "system/surface/workspace/components/central/styles.css",
    "system/surface/workspace/components/store/presentation/styles.css",
    "system/surface/workspace/styles.css",
  ]);
});
