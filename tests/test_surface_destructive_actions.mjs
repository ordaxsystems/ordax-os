import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

// Destructive-action guard: a confirmation must name its target and the
// safe choice (cancel) must be the initially focused control, so a stray
// Enter after arming a confirmation never executes the destructive action.
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFile(resolve(ROOT, path), "utf8");

const memory = await read("system/surface/ui/memory-review-controls.mjs");
assert.ok(
  !memory.includes('"memoryReviewRemoveConfirm",\n        pendingRemovalId,\n      )?.focus'),
  "memory remove confirmation must not focus the destructive confirm",
);
assert.ok(
  memory.includes('"memoryReviewRemoveCancel"'),
  "memory remove confirmation focuses cancel",
);
assert.ok(
  !memory.includes('querySelector("button[data-memory-review-clear-confirm]")?.focus'),
  "memory clear-all confirmation must not focus the destructive confirm",
);
assert.ok(
  memory.includes('querySelector("button[data-memory-review-clear-cancel]")?.focus'),
  "memory clear-all confirmation focuses cancel",
);

const store = await read("system/surface/ui/store-overview-controls.mjs");
assert.ok(
  !store.includes('querySelector("[data-store-confirm-remove]")?.focus'),
  "store removal confirmation must not focus the destructive confirm",
);
assert.ok(
  store.includes('querySelector("[data-store-cancel-remove]")?.focus'),
  "store removal confirmation focuses cancel",
);
assert.ok(
  store.includes('t("store.remove.confirmTitle", { app: entry.title })'),
  "store removal confirmation names the application",
);

const power = await read("system/surface/ui/power-controls.mjs");
assert.ok(
  power.includes("confirming = action;")
    && power.includes("toggle.focus({ preventScroll: true });"),
  "arming a power confirmation moves focus off the destructive button",
);

const settings = await read("system/surface/ui/settings-overview-controls.mjs");
assert.ok(
  settings.includes("networkForgetConfirmationSsid"),
  "forgetting a saved network requires an armed confirmation",
);
assert.ok(
  settings.includes('t("settings.network.forget.prompt", {'),
  "forget confirmation names the SSID",
);
assert.ok(
  settings.includes('action === "forget-confirm"'),
  "forget only executes from the confirmation control",
);

const members = await read(
  "system/surface/workspace/components/central/space-members-panel.tsx",
);
assert.ok(
  !members.includes("window.confirm('Remover este membro do Space?')"),
  "member removal confirmation must name the member and the Space",
);
assert.ok(
  members.includes("member.userId") && members.includes("activeSpaceName"),
  "member removal confirmation names member and Space",
);

console.log("SURFACE_DESTRUCTIVE_ACTIONS=PASS");
