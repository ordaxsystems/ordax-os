import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");

// The shipped Inter is a latin subset: its unicode-range excludes every
// Arabic/Hebrew codepoint, so RTL text the user types (Space names,
// memories, prompts, file names) renders only through fallback. Without
// named RTL families the host default picks the shaping font — on the
// native runtime, which ships only DejaVu, that choice is not the
// product's.
const RTL_FAMILIES = [
  "Noto Sans Arabic",
  "Noto Naskh Arabic",
  "Noto Nastaliq Urdu",
  "Noto Sans Hebrew",
  "Geeza Pro",
  "Arial Hebrew",
  "Tahoma",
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

test("every canonical stack names RTL families before the generic", () => {
  let stacks = 0;
  for (const owner of STACK_OWNERS) {
    for (const stack of stackDeclarations(read(owner))) {
      stacks += 1;
      const generic = stack.lastIndexOf("sans-serif");
      assert.ok(generic > 0, `${owner}: stack keeps generic sans-serif`);
      for (const family of RTL_FAMILIES) {
        const at = stack.indexOf(family);
        assert.ok(at > 0 && at < generic, `${owner}: ${family} named before generic`);
      }
    }
  }
  assert.equal(stacks, 6, "six canonical Inter stacks inventoried");
});

test("shipped Inter subset really excludes RTL script (fallback is load-bearing)", () => {
  const tokens = read("system/surface/ui/tokens.css");
  const range = tokens.match(/unicode-range:\s*([^;]+);/)[1].toUpperCase();
  for (const probe of ["U+05D0", "U+0627", "U+067E", "U+06AF", "U+FB50"]) {
    assert.ok(!range.includes(probe), `Inter subset excludes ${probe}`);
  }
});

test("locale profile resolves RTL direction and input stays unfiltered", () => {
  for (const locale of ["ar-EG", "he-IL", "fa-IR", "ur-PK"]) {
    assert.equal(createLocaleProfile(locale).direction, "rtl", `${locale} is rtl`);
  }
  assert.equal(createLocaleProfile("pt-BR").direction, "ltr");
  const owners = STACK_OWNERS.map(read).join("\n");
  assert.ok(!/beforeinput/.test(owners), "no beforeinput filter in stack owners");
});

test("README declares the RTL script rule", () => {
  const readme = read("system/surface/README.md");
  assert.ok(readme.includes("## RTL script rule"), "RTL script rule documented");
  for (const family of RTL_FAMILIES) {
    assert.ok(readme.includes(family), `README names ${family}`);
  }
});
