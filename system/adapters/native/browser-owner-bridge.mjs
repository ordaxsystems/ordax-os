import { hasBrowserHostTransport, postBrowserHostCommand } from "./browser-host-transport.mjs";

// Owner vault/extensions over the native browser bridge (vault.* /
// extensions.* commands in ordax_browser_host.py). Request/response by
// requestId on the same "ordax-browser-host" event channel as snapshots.
// Errors are the host's fixed tokens (never secrets); a missing bridge or
// a silent host fails honestly instead of pretending success.
const EVENT_NAME = "ordax-browser-host";
const REQUEST_TIMEOUT_MS = 15000;
let sequence = 0;

export function createBrowserOwnerBridge(windowRef = globalThis.window, options = {}) {
  const timeoutMs = options.timeoutMs ?? REQUEST_TIMEOUT_MS;
  if (!windowRef || typeof windowRef.addEventListener !== "function"
    || !hasBrowserHostTransport(windowRef)) {
    return null;
  }
  const pending = new Map();
  const onHostEvent = (event) => {
    const payload = event?.detail;
    if (!payload || typeof payload !== "object") return;
    if (payload.type !== "vault.result" && payload.type !== "extensions.result") return;
    const entry = pending.get(payload.requestId);
    if (!entry) return;
    pending.delete(payload.requestId);
    clearTimeout(entry.timer);
    if (payload.ok === true) entry.resolve(payload);
    else entry.reject(Object.assign(
      new Error(typeof payload.error === "string" ? payload.error : "owner-bridge-error"),
      { code: typeof payload.error === "string" ? payload.error : "owner-bridge-error" },
    ));
  };
  windowRef.addEventListener(EVENT_NAME, onHostEvent);

  const request = (command) => new Promise((resolve, reject) => {
    sequence += 1;
    const requestId = `owner-${sequence.toString(36)}-${Date.now().toString(36)}`;
    const timer = setTimeout(() => {
      pending.delete(requestId);
      reject(Object.assign(new Error("owner-bridge-timeout"), { code: "owner-bridge-timeout" }));
    }, timeoutMs);
    pending.set(requestId, { resolve, reject, timer });
    try {
      postBrowserHostCommand(windowRef, { type: command.type, requestId, ...command.fields });
    } catch (error) {
      pending.delete(requestId);
      clearTimeout(timer);
      reject(error);
    }
  });

  return Object.freeze({
    vaultList: (origin) => request({
      type: "vault.list",
      fields: origin ? { origin } : {},
    }),
    vaultSave: ({ origin, username, password, label = "" }) => request({
      type: "vault.save",
      fields: label ? { origin, username, password, label } : { origin, username, password },
    }),
    vaultReveal: (id) => request({ type: "vault.reveal", fields: { id } }),
    vaultDelete: (id) => request({ type: "vault.delete", fields: { id } }),
    vaultAutofill: (tabId, id) => request({ type: "vault.autofill", fields: { tabId, id } }),
    extensionsList: () => request({ type: "extensions.list", fields: {} }),
    extensionsInstall: (path) => request({ type: "extensions.install", fields: { path } }),
    extensionsSetEnabled: (id, enabled) => request({
      type: "extensions.set-enabled", fields: { id, enabled: enabled === true },
    }),
    extensionsRemove: (id) => request({ type: "extensions.remove", fields: { id } }),
    dispose() {
      windowRef.removeEventListener(EVENT_NAME, onHostEvent);
      for (const entry of pending.values()) {
        clearTimeout(entry.timer);
        entry.reject(Object.assign(new Error("owner-bridge-disposed"), { code: "owner-bridge-disposed" }));
      }
      pending.clear();
    },
  });
}
