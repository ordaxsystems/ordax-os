import {
  APP_STORE_CATALOG_PORT_SCHEMA,
  APP_STORE_CATALOG_SCHEMA,
  validateAppStoreCatalogSnapshot,
} from "../../contracts/app-store.mjs";
import {
  componentVersionIsNewer,
} from "../../contracts/component-manifest.mjs";
import {
  validateComponentRuntimeMetadata,
} from "../../contracts/component-runtime-metadata.mjs";
import {
  assertVerifiedAppStoreCatalogPort,
  validateVerifiedAppStoreCatalogSnapshot,
} from "../../contracts/verified-app-store-catalog.mjs";
import {
  assertVerifiedComponentPackageSource,
} from "../../contracts/verified-component-package-source.mjs";
import {
  getFirstPartyAppDeliveryPolicy,
} from "./delivery-policy.mjs";
import {
  listExternalFirstPartyComponentIds,
  hasNativeExternalFirstPartyModuleRead,
  hasNativeExternalFirstPartyProbation,
} from "./external-first-party-policy.mjs";
import { createStoreObserverDelivery } from "./store-observer-delivery.mjs";

const REQUEST_OPTIONS = Object.freeze({
  method: "GET",
  cache: "no-store",
  credentials: "same-origin",
  redirect: "error",
});

function unavailable(reason) {
  return validateAppStoreCatalogSnapshot({
    schema: APP_STORE_CATALOG_SCHEMA,
    state: "unavailable",
    entries: [],
    reason,
    authority: "none",
  });
}

function presentation(candidate) {
  return {
    description: candidate?.description ?? null,
    screenshots: candidate?.screenshots ?? null,
    permissions: candidate?.permissions ?? null,
  };
}

function candidateFlags(candidate) {
  return candidate === null
    ? { artifactIdentityVerified: false, provenanceVerified: false }
    : { artifactIdentityVerified: true, provenanceVerified: true };
}

function blockedEntry({
  appId,
  title,
  installedVersion = null,
  candidate = null,
  reason,
  removable = false,
}) {
  let availableVersion = candidate?.version ?? null;
  let flags = candidateFlags(candidate);
  if (
    installedVersion !== null
    && availableVersion !== null
    && !componentVersionIsNewer(availableVersion, installedVersion)
  ) {
    availableVersion = null;
    flags = candidateFlags(null);
  }
  return {
    appId,
    title,
    state: "blocked",
    installedVersion,
    availableVersion,
    installable: false,
    updatable: false,
    removable: installedVersion !== null && removable,
    blockedReason: reason,
    ...presentation(candidate),
    ...flags,
  };
}

function projectEntry({ appId, candidate, current, policy, pending = null, probationHostReady = true }) {
  const title = candidate?.title ?? appId;

  if (pending !== null) {
    const installedVersion = current.source === "slot" ? current.version : null;
    if (candidate === null && installedVersion === null) return null;
    if (pending.revision !== current.revision
      || candidate === null
      || pending.version !== candidate.version
      || pending.sourceCommit !== candidate.sourceCommit
      || current.source === "bundled"
      || installedVersion !== null
        && !componentVersionIsNewer(pending.version, installedVersion)) {
      return blockedEntry({
        appId, title, installedVersion, candidate,
        reason: "pending-slot-identity-drift",
        removable: policy.removable,
      });
    }
    if (pending.pendingHealth === "failed") {
      return blockedEntry({
        appId, title, installedVersion, candidate,
        reason: "pending-slot-health-failed",
        removable: policy.removable,
      });
    }
    return {
      appId, title, state: "staged",
      installedVersion, availableVersion: candidate.version,
      installable: false, updatable: false, removable: false,
      blockedReason: null, ...presentation(candidate), ...candidateFlags(candidate),
    };
  }

  if (current.source === "bundled") {
    return blockedEntry({
      appId,
      title,
      candidate,
      reason: "component-slot-bundled-source-conflict",
    });
  }

  // Explicit removal is absent from activation but remains manually reinstallable
  // through the SAME signed Store lifecycle; the first-run owner must use the
  // canonical Native removal marker to exclude automatic installation.
  if (current.source === "absent" || current.source === "removed") {
    if (candidate === null) return null;
    if (policy.deliveryClass === "structural") {
      return blockedEntry({
        appId,
        title,
        candidate,
        reason: "structural-app-cannot-use-store-lifecycle",
      });
    }
    if (!hasNativeExternalFirstPartyModuleRead(appId)) {
      return blockedEntry({
        appId, title, candidate,
        reason: "runtime-module-read-unavailable",
      });
    }
    if (!hasNativeExternalFirstPartyProbation(appId)) {
      return blockedEntry({
        appId, title, candidate,
        reason: "runtime-probation-unavailable",
      });
    }
    if (!probationHostReady) {
      return blockedEntry({
        appId, title, candidate,
        reason: "runtime-probation-host-unavailable",
      });
    }
    return {
      appId,
      title,
      state: "available",
      installedVersion: null,
      availableVersion: candidate.version,
      installable: true,
      updatable: false,
      removable: false,
      blockedReason: null,
      ...presentation(candidate),
      ...candidateFlags(candidate),
    };
  }

  const installedVersion = current.version;
  if (candidate === null) {
    return {
      appId,
      title,
      state: "installed",
      installedVersion,
      availableVersion: null,
      installable: false,
      updatable: false,
      removable: policy.removable,
      blockedReason: null,
      ...presentation(candidate),
      ...candidateFlags(null),
    };
  }

  if (
    candidate.version === installedVersion
    && candidate.sourceCommit === current.sourceCommit
  ) {
    return {
      appId,
      title,
      state: "installed",
      installedVersion,
      availableVersion: null,
      installable: false,
      updatable: false,
      removable: policy.removable,
      blockedReason: null,
      ...presentation(candidate),
      ...candidateFlags(null),
    };
  }

  if (componentVersionIsNewer(candidate.version, installedVersion)) {
    if (!hasNativeExternalFirstPartyModuleRead(appId)) {
      return blockedEntry({
        appId, title, installedVersion, candidate,
        reason: "runtime-module-read-unavailable",
        removable: policy.removable,
      });
    }
    if (!hasNativeExternalFirstPartyProbation(appId)) {
      return blockedEntry({
        appId, title, installedVersion, candidate,
        reason: "runtime-probation-unavailable",
        removable: policy.removable,
      });
    }
    if (!probationHostReady) {
      return blockedEntry({
        appId, title, installedVersion, candidate,
        reason: "runtime-probation-host-unavailable",
        removable: policy.removable,
      });
    }
    return {
      appId,
      title,
      state: "installed",
      installedVersion,
      availableVersion: candidate.version,
      installable: false,
      updatable: true,
      removable: policy.removable,
      blockedReason: null,
      ...presentation(candidate),
      ...candidateFlags(candidate),
    };
  }

  return blockedEntry({
    appId,
    title,
    installedVersion,
    candidate,
    reason: candidate.version === installedVersion
      ? "installed-catalog-identity-drift"
      : "verified-catalog-older-than-installed",
    removable: policy.removable,
  });
}

async function readJson(response, label) {
  if (!response || typeof response !== "object" || typeof response.ok !== "boolean") {
    throw new TypeError(`${label} response is invalid`);
  }
  if (!response.ok) {
    throw new Error(`${label} unavailable: HTTP ${response.status}`);
  }
  if (typeof response.json !== "function") {
    throw new TypeError(`${label} response must implement json()`);
  }
  return response.json();
}

// Independent Native reads must not serialize the whole Store or create an
// unbounded request fan-out as the first-party inventory grows.
const MAX_CONCURRENT_METADATA_READS = 4;
const DEFAULT_METADATA_TIMEOUT_MS = 5_000;

async function mapInSourceOrder(values, readOne, signal) {
  const results = new Array(values.length);
  let cursor = 0;
  await Promise.all(Array.from(
    { length: Math.min(MAX_CONCURRENT_METADATA_READS, values.length) },
    async () => {
      while (cursor < values.length && !signal.aborted) {
        const index = cursor++;
        results[index] = await readOne(values[index]);
      }
    },
  ));
  return results;
}

async function readCurrentWithinDeadline({
  fetchImpl, metadataUrl, appId, signal, timeoutMs, allowAbsentPending = false,
}) {
  if (signal.aborted) throw new Error("Store refresh superseded");
  const controller = new AbortController();
  let rejectCancelled;
  let cancelled = false;
  const cancelledPromise = new Promise((_, reject) => {
    rejectCancelled = reject;
  });
  const cancel = () => {
    if (cancelled) return;
    cancelled = true;
    controller.abort();
    rejectCancelled(new Error("Native current activation metadata unavailable"));
  };
  signal.addEventListener("abort", cancel, { once: true });
  const timeout = setTimeout(cancel, timeoutMs);
  try {
    const pending = (async () => {
      const response = await fetchImpl(metadataUrl, {
        ...REQUEST_OPTIONS,
        signal: controller.signal,
      });
      if (allowAbsentPending && response?.ok && response.status === 204)
        return null;
      return readJson(response,
        (allowAbsentPending ? "Pending" : "Current") + " activation metadata for " + appId);
    })();
    return await Promise.race([pending, cancelledPromise]);
  } finally {
    clearTimeout(timeout);
    signal.removeEventListener("abort", cancel);
  }
}

export function createVerifiedAppStoreProjection({
  verifiedCatalogPort,
  componentSource,
  fetchImpl = globalThis.fetch,
  metadataTimeoutMs = DEFAULT_METADATA_TIMEOUT_MS,
  observePending = false,
  probationHostReady = true,
} = {}) {
  const catalog = assertVerifiedAppStoreCatalogPort(verifiedCatalogPort);
  const source = assertVerifiedComponentPackageSource(componentSource);
  if (typeof observePending !== "boolean")
    throw new TypeError("Native pending Store observation must be boolean");
  if (typeof probationHostReady !== "boolean")
    throw new TypeError("Native Store probation host readiness must be boolean");
  if (typeof fetchImpl !== "function") {
    throw new TypeError("Verified Store projection requires fetchImpl()");
  }
  if (!Number.isInteger(metadataTimeoutMs) || metadataTimeoutMs < 1 || metadataTimeoutMs > 30_000) {
    throw new TypeError("Native current metadata timeout must be a bounded positive integer");
  }

  const listeners = new Set();
  let destroyed = false;
  let generation = 0;
  let snapshot = unavailable("verified-store-projection-loading");
  let currentObservations = Object.freeze([]);
  const notifyListeners = createStoreObserverDelivery(
    listeners, "OrdaX verified Store projection subscriber failed",
  );
  const emit = (next, observations = []) => {
    snapshot = validateAppStoreCatalogSnapshot(next);
    // Transient read-through of the SAME native verified current-slot reads.
    // Cleared on unavailable/refresh to prevent stale First Run decisions.
    currentObservations = Object.freeze([...observations]);
    notifyListeners(snapshot);
  };

  let activeRefresh = null;

  const build = async (signal) => {
    const verified = validateVerifiedAppStoreCatalogSnapshot(catalog.getSnapshot());
    if (verified.state !== "ready"
        && !/(?:loading|refreshing|disposed)$/.test(verified.reason ?? "")) {
      // Offline / sem conta (terminal unavailability only; loading/
      // refreshing keeps revoking stale actions until the signed decision
      // lands, without a duplicate local metadata sweep): the signed catalog is a suggestion for new
      // installs, never a gate on seeing what is already on this machine.
      // Project the LOCAL catalog (known first-party ids + current-slot
      // metadata read from the local host): installed apps stay visible,
      // searchable and removable; absent apps are honestly blocked with
      // verified-catalog-unavailable and are NEVER minted installable or
      // verified here. The owner-local install path (UI port, verified:
      // false) is how they install without the signed catalog; public
      // distribution still requires it. Only when no local metadata read
      // succeeds at all is the Store truly unavailable.
      const appIds = [...listExternalFirstPartyComponentIds()].sort();
      const observed = new Map();
      const resolved = await mapInSourceOrder(appIds, async (appId) => {
        if (signal.aborted) return null;
        const policy = getFirstPartyAppDeliveryPolicy(appId);
        if (policy === null) return null;
        let current;
        try {
          const raw = await readCurrentWithinDeadline({
            fetchImpl, metadataUrl: source.metadataUrl(appId, "current"),
            appId, signal, timeoutMs: metadataTimeoutMs,
          });
          current = validateComponentRuntimeMetadata(raw, {
            componentId: appId, state: "current",
          });
        } catch {
          return null;
        }
        if (signal.aborted) return null;
        observed.set(appId, current);
        if (current.source === "slot") {
          return {
            appId, title: appId, state: "installed",
            installedVersion: current.version, availableVersion: null,
            installable: false, updatable: false,
            removable: policy.removable, blockedReason: null,
            ...candidateFlags(null),
          };
        }
        if (current.source === "bundled") {
          return blockedEntry({
            appId, title: appId,
            reason: "component-slot-bundled-source-conflict",
          });
        }
        return blockedEntry({
          appId, title: appId,
          reason: "verified-catalog-unavailable",
        });
      }, signal);
      const entries = resolved.filter((entry) => entry !== null && entry !== undefined);
      if (signal.aborted || entries.length === 0) {
        return {
          catalog: unavailable(verified.reason ?? "verified-catalog-unavailable"),
          observations: [],
        };
      }
      return {
        catalog: validateAppStoreCatalogSnapshot({
          schema: APP_STORE_CATALOG_SCHEMA,
          state: "ready",
          entries,
          reason: null,
          authority: "none",
          catalogAgeSeconds: verified.catalogAgeSeconds ?? null,
        }),
        observations: appIds.map((appId) => observed.get(appId)).filter(Boolean),
      };
    }
    if (verified.state !== "ready") {
      return {
        catalog: unavailable(verified.reason ?? "verified-catalog-unavailable"),
        observations: [],
      };
    }

    const candidates = new Map(verified.entries.map((entry) => [entry.appId, entry]));
    const appIds = [...new Set([
      ...listExternalFirstPartyComponentIds(),
      ...verified.entries.map((entry) => entry.appId),
    ])].sort();

    const observed = new Map();
    const resolved = await mapInSourceOrder(appIds, async (appId) => {
      if (signal.aborted) return null;
      const candidate = candidates.get(appId) ?? null;
      const policy = getFirstPartyAppDeliveryPolicy(appId);
      if (policy === null) {
        return candidate === null ? null : blockedEntry({
          appId,
          title: candidate.title,
          candidate,
          reason: "first-party-delivery-policy-unavailable",
        });
      }

      let current;
      try {
        const metadataUrl = source.metadataUrl(appId, "current");
        const raw = await readCurrentWithinDeadline({
          fetchImpl, metadataUrl, appId, signal,
          timeoutMs: metadataTimeoutMs,
        });
        current = validateComponentRuntimeMetadata(raw, {
          componentId: appId,
          state: "current",
        });
        observed.set(appId, current);
      } catch {
        if (signal.aborted || candidate === null) return null;
        return blockedEntry({
          appId,
          title: candidate.title,
          candidate,
          reason: "activation-state-unavailable",
        });
      }
      if (signal.aborted) return null;
      let pending = null;
      if (observePending && (candidate !== null || current.source === "slot")) {
        try {
          const raw = await readCurrentWithinDeadline({
            fetchImpl, metadataUrl: source.metadataUrl(appId, "pending"),
            appId, signal, timeoutMs: metadataTimeoutMs,
            allowAbsentPending: true,
          });
          if (raw !== null) {
            pending = validateComponentRuntimeMetadata(raw, {
              componentId: appId, state: "pending",
            });
          }
        } catch {
          if (signal.aborted) return null;
          return blockedEntry({
            appId, title: candidate?.title ?? appId,
            installedVersion: current.source === "slot" ? current.version : null,
            candidate, reason: "pending-activation-state-unavailable",
            removable: policy.removable,
          });
        }
      }
      if (signal.aborted) return null;
      return projectEntry({ appId, candidate, current, policy, pending, probationHostReady });
    }, signal);

    if (signal.aborted) {
      return { catalog: unavailable("verified-store-projection-superseded"), observations: [] };
    }
    return {
      catalog: validateAppStoreCatalogSnapshot({
        schema: APP_STORE_CATALOG_SCHEMA,
        state: "ready",
        entries: resolved.filter((entry) => entry !== null && entry !== undefined),
        reason: null,
        authority: "none",
        catalogAgeSeconds: verified.catalogAgeSeconds ?? null,
      }),
      observations: appIds.map((appId) => observed.get(appId)).filter(Boolean),
    };
  };

  const performRefresh = async () => {
    if (destroyed) return snapshot;
    activeRefresh?.abort();
    const controller = new AbortController();
    activeRefresh = controller;
    const requestGeneration = ++generation;
    // Revoke any stale install/update buttons synchronously before current
    // activation metadata is fetched from the Native host.
    if (snapshot.state === "ready") {
      emit(unavailable("verified-store-projection-refreshing"));
    }
    let next;
    try {
      next = await build(controller.signal);
    } catch {
      next = { catalog: unavailable("verified-store-projection-unavailable"), observations: [] };
    }
    if (destroyed || requestGeneration !== generation) return snapshot;
    if (activeRefresh === controller) activeRefresh = null;
    emit(next.catalog, next.observations);
    return snapshot;
  };

  // The Native catalog subscription already starts the unique current-state
  // reconciliation. Callers awaiting that same verification must not abort it
  // and start another identical metadata sweep.
  let lastRefresh = Promise.resolve(snapshot);
  const refresh = () => {
    const pending = performRefresh();
    lastRefresh = pending;
    return pending;
  };

  const unsubscribeCatalog = catalog.subscribe(() => {
    void refresh();
  });

  const port = Object.freeze({
    schema: APP_STORE_CATALOG_PORT_SCHEMA,
    authority: "none",
    getSnapshot() {
      return snapshot;
    },
    subscribe(listener) {
      if (typeof listener !== "function") {
        throw new TypeError("Verified Store projection listener must be a function");
      }
      if (destroyed) return () => {};
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  });

  void refresh();

  return Object.freeze({
    port,
    refresh,
    waitForCurrentRefresh() {
      return destroyed ? Promise.resolve(snapshot) : lastRefresh;
    },
    getCurrentObservations() {
      return currentObservations;
    },
    destroy() {
      if (destroyed) return;
      destroyed = true;
      generation += 1;
      activeRefresh?.abort();
      activeRefresh = null;
      currentObservations = Object.freeze([]);
      unsubscribeCatalog?.();
      // A retained read-only Store port must fail closed after its runtime
      // owner exits. Clearing listeners alone kept the last installable
      // snapshot visible to other consumers after teardown.
      snapshot = unavailable("verified-store-projection-disposed");
      notifyListeners(snapshot);
      listeners.clear();
    },
  });
}
