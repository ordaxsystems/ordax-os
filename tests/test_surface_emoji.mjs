import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const EMOJI_FAMILIES = ['"Noto Color Emoji"', '"Apple Color Emoji"', '"Segoe UI Emoji"'];

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (/\.(mjs|js|ts|tsx|css|html)$/.test(name)) out.push(path);
  }
  return out;
}

const surfaceFiles = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
];
const read = (path) => readFileSync(path, "utf8");

test("every canonical Inter stack names the emoji families before sans-serif", () => {
  const stacks = [];
  for (const path of surfaceFiles.filter((p) => p.endsWith(".css"))) {
    for (const match of read(path).matchAll(/(--[\w-]*font[\w-]*)\s*:\s*([^;]+);/g)) {
      if (match[2].includes("Inter")) stacks.push([relative(root, path), match[1], match[2].trim()]);
    }
  }
  assert.ok(stacks.length >= 6, `expected canonical stacks, found ${stacks.length}`);
  for (const [file, token, value] of stacks) {
    for (const family of EMOJI_FAMILIES) {
      assert.ok(value.includes(family), `${file} ${token} missing ${family}: ${value}`);
      assert.ok(value.indexOf(family) < value.lastIndexOf("sans-serif"), `${file} ${token} emoji family after generic`);
    }
  }
});

test("no emoji picker or emoji shortcut owner exists to conflict", () => {
  for (const path of surfaceFiles) {
    const text = read(path);
    assert.ok(!/emoji[-_ ]?picker|emoticon/i.test(text), `${relative(root, path)} grew an emoji picker`);
    assert.ok(!/metaKey[^;\n]*["']\.["']|key\s*===\s*["']\.["'][^;\n]*metaKey/.test(text), `${relative(root, path)} binds an emoji shortcut`);
  }
});

test("emoji entry is not filtered: no beforeinput interception or pattern rejection", () => {
  for (const path of surfaceFiles) {
    const text = read(path);
    assert.ok(!text.includes("beforeinput"), `${relative(root, path)} intercepts beforeinput`);
    assert.ok(!/\bpattern\s*=\s*["'{]/.test(text), `${relative(root, path)} pattern-rejects field text`);
  }
});

test("README declares the emoji rule", () => {
  const readme = read(join(root, "system/surface/README.md"));
  assert.ok(readme.includes("## Emoji rule"));
  for (const family of EMOJI_FAMILIES) assert.ok(readme.includes(family));
});
