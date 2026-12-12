import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => readFile(path.join(root, rel), "utf8");

async function sources(dir) {
  const out = [];
  for (const entry of await readdir(path.join(root, dir), { withFileTypes: true })) {
    const rel = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...await sources(rel));
    else if (/\.(mjs|tsx)$/.test(entry.name)) out.push(rel);
  }
  return out;
}

test("every Surface img carries alt text (empty only when decorative)", async () => {
  const files = [
    ...await sources("system/surface/ui"),
    ...await sources("system/surface/workspace"),
  ];
  let images = 0;
  for (const file of files) {
    // The AssetImage owner forwards the caller's alt through props; its
    // call sites below are where alt is declared and checked.
    if (file.endsWith("components/asset-image.tsx")) continue;
    const text = await read(file);
    for (const match of text.matchAll(/<(?:img|AssetImage)\b[^>]*>/g)) {
      images += 1;
      assert.match(match[0], /\balt=/, `${file}: img without alt: ${match[0].slice(0, 120)}`);
    }
  }
  assert.ok(images >= 15, `img inventory shrank: ${images}`);
});

test("data-driven space cover falls back when it fails to load", async () => {
  const mount = await read("system/surface/ui/spaces/presentation/mount.mjs");
  const view = await read("system/surface/ui/spaces/presentation/view.mjs");
  const owner = await read("system/surface/ui/asset-fallback.mjs");
  assert.match(view, /data-asset-host[^>]*md-spaces-hero/);
  assert.match(view, /md-spaces-hero-cover/);
  assert.match(mount, /watchAssetImages\(page\)/);
  assert.match(mount, /assetImages\.destroy\(\)/);
  assert.match(owner, /addEventListener\('error', onError, true\)/);
  assert.match(owner, /removeEventListener\('error', onError, true\)/);
});

test("account avatar falls back to a monogram when the name is empty", async () => {
  const account = await read("system/surface/ui/account-overview-controls.mjs");
  assert.match(account, /displayName\.trim\(\)\.slice\(0, 1\)\.toLocaleUpperCase\(\) \|\| "O"/);
});

test("intelligence photos use the asset-failure owner and reserve size", async () => {
  const results = await read(
    "system/surface/workspace/components/intelligence/results.tsx",
  );
  assert.doesNotMatch(results, /<img\b/, "raw img bypasses AssetImage");
  const images = [...results.matchAll(/<AssetImage\b[^>]*>/g)];
  assert.ok(images.length >= 7, `AssetImage inventory shrank: ${images.length}`);
  for (const match of images) {
    assert.match(match[0], /\balt=/, match[0].slice(0, 120));
    assert.match(match[0], /\bwidth=/, match[0].slice(0, 120));
    assert.match(match[0], /\bheight=/, match[0].slice(0, 120));
  }
});
