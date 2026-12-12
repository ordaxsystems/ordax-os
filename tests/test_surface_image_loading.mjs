import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

// Image-loading sweep trap: every Surface image decodes off the critical
// path, only the web-shell wallpaper (the hero/LCP image) claims high fetch
// priority, and the gallery thumbnails/grid stay lazy. Workspace images go
// through the single AssetImage owner, which defaults decoding to async;
// native markup images declare it inline. Inventoried by program over
// ui/ + workspace/ so a new image cannot silently regress.

const root = fileURLToPath(new URL("..", import.meta.url));
const scopes = ["system/surface/ui", "system/surface/workspace"];
const assetImageOwner = "system/surface/workspace/components/asset-image.tsx";

function walk(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(path));
    else if (/\.(mjs|tsx|ts|js|html)$/.test(entry.name)) out.push(path);
  }
  return out;
}

function imageTags() {
  const tags = [];
  for (const scope of scopes) {
    for (const file of walk(join(root, scope))) {
      const rel = relative(root, file);
      if (rel === assetImageOwner) continue;
      const text = readFileSync(file, "utf8");
      for (const match of text.matchAll(/<(?:img|AssetImage)\b[^>]*>/g)) {
        tags.push({
          file: rel,
          line: text.slice(0, match.index).split("\n").length,
          tag: match[0].replace(/\s+/g, " "),
        });
      }
    }
  }
  return tags;
}

test("every Surface image decodes async", () => {
  const owner = readFileSync(join(root, assetImageOwner), "utf8");
  assert.match(
    owner,
    /<img alt="" decoding="async" \{\.\.\.props\}/,
    "AssetImage must default decoding to async for every workspace image",
  );
  const tags = imageTags();
  assert.ok(tags.length >= 15, `expected the Surface image inventory, got ${tags.length}`);
  const offenders = tags.filter(({ tag }) => tag.startsWith("<img")
    ? !/\bdecoding="async"/.test(tag)
    : /\bdecoding=/.test(tag) && !/\bdecoding="async"/.test(tag));
  assert.deepEqual(
    offenders.map(({ file, line }) => `${file}:${line}`),
    [],
    "native imgs need decoding=\"async\" and AssetImage callers must not override it away",
  );
});

test("only the web-shell wallpaper claims high fetch priority", () => {
  const tags = imageTags();
  const high = tags.filter(({ tag }) => /\bfetchPriority="high"|\bfetchpriority="high"/.test(tag));
  assert.equal(high.length, 1, `expected exactly one fetchPriority="high", got ${high.length}`);
  assert.match(high[0].file, /components\/web\/shell\.tsx$/);
  assert.match(high[0].tag, /web-wallpaper/);
  assert.doesNotMatch(high[0].tag, /loading="lazy"/, "the hero wallpaper must not be lazy");
});

test("gallery thumbnails and grid stay lazy", () => {
  const tags = imageTags().filter(({ file }) => file.endsWith("components/intelligence/results.tsx"));
  const lazy = tags.filter(({ tag }) => /loading="lazy"/.test(tag));
  assert.equal(lazy.length, 2, "gallery thumbs and grid images keep loading=\"lazy\"");
});
