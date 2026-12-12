import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Migration sweep guard: the Surface has no data-migration / import-data
// host port today. The owner backup/restore port (owner-direct backup
// export/inspect/restore over owner_state_backup.py, covered by the
// backup sweep) moves an OrdaX state archive, not a migration/import
// flow from another system, so it does not back migration copy. The
// only import-shaped control is the disabled Web
// resource-app "Importar" button (service not connected), and the only
// migration copy says importing Web preferences is not available yet.
// Internal state migrations (legacy -> Native, memory format evolution)
// are service-owned, fail closed on divergence, never overwrite existing
// state and never let partial state become active; no Surface code
// consumes them. The Surface must not promise a migration/import flow
// (partial results named, overwrite warned, success only with proof)
// without that port. File upload/importFile is covered by its own sweep.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

test("migration/import-data flow is not promised without a host port", () => {
  const portExists = [
    "data-migration.mjs",
    "migration.mjs",
    "data-import.mjs",
    "device-transfer.mjs",
  ].some((name) => existsSync(join(root, "system/contracts", name)));
  if (portExists) return; // a real port may back a real flow
  const promise =
    /migrar|migração|dataMigration|migrateData|importData|importar dados|transferir dados|transferência de dados|settings\.migration\.|settings\.import\.|import from|migrate from/i;
  const offenders = [];
  const scanned = [
    ...walk(join(root, "system/surface/ui")),
    ...walk(join(root, "system/surface/workspace")),
    ...walk(join(root, "system/services/preferences")),
    ...walk(join(root, "system/services/i18n/catalog")),
  ].filter((path) => /\.(mjs|tsx|ts)$/.test(path));
  for (const path of scanned) {
    if (promise.test(readFileSync(path, "utf8"))) {
      offenders.push(path.slice(root.length));
    }
  }
  assert.deepEqual(offenders, []);
  // The one import-shaped control stays disabled with its service named
  // not connected, so it cannot read as a working import.
  const appContent = readFileSync(
    join(root, "system/surface/workspace/components/web/app-content.tsx"),
    "utf8",
  );
  assert.match(appContent, /<Button disabled size="sm" aria-label=\{t\('web\.shell\.resource\.newDisabledAria'[^>]*title=\{t\('web\.shell\.serviceNotConnected'\)\}>/);
  assert.match(appContent, /'web\.shell\.resource\.import'/);
  assert.match(appContent, /web\.shell\.serviceNotConnected/);
});

test("web-preferences import stays named unavailable in every locale", () => {
  const firstRun = readFileSync(
    join(root, "system/services/i18n/first-run.mjs"),
    "utf8",
  );
  for (const unavailable of [
    "A importação das preferências da Web ainda não está disponível.",
    "Importing Web preferences is not available yet.",
    "La importación de preferencias web aún no está disponible.",
    "Der Import von Web-Einstellungen ist noch nicht verfügbar.",
    "L’importation des préférences Web n’est pas encore disponible.",
  ]) {
    assert.ok(firstRun.includes(unavailable), unavailable);
  }
});

test("internal state migrations fail closed and never overwrite", () => {
  const project = JSON.parse(
    readFileSync(
      join(root, "docs/contracts/project-native-state.json"),
      "utf8",
    ),
  );
  assert.equal(project.migration_policy.divergence_fails_closed, true);
  assert.equal(project.migration_policy.automatic_conflict_winner, null);
  assert.equal(project.migration_policy.legacy_deleted_by_migration, false);
  const personal = JSON.parse(
    readFileSync(
      join(root, "docs/contracts/personal-ordax-native-state.json"),
      "utf8",
    ),
  );
  assert.equal(
    personal.migration_policy.existing_native_state_overwrite,
    false,
  );
  assert.equal(
    personal.migration_policy.divergent_native_and_legacy_state,
    "fail-closed",
  );
  assert.equal(
    personal.migration_policy.successful_or_racing_create_requires_exact_readback,
    true,
  );
  const evolution = JSON.parse(
    readFileSync(join(root, "docs/contracts/state-evolution.json"), "utf8"),
  );
  assert.equal(
    evolution.migration_rules.partial_migration_must_not_become_active_state,
    true,
  );
  assert.equal(evolution.migration_rules.migration_inputs_are_validated, true);
  assert.equal(
    evolution.migration_rules.migration_outputs_are_validated,
    true,
  );
});
