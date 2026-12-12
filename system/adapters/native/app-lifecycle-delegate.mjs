import { hasNativeHostBridge, postNativeHostMessage } from "./host-bridge.mjs";
import { hasNativeExternalFirstPartyProbation } from "../../services/apps/external-first-party-policy.mjs";
import {
  validateAppLifecyclePlan,
} from "../../contracts/app-lifecycle-plan.mjs";
import {
  validateAppLifecycleRequestResultForRequest,
} from "../../contracts/app-lifecycle-request.mjs";
import {
  APP_LIFECYCLE_DELEGATE_SCHEMA,
  assertAppLifecycleDelegate,
} from "../../services/apps/store-lifecycle-request-service.mjs";

const ENDPOINT = "/__ordax/native/store-lifecycle";
const REQUEST_OPTIONS = Object.freeze({
  method: "POST",
  cache: "no-store",
  credentials: "same-origin",
  redirect: "error",
});
// The host downloads and verifies up to four artifacts before answering, so
// this must exceed its bounded acquisition budget. Without any deadline a
// hung host kept the request in flight forever: the Store button never
// recovered, the lifecycle service rejected every later request for the app
// as in-flight, and one stuck app blocked the whole update-all batch.
export const DEFAULT_STORE_LIFECYCLE_TIMEOUT_MS = 600_000;
const MAX_STORE_LIFECYCLE_TIMEOUT_MS = 1_800_000;

function requestPostLifecycleProbation(windowRef, plan, result) {
  if (
    result.state !== "accepted"
    || !["install", "update"].includes(plan.request.operation)
    || !hasNativeExternalFirstPartyProbation(plan.request.appId)
  ) {
    return false;
  }
  if (!hasNativeHostBridge(windowRef)) {
    return false;
  }
  postNativeHostMessage(windowRef, {
    type: "component.probation.request",
    componentId: plan.request.appId,
  });
  return true;
}

export function createNativeAppLifecycleDelegate(windowRef = globalThis.window, {
  onAccepted = null,
  lifecycleTimeoutMs = DEFAULT_STORE_LIFECYCLE_TIMEOUT_MS,
} = {}) {
  if (onAccepted !== null && typeof onAccepted !== "function") {
    throw new TypeError("Native Store accepted-receipt observer must be a function");
  }
  if (
    !Number.isSafeInteger(lifecycleTimeoutMs)
    || lifecycleTimeoutMs < 100
    || lifecycleTimeoutMs > MAX_STORE_LIFECYCLE_TIMEOUT_MS
  ) {
    throw new TypeError("Native Store lifecycle timeout is outside its bounds");
  }
  if (!windowRef || typeof windowRef.fetch !== "function") {
    throw new TypeError("Native app lifecycle delegate requires window.fetch");
  }

  const delegate = Object.freeze({
    schema: APP_LIFECYCLE_DELEGATE_SCHEMA,
    authority: "platform-component-lifecycle",
    async executeLifecycle(rawPlan) {
      const plan = validateAppLifecyclePlan(rawPlan);
      const controller = new AbortController();
      let timer = null;
      const timeout = new Promise((_, reject) => {
        timer = setTimeout(() => {
          controller.abort();
          reject(new Error(
            `Native app lifecycle timed out after ${lifecycleTimeoutMs}ms`,
          ));
        }, lifecycleTimeoutMs);
      });
      // A timeout reports failure to the caller so the Store recovers; if
      // the host still completes, its accepted receipt below still triggers
      // probation and the projection refresh that shows the real state.
      const operation = (async () => {
      const response = await windowRef.fetch(ENDPOINT, {
        ...REQUEST_OPTIONS,
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(plan),
      });
      if (!response || typeof response.ok !== "boolean") {
        throw new TypeError("Native app lifecycle response is invalid");
      }
      if (!response.ok) {
        throw new Error(`Native app lifecycle unavailable: HTTP ${response.status}`);
      }
      if (typeof response.json !== "function") {
        throw new TypeError("Native app lifecycle response must implement json()");
      }
      const result = validateAppLifecycleRequestResultForRequest(
        await response.json(),
        plan.request,
      );
      try {
        requestPostLifecycleProbation(windowRef, plan, result);
      } catch (error) {
        console.warn(
          "OrdaX post-lifecycle component probation trigger unavailable; candidate remains pending-health",
          error,
        );
      }
      if (result.state === "accepted" && onAccepted !== null) {
        // A Go-accepted receipt is not a CURRENT activation proof. Trigger
        // only a read-only refresh of the existing Store projection; never
        // mint installed state, alter the receipt or replay the lifecycle.
        try {
          void Promise.resolve(onAccepted(result)).catch(error => {
            console.warn("OrdaX Store current-slot observation refresh unavailable", error);
          });
        } catch (error) {
          console.warn("OrdaX Store current-slot observation refresh unavailable", error);
        }
      }
      return result;
      })();
      try {
        return await Promise.race([operation, timeout]);
      } finally {
        if (timer !== null) clearTimeout(timer);
      }
    },
  });

  return assertAppLifecycleDelegate(delegate);
}
