import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { formatByteSize } from "../system/services/i18n/byte-format.mjs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

test("byte sizes promote at the rounding ceiling instead of showing 1024 of a unit", () => {
  assert.equal(formatByteSize(0), "0 B");
  assert.equal(formatByteSize(1023), "1023 B");
  assert.equal(formatByteSize(1024), "1 KiB");
  assert.equal(formatByteSize(1048064), "1 MiB");
  assert.equal(formatByteSize(1048575), "1 MiB");
  assert.equal(formatByteSize(1023.6 * 1024 ** 2), "1.0 GiB");
  assert.equal(formatByteSize(1023.96 * 1024 ** 3), "1.0 TiB");
  assert.equal(formatByteSize(5 * 1024 ** 3), "5.0 GiB");
  assert.equal(formatByteSize(1536), "2 KiB");
});

test("invalid byte sizes are honest, never NaN or negative units", () => {
  assert.equal(formatByteSize(Number.NaN), "—");
  assert.equal(formatByteSize(-1), "—");
  assert.equal(formatByteSize(Number.POSITIVE_INFINITY), "—");
});

test("binary divisors carry binary labels in every Surface owner", () => {
  for (const path of [
    "system/surface/ui/system-overview-controls.mjs",
    "system/surface/ui/system-diagnostics-review.mjs",
    "system/surface/ui/home-status.mjs",
  ]) {
    const source = read(path);
    assert.ok(!/"(KB|MB|GB|TB)"/.test(source), `${path} labels a 1024 divisor with a decimal unit`);
  }
  assert.match(read("system/surface/ui/system-overview-controls.mjs"), /from "..\/..\/services\/i18n\/byte-format\.mjs"/);
  assert.match(read("system/surface/ui/system-diagnostics-review.mjs"), /from "..\/..\/services\/i18n\/byte-format\.mjs"/);
});
