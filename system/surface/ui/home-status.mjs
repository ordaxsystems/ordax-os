import {
  assertIdentitySessionPort,
  validateIdentitySessionSnapshot,
} from "../../contracts/identity-session.mjs";
import {
  assertNetworkStatusPort,
  validateNetworkStatusSnapshot,
} from "../../contracts/network-status.mjs";
import {
  assertSystemMetricsPort,
  validateSystemMetricsSnapshot,
} from "../../contracts/system-metrics.mjs";
import {
  assertSyncRuntimePort,
  validateSyncRuntimeSnapshot,
} from "../../contracts/sync-runtime.mjs";
import {
  assertUpdateStatusPort,
  validateUpdateStatusSnapshot,
} from "../../contracts/update-status.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { readHomeStatusWithDeadline } from "./home-status-read.mjs";
import { readHomeSnapshot } from "./home-snapshot-read.mjs";
import { baseUpdateNeedsAttention } from "../../services/update/presentation.mjs";
import { projectHomeSyncStatus } from "./home-sync-presentation.mjs";

const GIBIBYTE = 1024 ** 3;
const MEBIBYTE = 1024 ** 2;

function assertHomeStatus(root) {
  if (!root || typeof root.querySelector !== "function" || !root.ownerDocument) {
    throw new TypeError("Home status requires a Surface root");
  }
  const section = root.querySelector(".ordax-home-status");
  if (!section) throw new Error("Home status requires the canonical Home status section");
  return section;
}

function message(translate, messageId, state) {
  return Object.freeze({ text: translate(messageId), state });
}

function networkValue(snapshot, sourceState, translate) {
  if (sourceState !== "ready" || !snapshot) {
    return message(translate, sourceState === "loading" ? "home.status.loading" : "home.status.unavailable", sourceState);
  }
  const connected = snapshot.interfaces.find((item) => item.state === "connected");
  if (connected) {
    const key = connected.kind === "wifi"
      ? "home.status.network.wifi"
      : connected.kind === "ethernet"
        ? "home.status.network.ethernet"
        : "home.status.network.connected";
    return message(translate, key, "success");
  }
  if (snapshot.interfaces.length === 0) {
    return message(translate, "home.status.network.none", "warning");
  }
  if (snapshot.interfaces.some((item) => item.state === "unknown")) {
    return message(translate, "home.status.network.unknown", "neutral");
  }
  return message(translate, "home.status.network.disconnected", "warning");
}

function accountValue(snapshot, sourceState, translate) {
  if (sourceState !== "ready" || !snapshot || snapshot.state === "unavailable") {
    return message(translate, sourceState === "loading" ? "home.status.loading" : "home.status.unavailable", sourceState);
  }
  return snapshot.state === "signed-in"
    ? message(translate, "sidebar.account.signedIn", "success")
    : message(translate, "home.status.account.signedOut", "neutral");
}

function storageValue(snapshot, sourceState, translate, locale) {
  if (sourceState !== "ready" || !snapshot || snapshot.userStorageTotalBytes === 0) {
    return message(translate, sourceState === "loading" ? "home.status.loading" : "home.status.unavailable", sourceState);
  }
  const roundedMebibytes = Math.round((snapshot.userStorageTotalBytes / MEBIBYTE) * 10) / 10;
  const unit = snapshot.userStorageTotalBytes >= GIBIBYTE || roundedMebibytes >= 1024
    ? GIBIBYTE
    : MEBIBYTE;
  const unitLabel = unit === GIBIBYTE ? "GiB" : "MiB";
  const format = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  const used = snapshot.userStorageTotalBytes - snapshot.userStorageFreeBytes;
  return Object.freeze({
    text: format.format(used / unit) + " / " + format.format(snapshot.userStorageTotalBytes / unit) + " " + unitLabel,
    state: "success",
  });
}

const UPDATE_PHASES = Object.freeze({
  checking: ["home.status.updates.checking", "pending"],
  fetching: ["home.status.updates.fetching", "pending"],
  validating: ["home.status.updates.validating", "pending"],
  activating: ["home.status.updates.activating", "pending"],
  "health-wait": ["home.status.updates.finalizing", "pending"],
  "waiting-pause": ["home.status.updates.waitingPause", "neutral"],
  rollback: ["home.status.updates.rollback", "warning"],
  blocked: ["home.status.updates.blocked", "warning"],
  error: ["home.status.updates.error", "warning"],
});

const UPDATE_STATES = Object.freeze({
  running: ["home.status.updates.active", "success"],
  applied: ["home.status.updates.applied", "success"],
  updating: ["home.status.updates.fetching", "pending"],
  "network-error": ["home.status.updates.networkError", "warning"],
  "remote-error": ["home.status.updates.sourceError", "warning"],
  "pull-error": ["home.status.updates.error", "warning"],
  "rolled-back": ["home.status.updates.rollback", "warning"],
  rejected: ["home.status.updates.blocked", "warning"],
  pinned: ["home.status.updates.paused", "neutral"],
  disabled: ["home.status.unavailable", "unavailable"],
  unavailable: ["home.status.unavailable", "unavailable"],
});

function updateValue(snapshot, sourceState, translate) {
  if (sourceState !== "ready" || !snapshot) {
    return message(translate, sourceState === "loading" ? "home.status.loading" : "home.status.unavailable", sourceState);
  }
  if (baseUpdateNeedsAttention(snapshot)) {
    return message(translate, "home.status.updates.basePending", "warning");
  }
  if (snapshot.manualCheckPending) {
    return message(translate, "home.status.updates.checking", "pending");
  }
  const phase = UPDATE_PHASES[snapshot.phase];
  if (phase) return message(translate, phase[0], phase[1]);
  const status = UPDATE_STATES[snapshot.status];
  return status
    ? message(translate, status[0], status[1])
    : message(translate, "home.status.unavailable", "unavailable");
}

// Only real failed, unavailable or in-progress services raise the Home attention
// signal. The same presentation owns the detailed readouts, not a second poll.
export function homeStatusNeedsAttention(presentation, sourceState) {
  return Object.values(presentation).some((item) => item.state === "warning" || item.state === "pending")
    || Object.values(sourceState).some((value) => value === "unavailable");
}

export function mountHomeStatus(rootValue, {
  networkStatus = null,
  identitySession = null,
  syncRuntime = null,
  systemMetrics = null,
  updateStatus = null,
  surfaceLifecycle = null,
} = {}) {
  const root = rootValue;
  const section = assertHomeStatus(root);
  const networkPort = networkStatus === null ? null : assertNetworkStatusPort(networkStatus);
  const identityPort = identitySession === null ? null : assertIdentitySessionPort(identitySession);
  const syncPort = syncRuntime === null ? null : assertSyncRuntimePort(syncRuntime);
  const metricsPort = systemMetrics === null ? null : assertSystemMetricsPort(systemMetrics);
  const updatePort = updateStatus === null ? null : assertUpdateStatusPort(updateStatus);
  const lifecycle = assertSurfaceRenderLifecycle(surfaceLifecycle);
  const localization = lifecycle.localization;
  const documentObject = root.ownerDocument;
  const windowObject = documentObject.defaultView;
  const connection = section.querySelector("[data-home-status-connection]");
  const note = section.querySelector("[data-home-status-note]");
  const details = section.querySelector("[data-home-status-details]");
  const detailsToggle = section.querySelector("[data-home-status-toggle]");
  if (!details || !detailsToggle) throw new Error("Home status disclosure contract missing");
  const values = new Map(Array.from(section.querySelectorAll("[data-home-status-value]"))
    .map((element) => [element.dataset.homeStatusValue, element]));
  const state = {
    network: null,
    account: readHomeSnapshot(identityPort, validateIdentitySessionSnapshot),
    sync: readHomeSnapshot(syncPort, validateSyncRuntimeSnapshot),
    storage: null,
    updates: null,
  };
  const sourceState = {
    network: networkPort ? "loading" : "unavailable",
    account: identityPort && state.account && state.account.state !== "unavailable" ? "ready" : "unavailable",
    sync: syncPort && state.sync ? "ready" : "unavailable",
    storage: metricsPort ? "loading" : "unavailable",
    updates: updatePort ? "loading" : "unavailable",
  };
  let destroyed = false;
  let refreshing = false;
  let refreshQueued = false;
  // A manual choice wins for the lifetime of this Surface mount. Subsequent
  // provider events must not reopen a panel the user just closed.
  let userDetailsChoice = null;
  let detailsExpanded = false;
  const setDetailsExpanded = (next) => {
    detailsExpanded = next;
    if (details.hidden !== !next) details.hidden = !next;
    const aria = String(next);
    if (detailsToggle.getAttribute("aria-expanded") !== aria) {
      detailsToggle.setAttribute("aria-expanded", aria);
    }
    const label = localization.translate(next ? "home.status.collapse" : "home.status.expand");
    if (detailsToggle.textContent !== label) detailsToggle.textContent = label;
  };
  const onDetailsToggle = () => {
    userDetailsChoice = !detailsExpanded;
    setDetailsExpanded(userDetailsChoice);
  };
  detailsToggle.addEventListener("click", onDetailsToggle);

  const render = () => {
    if (destroyed) return;
    // Re-read current authoritative snapshots at render time. Subscription
    // notifications can be delayed across logout, reconnect and account swap.
    if (identityPort) {
      // Invalid snapshot reads unavailable, never throws inside the
      // publisher or freezes the last session as current.
      state.account = readHomeSnapshot(identityPort, validateIdentitySessionSnapshot);
      sourceState.account = !state.account || state.account.state === "unavailable" ? "unavailable" : "ready";
    }
    if (syncPort) {
      state.sync = readHomeSnapshot(syncPort, validateSyncRuntimeSnapshot);
      sourceState.sync = state.sync ? "ready" : "unavailable";
    }
    if (updatePort) {
      // Same rule as account/sync above: the subscription payload is only an
      // invalidation signal. A delayed payload must not resurrect an earlier
      // update state, an unpublished transition must still paint, and a
      // snapshot the contract rejects must never read as a healthy widget.
      // A null snapshot is still loading; a rejected one is unavailable.
      try {
        const snapshot = updatePort.getSnapshot();
        state.updates = snapshot === null ? null : validateUpdateStatusSnapshot(snapshot);
        sourceState.updates = snapshot === null ? "loading" : "ready";
      } catch {
        state.updates = null;
        sourceState.updates = "unavailable";
      }
    }
    const translate = localization.translate;
    const locale = localization.getLocale();
    const presentation = {
      internet: networkValue(state.network, sourceState.network, translate),
      account: accountValue(state.account, sourceState.account, translate),
      sync: projectHomeSyncStatus(state.sync, sourceState.sync, state.account, translate, locale),
      storage: storageValue(state.storage, sourceState.storage, translate, locale),
      updates: updateValue(state.updates, sourceState.updates, translate),
    };
    for (const [key, item] of Object.entries(presentation)) {
      const element = values.get(key);
      if (!element) continue;
      if (element.textContent !== item.text) element.textContent = item.text;
      if (element.dataset.state !== item.state) element.dataset.state = item.state;
    }

    const availableCount = Object.values(sourceState).filter((value) => value === "ready").length;
    const unavailableCount = Object.values(sourceState).filter((value) => value === "unavailable").length;
    const loadingCount = Object.values(sourceState).filter((value) => value === "loading").length;
    const connectionState = loadingCount > 0 && availableCount === 0
      ? "loading"
      : availableCount === 0
        ? "unavailable"
        : unavailableCount === 0 && loadingCount === 0
          ? "ready"
          : "partial";
    const attention = homeStatusNeedsAttention(presentation, sourceState);
    const badgeState = attention ? "attention" : connectionState;
    if (connection) {
      const messageId = attention ? "home.status.connection.attention" : connectionState === "loading"
        ? "home.status.loading"
        : connectionState === "ready"
          ? "home.status.connection.ready"
          : connectionState === "partial"
            ? "home.status.connection.partial"
            : "home.status.connection.unavailable";
      const nextMessage = translate(messageId);
      if (connection.textContent !== nextMessage) connection.textContent = nextMessage;
      if (connection.dataset.state !== badgeState) connection.dataset.state = badgeState;
    }
    if (note) {
      const messageId = attention ? "home.status.note.attention" : connectionState === "loading"
        ? "home.status.note.loading"
        : connectionState === "ready"
          ? "home.status.note.ready"
          : connectionState === "partial"
            ? "home.status.note.partial"
            : "home.status.note.unavailable";
      const nextMessage = translate(messageId);
      if (note.textContent !== nextMessage) note.textContent = nextMessage;
    }
    setDetailsExpanded(userDetailsChoice ?? attention);
  };

  const markReadPortsLoading = () => {
    // A new connectivity/read request invalidates old successful indicators.
    // Do not keep presenting a cached "connected" interface or disk amount
    // as if the OS confirmed it after the latest reconnect event.
    if (networkPort) {
      state.network = null;
      sourceState.network = "loading";
    }
    if (metricsPort) {
      state.storage = null;
      sourceState.storage = "loading";
    }
    render();
  };

  const refreshReadPorts = async () => {
    if (destroyed) return;
    markReadPortsLoading();
    // A connectivity/focus event during a pending read requires a fresh
    // snapshot after that read finishes; do not silently discard the event.
    if (refreshing) {
      refreshQueued = true;
      return;
    }
    refreshing = true;
    const reads = [
      ["network", networkPort, validateNetworkStatusSnapshot],
      ["storage", metricsPort, validateSystemMetricsSnapshot],
    ].filter(([, port]) => port !== null);
    await Promise.all(reads.map(async ([key, port, validate]) => {
      try {
        const snapshot = await readHomeStatusWithDeadline(port, validate);
        if (destroyed || refreshQueued) return;
        state[key] = snapshot;
        sourceState[key] = "ready";
      } catch {
        if (destroyed || refreshQueued) return;
        state[key] = null;
        sourceState[key] = "unavailable";
      } finally {
        // Independent readouts can settle separately: do not hold network
        // feedback behind a slow storage provider (or the reverse).
        render();
      }
    }));
    refreshing = false;
    if (refreshQueued && !destroyed) {
      refreshQueued = false;
      void refreshReadPorts();
    }
  };

  const unsubscribeIdentity = identityPort?.subscribe(() => {
    render();
  });
  const unsubscribeSync = syncPort?.subscribe(() => {
    render();
  });
  const unsubscribeUpdates = updatePort?.subscribe(() => {
    render();
  });
  const unsubscribeLocalization = localization.subscribe(render);
  const onRefresh = () => { void refreshReadPorts(); };
  const onVisibilityChange = () => {
    if (documentObject.visibilityState === "visible") onRefresh();
  };
  windowObject?.addEventListener("online", onRefresh, { passive: true });
  windowObject?.addEventListener("offline", onRefresh, { passive: true });
  windowObject?.addEventListener("focus", onRefresh, { passive: true });
  documentObject.addEventListener("visibilitychange", onVisibilityChange, { passive: true });
  render();
  void refreshReadPorts();

  return Object.freeze({
    dispose() {
      if (destroyed) return;
      destroyed = true;
      unsubscribeIdentity?.();
      unsubscribeSync?.();
      unsubscribeUpdates?.();
      unsubscribeLocalization?.();
      detailsToggle.removeEventListener("click", onDetailsToggle);
      windowObject?.removeEventListener("online", onRefresh);
      windowObject?.removeEventListener("offline", onRefresh);
      windowObject?.removeEventListener("focus", onRefresh);
      documentObject.removeEventListener("visibilitychange", onVisibilityChange);
    },
  });
}
