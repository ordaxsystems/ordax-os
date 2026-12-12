import assert from "node:assert/strict";
import test from "node:test";

import { LOCALIZATION_SCHEMA } from "../system/contracts/localization.mjs";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { createUpdateDiagnosticEvent } from "../system/services/diagnostics/journal.mjs";
import { redactDiagnosticText } from "../system/services/diagnostics/redaction.mjs";
import { createDiagnosticReportDocument } from "../system/services/diagnostics/report.mjs";
import { createDiagnosticReviewSummary } from "../system/services/diagnostics/summary.mjs";
import {
  SYSTEM_DIAGNOSTICS_SOURCE_MESSAGES,
} from "../system/services/i18n/catalog/system-diagnostics.mjs";
import { createDiagnosticReviewPresentation } from "../system/surface/ui/system-diagnostics-review.mjs";

// Diagnostics sweep trap: copied/exported diagnostic material must never carry
// a credential, in any of the shapes a host error can plausibly contain, and
// the review must not hide retained events behind an undisclosed filter.
const SECRET = "ZZSECRETZZ";
const SOURCE_SHA = "0123456789abcdef0123456789abcdef01234567";

const LEAK_SHAPES = [
  `{"password":"${SECRET}json"}`,
  `"passwd": "${SECRET}quoted"`,
  `access_token=${SECRET}at`,
  `refresh_token=${SECRET}rt`,
  `client_secret=${SECRET}cs`,
  `senha=${SECRET}pt`,
  `credential=${SECRET}cred`,
  `session=${SECRET}sess`,
  `cookie=${SECRET}cook`,
  `authorization=${SECRET}auth`,
  `pin=${SECRET}pin`,
  `x-api-key: ${SECRET}hdr`,
  `token: "${SECRET}quoted-token"`,
  `--password ${SECRET}cli`,
  `Authorization: Basic ${SECRET}basic64`,
  `Bearer ${SECRET}bearer`,
  `https://ana:${SECRET}url@host.example/path`,
  `eyJhbGciOiJIUzI1NiJ9.eyJz${SECRET}jwt.signature${SECRET}sig`,
  `ghp_${SECRET}ghabcdefghij`,
  `-----BEGIN PRIVATE KEY----- ${SECRET}pk -----END PRIVATE KEY-----`,
  `/Users/ana.${SECRET}mac/Documents`,
  `/home/ana.${SECRET}home/Documents`,
  `ana.${SECRET}mail@example.com`,
];

test("redaction policy covers every credential shape a host error can carry", () => {
  for (const shape of LEAK_SHAPES) {
    assert.equal(
      redactDiagnosticText(shape).includes(SECRET),
      false,
      `leaked: ${shape.replaceAll(SECRET, "<secret>")}`,
    );
  }
  // Identifying network material is redacted; clock times and stable
  // diagnostic codes are not.
  assert.equal(redactDiagnosticText("fe80::1ff:fe23:4567:890a"), "[ip]");
  assert.equal(redactDiagnosticText("aa:bb:cc:dd:ee:ff"), "[mac]");
  assert.equal(
    redactDiagnosticText("Basic authentication failed at 12:30:45"),
    "Basic authentication failed at 12:30:45",
  );
  assert.equal(
    redactDiagnosticText(`pull-error delivery 42 sha ${SOURCE_SHA}`),
    `pull-error delivery 42 sha ${SOURCE_SHA}`,
  );
  // Redaction runs before truncation: a secret starting inside the kept
  // window cannot survive as a partial value.
  assert.equal(
    redactDiagnosticText(`${"x".repeat(990)} token=${SECRET}tail`).includes(SECRET),
    false,
  );
});

function updateSnapshot() {
  return {
    sourceSha: SOURCE_SHA,
    deliveryNumber: 42,
    status: "pull-error",
    phase: "error",
    applyMode: "none",
    attemptId: `attempt-token=${SECRET}corr`,
    lastError: LEAK_SHAPES.join(" "),
    healthToken: `${SECRET}health`,
  };
}

test("journal, export document and copied summary carry no credential", () => {
  const update = updateSnapshot();
  const event = createUpdateDiagnosticEvent({ update });
  assert.equal(event.message.includes(SECRET), false);
  assert.equal(event.correlationKey.includes(SECRET), false);

  const journal = {
    events: [event],
    retentionLimit: 100,
    configuredStoreScope: "device",
    persistenceStatus: "device",
    persistenceErrorCode: "",
  };
  const document = createDiagnosticReportDocument({
    generatedAt: "2026-12-11T20:00:00.000Z",
    surface: { connectivity: "online", capabilityIds: ["diagnostics"] },
    update,
    journal,
  });
  assert.equal(document.text.includes(SECRET), false);

  const generatedAt = "2026-12-11T20:00:00.000Z";
  const summary = createDiagnosticReviewSummary({
    review: {
      schema: "ordax.diagnostic-review/1",
      generatedAt,
      scope: "explicit-local-review",
      manifest: {
        sources: [
          { id: "surface", status: "included", failureCode: "" },
          { id: "update", status: "included", failureCode: "" },
          { id: "metrics", status: "unavailable", failureCode: "" },
          { id: "history", status: "unavailable", failureCode: "" },
          { id: "journal", status: "included", failureCode: "" },
        ],
        hasFailures: false,
      },
      observations: { updateFreshness: null },
      report: { ...document.report, metrics: null, history: null },
    },
    fileName: document.fileName,
    mediaType: document.mediaType,
    text: document.text,
  });
  assert.equal(summary.text.includes(SECRET), false);
});

function localization() {
  return Object.freeze({
    schema: LOCALIZATION_SCHEMA,
    getLocale: () => "pt-BR",
    getProfile: () => createLocaleProfile("pt-BR"),
    translate(messageId, values = {}) {
      const message = SYSTEM_DIAGNOSTICS_SOURCE_MESSAGES[messageId];
      if (typeof message !== "string") throw new TypeError(`Unknown message: ${messageId}`);
      return message.replace(/\{([A-Za-z][A-Za-z0-9]*)\}/g, (match, key) => (
        values[key] === undefined || values[key] === null ? match : String(values[key])
      ));
    },
    subscribe: () => () => {},
  });
}

test("review presentation lists every retained event, newest first, unfiltered", () => {
  const events = Array.from({ length: 15 }, (_, index) => ({
    $schema: "ordax.diagnostic-event/2",
    eventCode: "system.update.state",
    component: "update",
    severity: index === 0 ? "error" : "info",
    occurredAt: `2026-12-11T20:00:${String(index).padStart(2, "0")}.000Z`,
    correlationKey: `update:attempt:attempt-${index}`,
    deliveryNumber: 42,
    sourceSha: SOURCE_SHA,
    targetSha: null,
    rejectedSha: null,
    status: "running",
    phase: "idle",
    message: "",
  }));
  const generatedAt = "2026-12-11T20:01:00.000Z";
  const presentation = createDiagnosticReviewPresentation({
    schema: "ordax.diagnostic-review-controller-state/1",
    phase: "ready",
    exportAvailable: true,
    copyAvailable: true,
    lastResult: null,
    document: {
      fileName: "ordax-diagnostico.json",
      review: {
        generatedAt,
        manifest: {
          hasFailures: false,
          sources: [
            { id: "surface", status: "included", failureCode: "" },
            { id: "journal", status: "included", failureCode: "" },
          ],
        },
        observations: { updateFreshness: null },
        report: {
          update: null,
          metrics: null,
          history: null,
          journal: {
            eventCount: events.length,
            retentionLimit: 100,
            configuredStoreScope: "device",
            persistenceStatus: "device",
            persistenceErrorCode: "",
            events,
          },
        },
      },
    },
  }, localization(), "America/Sao_Paulo");

  assert.equal(presentation.review.eventCount, 15);
  assert.equal(presentation.review.events.length, 15);
  assert.equal(presentation.review.events[0].correlationKey, "update:attempt:attempt-14");
  assert.equal(presentation.review.events.at(-1).severity, "error");
});
