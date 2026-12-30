import { createComponentUpdateScopes } from "../../services/components/update-presentation.mjs";
import { createPageKit } from "./page-kit.mjs";
import { createSectionPage, captureSectionNavigationScroll, restoreSectionNavigationScroll, restoreSectionFocusFallback } from "./section-navigation.mjs";
import { sameHostPresentationSnapshot } from "./host-presentation-snapshot.mjs";
import { markSurfaceFeedback } from "./surface-feedback.mjs";
import { formatByteSize } from "../../services/i18n/byte-format.mjs";
import { desktopMcpStatusPresentation } from "./desktop-mcp-status-presentation.mjs";
import { assertAppActivationPort } from "../../contracts/app-activation.mjs";
import {
  assertIntelligencePort,
  validateIntelligenceSnapshot,
} from "../../contracts/intelligence.mjs";
import {
  assertComponentManager,
  validateComponentManagerSnapshot,
} from "../../contracts/component-manager.mjs";
import {
  assertSurfaceHost,
  validateSurfaceSnapshot,
} from "../../contracts/surface-host.mjs";
import {
  assertSystemMetricsPort,
  validateSystemMetricsSnapshot,
} from "../../contracts/system-metrics.mjs";
import {
  assertRecoveryStatusPort,
  validateRecoveryStatusSnapshot,
} from "../../contracts/recovery-status.mjs";
import {
  assertUpdateHistoryPort,
  validateUpdateHistorySnapshot,
} from "../../contracts/update-history.mjs";
import {
  assertUpdateStatusPort,
  validateUpdateStatusSnapshot,
} from "../../contracts/update-status.mjs";
import { productVersionLabel } from "../../contracts/product-version.mjs";
import { explainSystemStateWithIntelligence } from "../../services/intelligence/client-actions.mjs";
import {
  shortSha,
  updateIsAlerting,
  baseUpdateNeedsAttention,
} from "../../services/update/presentation.mjs";
import { mountSystemDiagnosticsReview } from "./system-diagnostics-review.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import { resolveRegionalTimeZone } from "../../services/preferences/regional.mjs";

const SYSTEM_WINDOW_SELECTOR = '[data-window-id="system"]';
const SYSTEM_EXTENSION_SELECTOR = '[data-app-extension="system-overview"]';

const SYSTEM_SECTIONS = Object.freeze([
  Object.freeze({ id: "overview", messageId: "system.section.overview" }),
  Object.freeze({ id: "performance", messageId: "system.section.performance" }),
  Object.freeze({ id: "updates", messageId: "system.section.updates" }),
  Object.freeze({ id: "storage", messageId: "system.section.storage" }),
  Object.freeze({ id: "tools", messageId: "system.section.tools" }),
  Object.freeze({ id: "diagnostics", messageId: "system.section.diagnostics" }),
  Object.freeze({ id: "about", messageId: "system.section.about" }),
]);

const OVERVIEW_UPDATE_STATUS_MESSAGE_IDS = Object.freeze({
  running: "system.overview.update.status.running",
  applied: "system.overview.update.status.applied",
  updating: "system.overview.update.status.updating",
  "candidate-armed": "system.updates.phase.restartRequired",
  "stage-error": "system.overview.update.status.pullError",
  "activation-error": "system.overview.update.status.pullError",
  "network-error": "system.overview.update.status.networkError",
  "remote-error": "system.overview.update.status.remoteError",
  "pull-error": "system.overview.update.status.pullError",
  "rolled-back": "system.overview.update.status.rolledBack",
  rejected: "system.overview.update.status.rejected",
  pinned: "system.overview.update.status.pinned",
  disabled: "system.overview.update.status.disabled",
  unavailable: "system.overview.update.status.unavailable",
});

const UPDATE_TRANSPORT_MESSAGE_IDS = Object.freeze({
  "git-main": "system.updates.transport.gitMain",
  "official-signed-release-channel": "system.updates.transport.signedRelease",
});

const OVERVIEW_UPDATE_MODE_MESSAGE_IDS = Object.freeze({
  reload: "system.overview.update.mode.reload",
  "surface-restart": "system.overview.update.mode.surfaceRestart",
  "supervisor-restart": "system.overview.update.mode.supervisorRestart",
  initial: "system.overview.update.mode.initial",
});

const OVERVIEW_BASE_SUMMARY_MESSAGE_IDS = Object.freeze({
  "candidate-requested": "system.overview.update.summary.candidateRequested",
  "candidate-fetching": "system.overview.update.summary.candidateFetching",
  "candidate-ready": "system.overview.update.summary.candidateReady",
  staged: "system.overview.update.summary.staged",
  "activation-ready": "system.overview.update.summary.activationReady",
});

const UPDATE_PHASE_MESSAGE_IDS = Object.freeze({
  checking: "system.updates.phase.checking",
  fetching: "system.updates.phase.fetching",
  validating: "system.updates.phase.validating",
  activating: "system.updates.phase.activating",
  "restart-required": "system.updates.phase.restartRequired",
  "health-wait": "system.updates.phase.healthWait",
  "waiting-pause": "system.updates.phase.waitingPause",
  rollback: "system.updates.phase.rollback",
  blocked: "system.updates.phase.blocked",
  error: "system.updates.phase.error",
  idle: "system.updates.phase.idle",
});

const BASE_PHASE_MESSAGE_IDS = Object.freeze({
  "waiting-candidate": "system.updates.basePhase.waitingCandidate",
  "candidate-requested": "system.updates.basePhase.candidateRequested",
  "candidate-fetching": "system.updates.basePhase.candidateFetching",
  "candidate-ready": "system.updates.basePhase.candidateReady",
  staged: "system.updates.basePhase.staged",
  "activation-ready": "system.updates.basePhase.activationReady",
});

const BOOT_MESSAGE_IDS = Object.freeze({
  "candidate-requested": "system.updates.boot.requested",
  "candidate-fetching": "system.updates.boot.preparing",
  "candidate-ready": "system.updates.boot.readyForStaging",
  staged: "system.updates.boot.inactiveSlot",
  "activation-ready": "system.updates.boot.pendingActivation",
});

// Every lastError token the supervisor/host can publish maps to a human
// explanation. Unknown tokens fall back to a generic message; the raw code
// only ever appears inside the collapsed technical detail.
const UPDATE_DIAGNOSTIC_MESSAGE_IDS = Object.freeze({
  "reconciling-main-history": "system.updates.diagnostic.reconciling",
  "checkout-retry-wait": "system.updates.diagnostic.retryWait",
  "fetch-retry-wait": "system.updates.diagnostic.retryWait",
  "non-fast-forward": "system.updates.diagnostic.diverged",
  "pull-helper-refresh-failed": "system.updates.diagnostic.helpers",
  "helper-refresh-failed": "system.updates.diagnostic.helpers",
  "remote-check-failed": "system.updates.diagnostic.remoteCheck",
  // Supervisor classification tokens (remote-check-<reason>): the
  // specific localized cause below wins when a reason is present; this
  // map is the fallback. Raw token stays in technical detail only.
  "remote-check-dns": "system.updates.diagnostic.remoteCheck",
  "remote-check-tls": "system.updates.diagnostic.remoteCheck",
  "remote-check-repository-not-found": "system.updates.diagnostic.remoteCheck",
  "remote-check-rate-limited": "system.updates.diagnostic.remoteCheck",
  "remote-check-auth": "system.updates.diagnostic.remoteCheck",
  "remote-check-http-error": "system.updates.diagnostic.remoteCheck",
  "remote-check-timeout": "system.updates.diagnostic.remoteCheck",
  "remote-check-connectivity": "system.updates.diagnostic.remoteCheck",
  "remote-check-transport": "system.updates.diagnostic.gitUnavailable",
  "remote-check-runtime-unavailable": "system.updates.diagnostic.gitUnavailable",
  "remote-check-disk-full": "system.updates.diagnostic.generic",
  "remote-check-unknown": "system.updates.diagnostic.remoteCheck",
  "git-unavailable": "system.updates.diagnostic.gitUnavailable",
  "local-edits-pending": "system.updates.diagnostic.localEdits",
  "update-state-unavailable": "system.updates.diagnostic.stateUnavailable",
  "reload-health-timeout": "system.updates.diagnostic.generic",
});

function updateDiagnosticMessageId(lastError) {
  if (!lastError) return null;
  return UPDATE_DIAGNOSTIC_MESSAGE_IDS[lastError]
    ?? "system.updates.diagnostic.generic";
}

// Specific cause for each Supervisor remote-check classification, in
// every locale through the system catalog; the raw reason code stays in
// the collapsed technical detail only.
const REMOTE_CHECK_REASON_MESSAGE_IDS = Object.freeze({
  dns: "system.updates.diagnostic.remoteCheckReason.dns",
  tls: "system.updates.diagnostic.remoteCheckReason.tls",
  "repository-not-found": "system.updates.diagnostic.remoteCheckReason.repositoryNotFound",
  "rate-limited": "system.updates.diagnostic.remoteCheckReason.rateLimited",
  auth: "system.updates.diagnostic.remoteCheckReason.auth",
  "http-error": "system.updates.diagnostic.remoteCheckReason.httpError",
  timeout: "system.updates.diagnostic.remoteCheckReason.timeout",
  connectivity: "system.updates.diagnostic.remoteCheckReason.connectivity",
  transport: "system.updates.diagnostic.remoteCheckReason.transport",
  "runtime-unavailable": "system.updates.diagnostic.remoteCheckReason.runtimeUnavailable",
  "disk-full": "system.updates.diagnostic.remoteCheckReason.diskFull",
  unknown: "system.updates.diagnostic.remoteCheckReason.unknown",
  failed: "system.updates.diagnostic.remoteCheckReason.unknown",
});

function remoteCheckReasonOf(snapshot) {
  if (typeof snapshot?.remoteCheckReason === "string" && snapshot.remoteCheckReason) {
    return snapshot.remoteCheckReason;
  }
  const lastError = snapshot?.lastError ?? "";
  return lastError.startsWith("remote-check-")
    ? lastError.slice("remote-check-".length)
    : "";
}


// Dev Base resolution (dev-base-resolution.json, written by dev_channel.py
// beside the candidate cache): how long a Base request has waited and why
// the chosen artifact differs from the request. The host snapshot does not
// expose it yet; read defensively so the page lights up the moment the host
// publishes baseResolution/devBaseResolution, and stays silent until then.
const BASE_RESOLUTION_REASON_MESSAGE_IDS = Object.freeze({
  "exact-commit-published": "system.updates.baseResolution.reason.exactCommitPublished",
  "exact-commit-cached": "system.updates.baseResolution.reason.exactCommitCached",
  "exact-unpublished-compatible-ancestor": "system.updates.baseResolution.reason.compatibleAncestor",
  "exact-unpublished-newer-published": "system.updates.baseResolution.reason.newerPublished",
  "exact-unpublished-latest-published": "system.updates.baseResolution.reason.latestPublished",
});

function baseResolutionOf(snapshot) {
  const raw = snapshot?.baseResolution ?? snapshot?.devBaseResolution ?? null;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const sha = (value) => (typeof value === "string" && /^[0-9a-f]{40}$/.test(value) ? value : null);
  const requested = sha(raw.requested_source_commit ?? raw.requestedSourceCommit);
  const chosen = sha(raw.source_commit ?? raw.sourceCommit);
  const relation = typeof raw.relation === "string" ? raw.relation : "";
  const reason = typeof raw.reason === "string" ? raw.reason : "";
  const age = Number.isSafeInteger(raw.age_seconds) && raw.age_seconds >= 0
    ? raw.age_seconds
    : Number.isSafeInteger(raw.ageSeconds) && raw.ageSeconds >= 0 ? raw.ageSeconds : null;
  if (!requested && !chosen && !relation && !reason && age === null) return null;
  return { requested, chosen, relation, reason, ageSeconds: age, waiting: raw.waiting === true || chosen === null };
}

function formatBaseResolutionAge(ageSeconds, t) {
  if (ageSeconds === null) return null;
  if (ageSeconds < 90) return t("system.updates.baseResolution.age.underTwoMinutes");
  const minutes = Math.round(ageSeconds / 60);
  if (minutes < 90) return t("system.updates.baseResolution.age.minutes", { minutes });
  const hours = Math.round(minutes / 60);
  if (hours < 48) return t("system.updates.baseResolution.age.hours", { hours });
  const days = Math.round(hours / 24);
  return t("system.updates.baseResolution.age.days", { days });
}

function baseResolutionText(resolution, t) {
  if (!resolution) return null;
  const reasonMessageId = BASE_RESOLUTION_REASON_MESSAGE_IDS[resolution.reason]
    ?? (resolution.waiting
      ? "system.updates.baseResolution.reason.waiting"
      : "system.updates.baseResolution.reason.resolved");
  const ageText = formatBaseResolutionAge(resolution.ageSeconds, t);
  const waitingText = resolution.waiting && ageText
    ? t("system.updates.baseResolution.waitingAge", { age: ageText })
    : "";
  return `${t(reasonMessageId)}${waitingText}`;
}

function updateDiagnosticText(snapshot, t) {
  const reason = remoteCheckReasonOf(snapshot);
  if (reason) {
    return t(REMOTE_CHECK_REASON_MESSAGE_IDS[reason]
      ?? REMOTE_CHECK_REASON_MESSAGE_IDS.unknown);
  }
  const messageId = updateDiagnosticMessageId(snapshot?.lastError);
  return messageId ? t(messageId) : null;
}

function formatOverviewTimeWithSeconds(value, locale, timeZone) {
  if (typeof value !== "string" || !value || value === "unknown") return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat(locale, {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

function overviewUpdateStatusMessageId(status) {
  return OVERVIEW_UPDATE_STATUS_MESSAGE_IDS[status]
    ?? "system.overview.update.status.unavailable";
}

function overviewUpdateModeMessageId(mode) {
  return OVERVIEW_UPDATE_MODE_MESSAGE_IDS[mode]
    ?? "system.overview.update.mode.none";
}

function overviewUpdateSummaryMessageId(snapshot) {
  if (!baseUpdateNeedsAttention(snapshot)) {
    return overviewUpdateStatusMessageId(snapshot?.status);
  }
  return OVERVIEW_BASE_SUMMARY_MESSAGE_IDS[snapshot?.baseUpdatePhase]
    ?? "system.overview.update.summary.pending";
}

// Historical System timestamps were fixed to "America/Bahia", even after a
// user selected a different regional zone. The OS preference now owns it.
// History rows format one timestamp each; constructing Intl.DateTimeFormat
// per row costs ~0.2-0.4 ms apiece on every render. Cache the two shapes by
// locale and zone, bounded so locale/zone churn cannot grow it without end.
const overviewTimestampFormatters = new Map();

function overviewTimestampFormatter(kind, locale, timeZone, options) {
  const key = JSON.stringify([kind, locale, timeZone]);
  let formatter = overviewTimestampFormatters.get(key);
  if (formatter === undefined) {
    formatter = new Intl.DateTimeFormat(locale, { timeZone, ...options });
    if (overviewTimestampFormatters.size >= 16) overviewTimestampFormatters.clear();
    overviewTimestampFormatters.set(key, formatter);
  }
  return formatter;
}

function formatOverviewTimestamp(value, locale, timeZone) {
  if (typeof value !== "string" || !value || value === "unknown") return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return overviewTimestampFormatter("history", locale, timeZone, {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

function formatOverviewReceivedAt(value, locale, timeZone) {
  const date = new Date(value);
  if (!Number.isFinite(value) || Number.isNaN(date.getTime())) return null;
  return overviewTimestampFormatter("received", locale, timeZone, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

function validSystemSection(value) {
  return SYSTEM_SECTIONS.some((section) => section.id === value);
}

const CAPABILITY_MESSAGE_IDS = Object.freeze({
  "network.https": "system.capabilities.networkHttps",
  "network.status": "system.capabilities.networkStatus",
  "network.management": "system.capabilities.networkManagement",
  "system.boot-control": "system.capabilities.bootControl",
  "filesystem.user-space": "system.capabilities.userSpace",
  "system.metrics": "system.capabilities.metrics",
  "power.status": "system.capabilities.powerStatus",
  "intelligence.system": "system.capabilities.intelligence",
});

const COMPONENT_CHANNEL_MESSAGE_IDS = Object.freeze({
  "system-base": "system.components.channel.systemBase",
  "system-bundle": "system.components.channel.systemBundle",
  "development-git": "system.components.channel.developmentGit",
  "independent-component": "system.components.channel.independent",
});

const COMPONENT_HEALTH_MESSAGE_IDS = Object.freeze({
  healthy: "system.components.health.healthy",
  failed: "system.components.health.failed",
  unknown: "system.components.health.unknown",
});

export const COMPONENT_TITLE_MESSAGE_IDS = Object.freeze({
  "ordax-base": "system.components.title.ordaxBase",
  "surface-shell": "system.components.title.surfaceShell",
  "update-service": "system.components.title.updateService",
  "network-service": "system.components.title.networkService",
  "power-service": "system.components.title.powerService",
  "local-ai-service": "system.components.title.localAiService",
  "ordax-intelligence": "system.components.title.intelligence",
  "clock-service": "system.components.title.clockService",
  files: "app.files.title",
  settings: "app.settings.title",
  account: "app.account.title",
  system: "app.system.title",
  store: "app.store.title",
});

function node(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function formatUptime(seconds) {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h ${minutes}min`;
  if (hours > 0) return `${hours}h ${minutes}min`;
  return `${minutes}min`;
}

function ratio(used, total) {
  if (!Number.isFinite(used) || !Number.isFinite(total) || total <= 0) return 0;
  return Math.min(1, Math.max(0, used / total));
}

function percent(value) {
  return `${Math.round(value * 100)}%`;
}

// Above these the page asks for attention.
const FULL = 0.9;
const HOT = 85;
// Kept beside the person's folders, but not theirs.
const SYSTEM_FOLDERS = Object.freeze(["browser", "audio-state"]);

export function mountSystemOverviewControls(
  root,
  host,
  updateStatusPort = null,
  systemMetrics = null,
  surfaceLifecycle = null,
  updateHistory = null,
  appActivation = null,
  diagnosticReviewController = null,
  componentManager = null,
  intelligence = null,
  recoveryStatus = null,
  productRuntimeStatus = null,
  tools = null,
  performance = null,
) {
  if (!(root instanceof Element)) {
    throw new TypeError("System overview controls require a Surface root Element");
  }

  const hostPort = assertSurfaceHost(host);
  const updatePort = updateStatusPort === null ? null : assertUpdateStatusPort(updateStatusPort);
  const metricsPort = systemMetrics === null ? null : assertSystemMetricsPort(systemMetrics);
  const historyPort = updateHistory === null ? null : assertUpdateHistoryPort(updateHistory);
  const activationPort = appActivation === null ? null : assertAppActivationPort(appActivation);
  const componentPort = componentManager === null ? null : assertComponentManager(componentManager);
  const intelligencePort = intelligence === null ? null : assertIntelligencePort(intelligence);
  const recoveryPort = recoveryStatus === null ? null : assertRecoveryStatusPort(recoveryStatus);
  if (productRuntimeStatus !== null && typeof productRuntimeStatus?.read !== "function") {
    throw new TypeError("Desktop Product Runtime observation port requires read()");
  }
  const productRuntimePort = productRuntimeStatus;
  const lifecycle = assertSurfaceRenderLifecycle(surfaceLifecycle);
  const preferences = lifecycle.preferences == null
    ? null : assertPreferenceRuntimePort(lifecycle.preferences);
  const regionalTimeZone = () => resolveRegionalTimeZone(preferences?.getSnapshot() ?? {});
  const localization = lifecycle.localization;
  const t = localization.translate;
  const documentObject = root.ownerDocument;

  let hostSnapshot = validateSurfaceSnapshot(hostPort.getSnapshot());
  let updateSnapshot = updatePort?.getSnapshot();
  let updateFingerprint = updateSnapshot == null ? null : JSON.stringify(updateSnapshot);
  if (updateSnapshot !== null && updateSnapshot !== undefined) {
    updateSnapshot = validateUpdateStatusSnapshot(updateSnapshot);
  }
  let metricsSnapshot = null;
  let metricsPending = false;
  let metricsReadFailed = false;
  let metricsLastSuccessAt = null;
  let metricsMessageId = null;
  let metricsOrdinal = 0;
  let historySnapshot = null;
  let historyMessageId = null;
  let componentSnapshot = componentPort
    ? validateComponentManagerSnapshot(componentPort.getSnapshot())
    : null;
  let intelligenceSnapshot = intelligencePort === null
    ? null
    : validateIntelligenceSnapshot(intelligencePort.getSnapshot());
  let intelligencePending = false;
  let intelligenceAnswer = "";
  let intelligenceMessageId = null;
  let recoverySnapshot = null;
  let recoveryPending = false;
  let recoveryMessageId = null;
  let recoveryOrdinal = 0;
  let productRuntimeSnapshot = null;
  let productRuntimePending = false;
  let productRuntimeFailed = false;
  let productRuntimeCheckedAt = 0;
  let productRuntimeOrdinal = 0;
  let historyOrdinal = 0;
  let manualUpdatePending = false;
  let manualUpdateMessageId = null;
  let manualUpdateResult = null;
  let manualCheckBaseline = null;
  let activeSection = validSystemSection(lifecycle.getAppTarget("system"))
    ? lifecycle.getAppTarget("system")
    : "overview";
  let activeTool = "";
  let destroyed = false;
  let mountedSlot = null;
  let paintPending = false;
  // Each optional System dataset is read only when its visible section needs
  // it. A hidden System window must not spend three Host requests at boot.
  let metricsPrimed = false;
  let historyPrimed = false;
  let recoveryPrimed = false;
  let diagnosticsReviewMount = null;
  // One local read-only snapshot per System owner; repainting must not re-collect.
  let diagnosticReviewStarted = false;

  const findSlot = () =>
    root.querySelector(`${SYSTEM_WINDOW_SELECTOR} ${SYSTEM_EXTENSION_SELECTOR}`);

  const disposeDiagnosticsReview = () => {
    diagnosticsReviewMount?.dispose();
    diagnosticsReviewMount = null;
  };

  const focusIdentity = (element) => {
    if (!element || !element.dataset) return null;
    if (element.dataset.systemSection) {
      return Object.freeze({ kind: "section", value: element.dataset.systemSection });
    }
    if (element.dataset.systemOverviewRefresh !== undefined) {
      return Object.freeze({ kind: "metrics-refresh", value: "" });
    }
    if (element.dataset.systemManualUpdate !== undefined) {
      return Object.freeze({ kind: "manual-update", value: "" });
    }
    if (element.dataset.systemHistoryRefresh !== undefined) {
      return Object.freeze({ kind: "history-refresh", value: "" });
    }
    if (element.dataset.systemRecoveryRefresh !== undefined) {
      return Object.freeze({ kind: "recovery-refresh", value: "" });
    }
    if (element.dataset.systemDiagnosticsPrepare !== undefined) {
      return Object.freeze({ kind: "diagnostics-prepare", value: "" });
    }
    if (element.dataset.systemDiagnosticsCopy !== undefined) {
      return Object.freeze({ kind: "diagnostics-copy", value: "" });
    }
    if (element.dataset.systemDiagnosticsExport !== undefined) {
      return Object.freeze({ kind: "diagnostics-export", value: "" });
    }
    if (element.dataset.systemIntelligenceExplain !== undefined) {
      return Object.freeze({ kind: "intelligence-explain", value: "" });
    }
    if (element.tagName === "SUMMARY" && element.closest?.(".ordax-system-technical")) {
      return Object.freeze({ kind: "technical-summary", value: "" });
    }
    return null;
  };

  const findFocusTarget = (slot, identity) => {
    if (!identity) return null;
    for (const element of slot.querySelectorAll("button, summary")) {
      const candidate = focusIdentity(element);
      if (
        candidate
        && candidate.kind === identity.kind
        && candidate.value === identity.value
      ) {
        return element;
      }
    }
    return null;
  };

  const captureInteractionState = (slot) => {
    const windowBody = slot.closest(".ordax-window-body");
    const activeElement = documentObject.activeElement;
    const activeInside = activeElement && slot.contains(activeElement);
    return Object.freeze({
      section: slot.dataset.systemActiveSection ?? "",
      navigationScrollLeft: captureSectionNavigationScroll(slot),
      windowScrollTop: windowBody?.scrollTop ?? 0,
      windowScrollLeft: windowBody?.scrollLeft ?? 0,
      focus: activeInside ? focusIdentity(activeElement) : null,
      technicalOpen: slot.querySelector(".ordax-system-technical")?.open === true,
    });
  };

  const restoreInteractionState = (slot, snapshot) => {
    const sameSection = Boolean(snapshot) && snapshot.section === activeSection;
    restoreSectionNavigationScroll(slot, snapshot?.navigationScrollLeft ?? null, sameSection);
    if (!sameSection) return;

    const technical = slot.querySelector(".ordax-system-technical");
    if (technical) technical.open = snapshot.technicalOpen === true;

    const windowBody = slot.closest(".ordax-window-body");
    if (windowBody) {
      windowBody.scrollTop = snapshot.windowScrollTop;
      windowBody.scrollLeft = snapshot.windowScrollLeft;
    }

    const target = findFocusTarget(slot, snapshot.focus);
    if (!target || target.disabled || target.hidden || target.closest?.("[hidden]")) {
      restoreSectionFocusFallback(slot, snapshot.focus, target);
      return;
    }
    target.focus({ preventScroll: true });
  };

  const kit = createPageKit(documentObject);
  const hasProblem = () => updateIsAlerting(updateSnapshot) || hostSnapshot.connectivity === "offline";
  const bytes = (value) => formatByteSize(value, localization.getLocale());
  const when = (value) => formatOverviewTimestamp(value, localization.getLocale(), regionalTimeZone()) ?? "—";
  const deliveryLabel = (value) => Number.isSafeInteger(value) && value > 0
    ? t("system.overview.delivery.number", { value })
    : t("system.overview.delivery.unnumbered");
  const note = (kind, text) => markSurfaceFeedback(node(documentObject, "p", "", text), kind);
  const refreshMetricsButton = () => kit.button(
    metricsPending ? t("system.resources.action.refreshing") : t("system.resources.action.refresh"),
    { data: { systemOverviewRefresh: "" }, disabled: metricsPending || !metricsPort },
  );
  // A failed read keeps the last numbers on screen and says how old they are.
  const metricsNotes = () => {
    const notes = [];
    if (metricsReadFailed && metricsSnapshot) {
      notes.push(note("attention", t("system.resources.stale", {
        time: formatOverviewReceivedAt(metricsLastSuccessAt, localization.getLocale(), regionalTimeZone())
          ?? t("system.overview.time.unknown"),
      })));
    } else if (metricsMessageId) notes.push(note("attention", t(metricsMessageId)));
    return notes;
  };
  const metricsMissing = () => t(!metricsPort ? "system.overview.card.metricsUnavailable"
    : metricsPending ? "system.overview.card.metricsWaiting" : metricsMessageId ?? "system.resources.waiting");

  const measuredDials = () => {
    const { memoryTotalBytes, memoryAvailableBytes, userStorageTotalBytes, userStorageFreeBytes,
      processorLoadPercent, temperatureCelsius } = metricsSnapshot;
    const memory = ratio(memoryTotalBytes - memoryAvailableBytes, memoryTotalBytes);
    const storage = ratio(userStorageTotalBytes - userStorageFreeBytes, userStorageTotalBytes);
    const items = [{
      label: t("system.page.memory"), value: percent(memory), progress: memory,
      detail: t("system.resources.memory.availableOf", { available: bytes(memoryAvailableBytes), total: bytes(memoryTotalBytes) }),
      state: memory > FULL ? "attention" : "ok",
    }, {
      label: t("system.page.storage"), value: percent(storage), progress: storage,
      detail: t("system.resources.storage.freeOf", { free: bytes(userStorageFreeBytes), total: bytes(userStorageTotalBytes) }),
      state: storage > FULL ? "attention" : "ok",
    }];
    if (processorLoadPercent !== null) items.unshift({
      label: t("system.page.processor"), value: `${processorLoadPercent}%`, progress: processorLoadPercent / 100,
      detail: t(processorLoadPercent > 90 ? "system.page.processor.busy" : "system.page.processor.normal"),
    });
    if (temperatureCelsius !== null) items.push({
      label: t("system.page.temperature"), value: `${temperatureCelsius} °C`, progress: temperatureCelsius / 105,
      detail: t(temperatureCelsius >= HOT ? "system.page.temperature.hot" : "system.page.temperature.normal"),
      state: temperatureCelsius >= HOT ? "attention" : "ok",
    });
    return items;
  };

  const renderOverview = (view) => {
    const problem = hasProblem();
    const uptime = metricsSnapshot ? t("system.page.uptime", { value: formatUptime(metricsSnapshot.uptimeSeconds) }) : metricsMissing();
    const connectivity = t({
      online: "system.overview.connectivity.online", offline: "system.overview.connectivity.offline",
    }[hostSnapshot.connectivity] ?? "system.overview.connectivity.unknown");
    view.append(kit.status({
      state: problem ? "attention" : "ok",
      title: hostSnapshot.connectivity === "offline" ? t("system.overview.health.offline")
        : problem ? t(overviewUpdateSummaryMessageId(updateSnapshot)) : t("system.page.ok"),
      detail: uptime,
      notes: metricsNotes(),
      action: refreshMetricsButton(),
    }));
    if (metricsSnapshot) view.append(kit.dials(t("system.overview.aria"), measuredDials()));
    const rows = [
      kit.row({ label: t("system.overview.card.connectivity"), value: connectivity }),
      kit.row({
        label: t("system.section.updates"),
        detail: updateSnapshot ? deliveryLabel(updateSnapshot.deliveryNumber) : t("system.overview.card.deliveryUnavailable"),
        value: updateSnapshot ? updateHeadline().title : null,
        control: kit.button(t("system.page.see"), { data: { systemSection: "updates" } }),
      }),
    ];
    if (productRuntimePort) {
      const state = desktopMcpStatusPresentation(productRuntimeSnapshot, productRuntimeFailed);
      rows.push(kit.row({ label: t("system.overview.mcp.card"), detail: t(state.detailId), value: t(state.valueId) }));
    }
    view.append(kit.group("", rows));
  };

  const renderStorage = (view) => {
    if (!metricsSnapshot) {
      view.append(kit.status({ state: metricsPending ? "working" : "attention", title: metricsMissing(), action: refreshMetricsButton() }));
      return;
    }
    const { userStorageTotalBytes: total, userStorageFreeBytes: free, userFolders } = metricsSnapshot;
    const folders = userFolders.filter((folder) => !SYSTEM_FOLDERS.includes(folder.name));
    const used = total - free;
    const yours = folders.reduce((sum, folder) => sum + folder.bytes, 0);
    const parts = [
      ...folders.filter((folder) => folder.bytes > 0).map((folder, index) => ({ ...folder, tone: String(index % 5) })),
      { name: t("system.page.storage.system"), bytes: Math.max(0, used - yours), tone: "system" },
    ];
    const bar = node(documentObject, "div", "ordax-page-bar");
    bar.setAttribute("role", "meter");
    bar.setAttribute("aria-label", t("system.resources.storage.used"));
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", "100");
    bar.setAttribute("aria-valuenow", String(Math.round(ratio(used, total) * 100)));
    bar.setAttribute("aria-valuetext", t("system.resources.storage.freeOf", { free: bytes(free), total: bytes(total) }));
    for (const part of parts) {
      const piece = node(documentObject, "span", "");
      piece.dataset.tone = part.tone;
      piece.style.flexGrow = String(ratio(part.bytes, total));
      piece.title = `${part.name} · ${bytes(part.bytes)}`;
      bar.append(piece);
    }
    const rest = node(documentObject, "span", "");
    rest.style.flexGrow = String(ratio(free, total));
    bar.append(rest);
    view.append(kit.status({
      state: ratio(used, total) > FULL ? "attention" : "ok",
      title: t("system.page.storage.free", { value: bytes(free) }),
      detail: t("system.page.storage.used", { used: bytes(used), total: bytes(total) }),
      notes: [node(documentObject, "span", "", t("system.resources.storage.scope")), ...metricsNotes()],
      action: refreshMetricsButton(),
    }), bar);
    const open = (path) => kit.button(t("system.page.open"), { data: { launchApp: "files", appTarget: path } });
    view.append(kit.group(t("system.page.storage.where"), parts.map((part) => kit.row({
      label: part.name, value: bytes(part.bytes), data: { tone: part.tone },
      control: part.tone === "system" ? null : open(`/${part.name}`),
    }))));
  };

  /** What the updater is doing, in one title and the reasons behind it. */
  const updateHeadline = () => {
    const checking = manualUpdatePending || updateSnapshot.manualCheckPending || updateSnapshot.phase === "checking";
    const alerting = updateIsAlerting(updateSnapshot);
    const working = checking || ["fetching", "validating", "activating", "health-wait"].includes(updateSnapshot.phase);
    const title = checking
      ? t("system.updates.phase.checking")
      : !alerting && ["running", "applied"].includes(updateSnapshot.status) && updateSnapshot.phase === "idle"
        ? t("system.updates.hero.upToDate")
        : updateSnapshot.phase === "waiting-pause"
          ? t("system.updates.phase.waitingPause")
          : t(overviewUpdateSummaryMessageId(updateSnapshot));
    return { title, alerting, state: working ? "working" : alerting ? "attention" : "ok" };
  };

  const updateNotes = (alerting) => {
    const notes = [];
    if (updateSnapshot.bootRefreshRequired && updateSnapshot.baseUpdatePhase === "activation-ready") {
      notes.push(note("information", t("system.overview.update.detail.activationReady")));
    }
    if (updateSnapshot.phase === "restart-required") notes.push(note("information", t("system.updates.manual.restartDetail")));
    if (manualUpdateMessageId) {
      notes.push(note(manualUpdateMessageId === "system.updates.manual.failed" ? "attention" : "information", t(manualUpdateMessageId)));
    }
    // An old failed check is no longer news once the state above is healthy.
    const completedAt = manualUpdateResult
      ? (manualUpdateResult.ok || alerting ? manualUpdateResult.at : null)
      : updateSnapshot.manualCheckCompletedAt
        ? formatOverviewTimeWithSeconds(updateSnapshot.manualCheckCompletedAt, localization.getLocale(), regionalTimeZone())
        : null;
    const failed = manualUpdateResult ? !manualUpdateResult.ok : alerting;
    if (completedAt && failed) notes.push(note("attention", t("system.updates.manual.resultFailed", { value: completedAt })));
    const reason = updateDiagnosticText(updateSnapshot, t);
    if (reason) notes.push(note(alerting ? "attention" : "information", reason));
    else if (alerting) notes.push(note("attention", t("system.updates.attention.generic")));
    return notes;
  };

  const updateFacts = () => {
    const entries = [
      [t("system.updates.fact.commit"), shortSha(updateSnapshot.sourceSha)],
      [t("system.updates.fact.status"), t(overviewUpdateStatusMessageId(updateSnapshot.status))],
      [t("system.updates.fact.phase"), t(UPDATE_PHASE_MESSAGE_IDS[updateSnapshot.phase] ?? "system.updates.phase.idle")],
      [t("system.updates.fact.applyMode"), t(overviewUpdateModeMessageId(updateSnapshot.applyMode))],
    ];
    const add = (id, value) => { if (value) entries.push([t(`system.updates.fact.${id}`), value]); };
    add("runtimeSurface", updateSnapshot.runtimeSurfaceSha && shortSha(updateSnapshot.runtimeSurfaceSha));
    const transport = UPDATE_TRANSPORT_MESSAGE_IDS[updateSnapshot.updateTransport];
    add("transport", transport && t(transport));
    add("target", updateSnapshot.targetSha && shortSha(updateSnapshot.targetSha));
    add("attempt", updateSnapshot.attemptId);
    if (updateSnapshot.lastAppliedAt !== "unknown") {
      add("lastApplied", when(updateSnapshot.lastAppliedAt));
      add("duration", t("system.updates.duration", {
        apply: updateSnapshot.lastApplyDurationSeconds, stage: updateSnapshot.lastStageDurationSeconds,
      }));
    }
    add("blockedCommit", updateSnapshot.rejectedSha && shortSha(updateSnapshot.rejectedSha));
    const base = baseResolutionOf(updateSnapshot);
    if (updateSnapshot.bootRefreshRequired) {
      add("baseProgress", t(BASE_PHASE_MESSAGE_IDS[updateSnapshot.baseUpdatePhase] ?? "system.updates.basePhase.none"));
      add("baseCandidate", updateSnapshot.baseUpdateSha && shortSha(updateSnapshot.baseUpdateSha));
    }
    add("baseResolution", baseResolutionText(base, t));
    if (base?.chosen && base.chosen !== updateSnapshot.baseUpdateSha) add("baseCandidate", shortSha(base.chosen));
    add("boot", t(updateSnapshot.bootRefreshRequired
      ? BOOT_MESSAGE_IDS[updateSnapshot.baseUpdatePhase] ?? "system.updates.boot.pendingActivation"
      : "system.updates.boot.none"));
    return entries;
  };

  // Stable, privacy-safe Owner/Dev keys mirrored by ordax-diagnose.
  const updateCodes = () => {
    const base = baseResolutionOf(updateSnapshot);
    const power = updateSnapshot.hostPower ?? {};
    return [
      [t("system.updates.technical.code"), updateSnapshot.lastError],
      ["remote_check_reason", remoteCheckReasonOf(updateSnapshot)],
      ["manual_check_completed_at", updateSnapshot.manualCheckCompletedAt],
      ["base_resolution_requested", base?.requested],
      ["base_resolution_chosen", base?.chosen],
      ["base_resolution_relation", base?.relation],
      ["base_resolution_reason", base?.reason],
      ["base_resolution_age_seconds", base?.ageSeconds ?? null],
      ["power.last_action", power.lastAction],
      ["power.last_status", power.lastStatus],
      ["power.last_stage", power.lastStage],
      ["power.last_failure", power.lastFailure],
      ["power.last_mount_error", power.lastMountError],
    ].filter(([, value]) => value !== null && value !== undefined && !["", "unknown", "unavailable"].includes(value))
      .map(([label, value]) => node(documentObject, "p", "ordax-system-technical-line", `${label}: ${value}`));
  };

  const recoveryFacts = () => {
    const sha = (value) => value ? shortSha(value) : t("system.recovery.notObserved");
    const named = (prefix, names, value) => names[value] ? t(`system.recovery.${prefix}.${names[value]}`) : value;
    return [
      [t("system.recovery.fact.runningSlot"), named("slot",
        { current: "current", "known-good": "knownGood", candidate: "candidate", unknown: "unknown" }, recoverySnapshot.bootSlot)],
      [t("system.recovery.fact.runningSource"), sha(recoverySnapshot.runningSourceSha)],
      [t("system.recovery.fact.current"), sha(recoverySnapshot.currentSha)],
      [t("system.recovery.fact.knownGood"), sha(recoverySnapshot.knownGoodSha)],
      [t("system.recovery.fact.candidate"), sha(recoverySnapshot.candidateSha)],
      [t("system.recovery.fact.transaction"), t(recoverySnapshot.transactionPresent
        ? "system.recovery.transaction.present" : "system.recovery.transaction.absent")],
      [t("system.recovery.fact.entry"), named("entry",
        { verified: "verified", missing: "missing", invalid: "invalid", unavailable: "unavailable" }, recoverySnapshot.recoveryEntryStatus)],
    ];
  };

  /** The deliveries, newest first, and which of them reached this computer. */
  const renderReleases = () => {
    const refresh = kit.button(t("system.history.refresh"), { data: { systemHistoryRefresh: "" } });
    const title = t("system.page.releases");
    const options = { action: refresh, className: "ordax-page-scroll" };
    if (!historySnapshot) {
      return kit.group(title, [kit.row({ label: t(historyMessageId ?? "system.history.reading") })], options);
    }
    const applied = new Map(historySnapshot.applications.map((entry) => [entry.sourceSha, entry]).reverse());
    const rows = historySnapshot.releases.map((entry) => {
      const here = applied.get(entry.sourceSha);
      return kit.row({
        label: entry.title,
        detail: `${deliveryLabel(entry.deliveryNumber)} · ${when(entry.releasedAt)}`,
        value: here ? t(here.result === "applied" ? "system.page.release.here" : "system.history.result.rolledBack") : null,
        data: here ? { state: here.result === "applied" ? "here" : "undone" } : {},
      });
    });
    if (historyMessageId) rows.unshift(kit.row({ label: t(historyMessageId) }));
    return kit.group(title, rows.length ? rows : [kit.row({ label: t("system.history.applications.empty") })], options);
  };

  const renderSafety = () => {
    const rows = [kit.row({
      label: t("system.page.safety.back"),
      detail: t("system.page.safety.backDetail"),
      value: recoverySnapshot
        ? t(recoverySnapshot.knownGoodSha ? "system.page.safety.ready" : "system.page.safety.missing")
        : recoveryPort ? t(recoveryMessageId ? "system.page.safety.unread" : "system.updates.manual.pending") : null,
    })];
    if (updateSnapshot) {
      rows.push(kit.row({
        label: t("system.page.safety.restart"),
        value: t(updateSnapshot.phase === "restart-required" ? "system.page.safety.restartWhenYouCan" : "system.page.safety.restartNo"),
      }));
      if (updateSnapshot.lastAppliedAt !== "unknown") {
        rows.push(kit.row({ label: t("system.updates.fact.lastApplied"), value: when(updateSnapshot.lastAppliedAt) }));
      }
    }
    return kit.group(t("system.page.safety"), rows);
  };

  const renderUpdates = (view) => {
    if (!updateSnapshot) {
      view.append(kit.status({ state: "attention", title: t("system.overview.update.status.unavailable"), detail: t("system.updates.unavailable") }));
    } else {
      const { title, alerting, state } = updateHeadline();
      const checked = updateSnapshot.checkedAt && updateSnapshot.checkedAt !== "unknown"
        ? t("system.updates.hero.lastChecked", { value: when(updateSnapshot.checkedAt) })
        : t("system.updates.hero.neverChecked");
      const pending = manualUpdatePending || updateSnapshot.manualCheckPending;
      const action = updateSnapshot.manualCheckAvailable === true && typeof updatePort?.requestCheck === "function"
        ? kit.button(t(pending ? "system.updates.manual.pending"
          : updateSnapshot.phase === "waiting-pause" ? "system.updates.manual.now" : "system.updates.manual.action"), {
          primary: true, data: { systemManualUpdate: "" }, disabled: pending || updateSnapshot.phase === "restart-required",
        }) : null;
      view.append(kit.status({
        state, title, action,
        detail: `${deliveryLabel(updateSnapshot.deliveryNumber)} · ${hostSnapshot.connectivity === "offline" ? t("system.updates.hero.networkOffline") : checked}`,
        notes: updateNotes(alerting),
      }));
    }
    const side = renderSafety();
    const main = historyPort ? kit.columns(renderReleases(), side) : side;
    main.classList.add("ordax-page-fill");
    view.append(main);
    const technical = [];
    if (updateSnapshot) technical.push(kit.facts(updateFacts()), ...updateCodes());
    if (recoverySnapshot) {
      technical.push(node(documentObject, "strong", "", t("system.recovery.title")), kit.facts(recoveryFacts()));
      if (recoverySnapshot.recoveryEntryStatus !== "verified") technical.push(note("attention", t("system.recovery.entryWarning")));
    }
    if (recoveryMessageId) technical.push(note("attention", t(recoveryMessageId)));
    if (recoveryPort) {
      technical.push(kit.button(t(recoveryPending ? "system.recovery.refreshing" : "system.recovery.refresh"), {
        data: { systemRecoveryRefresh: "" }, disabled: recoveryPending,
      }));
    }
    if (technical.length) view.append(kit.details(t("system.updates.technical.title"), technical));
  };

  const mapped = (messages, value) => messages[value] ? t(messages[value]) : String(value ?? "");
  const componentTitleLabel = (id, fallback) => COMPONENT_TITLE_MESSAGE_IDS[id] ? t(COMPONENT_TITLE_MESSAGE_IDS[id]) : fallback;

  const renderAbout = (view) => {
    view.append(kit.status({
      state: "ok",
      title: productVersionLabel(),
      detail: updateSnapshot ? `${deliveryLabel(updateSnapshot.deliveryNumber)} · ${shortSha(updateSnapshot.sourceSha)}` : t("system.about.delivery.unavailable"),
    }));
    const machine = metricsSnapshot?.machine ?? null;
    const rows = [];
    if (machine?.model) rows.push(kit.row({ label: t("system.page.machine.model"), value: machine.model }));
    if (machine?.processor) rows.push(kit.row({ label: t("system.page.processor"), value: machine.processor }));
    if (metricsSnapshot) {
      rows.push(kit.row({ label: t("system.page.memory"), value: bytes(metricsSnapshot.memoryTotalBytes) }));
      rows.push(kit.row({ label: t("system.page.storage"), value: bytes(metricsSnapshot.userStorageTotalBytes) }));
    }
    if (rows.length) view.append(kit.group(t("system.page.machine"), rows));
    if (!componentSnapshot) {
      view.append(note("information", t("system.components.managerUnavailable")));
      return;
    }
    const scopes = createComponentUpdateScopes(componentSnapshot);
    const list = (titleId, components) => {
      const group = kit.group(t(titleId), components.map((component) => kit.row({
        label: componentTitleLabel(component.id, component.title),
        detail: mapped(COMPONENT_CHANNEL_MESSAGE_IDS, component.updateChannel.id),
        value: [`v${component.version}`, component.versionStage && t(`system.components.stage.${component.versionStage}`),
          mapped(COMPONENT_HEALTH_MESSAGE_IDS, component.health)].filter(Boolean).join(" · "),
        data: { componentId: component.id, releaseMode: component.releaseMode },
      })));
      group.classList.add("ordax-page-tiles");
      return group;
    };
    view.append(kit.details(t("system.components.scope.title"), [
      note("information", t("system.components.scope.productionBoundary")),
      list("system.components.scope.system", scopes.system),
      list("system.components.scope.applications", scopes.applications),
    ]));
  };

  const renderCapabilities = () => kit.details(t("system.capabilities.title"), hostSnapshot.capabilityIds.length
    ? [kit.facts(hostSnapshot.capabilityIds.map((id) => [CAPABILITY_MESSAGE_IDS[id] ? t(CAPABILITY_MESSAGE_IDS[id]) : id, id]))]
    : [note("information", t("system.capabilities.empty"))]);

  // Only where there is a model to ask.
  const renderIntelligence = () => {
    if (intelligenceSnapshot?.state !== "ready" && !intelligencePending && !intelligenceAnswer) return null;
    const rows = [kit.row({
      label: t("system.intelligence.title"),
      detail: intelligenceMessageId ? t(intelligenceMessageId) : intelligenceSnapshot?.modelId ?? "",
      control: kit.button(t(intelligencePending ? "system.intelligence.action.pending" : "system.intelligence.action.explain"), {
        data: { systemIntelligenceExplain: "" }, disabled: intelligenceSnapshot?.state !== "ready" || intelligencePending,
        title: t("system.intelligence.action.readyTitle"),
      }),
    })];
    if (intelligenceAnswer) rows.push(kit.row({ label: intelligenceAnswer, detail: t("system.intelligence.answer.provenance") }));
    return kit.group("", rows);
  };

  /** One tool at a time; it lives on while other pages are shown. */
  const renderTools = (view) => {
    const ids = tools?.ids ?? [];
    if (ids.length === 0) {
      view.append(note("information", t("system.tools.empty")));
      return;
    }
    if (!ids.includes(activeTool)) activeTool = ids[0];
    view.append(kit.choices(t("system.section.tools"), ids.map((id) => kit.choice(t(`system.tools.${id}`), {
      selected: id === activeTool, data: { systemTool: id },
    }))), tools.place(activeTool, documentObject));
  };

  const renderDiagnosticReviewMount = (view) => {
    if (diagnosticReviewController === null) return null;
    const mount = node(documentObject, "div", "ordax-page-stack ordax-page-fill");
    mount.dataset.systemDiagnosticsReviewMount = "";
    view.append(mount);
    return mount;
  };

  const paint = (slot, interaction = null) => {
    disposeDiagnosticsReview();
    slot.replaceChildren();
    slot.dataset.ordaxSystemOverviewView = "";
    slot.dataset.systemActiveSection = activeSection;
    slot.lang = localization.getLocale();

    const { page, content: view } = createSectionPage(documentObject, {
      name: "system",
      navigationLabel: t("system.navigation.aria"),
      dataKey: "systemSection",
      items: SYSTEM_SECTIONS.map(({ id, messageId }) => ({ id, label: t(messageId), active: activeSection === id })),
      title: t(`system.section.${activeSection}`),
    });
    let diagnosticMount = null;

    if (activeSection === "overview") renderOverview(view);
    else if (activeSection === "performance") {
      view.append(performance?.place() ?? note("information", t("system.overview.card.metricsUnavailable")));
    } else if (activeSection === "updates") renderUpdates(view);
    else if (activeSection === "storage") renderStorage(view);
    else if (activeSection === "about") renderAbout(view);
    else if (activeSection === "tools") renderTools(view);
    else {
      diagnosticMount = renderDiagnosticReviewMount(view);
      const intelligence = renderIntelligence();
      if (intelligence) view.append(intelligence);
      view.append(renderCapabilities());
    }
    slot.append(page);

    if (diagnosticMount) {
      diagnosticsReviewMount = mountSystemDiagnosticsReview(
        diagnosticMount,
        diagnosticReviewController,
        lifecycle,
      );
      // Entering Diagnostics is the user's request for a local review.
      // No report is exported, no network operation is initiated and a
      // subsequent repaint does not start a second collection.
      if (!diagnosticReviewStarted) {
        diagnosticReviewStarted = true;
        void diagnosticReviewController.prepare();
      }
    }
    restoreInteractionState(slot, interaction);
  };

  const renderView = (force = false) => {
    if (destroyed) return;
    const slot = findSlot();
    if (!slot) {
      disposeDiagnosticsReview();
      mountedSlot = null;
      paintPending = false;
      return;
    }
    const windowNode = slot.closest(SYSTEM_WINDOW_SELECTOR);
    // Minimized and inactive windows stay mounted; defer costly DOM rebuilds
    // until the existing Surface render lifecycle focuses the window.
    if (!windowNode || windowNode.hidden || windowNode.dataset.active !== "true") {
      paintPending = paintPending || force || slot !== mountedSlot;
      return;
    }
    // A tool redraws itself: news from elsewhere must not take the focus
    // away from someone typing in it.
    const settled = ["tools", "performance"].includes(activeSection) && slot === mountedSlot
      && slot.dataset.systemActiveSection === activeSection
      && slot.querySelector(activeSection === "tools" ? `[data-system-tool-place="${activeTool}"]` : "[data-system-performance]") !== null
      && slot.lang === localization.getLocale();
    const repaint = (force && !settled) || paintPending;
    if (!repaint && mountedSlot === slot) return;
    const interaction =
      repaint && slot === mountedSlot ? captureInteractionState(slot) : null;
    mountedSlot = slot;
    paintPending = false;
    paint(slot, interaction);
  };

  const replaceView = () => renderView(true);

  const refreshMetrics = async () => {
    if (!metricsPort || metricsPending) return;
    const ordinal = ++metricsOrdinal;
    metricsPending = true;
    metricsMessageId = null;
    replaceView();
    try {
      const next = validateSystemMetricsSnapshot(await metricsPort.read());
      if (destroyed || ordinal !== metricsOrdinal) return;
      metricsSnapshot = next;
      metricsReadFailed = false;
      metricsLastSuccessAt = Date.now();
    } catch {
      if (destroyed || ordinal !== metricsOrdinal) return;
      metricsReadFailed = true;
      metricsMessageId = metricsSnapshot
        ? "system.resources.readFailedPrevious"
        : "system.resources.readFailed";
    } finally {
      if (!destroyed && ordinal === metricsOrdinal) {
        metricsPending = false;
        replaceView();
      }
    }
  };

  const refreshProductRuntime = async () => {
    if (!productRuntimePort || productRuntimePending) return;
    const ordinal = ++productRuntimeOrdinal;
    productRuntimePending = true;
    try {
      const next = await productRuntimePort.read();
      if (!next || next.schema !== "ordax.product-runtime-supervisor-status/1"
          || next.host !== "ordax-desktop" || typeof next.processRunning !== "boolean"
          || typeof next.mcpReady !== "boolean"
          || typeof next.centralSessionAttested !== "boolean") {
        throw new Error("Invalid Desktop MCP observation");
      }
      if (destroyed || ordinal !== productRuntimeOrdinal) return;
      productRuntimeSnapshot = next;
      productRuntimeFailed = false;
    } catch {
      if (destroyed || ordinal !== productRuntimeOrdinal) return;
      productRuntimeSnapshot = null;
      productRuntimeFailed = true;
    } finally {
      if (!destroyed && ordinal === productRuntimeOrdinal) {
        productRuntimePending = false;
        productRuntimeCheckedAt = Date.now();
        replaceView();
      }
    }
  };
  const refreshRecovery = async () => {
    if (!recoveryPort || recoveryPending) return;
    const ordinal = ++recoveryOrdinal;
    recoveryPending = true;
    recoveryMessageId = null;
    replaceView();
    try {
      const next = validateRecoveryStatusSnapshot(await recoveryPort.read());
      if (destroyed || ordinal !== recoveryOrdinal) return;
      recoverySnapshot = next;
    } catch {
      if (destroyed || ordinal !== recoveryOrdinal) return;
      recoverySnapshot = null;
      recoveryMessageId = "system.recovery.readFailed";
    } finally {
      if (!destroyed && ordinal === recoveryOrdinal) {
        recoveryPending = false;
        replaceView();
      }
    }
  };

  const refreshHistory = async () => {
    if (!historyPort) return;
    const ordinal = ++historyOrdinal;
    historyMessageId = null;
    try {
      const next = validateUpdateHistorySnapshot(await historyPort.list());
      if (destroyed || ordinal !== historyOrdinal) return;
      historySnapshot = next;
    } catch {
      if (destroyed || ordinal !== historyOrdinal) return;
      historyMessageId = "system.history.readFailed";
    } finally {
      if (!destroyed && ordinal === historyOrdinal) replaceView();
    }
  };

  const refreshVisibleSection = () => {
    const windowNode = findSlot()?.closest(SYSTEM_WINDOW_SELECTOR);
    // Minimized windows remain mounted. Hidden or unfocused apps have no
    // reason to collect these optional snapshots in the background.
    if (destroyed || !windowNode || windowNode.hidden
      || windowNode.dataset.active !== "true") return;
    if (["overview", "storage", "diagnostics", "about"].includes(activeSection)
      && metricsPort && !metricsPrimed) {
      metricsPrimed = true;
      void refreshMetrics();
    }
    if (activeSection === "overview" && productRuntimePort && !productRuntimePending
        && Date.now() - productRuntimeCheckedAt > 15000) {
      // Only read while the native System window is visible and focused.
      void refreshProductRuntime();
    }
    if (activeSection === "updates") {
      if (historyPort && !historyPrimed) {
        historyPrimed = true;
        void refreshHistory();
      }
      if (recoveryPort && !recoveryPrimed) {
        recoveryPrimed = true;
        void refreshRecovery();
      }
    }
  };

  const onClick = (event) => {
    const manualUpdate = event.target.closest("[data-system-manual-update]");
    if (manualUpdate && root.contains(manualUpdate)) {
      if (!manualUpdatePending && !updateSnapshot?.manualCheckPending &&
          updateSnapshot?.phase !== "restart-required" &&
          updateSnapshot?.manualCheckAvailable === true &&
          typeof updatePort?.requestCheck === "function") {
        manualUpdatePending = true;
        manualUpdateMessageId = null;
        manualUpdateResult = null;
        manualCheckBaseline = {
          checkedAt: updateSnapshot?.checkedAt ?? "",
          status: updateSnapshot?.status ?? "",
          lastError: updateSnapshot?.lastError ?? "",
        };
        replaceView();
        void updatePort.requestCheck().then(() => {
          if (!destroyed) manualUpdateMessageId = "system.updates.manual.accepted";
        }).catch(() => {
          if (!destroyed) manualUpdateMessageId = "system.updates.manual.failed";
        }).finally(() => {
          if (destroyed) return;
          manualUpdatePending = false;
          replaceView();
        });
      }
      return;
    }
    const section = event.target.closest("[data-system-section]");
    if (section && root.contains(section) && validSystemSection(section.dataset.systemSection)) {
      const nextSection = section.dataset.systemSection;
      if (activationPort) {
        activationPort.publish({ appId: "system", target: nextSection });
      } else {
        activeSection = nextSection;
        replaceView();
        refreshVisibleSection();
      }
      return;
    }

    const tool = event.target.closest("[data-system-tool]");
    if (tool && root.contains(tool)) {
      activeTool = tool.dataset.systemTool;
      replaceView();
      return;
    }

    const refresh = event.target.closest("[data-system-overview-refresh]");
    if (refresh && root.contains(refresh)) {
      void refreshMetrics();
      void refreshProductRuntime();
      return;
    }
    const historyRefresh = event.target.closest("[data-system-history-refresh]");
    if (historyRefresh && root.contains(historyRefresh)) {
      void refreshHistory();
      return;
    }
    const recoveryRefresh = event.target.closest("[data-system-recovery-refresh]");
    if (recoveryRefresh && root.contains(recoveryRefresh)) {
      void refreshRecovery();
      return;
    }

    const intelligenceExplain = event.target.closest("[data-system-intelligence-explain]");
    if (
      intelligenceExplain
      && root.contains(intelligenceExplain)
      && intelligencePort
      && intelligenceSnapshot?.state === "ready"
      && !intelligencePending
    ) {
      intelligencePending = true;
      intelligenceAnswer = "";
      intelligenceMessageId = "system.intelligence.message.analyzing";
      replaceView();
      void explainSystemStateWithIntelligence(intelligencePort, {
        surface: hostSnapshot,
        metrics: metricsSnapshot,
      }).then((response) => {
        if (destroyed) return;
        intelligenceAnswer = response.text;
        intelligenceMessageId = "system.intelligence.message.completed";
      }).catch(() => {
        if (destroyed) return;
        intelligenceMessageId = "system.intelligence.message.failed";
      }).finally(() => {
        if (destroyed) return;
        intelligencePending = false;
        replaceView();
      });
    }
  };

  root.addEventListener("click", onClick);
  const unsubscribeRender = lifecycle.subscribeRender(() => {
    const persistedTarget = lifecycle.getAppTarget("system");
    const nextSection = validSystemSection(persistedTarget) ? persistedTarget : "overview";
    const sectionChanged = activeSection !== nextSection;
    activeSection = nextSection;
    renderView(sectionChanged);
    refreshVisibleSection();
  });
  const unsubscribePreferences = preferences?.subscribe(() => {
    if (!destroyed) replaceView();
  });
  const unsubscribeHost = hostPort.subscribe((snapshot) => {
    const nextSnapshot = validateSurfaceSnapshot(snapshot);
    // Keep the latest trusted observation without repainting an unchanged view.
    const presentationChanged = !sameHostPresentationSnapshot(hostSnapshot, nextSnapshot);
    hostSnapshot = nextSnapshot;
    if (presentationChanged) replaceView();
  });
  const unsubscribeActivation = activationPort?.subscribe((activation) => {
    if (
      activation.appId === "system"
      && activation.target !== null
      && validSystemSection(activation.target)
    ) {
      activeSection = activation.target;
      replaceView();
      refreshVisibleSection();
    }
  });
  const unsubscribeComponents = componentPort?.subscribe((snapshot) => {
    componentSnapshot = validateComponentManagerSnapshot(snapshot);
    replaceView();
  });
  const unsubscribeIntelligence = intelligencePort?.subscribe((snapshot) => {
    intelligenceSnapshot = validateIntelligenceSnapshot(snapshot);
    replaceView();
  });
  const unsubscribeUpdate = updatePort?.subscribe((snapshot) => {
    const nextSnapshot = validateUpdateStatusSnapshot(snapshot);
    const nextFingerprint = JSON.stringify(nextSnapshot);
    // Validate every host event, but avoid repainting an unchanged update.
    if (nextFingerprint === updateFingerprint) return;
    const previousAppliedSha = updateSnapshot?.lastAppliedSha ?? "";
    if (manualCheckBaseline && !nextSnapshot.manualCheckPending
        && (nextSnapshot.checkedAt !== manualCheckBaseline.checkedAt
          || nextSnapshot.status !== manualCheckBaseline.status
          || nextSnapshot.lastError !== manualCheckBaseline.lastError)) {
      manualCheckBaseline = null;
      manualUpdateMessageId = null;
      manualUpdateResult = {
        ok: !updateIsAlerting(nextSnapshot),
        at: formatOverviewReceivedAt(Date.now(), localization.getLocale(), regionalTimeZone()) ?? "",
      };
    }
    updateSnapshot = nextSnapshot;
    updateFingerprint = nextFingerprint;
    replaceView();
    if (historyPort && updateSnapshot.lastAppliedSha !== previousAppliedSha) {
      // Defer updated history until the user sees Updates; no background GET
      // for an unopened/minimized System window.
      historyPrimed = false;
      refreshVisibleSection();
    }
  });

  refreshVisibleSection();

  return Object.freeze({
    destroy() {
      destroyed = true;
      metricsOrdinal += 1;
      historyOrdinal += 1;
      recoveryOrdinal += 1;
      productRuntimeOrdinal += 1;
      disposeDiagnosticsReview();
      unsubscribeUpdate?.();
      unsubscribeIntelligence?.();
      unsubscribeComponents?.();
      unsubscribeActivation?.();
      unsubscribeHost?.();
      unsubscribePreferences?.();
      unsubscribeRender();
      root.removeEventListener("click", onClick);
      const slot = findSlot();
      if (slot?.dataset.ordaxSystemOverviewView !== undefined) {
        slot.replaceChildren();
        delete slot.dataset.ordaxSystemOverviewView;
      }
      mountedSlot = null;
    },
  });
}
