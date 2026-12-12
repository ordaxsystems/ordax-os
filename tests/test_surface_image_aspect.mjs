import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const read = (rel) => readFileSync(join(root, rel), "utf8");

// One image-aspect owner per sheet: an image never renders wider than its
// container, height follows the intrinsic ratio unless a class owner sets
// both dimensions, and a doubly-constrained box crops (cover) instead of
// stretching (the UA default object-fit: fill). Class owners that need the
// whole mark declare contain and win on specificity.
const owners = [
  ["system/surface/ui/tokens.css", /(^|\n)img\s*\{[^}]*max-width:\s*100%;[^}]*height:\s*auto;[^}]*object-fit:\s*cover;/],
  ["system/surface/ui/meridian.tokens.css", /\[data-meridian\] img\s*\{[^}]*max-width:100%;[^}]*height:auto;[^}]*object-fit:cover;/],
  ["system/surface/workspace/components/store/presentation/styles.css", /(^|\n)img\{[^}]*max-width:100%;[^}]*height:auto;[^}]*object-fit:cover;/],
];

test("image aspect policy has one owner per sheet", () => {
  for (const [rel, pattern] of owners) {
    assert.match(read(rel), pattern, rel);
  }
  assert.match(read("system/surface/README.md"), /## Image aspect rule/);
});

const walk = (dir, exts, out = []) => {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, exts, out);
    else if (exts.some((ext) => entry.endsWith(ext))) out.push(path);
  }
  return out;
};

test("no sheet stretches an image with fill, none or scale-down", () => {
  const sheets = [
    ...walk(join(root, "system/surface/ui"), [".css"]),
    ...walk(join(root, "system/surface/workspace"), [".css"]),
  ];
  assert.ok(sheets.length >= 32, `expected the Surface sheets, got ${sheets.length}`);
  let fits = 0;
  for (const sheet of sheets) {
    for (const match of readFileSync(sheet, "utf8").matchAll(/object-fit\s*:\s*([a-z-]+)/g)) {
      fits += 1;
      assert.ok(
        match[1] === "cover" || match[1] === "contain",
        `${sheet}: object-fit ${match[1]} distorts or shrinks the image`,
      );
    }
    // Backgrounds and masks size by keyword, never by a stretched pair.
    for (const match of readFileSync(sheet, "utf8").matchAll(/background-size\s*:\s*([^;}]+)/g)) {
      assert.ok(
        !/100%\s+100%/.test(match[1]),
        `${sheet}: background-size ${match[1]} stretches`,
      );
    }
  }
  assert.ok(fits >= 32, `expected the declared fits, got ${fits}`);
});

test("every img declares its intrinsic ratio or fills its box by class", () => {
  const sources = [
    ...walk(join(root, "system/surface/ui"), [".mjs", ".js"]),
    ...walk(join(root, "system/surface/workspace"), [".tsx", ".ts", ".js"]),
  ];
  let images = 0;
  for (const source of sources) {
    for (const match of readFileSync(source, "utf8").matchAll(/<(?:img|AssetImage)\b[^>]*>/g)) {
      images += 1;
      const tag = match[0];
      // AssetImage is the workspace img owner: its definition spreads the
      // caller props, so the ratio is declared (and checked) at each
      // AssetImage usage instead of on the inner img.
      const declared = (/width=/.test(tag) && /height=/.test(tag)) || tag.includes("{...props}");
      // The Spaces hero cover is a user image of unknown size stretched by
      // its class to inset:0 with object-fit:cover; no ratio to declare.
      const fillsBox = tag.includes("md-spaces-hero-cover");
      assert.ok(declared || fillsBox, `${source}: img without width/height: ${tag.slice(0, 120)}`);
    }
  }
  assert.ok(images >= 17, `expected the img sites, got ${images}`);
});

test("declared ratios match the shipped assets they name", () => {
  // width/height attributes reserve the aspect box before load; a ratio
  // that disagrees with the file makes the reserved box lie.
  const known = [
    ["ordax-symbol.png", 1254, 1254],
    ["ordax-web-wallpaper.jpg", 1920, 1088],
    ["ordax-landscape.jpg", 1920, 640],
    ["demo-salvador-1.jpg", 1280, 768],
    ["demo-salvador-2.jpg", 1024, 768],
    ["demo-salvador-3.jpg", 1024, 768],
    ["demo-recipe.jpg", 1024, 768],
  ];
  const results = read("system/surface/workspace/components/intelligence/results.tsx");
  for (const [name, w, h] of known.slice(3)) {
    assert.ok(results.includes(`w: ${w}, h: ${h}`) || results.includes(`width={${w}} height={${h}}`),
      `${name} ratio ${w}x${h} not declared where it renders`);
  }
  const shell = read("system/surface/workspace/components/web/shell.tsx");
  assert.match(shell, /web-wallpaper[^>]*width=\{1920\} height=\{1088\}/);
});
