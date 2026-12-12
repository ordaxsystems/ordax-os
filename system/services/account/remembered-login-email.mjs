// Device/browser-local convenience only. Never store passwords or provider tokens.
// The same-origin profile keeps this value across Surface updates and restarts.
import { normalizeIdentityEmail } from "../../contracts/identity-credentials.mjs";

const EMAIL_KEY = "ordax.account.remembered-email.v1";

export function readRememberedLoginEmail(windowRef = globalThis.window) {
  try {
    return normalizeIdentityEmail(windowRef?.localStorage?.getItem(EMAIL_KEY)) ?? "";
  } catch {
    return "";
  }
}

export function rememberVerifiedLoginEmail(windowRef, email) {
  const normalized = normalizeIdentityEmail(email);
  if (normalized === null) return false;
  try {
    if (typeof windowRef?.localStorage?.setItem !== "function") return false;
    windowRef.localStorage.setItem(EMAIL_KEY, normalized);
    return true;
  } catch {
    return false;
  }
}

export function forgetRememberedLoginEmail(windowRef = globalThis.window) {
  try {
    windowRef?.localStorage?.removeItem(EMAIL_KEY);
    return true;
  } catch {
    return false;
  }
}
