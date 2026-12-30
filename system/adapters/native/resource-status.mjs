import {
  RESOURCE_STATUS_SCHEMA,
  assertResourceStatusPort,
  validateResourceStatus,
} from "../../contracts/resource-status.mjs";

const ENDPOINT = "/__ordax/native/resources";
const READ_TIMEOUT_MS = 8000;

/** Null-safe by its caller: a host without the endpoint simply has no alerts. */
export async function createNativeResourceStatus(windowRef = globalThis.window) {
  if (typeof windowRef?.fetch !== "function") throw new TypeError("Native resource status requires window.fetch");
  const request = (options) => windowRef.fetch(ENDPOINT, {
    cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(READ_TIMEOUT_MS), ...options,
  });
  const port = {
    schema: RESOURCE_STATUS_SCHEMA,
    async read() {
      const response = await request({ method: "GET" });
      if (!response.ok) throw new Error(`Native resource status request failed: ${response.status}`);
      return validateResourceStatus(await response.json());
    },
    /** "closed", or "gone" when it had already ended. */
    async close(id) {
      const response = await request({
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "close", id }),
      });
      if (response.status === 409 && (await response.json()).reason === "gone") return "gone";
      if (!response.ok) throw new Error(`Native resource close request failed: ${response.status}`);
      return "closed";
    },
  };
  await port.read();
  return Object.freeze(assertResourceStatusPort(port));
}
