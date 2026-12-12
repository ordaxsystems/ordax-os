import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import { markSurfaceFeedback } from "../system/surface/ui/surface-feedback.mjs";
import { notice } from "../system/surface/ui/meridian/primitives.mjs";

const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

function fakeElement() {
  return {
    dataset: {},
    attrs: {},
    setAttribute(name, value) { this.attrs[name] = value; },
  };
}

test("attention feedback announces assertively, information politely", () => {
  const attention = markSurfaceFeedback(fakeElement(), "attention");
  assert.equal(attention.attrs.role, "alert");
  assert.equal(attention.attrs["aria-live"], "assertive");
  assert.equal(attention.attrs["aria-atomic"], "true");
  assert.equal(attention.dataset.surfaceFeedbackTone, "attention");

  const information = markSurfaceFeedback(fakeElement(), "information");
  assert.equal(information.attrs.role, "status");
  assert.equal(information.attrs["aria-live"], "polite");

  assert.throws(() => markSurfaceFeedback(fakeElement(), "urgent"), TypeError);
});

test("meridian notice carries its urgency role and a warning glyph", () => {
  const warning = notice("Falha ao desbloquear", "warning");
  assert.match(warning, /role="alert"/);
  assert.match(warning, /md-notice--warning/);
  assert.doesNotMatch(warning, /M2 8a17 17/); // not the wifi glyph

  const neutral = notice("Tudo certo");
  assert.match(neutral, /role="status"/);
  assert.match(neutral, /md-notice--neutral/);
});

test("notice and banner have owned styles above the text floor", async () => {
  const journeys = await read("system/surface/ui/journeys/styles.css");
  assert.match(journeys, /\[data-meridian\] \.md-notice\{/);
  assert.match(journeys, /\[data-meridian\] \.md-notice--warning\{[^}]*--md-danger/);
  // Example banner disclosure ink is strengthened, never plain muted on subtle.
  assert.match(journeys, /\.md-settings-example-banner\{[^}]*color:color-mix\(in srgb,var\(--md-muted\) 82%,var\(--md-ink\)\)/);
});

test("settings attention feedback is painted as attention", async () => {
  const settings = await read("system/surface/ui/settings.css");
  assert.match(settings, /\[data-surface-feedback-tone="attention"\]\{[^}]*--ordax-danger/);
});
