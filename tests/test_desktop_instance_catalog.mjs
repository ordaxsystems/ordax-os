// Cross-check: the Desktop capability catalog (desktop-instance.cjs) must
// agree with the contract files that own each schema id. The catalog is
// the SSOT for "what this Desktop instance claims"; the contracts are the
// SSOT for the schema definitions. If a contract renames a schema and the
// catalog is not updated, this test fails instead of the digest silently
// claiming a capability that no longer exists under that name.
//
// Only schema ids exported from their contract files can be cross-checked
// here. The Surface schemas are module-private constants in
// surface-runtime-bridge.mjs, exported for this test under explicit names;
// Files, the observation routes and Local AI have no versioned schema in
// this repo and are deliberately not in the catalog (see
// desktop/docs/MCP-INSTANCE-BINDING.md).
import assert from "node:assert/strict";
import test from "node:test";
import { createRequire } from "node:module";
import {
  DESKTOP_INTELLIGENCE_REQUEST_SCHEMA,
} from "../system/contracts/desktop-intelligence.mjs";
import { INTELLIGENCE_PORT_SCHEMA } from "../system/contracts/intelligence.mjs";
import {
  DESKTOP_SURFACE_STATE_SCHEMA,
  DESKTOP_SURFACE_COMMAND_SCHEMA,
  DESKTOP_SURFACE_PROJECT_LINKS_SCHEMA,
} from "../system/adapters/desktop/surface-runtime-bridge.mjs";

const require = createRequire(import.meta.url);
const {
  DESKTOP_CATALOG,
  DESKTOP_INSTANCE_SCHEMA,
  computeDesktopCatalogDigest,
} = require("../desktop/desktop-instance.cjs");
const { DESKTOP_HEALTH_SCHEMA } =
  require("../desktop/desktop-health.cjs");

test("Desktop capability catalog matches its contract schema ids", () => {
  const byName = new Map(
    DESKTOP_CATALOG.map((entry) => [entry.name, entry.schema]),
  );
  assert.equal(byName.get("ordax.surface.status"), DESKTOP_SURFACE_STATE_SCHEMA);
  assert.equal(byName.get("ordax.surface.open"), DESKTOP_SURFACE_COMMAND_SCHEMA);
  assert.equal(
    byName.get("ordax.surface.project-links"),
    DESKTOP_SURFACE_PROJECT_LINKS_SCHEMA,
  );
  assert.equal(
    byName.get("ordax.intelligence.respond"),
    DESKTOP_INTELLIGENCE_REQUEST_SCHEMA,
  );
  assert.equal(
    byName.get("ordax.intelligence.snapshot"),
    INTELLIGENCE_PORT_SCHEMA,
  );
  assert.equal(byName.get("ordax.desktop.health"), DESKTOP_HEALTH_SCHEMA);
  assert.equal(byName.get("ordax.desktop.instance"), DESKTOP_INSTANCE_SCHEMA);
  assert.equal(byName.size, DESKTOP_CATALOG.length, "no duplicate names");
  assert.equal(
    computeDesktopCatalogDigest(),
    computeDesktopCatalogDigest(DESKTOP_CATALOG),
    "the published digest derives from this exact catalog",
  );
});
