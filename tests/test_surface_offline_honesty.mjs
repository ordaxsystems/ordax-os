import { readFileSync } from "node:fs";
import test from "node:test";
import assert from "node:assert/strict";

// Offline honesty anchors: every Surface area that depends on a remote
// port must keep its stale/error/idempotency mechanism. Removing one
// anchor means that area can present old state as current, lose user
// data, or duplicate a send after reconnect. The anchors are the exact
// message ids and guards that implement the honesty, not copy text.
const ANCHORS = [
  // Connectivity badge: failed read renders the last snapshot as stale,
  // never as current connected.
  ["system/surface/ui/network-tray-controls.mjs", "network.tray.stale.label"],
  ["system/surface/ui/network-tray-controls.mjs", 'lastObservation = stale ? "stale" : "current"'],
  // Quick panel: stale management snapshot is labelled stale with the
  // last-read time; a failed read is a warning, never a barrier (actions
  // stay enabled, scan/retry is the explicit recovery).
  ["system/surface/ui/network-quick-panel.mjs", "network.quick.summary.staleLabel"],
  ["system/surface/ui/network-quick-panel.mjs", "network.quick.networksStale"],
  ["system/surface/ui/network-quick-panel.mjs", "A failed read is a warning, never a barrier"],
  // Settings network: stale interfaces/management are labelled with the
  // last successful read time; connector failure is visible feedback.
  ["system/surface/ui/settings-overview-controls.mjs", "settings.network.management.stale"],
  ["system/surface/ui/settings-overview-controls.mjs", "settings.network.interfaces.stale"],
  ["system/surface/ui/settings-overview-controls.mjs", "settings.connector.error"],
  // Home status: online/offline events invalidate cached indicators and
  // re-read; pending sync work stays visible while transport is down.
  ["system/surface/ui/home-status.mjs", 'addEventListener("offline", onRefresh'],
  ["system/surface/ui/home-status.mjs", 'addEventListener("online", onRefresh'],
  ["system/surface/ui/home-sync-presentation.mjs", "home.status.sync.pendingMany"],
  ["system/surface/ui/home-pending.mjs", "home.pending.sync.transport.unavailable"],
  // Account Space creation: an unconfirmed write keeps its idempotency
  // key and fields; retry never repeats an accepted mutation blindly.
  ["system/surface/ui/account-overview-controls.mjs", "createUnconfirmed"],
  ["system/surface/ui/account-overview-controls.mjs", "account.spaces.create.retryUnconfirmed"],
  // Space members: uncertain membership actions retain their retry key.
  ["system/surface/workspace/components/central/space-members-panel.tsx", "retain uncertain retry keys"],
  // Store lifecycle: an uncertain request keeps its receipt so retry
  // reuses the same requestId instead of duplicating the send.
  ["system/surface/ui/store-overview-controls.mjs", "uncertainRequestIds"],
  ["system/surface/ui/store-experience.mjs", "store.presentation.failed"],
  // Web account: offline blocks identity actions and refresh, with the
  // session explicitly marked possibly outdated.
  ["system/surface/workspace/components/central/primitives.tsx", "connectivity === 'offline'"],
  ["system/surface/workspace/components/central/desktop.tsx", "disabled={offline || loading || refreshPending}"],
  // First-run: network/identity failure keeps local offline setup open.
  ["system/surface/ui/first-run.mjs", "Continuar offline"],
  // Manual update check failure is reported, not swallowed.
  ["system/surface/ui/system-overview-controls.mjs", "system.updates.manual.failed"],
];

test("offline honesty anchors remain in every remote-dependent Surface area", () => {
  const missing = [];
  for (const [file, anchor] of ANCHORS) {
    const source = readFileSync(new URL("../" + file, import.meta.url), "utf8");
    if (!source.includes(anchor)) missing.push(`${file}: ${anchor}`);
  }
  assert.deepEqual(missing, [], "offline honesty anchor removed:\n" + missing.join("\n"));
});
