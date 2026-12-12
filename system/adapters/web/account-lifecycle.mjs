import {
  ACCOUNT_LIFECYCLE_SCHEMA,
  validateAccountCloseRequest,
  validateAccountLifecycleSnapshot,
} from "../../contracts/account-lifecycle.mjs";
import { assertIdentitySessionPort } from "../../contracts/identity-session.mjs";

export function createSameOriginAccountLifecycle(
  windowRef = globalThis.window,
  identitySession = null,
) {
  if (!windowRef || typeof windowRef.fetch !== "function") {
    throw new TypeError("Account lifecycle adapter requires window.fetch");
  }
  const session = identitySession === null ? null : assertIdentitySessionPort(identitySession);
  let snapshot = validateAccountLifecycleSnapshot({ supportedActions: [] });
  let disposed = false;
  let refreshPromise = null;
  // Close-account support belongs to one subject. A switch invalidates the
  // previous account's answer before the new account's read can land.
  let subjectId = null;
  let subjectGeneration = 0;
  const listeners = new Set();

  const emit = () => {
    if (disposed) return;
    for (const listener of [...listeners]) listener(snapshot);
  };

  const setSupported = (enabled) => {
    const next = validateAccountLifecycleSnapshot({
      supportedActions: enabled === true ? ["close-account"] : [],
    });
    const before = snapshot.supportedActions.join(",");
    const after = next.supportedActions.join(",");
    snapshot = next;
    if (before !== after) emit();
  };

  const refresh = () => {
    if (disposed) return Promise.resolve(snapshot);
    if (session && session.getSnapshot().state !== "signed-in") {
      setSupported(false);
      return Promise.resolve(snapshot);
    }
    if (refreshPromise) return refreshPromise;
    const generation = subjectGeneration;
    const isCurrent = () => generation === subjectGeneration && !disposed;
    const attempt = (async () => {
      try {
        const response = await windowRef.fetch("/auth/session", {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          headers: { Accept: "application/json" },
        });
        if (!isCurrent()) return snapshot;
        if (!response.ok) {
          setSupported(false);
          return snapshot;
        }
        const payload = await response.json();
        if (!isCurrent()) return snapshot;
        setSupported(
          payload?.authenticated === true
          && payload?.accountCloseEnabled === true,
        );
      } catch {
        if (isCurrent()) setSupported(false);
      }
      return snapshot;
    })();
    const tracked = attempt.finally(() => {
      if (refreshPromise === tracked) refreshPromise = null;
    });
    refreshPromise = tracked;
    return refreshPromise;
  };

  let initialSessionEmission = true;
  const unsubscribe = session?.subscribe((sessionSnapshot) => {
    const nextSubjectId = sessionSnapshot.state === "signed-in"
      ? sessionSnapshot.subjectId
      : null;
    if (nextSubjectId !== subjectId) {
      subjectId = nextSubjectId;
      subjectGeneration += 1;
      refreshPromise = null;
      setSupported(false);
    }
    if (initialSessionEmission) {
      initialSessionEmission = false;
      return;
    }
    if (sessionSnapshot.state !== "signed-in") return;
    void refresh();
  }) ?? (() => {});

  return Object.freeze({
    schema: ACCOUNT_LIFECYCLE_SCHEMA,
    getSnapshot() {
      return snapshot;
    },
    refresh,
    subscribe(listener) {
      if (typeof listener !== "function") {
        throw new TypeError("Account lifecycle listener must be a function");
      }
      listeners.add(listener);
      listener(snapshot);
      return () => listeners.delete(listener);
    },
    async closeAccount(request) {
      if (!snapshot.supportedActions.includes("close-account")) {
        throw new Error("Account close is unavailable");
      }
      const value = validateAccountCloseRequest(request);
      const body = new URLSearchParams();
      body.set("password", value.password);
      body.set("confirmation", value.confirmation);
      const response = await windowRef.fetch("/account/close", {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        redirect: "manual",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        },
        body: body.toString(),
      });
      if (!response.ok) {
        throw new Error(`Account close failed: ${response.status}`);
      }
      const payload = await response.json();
      if (payload?.closed !== true) {
        throw new Error("Account close response is invalid");
      }
      setSupported(false);
      await session?.refresh?.();
      return Object.freeze({ closed: true });
    },
    dispose() {
      disposed = true;
      unsubscribe();
      listeners.clear();
    },
  });
}
