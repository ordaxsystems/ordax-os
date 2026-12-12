import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { pdfSafeText } from "../system/surface/workspace/lib/intelligence/pdf-text.mjs";

// jsPDF's built-in helvetica is WinAnsi: characters outside it used to be
// written as unrelated glyphs (arrow -> "!'", emoji -> mojibake). The PDF
// path must transliterate deterministically; copy stays faithful.

test("WinAnsi text passes through untouched", () => {
  const text = "Ação coração açúcar órgão êxito à noite — “aspas” ‘simples’ «fr» espera… • item € 10 × 3 ÷ 2 ± 5 °C";
  assert.equal(pdfSafeText(text), text);
});

test("common symbols become their ASCII spelling, never garbage glyphs", () => {
  assert.equal(pdfSafeText("a → b ← c ↑ d ↓ e ⇒ f"), "a -> b <- c ^ d v e => f");
  assert.equal(pdfSafeText("✓ feito ✗ erro ★ ⚠ ●"), "[x] feito [ ] erro * (!) •");
  assert.equal(pdfSafeText("1 ≤ 2 ≥ 0 ≠ −3"), "1 <= 2 >= 0 != -3");
});

test("unmappable characters become a visible question mark, one per code point", () => {
  assert.equal(pdfSafeText("ok 🚀 foguete"), "ok ? foguete");
  assert.equal(pdfSafeText("你好世界"), "????");
  assert.equal(pdfSafeText("Привет"), "??????");
});

test("decomposed accents compose instead of degrading", () => {
  assert.equal(pdfSafeText("cafe\u0301 ac\u0327a\u0303o"), "café ação");
});

test("invisible format characters do not become spaces or marks", () => {
  assert.equal(pdfSafeText("a\u200bb\ufe0f 👍🏽"), "ab ?");
});

test("only the PDF path transliterates; entryToText stays faithful", async () => {
  const source = await readFile(
    new URL("../system/surface/workspace/lib/intelligence/export.ts", import.meta.url),
    "utf8",
  );
  assert.match(source, /pdfSafeText\(entryToText\(e, t, locale\)\)/);
  const entryToTextBody = source.slice(source.indexOf("export function entryToText"), source.indexOf("export async function exportEntryPdf"));
  assert.doesNotMatch(entryToTextBody, /pdfSafeText/);
});
