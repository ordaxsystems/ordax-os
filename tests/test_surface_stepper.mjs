import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

import { createJourneyScenarios } from "../system/surface/ui/journeys/scenarios.mjs";
import { createJourneyView } from "../system/surface/ui/journeys/view.mjs";
import { translateFirstRunText } from "../system/services/i18n/first-run.mjs";
import { loadSurfaceLocale } from "../system/services/i18n/surface.mjs";

// es-ES/de-DE/fr-FR tables load lazily (see surface-locale-tables.mjs);
// preload them so synchronous translation assertions see real tables.
await Promise.all(["es-ES", "de-DE", "fr-FR"].map((locale) => loadSurfaceLocale(locale)));


const read = (path) => readFile(new URL("../" + path, import.meta.url), "utf8");
const data = {
  spaces: [{ id: "e1", name: "S" }], activeSpace: "e1", projects: [], files: [],
  profiles: [], store: [{ id: "e1", name: "E", icon: "x", description: "d" }], devices: [],
};
const ui = {
  windows: [], pendingDraftCount: 0,
  lab: { topics: [], system: { host: "h", capacity: "1", used: "1", free: "1", volumes: [] } },
};

test("step count is localized in every locale, never a hardcoded connector", () => {
  const expected = {
    "pt-BR": "Etapa 3 de 5", "en-US": "Step 3 of 5", "es-ES": "Paso 3 de 5",
    "de-DE": "Schritt 3 von 5", "fr-FR": "Étape 3 sur 5",
  };
  for (const [locale, text] of Object.entries(expected)) {
    const { storyboards } = createJourneyScenarios(locale);
    const { journeyView } = createJourneyView(locale);
    const html = journeyView("update", storyboards.update,
      { entity: null, step: "download", trail: [], fields: {}, visited: ["idle", "available", "download"] },
      data, ui);
    assert.ok(html.includes(`<span class="md-step-count">${text}</span>`),
      `${locale} step count must read "${text}"`);
  }
});

test("completed steps are named for assistive tech, not only checked or colored", () => {
  const { storyboards } = createJourneyScenarios("pt-BR");
  const { journeyView } = createJourneyView("pt-BR");
  const operation = journeyView("update", storyboards.update,
    { entity: null, step: "download", trail: [], fields: {}, visited: ["idle", "available", "download"] },
    data, ui);
  // Two groups before the current one: both done, both named.
  assert.equal((operation.match(/data-state="done"/g) ?? []).length, 2);
  assert.equal((operation.match(/md-sr-only"> — Concluído</g) ?? []).length, 2);
  assert.equal((operation.match(/aria-current="step"/g) ?? []).length, 1);

  const history = journeyView("store", storyboards.store,
    { entity: "e1", step: "download", trail: [], fields: {}, visited: ["details", "compatibility", "download"] },
    data, ui);
  assert.equal((history.match(/data-state="done"/g) ?? []).length, 2);
  assert.equal((history.match(/md-sr-only"> — Concluído</g) ?? []).length, 2);
  assert.equal((history.match(/aria-current="step"/g) ?? []).length, 1);
});

test("first-run eyebrow numbering derives from the active journey", async () => {
  const source = await read("system/surface/ui/first-run.mjs");
  // No pinned step number survives: Desktop filters the network step, so a
  // literal "Etapa 3 · Conta" counts a step its rail does not show.
  assert.doesNotMatch(source, /"Etapa \d+ ·/);
  for (const call of [
    'stepEyebrow("network", "Rede")', 'stepEyebrow("account", "Conta")',
    'stepEyebrow("security", "Proteção")', 'stepEyebrow("spaces", "Espaços")',
    'stepEyebrow("aura", "Aura e privacidade")',
  ]) assert.ok(source.includes(call), `missing ${call}`);
  // The rail names done steps instead of only coloring them.
  assert.ok(source.includes('"ordax-first-run-sr-only", " — Concluído"'));
});

test("derived eyebrow combinations translate in every locale", () => {
  // Desktop numbering: Conta is step 2 there, Aura step 5.
  assert.equal(translateFirstRunText("en-US", "Etapa 2 · Conta"), "Step 2 · Account");
  assert.equal(translateFirstRunText("en-US", "Etapa 5 · Aura e privacidade"), "Step 5 · Aura and privacy");
  assert.equal(translateFirstRunText("es-ES", "Etapa 2 · Conta"), "Paso 2 · Cuenta");
  assert.equal(translateFirstRunText("de-DE", "Etapa 4 · Espaços"), "Schritt 4 · Bereiche");
  assert.equal(translateFirstRunText("fr-FR", "Etapa 3 · Proteção"), "Étape 3 · Protection");
  assert.equal(translateFirstRunText("en-US", " — Concluído"), " — Completed");
});
