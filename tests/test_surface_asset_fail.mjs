import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { markFailedAssetImage, watchAssetImages } from "../system/surface/ui/asset-fallback.mjs";

function fakeImage({ alt = "", src = "x.jpg", complete = false, naturalWidth = 10 } = {}) {
  const host = { dataset: {} };
  return {
    tagName: "IMG", dataset: {}, hidden: false, complete, naturalWidth, host,
    getAttribute: (name) => (name === "alt" ? alt : name === "src" ? src : null),
    closest: (selector) => (selector === "[data-asset-host]" ? host : null),
  };
}
function fakeRoot(images) {
  const listeners = new Map();
  return {
    querySelectorAll: () => images,
    addEventListener: (type, fn, capture) => listeners.set(type, { fn, capture }),
    removeEventListener: (type) => listeners.delete(type),
    fire: (target) => listeners.get("error")?.fn({ target }),
    listeners,
  };
}

test("failed decorative image hides and marks its asset host", () => {
  const image = fakeImage();
  const root = fakeRoot([image]);
  const watcher = watchAssetImages(root);
  assert.equal(root.listeners.get("error").capture, true, "error does not bubble: capture required");
  root.fire(image);
  assert.equal(image.hidden, true);
  assert.equal(image.dataset.assetState, "failed");
  assert.equal(image.host.dataset.assetState, "failed", "host marked so CSS restores fallback art");
  watcher.destroy();
  assert.equal(root.listeners.size, 0);
});

test("failed informative image stays: alt text is the fallback", () => {
  const image = fakeImage({ alt: "Prévia do projeto" });
  assert.equal(markFailedAssetImage(image), true);
  assert.equal(image.hidden, false);
  assert.equal(image.dataset.assetState, "failed");
  assert.equal(markFailedAssetImage(image), false, "idempotent");
});

test("already-failed image is caught by the scan, healthy one untouched", () => {
  const broken = fakeImage({ complete: true, naturalWidth: 0 });
  const healthy = fakeImage({ complete: true, naturalWidth: 640 });
  const pending = fakeImage({ complete: false, naturalWidth: 0 });
  watchAssetImages(fakeRoot([broken, healthy, pending])).destroy();
  assert.equal(broken.hidden, true);
  assert.equal(healthy.dataset.assetState, undefined);
  assert.equal(pending.dataset.assetState, undefined, "still loading is not failed");
});

test("inventory: every workspace img goes through AssetImage, vanilla owners watch", () => {
  const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory() ? walk(`${dir}/${entry.name}`) : [`${dir}/${entry.name}`]);
  const workspace = walk("system/surface/workspace").filter((f) => f.endsWith(".tsx"));
  for (const file of workspace) {
    if (file.endsWith("asset-image.tsx")) continue;
    assert.ok(!readFileSync(file, "utf8").includes("<img "),
      `${file} renders a raw <img> without the asset-failure owner`);
  }
  const assetImage = readFileSync("system/surface/workspace/components/asset-image.tsx", "utf8");
  assert.match(assetImage, /onError/, "AssetImage handles failure");
  assert.match(assetImage, /failedSrc === props\.src/, "failure keyed to src: new source retries");
  for (const owner of [
    "system/surface/ui/spaces/presentation/mount.mjs",
    "system/surface/ui/journeys/settings-mount.mjs",
  ]) assert.match(readFileSync(owner, "utf8"), /watchAssetImages/, `${owner} watches its images`);
  const spacesCss = readFileSync("system/surface/ui/spaces/presentation/styles.css", "utf8");
  assert.match(spacesCss, /has-cover\[data-asset-state="failed"\] \.md-spaces-hero-art\{display:block\}/,
    "failed cover restores the fallback art it suppressed");
  // Background/font/icon owners keep a non-asset fallback layer.
  assert.match(readFileSync("system/surface/ui/tokens.css", "utf8"), /font-display: swap/);
  assert.match(readFileSync("system/surface/ui/meridian.tokens.css", "utf8"),
    /--md-font:Inter,"Inter Fallback",system-ui/,
    "Meridian font stack keeps the metric-matched Inter Fallback before system-ui");
  assert.match(readFileSync("system/surface/ui/meridian/icons.mjs", "utf8"), /\?\? paths\.central/);
});
