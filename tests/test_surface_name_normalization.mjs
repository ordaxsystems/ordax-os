import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { normalizeDisplayName } from "../system/services/surface/name-normalization.mjs";

test("visually identical name variants normalize to one identity", () => {
  const variants = [
    "Minha Casa", "Minha  Casa", "Minha\u00a0Casa", "Minha\nCasa",
    " Minha Casa ", "Minha\tCasa",
  ];
  assert.deepEqual([...new Set(variants.map(normalizeDisplayName))], ["Minha Casa"]);
  assert.equal(normalizeDisplayName("Minha\u200bCasa"), "MinhaCasa");
});

test("NFD and NFC spellings normalize to the same stored name", () => {
  assert.equal(normalizeDisplayName("Cafe\u0301"), "Caf\u00e9");
  assert.equal(normalizeDisplayName("Cafe\u0301"), normalizeDisplayName("Caf\u00e9"));
  assert.equal(normalizeDisplayName("  \u00a0 "), "");
  assert.equal(normalizeDisplayName(null), "");
});

test("every user-typed identity name goes through the single owner", () => {
  const owners = [
    "system/surface/ui/account-overview-controls.mjs",
    "system/surface/ui/first-run.mjs",
    "system/surface/ui/spaces/presentation/mount.mjs",
  ];
  for (const owner of owners) {
    const source = readFileSync(new URL(`../${owner}`, import.meta.url), "utf8");
    assert.match(source, /normalizeDisplayName\(/, owner);
    assert.doesNotMatch(source, /const (?:name|nextName) = [^\n]*\.trim\(\)/, owner);
  }
});
