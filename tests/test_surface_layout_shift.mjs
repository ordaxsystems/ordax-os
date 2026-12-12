import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

// Layout-shift sweep: the main vertical scroll containers reserve the
// scrollbar gutter so content does not jump sideways when a scrollbar
// appears as data arrives, and every <img> carries intrinsic dimensions
// (or is absolutely positioned inside a reserved box) so loading an
// image never moves its neighbours. jsdom has no layout; this trap
// proves the declared rules, real rendering is Chromium/CI.

const root = new URL("../", import.meta.url);
const read = (path) => readFile(new URL(path, root), "utf8");

function ruleBody(css, selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = css.match(new RegExp(`(?:^|[},])\\s*${escaped}\\s*\\{([^{}]*)\\}`));
  return match?.[1] ?? "";
}

test("main vertical scroll containers reserve the scrollbar gutter", async () => {
  const owners = [
    ["system/surface/ui/surface.css", [".ordax-window-body", ".ordax-quick-panel"]],
    ["system/surface/ui/identity.css", [".ordax-launcher-panel", ".ordax-native-navigation-list"]],
    ["system/surface/ui/space-switcher.css", [".ordax-space-switcher-list"]],
    ["system/surface/ui/notification-center.css", [".ordax-notification-scroll"]],
    ["system/surface/ui/first-run.css", [".ordax-first-run-body"]],
    ["system/surface/workspace/styles.css", [".oi-result-body", ".search-results"]],
  ];
  for (const [path, selectors] of owners) {
    const css = await read(path);
    for (const selector of selectors) {
      assert.match(
        ruleBody(css, selector),
        /scrollbar-gutter:\s*stable/,
        `${path} ${selector} must reserve the scrollbar gutter`,
      );
    }
  }
  const workspace = await read("system/surface/workspace/styles.css");
  assert.match(
    workspace,
    /\.web-pages,\.web-window-content\{[^}]*scrollbar-gutter:stable/,
    "web pages/window content must reserve the scrollbar gutter",
  );
});

test("lightbox image carries intrinsic dimensions", async () => {
  const results = await read(
    "system/surface/workspace/components/intelligence/results.tsx",
  );
  const lightbox = results.match(/oi-lightbox[\s\S]*?<(?:img|AssetImage)[^>]*>/);
  assert.ok(lightbox, "lightbox img must exist");
  assert.match(lightbox[0], /width=\{photos\[zoom\]!\.w\}/);
  assert.match(lightbox[0], /height=\{photos\[zoom\]!\.h\}/);
});

test("spaces hero cover fills a reserved absolute box", async () => {
  const css = await read("system/surface/ui/spaces/presentation/styles.css");
  assert.match(
    ruleBody(css, "[data-meridian] .md-spaces-hero-cover"),
    /position:absolute;(?:pointer-events:none;)?inset:0;width:100%;height:100%/,
  );
});
