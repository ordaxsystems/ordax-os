import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import {
  SPACE_CAPABILITY_PROVIDER_SCHEMA,
  SPACE_CAPABILITY_SNAPSHOT_SCHEMA,
} from "../system/contracts/space-experience.mjs";
import {
  SPACE_TYPE_CATALOG,
  composeSpaceExperience,
} from "../system/services/spaces/composition.mjs";

// H3 trigger guard (owner decision 2026-12-11, option A): the Space type
// taxonomy stays dormant until the first transactional capability provider.
// Navigation/dashboard/card-metric items still carry only a raw pt `label`
// (no `label_id`), so a provider publishing metrics today would leak pt copy
// into every locale through the Account card. This guard fails the moment a
// non-Aura provider is wired into the Native composition while projection
// items lack `label_id` -- that PR must add `label_id` plus keys in all five
// locales for navigation/dashboard/metrics in the same change, before the
// provider publishes any metric. See docs/SPACES-AND-PROFILES.md and
// docs/contracts/spaces-and-profile-packs.json (projection_label_trigger).

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(resolve(root, path), "utf8");

function projectionItems(catalog) {
  return catalog.types.flatMap((type) => [...type.navigation, ...type.dashboard]);
}

function wiredProviders(nativeSource) {
  const match = nativeSource.match(/providers:\s*\[([^\]]*)\]/);
  assert.ok(match, "Native composition must wire Space capability providers explicitly");
  return match[1].split(",").map((entry) => entry.trim()).filter(Boolean);
}

function assertDormantTaxonomyGuard({ nativeSource, catalog }) {
  const unlabeled = projectionItems(catalog).filter((item) => !item.labelId);
  if (unlabeled.length === 0) return;
  const providers = wiredProviders(nativeSource);
  if (providers.length !== 1 || providers[0] !== "selectedSpaceAuraCapability") {
    throw new Error(
      `H3 trigger: ${unlabeled.length} Space projection items lack label_id, so no ` +
      `transactional provider may be wired (found: ${providers.join(", ") || "none"}). ` +
      "Add label_id + five-locale keys for navigation/dashboard/metrics in the same PR first.",
    );
  }
}

function assertMetricLabelsLocalized(definition, metrics) {
  for (const metricId of Object.keys(metrics)) {
    const item = definition.dashboard.find((entry) => entry.id === metricId);
    if (item && !item.labelId) {
      throw new Error(
        `H3 trigger: metric ${metricId} of ${definition.key} has no label_id; ` +
        "a provider must not publish it until label_id + five-locale keys land in the same PR.",
      );
    }
  }
}

test("H3 dormant state: type names localized, projection items unlabeled, only Aura wired", () => {
  for (const type of SPACE_TYPE_CATALOG.types) {
    assert.match(type.labelId, /^space\.type\./);
  }
  const items = projectionItems(SPACE_TYPE_CATALOG);
  assert.ok(items.length > 0);
  assert.equal(items.some((item) => item.labelId), false);
  const native = read("system/composition/native/main.mjs");
  assert.deepEqual(wiredProviders(native), ["selectedSpaceAuraCapability"]);
  assert.doesNotThrow(() => assertDormantTaxonomyGuard({ nativeSource: native, catalog: SPACE_TYPE_CATALOG }));
  // The one wired provider publishes no metrics, so nothing dormant renders.
  assert.match(read("system/services/spaces/aura-provider.mjs"), /metrics:\s*Object\.freeze\(\{\}\)/);
});

test("H3 trigger is recorded in the canonical contract", () => {
  const contract = JSON.parse(read("docs/contracts/spaces-and-profile-packs.json"));
  const trigger = contract.space_type.projection_label_trigger;
  assert.ok(trigger, "space_type.projection_label_trigger must exist");
  assert.equal(trigger.state, "dormant-until-first-transactional-provider");
  assert.equal(trigger.provider_must_not_publish_metrics_without_label_id, true);
  assert.deepEqual(trigger.required_in_same_pr, [
    "label_id on navigation/dashboard/card-metric items",
    "message keys in pt-BR, en-US, es-ES, de-DE and fr-FR",
    "fix unaccented general.personal labels (Visao geral/Configuracoes)",
  ]);
});

test("H3 negative: simulated transactional provider metrics are refused without label_id", () => {
  const definition = SPACE_TYPE_CATALOG.types.find((type) => type.key === "food.pizzeria");
  assert.throws(
    () => assertMetricLabelsLocalized(definition, { "orders.today": 42 }),
    /H3 trigger: metric orders\.today .* no label_id/,
  );
  // Hazard proof: composing that provider today leaks raw pt labels.
  const listeners = new Set();
  const orders = {
    schema: SPACE_CAPABILITY_PROVIDER_SCHEMA,
    capability: "orders",
    spaceTypes: ["food.pizzeria"],
    getSnapshot(space) {
      return {
        schema: SPACE_CAPABILITY_SNAPSHOT_SCHEMA,
        state: "ready",
        spaceId: space.id,
        metrics: { "orders.today": 42 },
        auraContext: null,
      };
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
  const experience = composeSpaceExperience(
    { id: "space-1", ownerId: "owner-1", name: "Space", kind: "professional", state: "active", profilePack: null, domain: "food", subtype: "pizzeria" },
    [orders],
  );
  assert.deepEqual(
    experience.spaceCardMetrics.map((item) => [item.label, item.value]),
    [["Pedidos hoje", 42]],
  );
});

test("H3 negative: wiring a transactional provider into Native fails the guard", () => {
  const native = read("system/composition/native/main.mjs");
  const simulated = native.replace(
    "providers: [selectedSpaceAuraCapability]",
    "providers: [selectedSpaceAuraCapability, ordersProvider]",
  );
  assert.notEqual(simulated, native);
  assert.throws(
    () => assertDormantTaxonomyGuard({ nativeSource: simulated, catalog: SPACE_TYPE_CATALOG }),
    /H3 trigger: .* lack label_id/,
  );
});

test("H3 future: metric with label_id passes the guard", () => {
  const definition = {
    key: "food.pizzeria",
    dashboard: [{ id: "orders.today", labelId: "space.metric.orders.today" }],
  };
  assert.doesNotThrow(() => assertMetricLabelsLocalized(definition, { "orders.today": 42 }));
});
