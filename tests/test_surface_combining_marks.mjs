import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");

// Accented text arrives both precomposed (NFC) and decomposed (NFD —
// macOS file names, some IMEs, pasted text). The shipped Inter subset's
// cmap carries combining grave/acute/tilde/macron/diaeresis/hook/dot-
// below with GPOS mark attachment, but the declared unicode-range used
// to exclude most of them (and claim U+0329, which the file lacks), so
// an NFD accent fell back per-character to another font and lost mark
// attachment while its base letter rendered in Inter.
const MARKS_IN_FILE = [0x0300, 0x0301, 0x0303, 0x0304, 0x0308, 0x0309, 0x0323];
const MARKS_NOT_IN_FILE = [0x0302, 0x0327, 0x0329];

const FACE_OWNERS = [
  "system/surface/ui/tokens.css",
  "system/surface/workspace/components/store/presentation/styles.css",
];

function unicodeRange(css) {
  const match = css.match(/unicode-range\s*:\s*([^;}]+)/);
  assert.ok(match, "every Inter @font-face owner declares unicode-range");
  const covered = new Set();
  for (const part of match[1].split(",")) {
    const token = part.trim().replace(/^U\+/i, "");
    if (token.includes("-")) {
      const [a, b] = token.split("-");
      for (let cp = parseInt(a, 16); cp <= parseInt(b, 16); cp += 1) covered.add(cp);
    } else if (token) {
      covered.add(parseInt(token, 16));
    }
  }
  return covered;
}

test("unicode-range covers every combining mark the shipped Inter contains", () => {
  for (const owner of FACE_OWNERS) {
    const covered = unicodeRange(read(owner));
    for (const mark of MARKS_IN_FILE) {
      assert.ok(covered.has(mark), `${owner} must cover U+${mark.toString(16).toUpperCase()}`);
    }
    for (const mark of MARKS_NOT_IN_FILE) {
      assert.ok(!covered.has(mark), `${owner} must not claim U+${mark.toString(16).toUpperCase()}, absent from the subset`);
    }
  }
});

test("both @font-face owners declare the same coverage", () => {
  const [a, b] = FACE_OWNERS.map((owner) => unicodeRange(read(owner)));
  assert.deepEqual([...a].sort((x, y) => x - y), [...b].sort((x, y) => x - y));
});

test("NFD Portuguese accents stay in Inter except the declared residue", () => {
  const covered = unicodeRange(read(FACE_OWNERS[0]));
  // café / São / açaí decomposed: acute and tilde are in the subset and
  // must be covered; cedilla is the declared font-subset residue.
  for (const word of ["café", "São Paulo", "avó", "três".replace("ê", "e")]) {
    for (const ch of word.normalize("NFD")) {
      assert.ok(covered.has(ch.codePointAt(0)), `${word} NFD U+${ch.codePointAt(0).toString(16)} covered`);
    }
  }
  const cedilla = [..."açaí".normalize("NFD")].find((ch) => ch.codePointAt(0) === 0x0327);
  assert.ok(cedilla && !covered.has(0x0327), "cedilla residue stays declared, not claimed");
});

test("accent input is never filtered and composition never submits early", () => {
  const walk = (dir) =>
    fs.readdirSync(path.join(root, dir), { withFileTypes: true }).flatMap((entry) => {
    const rel = path.join(dir, entry.name);
    return entry.isDirectory() ? walk(rel) : [rel];
  });
  const sources = [...walk("system/surface/ui"), ...walk("system/surface/workspace")]
    .filter((rel) => /\.(mjs|js|ts|tsx|html)$/.test(rel));
  assert.ok(sources.length > 100, "inventory is executable, not a sample");
  for (const rel of sources) {
    const text = read(rel);
    assert.ok(!/beforeinput/.test(text), `${rel} must not intercept accent input`);
    assert.ok(!/\bpattern\s*=/.test(text), `${rel} must not pattern-filter accents`);
  }
  assert.match(read("system/surface/ui/keyboard-submit.mjs"), /isComposing !== true/);
  assert.match(read("system/surface/README.md"), /## Combining marks rule/);
});
