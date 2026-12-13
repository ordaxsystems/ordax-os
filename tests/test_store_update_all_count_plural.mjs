import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { translateSurfaceMessage } from "../system/services/i18n/surface.mjs";

// The Store "update all" batch status interpolated raw counts into plural
// participles, so a single outcome rendered as "1 aceitos" (pt),
// "1 aceptadas" (es) or "1 acceptées" (fr). Following the established
// Surface .one/.many pattern, each outcome now resolves through
// store.updateAll.count.<outcome>.one/.many in all five locales and the
// status templates only join the already-localized segments.
const LOCALES = ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"];
const OUTCOMES = ["accepted", "rejected", "skipped"];
const PLURAL_MARKERS = /aceitos|aceptadas|acceptées|recusados|rechazadas|refusées|ignorados|omitidas|ignorées/;

function segment(locale, outcome, count) {
  return translateSurfaceMessage(
    locale,
    `store.updateAll.count.${outcome}.${count === 1 ? "one" : "many"}`,
    { count: String(count) },
  );
}

function render(locale, state, counts) {
  return translateSurfaceMessage(locale, `store.updateAll.status.${state}`, {
    accepted: segment(locale, "accepted", counts[0]),
    rejected: segment(locale, "rejected", counts[1]),
    skipped: segment(locale, "skipped", counts[2]),
  });
}

test("update-all count segments are localized in every Surface locale", () => {
  for (const locale of LOCALES) {
    for (const outcome of OUTCOMES) {
      const one = segment(locale, outcome, 1);
      assert.ok(one.startsWith("1 "), `${locale}/${outcome} singular must spell the count: ${one}`);
      assert.ok(!PLURAL_MARKERS.test(one), `${locale}/${outcome} singular still plural: ${one}`);
      const many = segment(locale, outcome, 2);
      assert.ok(many.startsWith("2 "), `${locale}/${outcome} plural must interpolate count: ${many}`);
    }
  }
});

test("composed batch status is singular for a count of 1 and plural otherwise", () => {
  assert.equal(
    render("pt-BR", "requests-processed", [1, 1, 1]),
    "Pedidos processados: 1 aceito, 1 recusado e 1 ignorado. A instalação ainda depende do sistema.",
  );
  assert.equal(
    render("pt-BR", "cancelled", [1, 0, 2]),
    "Fila cancelada: 1 aceito, 0 recusados e 2 ignorados. Solicitações já delegadas não são revertidas.",
  );
  for (const locale of LOCALES) {
    const text = render(locale, "requests-processed", [1, 1, 1]);
    assert.ok(!PLURAL_MARKERS.test(text), `${locale} composed status still plural for 1: ${text}`);
  }
});

test("the Store caller selects the singular segment for a count of 1", () => {
  const source = readFileSync(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  for (const outcome of OUTCOMES) {
    assert.ok(source.includes(`"store.updateAll.count.${outcome}.one"`), `caller must use the ${outcome} singular key`);
    assert.ok(source.includes(`"store.updateAll.count.${outcome}.many"`), `caller must use the ${outcome} plural key`);
  }
});
