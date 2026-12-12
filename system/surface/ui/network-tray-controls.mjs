import {
  assertNetworkStatusPort,
  validateNetworkStatusSnapshot,
} from "../../contracts/network-status.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import { resolveRegionalTimeZone } from "../../services/preferences/regional.mjs";
import { createVisibilityPoll } from "../../services/surface/visibility-poll.mjs";

const POLL_INTERVAL_MS = 5000;

export function formatNetworkReceivedAt(value, locale = "pt-BR", timeZone = resolveRegionalTimeZone()) {
  const date = new Date(value);
  if (!Number.isFinite(value) || Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat(locale, {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

function signalLevel(signalDbm) {
  if (!Number.isInteger(signalDbm)) return 0;
  if (signalDbm >= -50) return 4;
  if (signalDbm >= -60) return 3;
  if (signalDbm >= -70) return 2;
  return 1;
}

function signalMessageId(level) {
  return [
    null,
    "network.signal.weak",
    "network.signal.fair",
    "network.signal.good",
    "network.signal.strong",
  ][level] ?? null;
}

function choosePrimaryInterface(snapshot) {
  const connected = snapshot.interfaces.filter((entry) => entry.state === "connected");
  const wifi = connected
    .filter((entry) => entry.kind === "wifi")
    .sort((left, right) => (right.signalDbm ?? -999) - (left.signalDbm ?? -999))[0];
  if (wifi) return wifi;
  const ethernet = connected.find((entry) => entry.kind === "ethernet");
  if (ethernet) return ethernet;
  if (connected[0]) return connected[0];
  return (
    snapshot.interfaces.find((entry) => entry.kind === "wifi")
    ?? snapshot.interfaces.find((entry) => entry.kind === "ethernet")
    ?? snapshot.interfaces[0]
    ?? null
  );
}

function kindKey(entry) {
  if (entry?.kind === "wifi") return "wifi";
  if (entry?.kind === "ethernet") return "ethernet";
  return "other";
}

function stateCopy(entry) {
  if (!entry) {
    return {
      kind: "unknown",
      state: "unknown",
      signalLevel: 0,
      labelMessageId: "network.status.unavailable.label",
      titleMessageId: "network.status.unavailable.title",
      qualityMessageId: null,
    };
  }

  const key = kindKey(entry);
  if (entry.state !== "connected") {
    return {
      kind: entry.kind,
      state: entry.state,
      signalLevel: 0,
      labelMessageId:
        entry.state === "unknown"
          ? `network.kind.${key}`
          : `network.status.${key}.disconnected.label`,
      titleMessageId:
        entry.state === "unknown"
          ? `network.status.${key}.unknown.title`
          : `network.status.${key}.disconnected.title`,
      qualityMessageId: null,
    };
  }

  if (entry.kind === "wifi") {
    const level = signalLevel(entry.signalDbm);
    return {
      kind: "wifi",
      state: "connected",
      signalLevel: level,
      labelMessageId: "network.kind.wifi",
      titleMessageId:
        level > 0
          ? "network.status.wifi.connectedSignal.title"
          : "network.status.wifi.connected.title",
      qualityMessageId: signalMessageId(level),
    };
  }

  if (entry.kind === "ethernet") {
    return {
      kind: "ethernet",
      state: "connected",
      signalLevel: 0,
      labelMessageId: "network.kind.ethernet",
      titleMessageId: "network.status.ethernet.connected.title",
      qualityMessageId: null,
    };
  }

  return {
    kind: "other",
    state: "connected",
    signalLevel: 0,
    labelMessageId: "network.kind.other",
    titleMessageId: "network.status.other.connected.title",
    qualityMessageId: null,
  };
}

// The tray only paints the summarized primary interface. Compare those exact
// visible fields so the 5-second poll does not rewrite the DOM when nothing
// the user can see changed (same policy as the battery tray).
export function sameNetworkTraySummary(previous, next) {
  if (previous === null || next === null) return false;
  return previous.kind === next.kind
    && previous.state === next.state
    && previous.signalLevel === next.signalLevel
    && previous.labelMessageId === next.labelMessageId
    && previous.titleMessageId === next.titleMessageId
    && previous.qualityMessageId === next.qualityMessageId;
}

export function summarizeNetworkStatus(value) {
  const snapshot = validateNetworkStatusSnapshot(value);
  return Object.freeze(stateCopy(choosePrimaryInterface(snapshot)));
}

function localizeSummary(summary, translate) {
  const titleValues = summary.qualityMessageId
    ? { quality: translate(summary.qualityMessageId) }
    : {};
  return Object.freeze({
    ...summary,
    label: translate(summary.labelMessageId),
    title: translate(summary.titleMessageId, titleValues),
  });
}

export function mountNetworkTrayControls(
  root,
  networkStatus,
  surfaceLifecycle,
  { pollIntervalMs = POLL_INTERVAL_MS } = {},
) {
  if (!(root instanceof Element)) {
    throw new TypeError("Network tray controls require a Surface root Element");
  }
  const port = assertNetworkStatusPort(networkStatus);
  const lifecycle = assertSurfaceRenderLifecycle(surfaceLifecycle);
  const preferences = lifecycle.preferences == null
    ? null : assertPreferenceRuntimePort(lifecycle.preferences);
  const localization = lifecycle.localization;
  const t = localization.translate;
  const tray = root.querySelector("[data-connectivity-tray]");
  const label = root.querySelector("[data-connectivity-label]");
  const icon = root.querySelector("[data-connectivity-icon]");
  if (!tray || !label || !icon) {
    throw new Error("Network tray controls require the shared system tray");
  }

  let destroyed = false;
  let polling = false;
  let lastSnapshot = null;
  let lastSummary = null;
  let lastSuccessAt = null;
  let lastObservation = "initial";
  let observedTimeZone = resolveRegionalTimeZone(preferences?.getSnapshot() ?? {});

  const receivedAt = () =>
    formatNetworkReceivedAt(lastSuccessAt, localization.getLocale(),
      resolveRegionalTimeZone(preferences?.getSnapshot() ?? {}))
    ?? t("network.time.unknown");

  const render = (snapshot, { stale = false } = {}) => {
    lastSummary = summarizeNetworkStatus(snapshot);
    const next = localizeSummary(lastSummary, t);
    lastObservation = stale ? "stale" : "current";
    tray.dataset.networkKind = next.kind;
    tray.dataset.networkState = next.state;
    tray.dataset.networkObservation = lastObservation;
    tray.title = stale
      ? t("network.tray.stale.title", { title: next.title, time: receivedAt() })
      : next.title;
    // aria-label overrides the visible label for assistive tech; the hover
    // title alone would hide kind, state and staleness from it.
    tray.ariaLabel = `${tray.title}. ${t("shell.network.quickOpen")}`;
    label.textContent = stale
      ? t("network.tray.stale.label", { label: next.label })
      : next.label;
    icon.dataset.state = stale
      ? "unknown"
      : next.state === "connected" ? "online" : "offline";
    icon.dataset.networkKind = next.kind;
    icon.dataset.signalLevel = String(next.signalLevel);
    tray.dataset.networkDetailOwner = "true";
  };

  const renderUnavailable = () => {
    lastSummary = null;
    lastObservation = "unavailable";
    tray.dataset.networkKind = "unknown";
    tray.dataset.networkState = "unknown";
    tray.dataset.networkObservation = lastObservation;
    tray.title = t("network.tray.unavailable.title");
    tray.ariaLabel = `${tray.title}. ${t("shell.network.quickOpen")}`;
    label.textContent = t("network.tray.unavailable.label");
    icon.dataset.state = "unknown";
    icon.dataset.networkKind = "unknown";
    icon.dataset.signalLevel = "0";
    tray.dataset.networkDetailOwner = "true";
  };

  const refresh = async () => {
    if (destroyed || polling) return;
    polling = true;
    try {
      const snapshot = validateNetworkStatusSnapshot(await port.read());
      if (destroyed) return;
      const unchanged = sameNetworkTraySummary(
        lastSummary, summarizeNetworkStatus(snapshot),
      ) && lastObservation === "current";
      lastSnapshot = snapshot;
      // Keep the most recent successful observation time, even when the
      // visible summary does not change. A later failure must use this time.
      lastSuccessAt = Date.now();
      if (!unchanged) render(snapshot);
    } catch {
      if (destroyed) return;
      if (lastSnapshot) {
        if (lastObservation !== "stale") render(lastSnapshot, { stale: true });
      } else if (lastObservation !== "unavailable") {
        renderUnavailable();
      }
    } finally {
      if (!destroyed) polling = false;
    }
  };

  const rerenderPresentation = () => {
    if (destroyed) return;
    if (lastSnapshot) {
      render(lastSnapshot, { stale: lastObservation === "stale" });
    } else {
      renderUnavailable();
    }
  };
  const unsubscribeLocalization = localization.subscribe(rerenderPresentation);
  const unsubscribePreferences = preferences?.subscribe((snapshot) => {
    const nextTimeZone = resolveRegionalTimeZone(snapshot);
    if (nextTimeZone === observedTimeZone) return;
    observedTimeZone = nextTimeZone;
    rerenderPresentation();
  });

  const poll = createVisibilityPoll({
    documentObject: root.ownerDocument,
    intervalMs: pollIntervalMs,
    task: () => void refresh(),
  });

  return Object.freeze({
    refresh,
    destroy() {
      destroyed = true;
      poll.destroy();
      unsubscribeLocalization();
      unsubscribePreferences?.();
      lastSnapshot = null;
      lastSummary = null;
      lastSuccessAt = null;
      delete tray.dataset.networkObservation;
      delete tray.dataset.networkDetailOwner;
    },
  });
}
