import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { validateUpdateStatusSnapshot } from "../system/contracts/update-status.mjs";

const base = Object.freeze({
  sourceSha: "c96ec366c2be32e08b3dae924d9cd380cb60663c",
  status: "running",
  phase: "idle",
  applyMode: "none",
});
const receipt = Object.freeze({
  lastAction: "shutdown",
  lastStatus: "failed",
  lastStage: "root-readonly",
  lastFailure: "remount-failed",
  lastMountError: "device-busy",
});

test("Surface retains bounded, immutable host power receipts in update watcher state", () => {
  const result = validateUpdateStatusSnapshot({ ...base, hostPower: receipt });
  assert.deepEqual(result.hostPower, receipt);
  assert.equal(Object.isFrozen(result.hostPower), true);
});

test("older or Stable/MVP update snapshots remain compatible", () => {
  assert.equal(validateUpdateStatusSnapshot(base).hostPower, null);
  assert.equal(validateUpdateStatusSnapshot({
    ...base,
    hostPower: {
      lastAction: "shutdown", lastStatus: "failed",
      lastStage: "root-readonly", lastFailure: "remount-failed",
    },
  }).hostPower.lastMountError, "unavailable");
});

test("unexpected power code is never accepted into diagnostic presentation", () => {
  for (const [field, malicious] of [
    ["lastAction", "shutdown;rm -rf /"],
    ["lastStatus", "success"],
    ["lastStage", "/state/ordax/private"],
    ["lastFailure", "secret-token"],
    ["lastMountError", "device-busy: PRIVATE_SECRET"],
  ]) {
    assert.throws(
      () => validateUpdateStatusSnapshot({
        ...base,
        hostPower: { ...receipt, [field]: malicious },
      }),
      TypeError,
    );
  }
});

test("System updates exposes exact canonical receipt keys without any new power action", () => {
  const source = readFileSync(
    new URL("../system/surface/ui/system-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  // Receipt keys stay exposed, collapsed under Technical details, and
  // unavailable/unknown values are never rendered as raw facts.
  assert.ok(source.includes("const power = updateSnapshot.hostPower ?? {}"));
  assert.ok(source.includes('["power.last_mount_error", power.lastMountError]'));
  for (const field of ["lastAction", "lastStatus", "lastStage", "lastFailure"]) {
    const key = `power.last_${field.slice(4).toLowerCase()}`;
    assert.ok(source.includes(`["${key}", power.${field}]`));
  }
  assert.ok(source.includes('!["", "unknown", "unavailable"].includes(value)'));
  assert.ok(!source.includes("addFact(t(\"system.updates.fact.diagnostic\"), updateSnapshot.lastError)"));
});

test("Updates page translates diagnostic tokens and announces state", () => {
  const source = readFileSync(
    new URL("../system/surface/ui/system-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  assert.ok(source.includes('"remote-check-failed": "system.updates.diagnostic.remoteCheck"'));
  assert.ok(source.includes('"system.updates.diagnostic.generic"'));
  const kit = readFileSync(new URL("../system/surface/ui/page-kit.mjs", import.meta.url), "utf8");
  assert.ok(kit.includes('copy.setAttribute("aria-live", "polite")'), "the status says its news aloud");
  assert.ok(source.includes("kit.status({"));
  assert.ok(source.includes('"system.updates.hero.networkOffline"'));
  assert.ok(source.includes('"system.updates.manual.resultFailed"'));
  // Detailed Supervisor classification + completion time reach the page;
  // raw reason code stays in technical detail only.
  assert.ok(source.includes('"remote-check-dns"'));
  assert.ok(source.includes('"remote-check-runtime-unavailable"'));
  assert.ok(source.includes("REMOTE_CHECK_REASON_MESSAGE_IDS"));
  assert.ok(source.includes('"system.updates.diagnostic.remoteCheckReason.dns"'));
  assert.ok(source.includes('"system.updates.diagnostic.remoteCheckReason.diskFull"'));
  assert.ok(source.includes("updateSnapshot.manualCheckCompletedAt"));
  assert.ok(source.includes('["remote_check_reason"'));
});

test("Updates page reads dev Base resolution defensively (age + reason)", () => {
  const source = readFileSync(
    new URL("../system/surface/ui/system-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  // Supervisor publishes baseResolution (from dev-base-resolution.json);
  // UI stays silent without it (old snapshot) and lights up when present.
  assert.ok(source.includes("snapshot?.baseResolution ?? snapshot?.devBaseResolution"));
  assert.ok(source.includes("BASE_RESOLUTION_REASON_MESSAGE_IDS"));
  assert.ok(source.includes("exact-unpublished-newer-published"));
  assert.ok(source.includes('"system.updates.baseResolution.waitingAge"'));
  assert.ok(source.includes('["base_resolution_age_seconds"'));
  assert.ok(source.includes('["base_resolution_reason"'));
});
