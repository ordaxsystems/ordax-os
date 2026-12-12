import assert from "node:assert/strict";
import test from "node:test";

import { validateNetworkManagementSnapshot } from "../system/contracts/network-management.mjs";
import {
  isNetworkConnectTerminalFailure,
  isNetworkConnectTimedOut,
  networkManagementFailureMessageId,
} from "../system/services/network/management-runtime.mjs";

const base = {
  wifiInterface: "wlan0", currentSsid: "Casa", savedSsid: "Casa",
  networks: [{ ssid: "Casa", signalDbm: -40, security: "wpa-psk", connected: true, saved: true }],
  ipAddress: "192.168.0.42", ipv6Address: "2804::1",
};

test("carrier-down stale snapshot is reconciled, rfkill kept", () => {
  const snapshot = validateNetworkManagementSnapshot({
    ...base, currentSsid: null,
    linkState: { state: "connected", authFailures: 0, wpaState: "COMPLETED", rfkillBlocked: true },
  });
  assert.equal(snapshot.linkState.state, "disconnected");
  assert.equal(snapshot.linkState.wpaState, "DISCONNECTED");
  assert.equal(snapshot.linkState.rfkillBlocked, true);
  assert.equal(snapshot.ipAddress, null);
  assert.equal(snapshot.networks[0].connected, false);
});

test("dhcp-failed does not present the old IP", () => {
  const snapshot = validateNetworkManagementSnapshot({
    ...base,
    linkState: { state: "dhcp-failed", authFailures: 0, wpaState: "COMPLETED" },
  });
  assert.equal(snapshot.currentSsid, "Casa");
  assert.equal(snapshot.ipAddress, null);
  assert.equal(snapshot.ipv6Address, null);
});

test("host async failure reasons are valid link states", () => {
  for (const state of ["dhcp-runtime-unavailable", "network-native-failure"]) {
    const snapshot = validateNetworkManagementSnapshot({
      ...base, currentSsid: null,
      linkState: { state, authFailures: 0, wpaState: null },
    });
    assert.equal(snapshot.linkState.state, state);
    assert.equal(isNetworkConnectTerminalFailure(state), true);
  }
});

test("connect pending clears on terminal state and on timeout", () => {
  for (const state of ["authentication-failed", "dhcp-failed",
    "network-broker-timeout", "disconnected", "no-wifi-interface"]) {
    assert.equal(isNetworkConnectTerminalFailure(state), true, state);
  }
  assert.equal(isNetworkConnectTerminalFailure("connecting"), false);
  assert.equal(isNetworkConnectTerminalFailure("connected"), false);
  const connecting = { action: "connect", ssid: "Casa", since: 1000 };
  assert.equal(isNetworkConnectTimedOut(connecting, 1000 + 50000), false);
  assert.equal(isNetworkConnectTimedOut(connecting, 1000 + 50001), true);
  assert.equal(isNetworkConnectTimedOut(null, 999999), false);
  assert.equal(
    networkManagementFailureMessageId("connect", { networkReason: "network-broker-timeout" }),
    "network.management.error.brokerTimeout",
  );
});

test("adapter connect timeout rejects instead of pending forever", async () => {
  const { createNativeNetworkManagement } = await import(
    "../system/adapters/native/network-management.mjs");
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  let posts = 0;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: "a".repeat(64) }) };
      }
      if (options.method === "GET") return { ok: true, json: async () => snapshot };
      posts += 1;
      return new Promise(() => {}); // wedged host: never answers, ignores abort
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow, { timeoutMs: 30 });
  await assert.rejects(
    port.connect({ ssid: "Casa", password: "validpassword" }),
    (error) => error.networkReason === "network-broker-timeout",
  );
  assert.equal(posts, 1, "timed-out POST is never replayed");
  // Status poll also rejects on timeout so UI catch can expire pending.
  const hangingStatus = {
    fetch: async (url) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: "a".repeat(64) }) };
      }
      return new Promise(() => {});
    },
  };
  const port2 = await createNativeNetworkManagement(hangingStatus, { timeoutMs: 30 });
  await assert.rejects(port2.status(),
    (error) => error.networkReason === "network-broker-timeout");
});
