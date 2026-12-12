import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

// Anti-shadow presentation policy (foreign installed apps must never shadow a
// first-party launcher identity) is dormant by contract: there is no source
// of committed foreign installed-application records in production yet
// (installation_available=false, launcher composition not implemented).
// The first source that feeds foreign records into a presentation surface
// must land together with composeApplicationPresentations wired in the same
// change. This guard fails if the foreign catalog is wired without it.

const root = fileURLToPath(new URL("..", import.meta.url));

const DEFINITION_FILES = new Set([
  "system/surface/ui/application-presentations.mjs",
  "system/services/apps/installed-catalog.mjs",
  "system/contracts/installed-application.mjs",
]);

// Tokens that mean "a foreign installed-application source is being consumed".
const FOREIGN_SOURCE_TOKENS = [
  "createInstalledApplicationCatalog",
  "apps/installed-catalog",
  "listPresentations",
];
const PROTECTION_TOKEN = "composeApplicationPresentations";

function productionSources(dir = join(root, "system")) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name !== "node_modules" && entry.name !== "tests") {
        out.push(...productionSources(path));
      }
    } else if (/\.(mjs|js|ts|tsx)$/.test(entry.name)) {
      out.push(path);
    }
  }
  return out;
}

export function antiShadowViolations(sources) {
  const violations = [];
  for (const { file, text } of sources) {
    if (DEFINITION_FILES.has(file)) continue;
    const consumesForeign = FOREIGN_SOURCE_TOKENS.some((token) => text.includes(token));
    if (consumesForeign && !text.includes(PROTECTION_TOKEN)) {
      violations.push(
        `${file}: foreign installed-application catalog wired without ` +
        `${PROTECTION_TOKEN} (anti-shadow presentation trigger)`,
      );
    }
  }
  return violations;
}

function readSources() {
  return productionSources().map((path) => ({
    file: relative(root, path).split("\\").join("/"),
    text: readFileSync(path, "utf8"),
  }));
}

test("anti-shadow presentation policy is dormant: no foreign source in production", () => {
  const sources = readSources();
  assert.ok(sources.length > 100, "production inventory must not shrink");
  const consumers = sources.filter(({ file, text }) =>
    !DEFINITION_FILES.has(file)
    && [...FOREIGN_SOURCE_TOKENS, PROTECTION_TOKEN].some((token) => text.includes(token)));
  assert.deepEqual(consumers.map(({ file }) => file), []);
  assert.deepEqual(antiShadowViolations(sources), []);

  const contract = JSON.parse(
    readFileSync(join(root, "docs/contracts/application-compatibility.json"), "utf8"),
  );
  assert.equal(contract.installation_available, false);
  assert.equal(contract.execution_available, false);
});

test("anti-shadow trigger is documented in the canonical contract", () => {
  const contract = JSON.parse(
    readFileSync(join(root, "docs/contracts/application-compatibility.json"), "utf8"),
  );
  const trigger = contract.anti_shadow_presentation_trigger;
  assert.ok(trigger, "anti_shadow_presentation_trigger must exist");
  assert.equal(trigger.state, "dormant-until-first-foreign-installed-source");
  assert.equal(trigger.foreign_catalog_must_not_render_without_compose, true);
  assert.match(trigger.trigger, /first .*foreign|first .*installed/i);
  assert.ok(
    trigger.required_in_same_pr.some((item) => item.includes(PROTECTION_TOKEN)),
    "trigger must require composeApplicationPresentations in the same PR",
  );
});

test("wiring the foreign catalog without the protection fails the guard", () => {
  const simulated = [{
    file: "system/composition/native/main.mjs",
    text: [
      'import { createInstalledApplicationCatalog } from "../../services/apps/installed-catalog.mjs";',
      "const presentations = createInstalledApplicationCatalog(records).listPresentations();",
    ].join("\n"),
  }];
  const violations = antiShadowViolations(simulated);
  assert.equal(violations.length, 1);
  assert.match(violations[0], /anti-shadow presentation trigger/);
});

test("wiring the foreign catalog through the protection passes the guard", () => {
  const simulated = [{
    file: "system/composition/native/main.mjs",
    text: [
      'import { createInstalledApplicationCatalog } from "../../services/apps/installed-catalog.mjs";',
      'import { composeApplicationPresentations } from "../../surface/ui/application-presentations.mjs";',
      "const presentations = composeApplicationPresentations(",
      "  listFirstPartyApps(), createInstalledApplicationCatalog(records));",
    ].join("\n"),
  }];
  assert.deepEqual(antiShadowViolations(simulated), []);
});
