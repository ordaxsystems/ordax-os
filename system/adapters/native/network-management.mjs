import { readNativeSession } from "./session-read.mjs";

import {
  NETWORK_MANAGEMENT_SCHEMA,
  assertNetworkManagementPort,
  validateNetworkManagementSnapshot,
  validateWifiCredentials,
} from "../../contracts/network-management.mjs";


const NETWORK_ENDPOINT = "/__ordax/native/network-management";
const TOKEN_HEADER = "X-OrdaX-Network-Token";

// Keep transport/protocol failures distinct from WPA and DHCP errors. Never
// expose fetch exceptions, SSIDs, credentials or native response bodies.
function nativeNetworkFailure(reason) {
  const error = new Error("Native Wi-Fi request did not yield a verified result");
  error.networkReason = reason;
  return error;
}

// Every request is deadline-bounded: a wedged host fetch must reject so
// callers clear their pending/connecting state instead of disabling the
// network controls forever. Budgets sit above the host's own timeouts
// (scan 20s, other broker actions 12s, connect answers immediately).
const REQUEST_TIMEOUT_MS = Object.freeze({
  status: 8000, scan: 25000, connect: 15000, reconnect: 15000,
  disconnect: 18000, forget: 18000,
});

function withDeadline(promise, timeoutMs, reason) {
  let timer = null;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => reject(nativeNetworkFailure(reason)), timeoutMs);
  });
  return Promise.race([promise, deadline]).finally(() => clearTimeout(timer));
}

async function readNetworkToken(windowRef, timeoutMs = REQUEST_TIMEOUT_MS.status) {
  let response;
  try {
    response = await withDeadline(
      readNativeSession(windowRef), timeoutMs, "network-broker-timeout");
  } catch (error) {
    if (error?.networkReason === "network-broker-timeout") throw error;
    throw nativeNetworkFailure("network-session-unavailable");
  }
  if (!response.ok || typeof response.payload?.networkToken !== "string"
      || response.payload.networkToken.length < 16) {
    throw nativeNetworkFailure("network-session-unavailable");
  }
  return response.payload.networkToken;
}

async function fetchNetwork(windowRef, options, timeoutMs) {
  const controller = typeof AbortController === "function"
    ? new AbortController() : null;
  if (controller) options.signal = controller.signal;
  try {
    // Race as well as abort: a fetch that ignores the signal must not
    // keep the caller's pending state alive past the deadline. The
    // possibly-accepted POST is never replayed after a timeout.
    return await withDeadline(
      windowRef.fetch(NETWORK_ENDPOINT, options),
      timeoutMs, "network-broker-timeout",
    ).catch((error) => {
      if (error?.networkReason === "network-broker-timeout") {
        controller?.abort();
      }
      throw error;
    });
  } catch (error) {
    if (error?.networkReason === "network-broker-timeout") throw error;
    // A failed localhost transport cannot be interpreted as wrong Wi-Fi credentials.
    // Never replay a possibly accepted POST after a transport failure.
    throw nativeNetworkFailure("network-host-unreachable");
  }
}

export async function createNativeNetworkManagement(
  windowRef = globalThis.window, { timeoutMs = null } = {},
) {
  if (!windowRef || typeof windowRef.fetch !== "function") {
    throw new TypeError("Native network management adapter requires window.fetch");
  }
  if (timeoutMs !== null && (!Number.isFinite(timeoutMs) || timeoutMs <= 0)) {
    throw new TypeError("Native network management timeout must be positive");
  }
  const budgetFor = (action) => timeoutMs ?? REQUEST_TIMEOUT_MS[action ?? "status"];

  let token = await readNetworkToken(windowRef, budgetFor("status"));

  const request = async (method, action = null, payload = {}) => {
    const budget = budgetFor(action);
    const options = {
      method,
      cache: "no-store",
      credentials: "same-origin",
      headers: { [TOKEN_HEADER]: token },
    };
    if (method === "POST") {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify({ action, ...payload });
    }
    let response = await fetchNetwork(windowRef, options, budget);
    if (response.status === 403) {
      // The Native host can restart while First Run remains open, rotating
      // its independent network grant. 403 occurs before any Wi-Fi action;
      // retry only when an authenticated session supplies a DIFFERENT token.
      // Do not repeat an action that reached the broker (409/503/timeout).
      const refreshedToken = await readNetworkToken(windowRef, budget);
      if (refreshedToken !== token) {
        token = refreshedToken;
        options.headers[TOKEN_HEADER] = token;
        response = await fetchNetwork(windowRef, options, budget);
      }
    }
    if (!response.ok) {
      const error = new Error(`Native network management request failed: ${response.status}`);
      error.status = response.status;
      if ([400, 409, 503].includes(response.status) &&
          (method === "POST" || response.status === 503)) {
        // Only allowlisted, non-secret reason codes cross the Native boundary.
        try {
          const body = await withDeadline(response.json(), budget, "network-broker-timeout");
          if (["authentication-failed", "dhcp-failed", "supplicant-start-failed",
               "network-owner-unavailable", "dhcp-runtime-unavailable",
               "scan-failed", "connect-failed", "reconnect-failed",
               "saved-network-unavailable",
               "network-broker-unavailable",
               "network-broker-timeout", "network-broker-io-failed",
               "wifi-tools-unavailable", "wifi-key-derivation-unavailable", "no-wifi-interface",
               "credential-save-failed", "disconnect-state-failed",
               "credential-delete-failed", "reconnect-state-failed",
               "network-request-invalid", "invalid-credentials",
               "network-native-response-invalid"].includes(body?.reason)) {
            error.networkReason = body.reason;
          }
        } catch {
          // A legacy empty response remains a bounded generic failure.
        }
      }
      if (!error.networkReason && response.status === 400) {
        // Old/empty Native error bodies still mean the request was rejected
        // before the broker. Never invent a WPA or password failure.
        error.networkReason = "network-request-invalid";
      }
      if (!error.networkReason && response.status === 503) {
        error.networkReason = "network-native-failure";
      }
      if (response.status === 404) {
        error.networkReason = "network-endpoint-unavailable";
      }
      throw error;
    }
    // A successful native operation may still return an unreadable snapshot.
    // Report missing confirmation separately; never replay a connection POST.
    try {
      return validateNetworkManagementSnapshot(
        await withDeadline(response.json(), budget, "network-broker-timeout"));
    } catch (error) {
      if (error?.networkReason === "network-broker-timeout") throw error;
      throw nativeNetworkFailure("network-snapshot-invalid");
    }
  };

  const port = {
    schema: NETWORK_MANAGEMENT_SCHEMA,
    status() {
      return request("GET");
    },
    scan() {
      return request("POST", "scan");
    },
    connect(credentials) {
      const value = validateWifiCredentials(credentials);
      return request("POST", "connect", value);
    },
    disconnect() {
      return request("POST", "disconnect");
    },
    forget() {
      return request("POST", "forget");
    },
    reconnect() {
      return request("POST", "reconnect");
    },
  };

  assertNetworkManagementPort(port);
  try {
    // Probe once so a host without the endpoint/session fails closed here
    // instead of advertising a port that can never work. The result is NOT
    // a frozen capability: a snapshot with wifiInterface === null (no
    // adapter at boot) keeps the same port, and every status()/scan()
    // re-probes the broker, so an adapter inserted after boot enables
    // management without restarting the Surface.
    await port.status();
  } catch (error) {
    // A live broker can be busy or temporarily between supervisor restarts,
    // and the host reports no-wifi-interface only after checking real WLAN
    // hardware. All three are re-probable states, not absent capability:
    // keep the same port and let the next status()/scan() observe the
    // adapter or broker that appears later. Never invent success or
    // replay a POST; unverified failures still fail closed.
    if (!((error?.status === 503 || error?.networkReason === "network-broker-timeout") && [
      "network-broker-timeout", "network-broker-unavailable",
      "no-wifi-interface",
    ].includes(error?.networkReason))) {
      throw error;
    }
  }
  return Object.freeze(port);
}
