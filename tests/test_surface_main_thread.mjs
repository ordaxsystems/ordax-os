import assert from "node:assert/strict";
import test from "node:test";

import { LOCALIZATION_SCHEMA } from "../system/contracts/localization.mjs";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { createLocaleFormatting } from "../system/services/i18n/formatting.mjs";
import { createDiagnosticReviewPresentation } from "../system/surface/ui/system-diagnostics-review.mjs";

// Main-thread rule: constructing an Intl formatter costs ~0.2-0.4 ms, using
// one ~0.002 ms. A list render that formats one value per row (64
// notifications, up to 500 diagnostic events) must construct each distinct
// formatter once, never once per row. These tests count constructions
// instead of timing, so they are deterministic on a loaded machine.

function localization(initialLocale = "pt-BR") {
  let locale = initialLocale;
  return {
    schema: LOCALIZATION_SCHEMA,
    getLocale: () => locale,
    getProfile: () => createLocaleProfile(locale),
    translate: (id) => id,
    subscribe: () => () => {},
    setLocale(next) { locale = next; },
  };
}

function countConstructions(kind, run) {
  const Original = Intl[kind];
  let constructions = 0;
  Intl[kind] = class extends Original {
    constructor(...args) {
      super(...args);
      constructions += 1;
    }
  };
  try {
    return { result: run(), constructions };
  } finally {
    Intl[kind] = Original;
  }
}

test("repeated date formatting constructs one formatter, output unchanged", () => {
  const formatting = createLocaleFormatting(localization());
  const options = { timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "medium" };
  const native = new Intl.DateTimeFormat("pt-BR", options);
  const { result, constructions } = countConstructions("DateTimeFormat", () =>
    Array.from({ length: 64 }, (_, index) =>
      formatting.formatDate(Date.UTC(2026, 11, 11, 12, index), options)));
  assert.equal(constructions, 1);
  assert.deepEqual(
    result,
    Array.from({ length: 64 }, (_, index) =>
      native.format(new Date(Date.UTC(2026, 11, 11, 12, index)))),
  );
});

test("different options and a locale switch never reuse a stale formatter", () => {
  const port = localization();
  const formatting = createLocaleFormatting(port);
  const instant = Date.UTC(2026, 11, 11, 12, 30);
  const { constructions } = countConstructions("DateTimeFormat", () => {
    formatting.formatDate(instant, { timeZone: "UTC", dateStyle: "short" });
    formatting.formatDate(instant, { timeZone: "UTC", dateStyle: "short" });
    formatting.formatDate(instant, { timeZone: "America/Sao_Paulo", dateStyle: "short" });
    port.setLocale("en-US");
    const english = formatting.formatDate(instant, { timeZone: "UTC", dateStyle: "short" });
    assert.equal(
      english,
      new Intl.DateTimeFormat("en-US", { timeZone: "UTC", dateStyle: "short" })
        .format(new Date(instant)),
    );
  });
  // UTC/pt-BR, Sao_Paulo/pt-BR, UTC/en-US, plus the native comparison above.
  assert.equal(constructions, 4);
});

test("number formatting reuses formatters and invalid options still throw", () => {
  const formatting = createLocaleFormatting(localization());
  const { constructions } = countConstructions("NumberFormat", () => {
    for (let index = 0; index < 100; index += 1) {
      formatting.formatNumber(index + 0.5, { maximumFractionDigits: 1 });
      formatting.formatPercent(index / 100, { maximumFractionDigits: 1 });
    }
  });
  assert.equal(constructions, 2);
  assert.throws(
    () => formatting.formatNumber(1, { style: "currency" }),
    /style cannot be overridden/,
  );
  assert.throws(() => formatting.formatDate(Number.NaN), /Date value must be a Date/);
});

test("diagnostic presentation formats 500 events with one formatter", () => {
  const events = Array.from({ length: 500 }, (_, index) => ({
    severity: "info",
    occurredAt: new Date(Date.UTC(2026, 11, 11, 12, 0, index % 60)).toISOString(),
    component: "update",
    eventCode: "system.update.state",
    correlationKey: `update:attempt:${index}`,
    message: "state changed",
    status: "running",
    phase: "idle",
  }));
  const snapshot = {
    schema: "ordax.diagnostic-review-controller-state/1",
    phase: "ready",
    exportAvailable: true,
    copyAvailable: true,
    lastResult: null,
    document: {
      fileName: "diagnostics.json",
      review: {
        generatedAt: "2026-12-11T12:00:00Z",
        manifest: { sources: [], hasFailures: false },
        observations: { updateFreshness: null },
        report: {
          journal: { events, eventCount: events.length, persistenceStatus: "device" },
          update: null,
          metrics: null,
          history: null,
        },
      },
    },
  };
  const { result, constructions } = countConstructions("DateTimeFormat", () =>
    createDiagnosticReviewPresentation(snapshot, localization(), "America/Sao_Paulo"));
  assert.equal(result.review.events.length, 500);
  assert.equal(constructions, 1);
  assert.equal(
    result.review.events[0].occurredAt,
    new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo",
      dateStyle: "short",
      timeStyle: "medium",
    }).format(new Date(events.at(-1).occurredAt)),
  );
});
