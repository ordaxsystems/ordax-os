import assert from "node:assert/strict";
import test from "node:test";

import {
  NETWORK_MANAGEMENT_SCHEMA,
  WifiCredentialsValidationError,
  assertNetworkManagementPort,
  validateNetworkManagementSnapshot,
  validateWifiCredentials,
} from "../system/contracts/network-management.mjs";

test("network management validates bounded Wi-Fi snapshots", () => {
  const snapshot = validateNetworkManagementSnapshot({
    wifiInterface: "wlan0",
    currentSsid: "Casa",
    savedSsid: "Casa",
    networks: [
      { ssid: "Casa", signalDbm: -42, security: "wpa-psk", connected: true, saved: true },
      { ssid: "Escritório", signalDbm: -61, security: "wpa-psk", connected: false, saved: false },
    ],
  });
  assert.equal(snapshot.networks.length, 2);
  assert.equal(snapshot.currentSsid, "Casa");
  assert.ok(Object.isFrozen(snapshot.networks));
});

test("network management credentials stay input-only", () => {
  const credentials = validateWifiCredentials({ ssid: "Casa", password: "segredo123" });
  assert.equal(credentials.password, "segredo123");
  const snapshot = validateNetworkManagementSnapshot({
    wifiInterface: "wlan0",
    currentSsid: null,
    savedSsid: "Casa",
    networks: [],
    password: "must-not-cross-snapshot",
  });
  assert.equal("password" in snapshot, false);
});

test("network management rejects duplicates and invalid credentials", () => {
  assert.throws(() => validateWifiCredentials({ ssid: "Casa", password: "curta" }), WifiCredentialsValidationError);
  assert.throws(() => validateWifiCredentials({ ssid: "", password: "12345678" }), WifiCredentialsValidationError);
  assert.throws(() => validateNetworkManagementSnapshot({
    wifiInterface: "wlan0",
    currentSsid: null,
    savedSsid: null,
    networks: [
      { ssid: "Casa", signalDbm: -40, security: "wpa-psk" },
      { ssid: "Casa", signalDbm: -50, security: "wpa-psk" },
    ],
  }));
});

test("network management enforces real SSID and WPA passphrase byte limits", () => {
  assert.doesNotThrow(() => validateWifiCredentials({ ssid: "á".repeat(16), password: "12345678" }));
  assert.throws(() => validateWifiCredentials({ ssid: "á".repeat(17), password: "12345678" }));
  assert.throws(() => validateWifiCredentials({ ssid: "Casa", password: "x".repeat(64) }));
  assert.doesNotThrow(() => validateWifiCredentials({ ssid: "Casa", password: "ab".repeat(32) }));
  assert.throws(() => validateWifiCredentials({ ssid: "Casa", password: "senha\ninvalida" }));
});

test("native network adapter reports safe WPA/DHCP failures without exposing secrets", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  let reason = "dhcp-failed";
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: "012345678901234567890123456789ab" }) };
      }
      if (options.method === "GET") return { ok: true, json: async () => snapshot };
      return { ok: false, status: reason === "dhcp-failed" || reason === "untrusted-secret" ? 409 : 503,
        json: async () => ({ reason, password: "PRIVATE_VALUE" }) };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  for (const [nextReason, expected] of [["dhcp-failed", "dhcp-failed"],
    ["network-owner-unavailable", "network-owner-unavailable"],
    ["dhcp-runtime-unavailable", "dhcp-runtime-unavailable"],
    ["scan-failed", "scan-failed"],
    ["connect-failed", "connect-failed"],
    ["reconnect-failed", "reconnect-failed"],
    ["saved-network-unavailable", "saved-network-unavailable"],
    ["network-broker-unavailable", "network-broker-unavailable"],
    ["network-broker-timeout", "network-broker-timeout"],
    ["network-broker-io-failed", "network-broker-io-failed"],
    ["wifi-key-derivation-unavailable", "wifi-key-derivation-unavailable"],
    ["wifi-tools-unavailable", "wifi-tools-unavailable"],
    ["no-wifi-interface", "no-wifi-interface"],
    ["credential-save-failed", "credential-save-failed"],
    ["disconnect-state-failed", "disconnect-state-failed"],
    ["credential-delete-failed", "credential-delete-failed"],
    ["reconnect-state-failed", "reconnect-state-failed"],
    ["untrusted-secret", undefined]]) {
    reason = nextReason;
    await assert.rejects(port.connect({ ssid: "Casa", password: "validpassword" }), (error) => {
      assert.equal(error.networkReason, expected);
      assert.equal(JSON.stringify(error).includes("PRIVATE_VALUE"), false);
      return true;
    });
  }
});

test("Native Wi-Fi preserves bounded HTTP 400 input reasons before touching WPA", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const token = "a".repeat(64);
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  let reason = "network-request-invalid";
  let attempts = 0;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: token }) };
      }
      if (options.method === "GET") return { ok: true, json: async () => snapshot };
      attempts++;
      if (reason === "empty") return { ok: false, status: 400, json: async () => { throw new SyntaxError("empty"); } };
      if (reason === "network-native-response-invalid") {
        return { ok: false, status: 503, json: async () => ({ reason }) };
      }
      return { ok: false, status: 400, json: async () => ({ reason, password: "PRIVATE_VALUE" }) };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  for (const [next, expected] of [
    ["network-request-invalid", "network-request-invalid"],
    ["invalid-credentials", "invalid-credentials"],
    ["empty", "network-request-invalid"],
    ["network-native-response-invalid", "network-native-response-invalid"],
  ]) {
    reason = next;
    const prior = attempts;
    await assert.rejects(port.connect({ ssid: "Casa", password: "validpassword" }), (error) => {
      assert.equal(error.networkReason, expected);
      assert.equal(JSON.stringify(error).includes("PRIVATE_VALUE"), false);
      return true;
    });
    assert.equal(attempts, prior + 1, "a rejected POST cannot be automatically replayed");
  }
});

test("Native Wi-Fi reconnects to a rotated host grant without repeating accepted writes", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const a = "a".repeat(64);
  const b = "b".repeat(64);
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  let hostToken = a;
  let sessionReads = 0;
  let accepted = 0;
  const requests = [];
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        sessionReads += 1;
        return { ok: true, json: async () => ({ networkToken: hostToken }) };
      }
      requests.push({ method: options.method, token: options.headers["X-OrdaX-Network-Token"] });
      if (options.headers["X-OrdaX-Network-Token"] !== hostToken) {
        return { ok: false, status: 403 };
      }
      if (options.method === "GET") return { ok: true, json: async () => snapshot };
      accepted += 1;
      return { ok: true, json: async () => snapshot };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  hostToken = b; // Native host restarted after First Run loaded its network port.
  await port.connect({ ssid: "Casa", password: "validpassword" });
  assert.equal(sessionReads, 2);
  assert.equal(accepted, 1);
  assert.deepEqual(requests.slice(-2).map((entry) => entry.token), [a, b]);

  await port.reconnect();
  assert.equal(sessionReads, 2, "refreshed grant remains shared by subsequent actions");
  assert.equal(accepted, 2);
});

test("Native Wi-Fi never retries a denied action without a rotated token", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const token = "a".repeat(64);
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  let postRequests = 0;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: token }) };
      }
      if (options.method === "GET") return { ok: true, json: async () => snapshot };
      postRequests += 1;
      return { ok: false, status: 403 };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  await assert.rejects(port.connect({ ssid: "Casa", password: "validpassword" }), (error) => {
    assert.equal(error.status, 403);
    return true;
  });
  assert.equal(postRequests, 1, "403 with the same token must remain denied");
});

test("Native Wi-Fi does not replay a rejected WPA/DHCP broker action", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const token = "a".repeat(64);
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  let postRequests = 0;
  let sessionReads = 0;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        sessionReads += 1;
        return { ok: true, json: async () => ({ networkToken: token }) };
      }
      if (options.method === "GET") return { ok: true, json: async () => snapshot };
      postRequests += 1;
      return { ok: false, status: 409, json: async () => ({ reason: "authentication-failed" }) };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  await assert.rejects(port.connect({ ssid: "Casa", password: "validpassword" }), (error) => {
    assert.equal(error.networkReason, "authentication-failed");
    return true;
  });
  assert.equal(postRequests, 1);
  assert.equal(sessionReads, 1);
});

test("Native Wi-Fi classifies localhost failure and malformed successful response without replay", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const token = "a".repeat(64);
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  let mode = "transport";
  let attempts = 0;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: token }) };
      }
      if (options.method === "GET") return { ok: true, json: async () => snapshot };
      attempts += 1;
      if (mode === "transport") throw new TypeError("private transport exception");
      if (mode === "invalid-snapshot") return { ok: true, json: async () => ({ password: "secret" }) };
      if (mode === "missing-endpoint") return { ok: false, status: 404 };
      return { ok: false, status: 503, json: async () => { throw new SyntaxError("missing body"); } };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  for (const [nextMode, reason] of [
    ["transport", "network-host-unreachable"],
    ["invalid-snapshot", "network-snapshot-invalid"],
    ["missing-endpoint", "network-endpoint-unavailable"],
    ["native-503", "network-native-failure"],
  ]) {
    mode = nextMode;
    const before = attempts;
    await assert.rejects(port.connect({ ssid: "Casa", password: "validpassword" }), (error) => {
      assert.equal(error.networkReason, reason);
      assert.equal(String(error.message).includes("secret"), false);
      assert.equal(String(error.message).includes("private"), false);
      return true;
    });
    assert.equal(attempts, before + 1, "a possibly accepted POST cannot be replayed");
  }
});

test("Native Wi-Fi identifies an unavailable session without leaking its contents", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const fakeWindow = {
    fetch: async () => ({ ok: false, status: 503 }),
  };
  await assert.rejects(createNativeNetworkManagement(fakeWindow), (error) => {
    assert.equal(error.networkReason, "network-session-unavailable");
    return true;
  });
});

test("network management port has explicit bounded actions", () => {
  const port = {
    schema: NETWORK_MANAGEMENT_SCHEMA,
    status() {},
    scan() {},
    connect() {},
    disconnect() {},
    forget() {},
    reconnect() {},
  };
  assert.equal(assertNetworkManagementPort(port), port);
  assert.equal("shell" in port, false);
});

test("Native Wi-Fi keeps a proven live busy controller available after transient first status timeout", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  const token = "a".repeat(64);
  let mode = "busy";
  let reads = 0;
  let posts = 0;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: token }) };
      }
      if (options.method === "POST") {
        posts += 1;
        return { ok: false, status: 503, json: async () => ({ reason: "network-broker-timeout" }) };
      }
      reads += 1;
      if (mode === "busy") {
        return { ok: false, status: 503, json: async () => ({ reason: "network-broker-timeout" }) };
      }
      if (mode === "no-radio") {
        return { ok: false, status: 503, json: async () => ({ reason: "no-wifi-interface" }) };
      }
      if (mode === "unknown") {
        return { ok: false, status: 503, json: async () => ({ reason: "untrusted-reason" }) };
      }
      return { ok: true, json: async () => snapshot };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  assert.equal(reads, 1, "a transient initial read is not retried behind the boot curtain");
  assert.equal(posts, 0);
  mode = "healthy";
  assert.deepEqual(await port.status(), { ...snapshot, linkState: null, ipAddress: null, ipv6Address: null });
  assert.equal(reads, 2, "the same port reads the recovered real controller");
  mode = "busy";
  await assert.rejects(port.connect({ ssid: "Casa", password: "validpassword" }), error => {
    assert.equal(error.networkReason, "network-broker-timeout");
    return true;
  });
  assert.equal(posts, 1, "a mutating action is never automatically replayed");

  // No adapter at probe time is a re-probable state, not a frozen absent
  // capability: the same port must observe a later hotplug insertion.
  mode = "no-radio";
  const hotplugPort = await createNativeNetworkManagement(fakeWindow);
  await assert.rejects(hotplugPort.status(), error => {
    assert.equal(error.networkReason, "no-wifi-interface");
    return true;
  });
  mode = "healthy";
  assert.deepEqual(await hotplugPort.status(), { ...snapshot, linkState: null, ipAddress: null, ipv6Address: null });
  mode = "unknown";
  await assert.rejects(createNativeNetworkManagement(fakeWindow), error => {
    assert.equal(error.networkReason, "network-native-failure");
    return true;
  });
});

test("Native Wi-Fi retains verified WLAN operations across cold-boot broker restart without replaying actions", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const snapshot = { wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [] };
  const token = "c".repeat(64);
  let mode = "supervisor-restarting";
  let statusReads = 0;
  let attemptedWrites = 0;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: token }) };
      }
      if (options.method === "GET") {
        statusReads++;
        if (mode === "no-wlan") return { ok: false, status: 503, json: async () => ({ reason: "no-wifi-interface" }) };
        if (mode === "unknown") return { ok: false, status: 503, json: async () => ({ reason: "untrusted-secret" }) };
        if (mode === "supervisor-restarting") return { ok: false, status: 503, json: async () => ({ reason: "network-broker-unavailable" }) };
        return { ok: true, json: async () => snapshot };
      }
      attemptedWrites++;
      return { ok: false, status: 503, json: async () => ({ reason: "network-broker-unavailable", password: "PRIVATE" }) };
    },
  };
  const management = await createNativeNetworkManagement(fakeWindow);
  assert.equal(statusReads, 1, "bootstrap must not poll or pretend the unavailable broker responded");
  await assert.rejects(management.connect({ ssid: "Casa", password: "12345678" }), error => {
    assert.equal(error.networkReason, "network-broker-unavailable");
    assert.equal(JSON.stringify(error).includes("PRIVATE"), false);
    return true;
  });
  assert.equal(attemptedWrites, 1, "a failed connection must not replay");
  mode = "ready";
  assert.deepEqual(await management.status(), { ...snapshot, linkState: null, ipAddress: null, ipv6Address: null });
  assert.equal(statusReads, 2, "recovery uses the same Native port, not a parallel owner");
  // Boot without an adapter keeps a re-probable port (hotplug insertion
  // must not require a Surface restart); unverified failures fail closed.
  mode = "no-wlan";
  const hotplug = await createNativeNetworkManagement(fakeWindow);
  mode = "ready";
  assert.deepEqual(await hotplug.status(), { ...snapshot, linkState: null, ipAddress: null, ipv6Address: null });
  mode = "unknown";
  await assert.rejects(createNativeNetworkManagement(fakeWindow), error => {
    assert.equal(error.networkReason, "network-native-failure");
    return true;
  });
});

test("Native Wi-Fi port survives boot without adapter and enables management on hotplug", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const token = "d".repeat(64);
  const absent = {
    wifiInterface: null, currentSsid: null, savedSsid: null, networks: [],
    unavailableReason: "no-wlan-interface",
  };
  const present = {
    wifiInterface: "wlan0", currentSsid: null, savedSsid: null,
    networks: [{ ssid: "Casa", signalDbm: -40, security: "wpa-psk", connected: false, saved: false }],
  };
  let inserted = false;
  let reads = 0;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: token }) };
      }
      reads += 1;
      if (!inserted && options.method === "POST") {
        return { ok: false, status: 503, json: async () => ({ reason: "no-wifi-interface" }) };
      }
      return { ok: true, json: async () => (inserted ? present : absent) };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  assert.equal(reads, 1, "initial probe happens once, without polling");
  assert.deepEqual(await port.status(), { ...absent, linkState: null, ipAddress: null, ipv6Address: null });
  await assert.rejects(port.scan(), error => {
    assert.equal(error.networkReason, "no-wifi-interface");
    return true;
  });
  inserted = true; // USB Wi-Fi adapter plugged in after boot.
  assert.deepEqual(await port.status(), { ...present, linkState: null, ipAddress: null, ipv6Address: null });
  assert.deepEqual(await port.scan(), { ...present, linkState: null, ipAddress: null, ipv6Address: null });
});

test("open networks and bounded linkState cross the contract without secrets", () => {
  const snapshot = validateNetworkManagementSnapshot({
    wifiInterface: "wlan0",
    currentSsid: null,
    savedSsid: null,
    networks: [
      { ssid: "Livre", signalDbm: -50, security: "open", connected: false, saved: false },
    ],
    linkState: { state: "connecting", authFailures: 2, wpaState: "ASSOCIATING", psk: "PRIVATE" },
  });
  assert.equal(snapshot.networks[0].security, "open");
  assert.deepEqual(snapshot.linkState, { state: "connecting", authFailures: 2, wpaState: "ASSOCIATING", rfkillBlocked: false });
  assert.equal(JSON.stringify(snapshot).includes("PRIVATE"), false);
  assert.equal(validateWifiCredentials({ ssid: "Livre", password: "" }).password, "");
  assert.throws(() => validateWifiCredentials({ ssid: "Casa", password: "curta" }), WifiCredentialsValidationError);
  assert.throws(() => validateNetworkManagementSnapshot({
    wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [],
    linkState: { state: "evil", authFailures: 0, wpaState: null },
  }));
  assert.throws(() => validateNetworkManagementSnapshot({
    wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [],
    linkState: { state: "connected", authFailures: 10000, wpaState: null },
  }));
  const absent = validateNetworkManagementSnapshot({
    wifiInterface: null, currentSsid: null, savedSsid: null, networks: [],
    unavailableReason: "no-wlan-interface",
    linkState: { state: "no-wifi-interface", authFailures: 0, wpaState: null },
  });
  assert.equal(absent.linkState.state, "no-wifi-interface");
  const addressed = validateNetworkManagementSnapshot({
    wifiInterface: "wlan0", currentSsid: "Casa", savedSsid: null, networks: [],
    linkState: { state: "disconnected", authFailures: 0, wpaState: "INACTIVE", rfkillBlocked: true },
    ipAddress: "192.168.0.42", ipv6Address: "2804::1",
  });
  assert.equal(addressed.linkState.rfkillBlocked, true);
  assert.equal(addressed.ipAddress, "192.168.0.42");
  assert.equal(addressed.ipv6Address, "2804::1");
  assert.throws(() => validateNetworkManagementSnapshot({
    wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [],
    ipAddress: "999.1.1.1",
  }));
  assert.throws(() => validateNetworkManagementSnapshot({
    wifiInterface: "wlan0", currentSsid: null, savedSsid: null, networks: [],
    linkState: { state: "connected", authFailures: 0, wpaState: null, rfkillBlocked: "yes" },
  }));
});

test("native adapter connects open network and returns connecting snapshot", async () => {
  const { createNativeNetworkManagement } = await import("../system/adapters/native/network-management.mjs");
  const connecting = {
    wifiInterface: "wlan0", currentSsid: null, savedSsid: null,
    networks: [{ ssid: "Livre", signalDbm: -50, security: "open", connected: false, saved: false }],
    linkState: { state: "connecting", authFailures: 0, wpaState: null },
  };
  let posted = null;
  const fakeWindow = {
    fetch: async (url, options) => {
      if (url === "/__ordax/native/session") {
        return { ok: true, json: async () => ({ networkToken: "a".repeat(64) }) };
      }
      if (options.method === "POST") posted = JSON.parse(options.body);
      return { ok: true, json: async () => connecting };
    },
  };
  const port = await createNativeNetworkManagement(fakeWindow);
  const snapshot = await port.connect({ ssid: "Livre", password: "" });
  assert.equal(posted.password, "");
  assert.equal(snapshot.linkState.state, "connecting");
});
