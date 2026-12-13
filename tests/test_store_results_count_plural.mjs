import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { translateSurfaceMessage } from "../system/services/i18n/surface.mjs";

// The Store result counter used the plural message for every count, so a
// single result rendered as "1 resultados" / "1 results" / "1 Ergebnisse" /
// "1 résultats". Following the established Surface pattern (e.g.
// account.card.pending.one), the singular lives in store.results.count.one
// for all five locales and both call sites select it when the count is 1.
const LOCALES = ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"];

test("store results singular is localized in every Surface locale", () => {
  for (const locale of LOCALES) {
    const one = translateSurfaceMessage(locale, "store.results.count.one");
    assert.notEqual(one, "store.results.count.one", `${locale} missing singular`);
    assert.ok(one.startsWith("1 "), `${locale} singular must spell the count: ${one}`);
    assert.ok(!/resultados|results|Ergebnisse|résultats/.test(one),
      `${locale} singular still plural: ${one}`);
    const many = translateSurfaceMessage(locale, "store.results.count", { count: "2" });
    assert.ok(many.startsWith("2 "), `${locale} plural must interpolate count: ${many}`);
    assert.notEqual(many, one, `${locale} plural must differ from singular`);
  }
});

test("both Store call sites select the singular message for a count of 1", () => {
  for (const file of ["store-overview-controls.mjs", "native-store-catalog-preview.mjs"]) {
    const source = readFileSync(new URL(`../system/surface/ui/${file}`, import.meta.url), "utf8");
    assert.ok(source.includes('"store.results.count.one"'), `${file} must use the singular key`);
    assert.ok(source.includes('"store.results.count"'), `${file} must keep the plural key`);
  }
});
