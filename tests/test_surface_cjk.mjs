import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");

// The shipped Inter is a latin subset: its unicode-range excludes every
// CJK codepoint, so Chinese/Japanese/Korean text the user types (Space
// names, memories, prompts, file names) renders only through fallback.
// The document language is never a CJK language, so without named CJK
// families the host default picks the Han variant — or tofu on the
// native runtime, which ships only DejaVu.
const CJK_FAMILIES = [
  "Noto Sans CJK SC",
  "Noto Sans CJK TC",
  "Noto Sans CJK JP",
  "Noto Sans CJK KR",
  "PingFang SC",
  "PingFang TC",
  "Hiragino Sans",
  "Microsoft YaHei",
  "Microsoft JhengHei",
  "Malgun Gothic",
];

const STACK_OWNERS = [
  "system/surface/ui/tokens.css",
  "system/surface/ui/meridian.tokens.css",
  "system/surface/ui/color-palettes.css",
  "system/surface/workspace/styles.css",
];

function stackDeclarations(css) {
  return [...css.matchAll(/--[\w-]*font[\w-]*\s*:\s*([^;]+);/g)]
    .map((m) => m[1].trim())
    .filter((value) => value.includes("Inter"));
}

test("every canonical stack names CJK families before the generic", () => {
  let stacks = 0;
  for (const owner of STACK_OWNERS) {
    for (const stack of stackDeclarations(read(owner))) {
      stacks += 1;
      const generic = stack.lastIndexOf("sans-serif");
      assert.ok(generic > 0, `${owner}: stack keeps generic sans-serif`);
      for (const family of CJK_FAMILIES) {
        const at = stack.indexOf(family);
        assert.ok(at > 0 && at < generic, `${owner}: ${family} named before generic`);
      }
    }
  }
  assert.equal(stacks, 6, "six canonical Inter stacks inventoried");
});

test("shipped Inter subset really excludes CJK (fallback is load-bearing)", () => {
  const tokens = read("system/surface/ui/tokens.css");
  const range = tokens.match(/unicode-range:\s*([^;]+);/)[1].toUpperCase();
  for (const probe of ["U+4E00", "U+3042", "U+30A2", "U+AC00", "U+3400"]) {
    assert.ok(!range.includes(probe), `Inter subset excludes ${probe}`);
  }
});

test("CJK input is unfiltered and IME composition is not submitted early", () => {
  const ui = STACK_OWNERS.concat([
    "system/surface/ui/keyboard-submit.mjs",
  ]).map(read).join("\n");
  assert.ok(!/beforeinput/.test(ui), "no beforeinput filter in stack owners");
  const submit = read("system/surface/ui/keyboard-submit.mjs");
  assert.ok(/isComposing/.test(submit), "Enter guard respects IME composition");
});

test("README declares the CJK rule", () => {
  const readme = read("system/surface/README.md");
  assert.ok(readme.includes("## CJK rule"), "CJK rule documented");
  for (const family of CJK_FAMILIES) {
    assert.ok(readme.includes(family), `README names ${family}`);
  }
});
