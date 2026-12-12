export const NETWORK_MANAGEMENT_SCHEMA = "ordax.network-management/1";

// Invalid credentials are distinct from malformed native network snapshots.
export class WifiCredentialsValidationError extends TypeError {}

const INTERFACE_RE = /^[A-Za-z0-9_.:-]{1,32}$/;
const SECURITY_MODES = new Set(["wpa-psk", "open"]);
const LINK_STATES = new Set([
  "connected", "connecting", "authentication-failed", "handshake-timeout",
  "dhcp-failed", "ssid-mismatch", "disconnected", "paused",
  "no-wifi-interface", "connect-failed", "reconnect-failed",
  "network-broker-timeout", "network-broker-unavailable",
  "network-owner-unavailable", "supplicant-start-failed",
  "saved-network-unavailable", "credential-save-failed",
  // Host async-connect failure reasons: omitting them made every status
  // poll throw snapshot-invalid, so the UI pending/connecting state
  // could never observe the failure and clear.
  "dhcp-runtime-unavailable", "network-native-failure",
  // Every bounded async connect/reconnect failure reason the host can
  // publish through status; omitting one makes the poll throw
  // snapshot-invalid exactly when the UI needs the named failure.
  "wifi-key-derivation-unavailable", "wifi-tools-unavailable",
  "credential-delete-failed", "disconnect-state-failed",
  "reconnect-state-failed", "scan-failed",
]);
const WPA_STATES = new Set([
  "COMPLETED", "4WAY_HANDSHAKE", "GROUP_HANDSHAKE", "AUTHENTICATING",
  "ASSOCIATING", "ASSOCIATED", "SCANNING", "DISCONNECTED", "INACTIVE",
  "INTERFACE_DISABLED",
]);
const MAX_NETWORKS = 32;
const textEncoder = new TextEncoder();

function hasControlCharacter(value) {
  return [...value].some((character) => character.codePointAt(0) < 32);
}

function optionalSsid(value, field) {
  if (value === null) return null;
  if (
    typeof value !== "string"
    || value.length < 1
    || textEncoder.encode(value).length > 32
    || hasControlCharacter(value)
  ) {
    throw new TypeError(`Network management ${field} must be null or a valid Wi-Fi SSID`);
  }
  return value;
}

function validateNetwork(value) {
  if (!value || typeof value !== "object") {
    throw new TypeError("Network management network must be an object");
  }
  const ssid = optionalSsid(value.ssid, "ssid");
  if (ssid === null) throw new TypeError("Network management SSID is required");
  if (!Number.isInteger(value.signalDbm) || value.signalDbm < -200 || value.signalDbm > 0) {
    throw new TypeError("Network management signalDbm is invalid");
  }
  if (!SECURITY_MODES.has(value.security)) {
    throw new TypeError("Network management security mode is invalid");
  }
  return Object.freeze({
    ssid,
    signalDbm: value.signalDbm,
    security: value.security,
    connected: value.connected === true,
    saved: value.saved === true,
  });
}

// Bounded, secret-free broker link state: allowlisted tokens only, never
// SSID/PSK/log text. Absent/null stays null (older hosts).
function validateLinkState(value) {
  if (value === undefined || value === null) return null;
  if (!value || typeof value !== "object" || !LINK_STATES.has(value.state)) {
    throw new TypeError("Network management linkState is invalid");
  }
  const authFailures = value.authFailures ?? 0;
  if (!Number.isInteger(authFailures) || authFailures < 0 || authFailures > 999) {
    throw new TypeError("Network management linkState authFailures is invalid");
  }
  const wpaState = value.wpaState ?? null;
  if (wpaState !== null && !WPA_STATES.has(wpaState)) {
    throw new TypeError("Network management linkState wpaState is invalid");
  }
  const rfkillBlocked = value.rfkillBlocked ?? false;
  if (typeof rfkillBlocked !== "boolean") {
    throw new TypeError("Network management linkState rfkillBlocked is invalid");
  }
  return Object.freeze({ state: value.state, authFailures, wpaState, rfkillBlocked });
}

// Bounded address display fields; absent/null stays null (older hosts).
function optionalAddress(value, field, pattern, maxLength) {
  if (value === undefined || value === null) return null;
  if (typeof value !== "string" || value.length > maxLength || !pattern.test(value)) {
    throw new TypeError(`Network management ${field} is invalid`);
  }
  return value;
}
const IPV4_RE = /^(25[0-5]|2[0-4][0-9]|1?[0-9]{1,2})(\.(25[0-5]|2[0-4][0-9]|1?[0-9]{1,2})){3}$/;
const IPV6_RE = /^[0-9a-fA-F:]{2,45}$/;

export function validateNetworkManagementSnapshot(value) {
  if (!value || typeof value !== "object") {
    throw new TypeError("Network management snapshot must be an object");
  }
  // A host without a Windows/Linux WLAN interface is not a connected Wi-Fi
  // device. Preserve v1's successful shape for the Linux broker; use this
  // explicit unavailable envelope only when the host proved no interface.
  if (value.wifiInterface === null) {
    if (value.unavailableReason !== "no-wlan-interface" ||
        value.currentSsid !== null || value.savedSsid !== null ||
        !Array.isArray(value.networks) || value.networks.length !== 0) {
      throw new TypeError("Absent Wi-Fi interface must not advertise networks or credentials");
    }
    return Object.freeze({
      wifiInterface: null, currentSsid: null, savedSsid: null,
      networks: Object.freeze([]), unavailableReason: "no-wlan-interface",
      linkState: validateLinkState(value.linkState),
      // No adapter: any address in the envelope is stale by definition.
      ipAddress: null,
      ipv6Address: null,
    });
  }
  if (typeof value.wifiInterface !== "string" || !INTERFACE_RE.test(value.wifiInterface) ||
      value.unavailableReason !== undefined) {
    throw new TypeError("Network management wifiInterface is invalid");
  }
  if (!Array.isArray(value.networks) || value.networks.length > MAX_NETWORKS) {
    throw new TypeError("Network management networks must be a bounded array");
  }
  let networks = value.networks.map(validateNetwork);
  const names = new Set(networks.map((entry) => entry.ssid));
  if (names.size !== networks.length) {
    throw new TypeError("Network management SSIDs must be unique");
  }
  const currentSsid = optionalSsid(value.currentSsid ?? null, "currentSsid");
  let linkState = validateLinkState(value.linkState);
  let ipAddress = optionalAddress(value.ipAddress, "ipAddress", IPV4_RE, 15);
  let ipv6Address = optionalAddress(value.ipv6Address, "ipv6Address", IPV6_RE, 45);
  // Reconcile internally inconsistent (stale) snapshots instead of
  // advertising them: carrier loss can clear currentSsid/IP in the host
  // while the broker link-state file still says connected/COMPLETED,
  // and a DHCP failure must not keep presenting the previous lease.
  if (linkState?.state === "connected" && currentSsid === null) {
    linkState = Object.freeze({
      ...linkState, state: "disconnected", wpaState: "DISCONNECTED",
    });
    ipAddress = null;
    ipv6Address = null;
    networks = networks.map((entry) => entry.connected
      ? Object.freeze({ ...entry, connected: false }) : entry);
  } else if (linkState?.state === "dhcp-failed") {
    ipAddress = null;
    ipv6Address = null;
  }
  return Object.freeze({
    wifiInterface: value.wifiInterface,
    currentSsid,
    savedSsid: optionalSsid(value.savedSsid ?? null, "savedSsid"),
    networks: Object.freeze(networks),
    linkState,
    ipAddress,
    ipv6Address,
  });
}

export function validateWifiCredentials(value) {
  if (!value || typeof value !== "object") {
    throw new WifiCredentialsValidationError("Wi-Fi credentials must be an object");
  }
  let ssid;
  try {
    ssid = optionalSsid(value.ssid, "ssid");
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
    throw new WifiCredentialsValidationError("Wi-Fi SSID must contain 1 to 32 valid UTF-8 bytes");
  }
  if (ssid === null) throw new WifiCredentialsValidationError("Wi-Fi SSID is required");
  // Empty password is an open network; a present password keeps the
  // WPA passphrase bounds (8-63 bytes, no control characters), except
  // a 64-hex-digit raw PSK, which the host uses verbatim.
  const passwordBytes = typeof value.password === "string" ? textEncoder.encode(value.password).length : 0;
  const rawPsk = typeof value.password === "string" && /^[0-9a-fA-F]{64}$/.test(value.password);
  if (
    typeof value.password !== "string"
    || (!rawPsk && passwordBytes !== 0 && (passwordBytes < 8 || passwordBytes > 63))
    || hasControlCharacter(value.password)
  ) {
    throw new WifiCredentialsValidationError("Wi-Fi password must be empty (open), contain 8 to 63 valid bytes, or be a 64-hex-digit PSK");
  }
  return Object.freeze({ ssid, password: value.password });
}

export function assertNetworkManagementPort(port) {
  if (!port || typeof port !== "object" || port.schema !== NETWORK_MANAGEMENT_SCHEMA) {
    throw new TypeError("A compatible network-management port is required");
  }
  for (const method of ["status", "scan", "connect", "disconnect", "forget", "reconnect"]) {
    if (typeof port[method] !== "function") {
      throw new TypeError(`Network-management port must implement ${method}()`);
    }
  }
  return port;
}
