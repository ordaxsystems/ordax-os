import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { projectHomeSyncStatus } from "../system/surface/ui/home-sync-presentation.mjs";

// Backup sweep guard: backup controls may only be promised when a real
// backup/restore host port backs them (owner-direct backup port over
// owner_state_backup.py). The product contracts keep *cloud* backup as a
// future value category; sync/continuity stays honest: an empty local
// queue is never presented as a completed cloud backup.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

test("backup controls are not promised without a host port", () => {
  const portExists =
    existsSync(join(root, "system/contracts/backup.mjs")) ||
    existsSync(join(root, "system/contracts/backup-restore.mjs")) ||
    existsSync(join(root, "system/contracts/data-backup.mjs")) ||
    (existsSync(join(root, "system/surface/runtime/owner_state_backup.py")) &&
      readFileSync(join(root, "system/composition/native/owner-direct.mjs"), "utf8")
        .includes("/__ordax/native/owner-backup"));
  if (portExists) return; // a real port may back real controls
  const promise =
    /backup|restoreData|backupNow|lastBackup|settings\.backup\.|account\.backup\./i;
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
});

test("contracts keep backup a future, unpriced category", () => {
  const site = JSON.parse(
    readFileSync(join(root, "docs/contracts/public-site.json"), "utf8"),
  );
  const availability = JSON.stringify(site);
  assert.match(availability, /"backup":\s*"coming-soon"/);
  const quotas = JSON.parse(
    readFileSync(join(root, "docs/contracts/service-quotas.json"), "utf8"),
  );
  const backupQuota = JSON.stringify(quotas).match(
    /"key":\s*"backup\.bytes"[^}]*"commercial_value_assigned":\s*false/,
  );
  assert.ok(backupQuota, "backup.bytes quota stays commercially unassigned");
});

test("empty sync queue is never presented as backed up", () => {
  const translate = (id) => id;
  const base = {
    pendingMutationCount: 0,
    queuePersistence: "device",
    trackedDataClasses: [],
  };
  const signedIn = { state: "signed-in" };
  // Host required / continuity inactive: no success claim.
  for (const snapshot of [
    { ...base, transport: "host-required", accountContinuity: "not-active" },
    { ...base, transport: "available", accountContinuity: "not-active" },
    { ...base, transport: "host-required", accountContinuity: "active" },
  ]) {
    const status = projectHomeSyncStatus(
      snapshot, "ready", signedIn, translate, "pt-BR",
    );
    assert.notEqual(status.state, "success");
    assert.notEqual(status.text, "home.status.sync.current");
  }
  // Only active continuity over an available transport may claim current.
  const current = projectHomeSyncStatus(
    { ...base, transport: "available", accountContinuity: "active" },
    "ready", signedIn, translate, "pt-BR",
  );
  assert.equal(current.state, "success");
  // Account copy keeps the same honesty in words.
  const account = readFileSync(
    join(root, "system/services/i18n/catalog/account.mjs"), "utf8",
  );
  assert.match(account, /account\.card\.noPending\.detail[^]*não prova que exista uma conta ou nuvem sincronizada/);
});
