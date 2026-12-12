import { captureSectionNavigationScroll, restoreSectionNavigationScroll, restoreSectionFocusFallback } from "./section-navigation.mjs";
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
import { PRODUCT_VERSION, productVersionLabel } from "../../contracts/product-version.mjs";
import { createComponentUpdateScopes } from "../../services/components/update-presentation.mjs";
import { explainSystemStateWithIntelligence } from "../../services/intelligence/client-actions.mjs";
import {
  isRepositoryOnlyUpdate,
  shortSha,
  updateIsAlerting,
} from "../../services/update/presentation.mjs";
import { mountSystemDiagnosticsReview } from "./system-diagnostics-review.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import { resolveRegionalTimeZone } from "../../services/preferences/regional.mjs";

const SYSTEM_WINDOW_SELECTOR = '[data-window-id="system"]';
const SYSTEM_EXTENSION_SELECTOR = '[data-app-extension="system-overview"]';

const SYSTEM_SECTIONS = Object.freeze([
  Object.freeze({ id: "overview", messageId: "system.section.overview" }),
  Object.freeze({ id: "updates", messageId: "system.section.updates" }),
  Object.freeze({ id: "storage", messageId: "system.section.storage" }),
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

const OVERVIEW_BASE_DETAIL_MESSAGE_IDS = Object.freeze({
  "candidate-requested": "system.overview.update.detail.candidateRequested",
  "candidate-fetching": "system.overview.update.detail.candidateFetching",
  "candidate-ready": "system.overview.update.detail.candidateReady",
  staged: "system.overview.update.detail.staged",
  "activation-ready": "system.overview.update.detail.activationReady",
});

const UPDATE_PHASE_MESSAGE_IDS = Object.freeze({
  checking: "system.updates.phase.checking",
  fetching: "system.updates.phase.fetching",
  validating: "system.updates.phase.validating",
  activating: "system.updates.phase.activating",
  "restart-required": "system.updates.phase.restartRequired",
  "health-wait": "system.updates.phase.healthWait",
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
  // Supervisor classification tokens (remote-check-<reason>): every one
  // maps to the human remote-check explanation; pt-BR gets the specific
  // cause below. Raw token stays in technical detail only.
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

// Specific pt-BR cause for each Supervisor remote-check classification.
// Other locales keep the catalog explanation above until translated.
const REMOTE_CHECK_REASON_TEXT_PT_BR = Object.freeze({
  dns: "Não foi possível resolver o endereço da fonte de atualização (DNS). Verifique a rede e tente de novo; a entrega atual segue funcionando.",
  tls: "A conexão segura com a fonte de atualização falhou (certificado/TLS) — geralmente relógio errado. O relógio se acerta sozinho com rede; tente de novo em instantes.",
  "repository-not-found": "A fonte de atualização não foi encontrada (repositório/URL). A entrega atual segue funcionando.",
  "rate-limited": "A fonte de atualização limitou as consultas por enquanto. Tente de novo mais tarde; a entrega atual segue funcionando.",
  auth: "A fonte de atualização recusou o acesso (autenticação). A entrega atual segue funcionando.",
  "http-error": "A fonte de atualização respondeu com erro do servidor. Tente de novo mais tarde; a entrega atual segue funcionando.",
  timeout: "A consulta à fonte de atualização demorou demais e foi interrompida. Verifique a rede e tente de novo.",
  connectivity: "Sem caminho de rede até a fonte de atualização. Verifique a conexão Wi-Fi e tente de novo.",
  transport: "O transporte seguro de atualização não está disponível neste momento. A entrega atual segue funcionando.",
  "runtime-unavailable": "O componente que consulta atualizações não está montado agora. A entrega atual segue funcionando; reiniciar pode resolver.",
  "disk-full": "Sem espaço livre para baixar a atualização. Libere espaço e tente de novo.",
  unknown: "Não foi possível consultar a fonte de atualização. Verifique a rede e tente de novo; a entrega atual segue funcionando.",
  failed: "Não foi possível consultar a fonte de atualização. Verifique a rede e tente de novo; a entrega atual segue funcionando.",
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

function updateDiagnosticText(snapshot, locale, t) {
  const reason = remoteCheckReasonOf(snapshot);
  if (reason && String(locale ?? "").toLowerCase().startsWith("pt")) {
    return REMOTE_CHECK_REASON_TEXT_PT_BR[reason]
      ?? REMOTE_CHECK_REASON_TEXT_PT_BR.unknown;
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
  if (!snapshot?.bootRefreshRequired) {
    return overviewUpdateStatusMessageId(snapshot?.status);
  }
  return OVERVIEW_BASE_SUMMARY_MESSAGE_IDS[snapshot?.baseUpdatePhase]
    ?? "system.overview.update.summary.pending";
}

function overviewUpdateDetailMessageId(snapshot) {
  if (!snapshot?.bootRefreshRequired) return null;
  return OVERVIEW_BASE_DETAIL_MESSAGE_IDS[snapshot?.baseUpdatePhase]
    ?? "system.overview.update.detail.pending";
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

const COMPONENT_RELEASE_MODE_MESSAGE_IDS = Object.freeze({
  "base-ab": "system.components.releaseMode.baseAb",
  "component-slot": "system.components.releaseMode.componentSlot",
  "git-app": "system.components.releaseMode.gitApp",
  bundled: "system.components.releaseMode.bundled",
});

const COMPONENT_KIND_MESSAGE_IDS = Object.freeze({
  base: "system.components.kind.base",
  shell: "system.components.kind.shell",
  service: "system.components.kind.service",
  app: "system.components.kind.app",
});

const COMPONENT_HEALTH_MESSAGE_IDS = Object.freeze({
  healthy: "system.components.health.healthy",
  failed: "system.components.health.failed",
  unknown: "system.components.health.unknown",
});

const COMPONENT_STAGE_MESSAGE_IDS = Object.freeze({
  beta: "system.components.stage.beta",
  stable: "system.components.stage.stable",
});

const COMPONENT_CHANNEL_MESSAGE_IDS = Object.freeze({
  "system-base": "system.components.channel.systemBase",
  "system-bundle": "system.components.channel.systemBundle",
  "development-git": "system.components.channel.developmentGit",
  "independent-component": "system.components.channel.independent",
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

const COMPONENT_FAILURE_DOMAIN_MESSAGE_IDS = Object.freeze({
  boot: "system.components.failureDomain.boot",
  surface: "system.components.failureDomain.surface",
  service: "system.components.failureDomain.service",
  app: "system.components.failureDomain.app",
});

const INTELLIGENCE_STATE_MESSAGE_IDS = Object.freeze({
  ready: "system.intelligence.state.ready",
  busy: "system.intelligence.state.busy",
  degraded: "system.intelligence.state.degraded",
  error: "system.intelligence.state.error",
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

function appendMetricCard(documentObject, container, { label, value, detail = "", progress = null }) {
  const card = node(documentObject, "article", "ordax-system-card");
  card.append(node(documentObject, "span", "ordax-system-card-label", label));
  card.append(node(documentObject, "strong", "ordax-system-card-value", value));
  if (progress !== null) {
    const track = node(documentObject, "span", "ordax-system-meter");
    const fill = node(documentObject, "span", "ordax-system-meter-fill");
    const meterValue = Math.round(Math.min(1, Math.max(0, progress)) * 100);
    track.setAttribute("role", "meter");
    track.setAttribute("aria-label", label);
    track.setAttribute("aria-valuemin", "0");
    track.setAttribute("aria-valuemax", "100");
    track.setAttribute("aria-valuenow", String(meterValue));
    track.setAttribute("aria-valuetext", `${meterValue}%`);
    fill.setAttribute("aria-hidden", "true");
    fill.style.setProperty("--ordax-system-meter-value", percent(progress));
    track.append(fill);
    card.append(track);
  }
  if (detail) card.append(node(documentObject, "small", "ordax-system-card-detail", detail));
  container.append(card);
}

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

  const renderHeader = (view) => {
    const header = node(documentObject, "header", "ordax-system-header");
    const copy = node(documentObject, "div", "ordax-system-header-copy");
    copy.append(
      node(documentObject, "span", "ordax-system-eyebrow", t("system.eyebrow")),
      node(documentObject, "h3", "ordax-system-title", t(`system.section.${activeSection}`)),
      node(
        documentObject,
        "p",
        "ordax-system-subtitle",
        t(`system.section.${activeSection}.subtitle`),
      ),
    );

    const health = node(documentObject, "span", "ordax-system-health");
    const alerting = updateIsAlerting(updateSnapshot);
    health.dataset.state =
      alerting || hostSnapshot.connectivity === "offline"
        ? "attention"
        : "observed";
    health.textContent = updateSnapshot?.bootRefreshRequired
      ? t(overviewUpdateSummaryMessageId(updateSnapshot))
      : alerting
        ? t("system.overview.health.updateAttention")
        : hostSnapshot.connectivity === "offline"
          ? t("system.overview.health.offline")
          : updateSnapshot
            ? t(overviewUpdateStatusMessageId(updateSnapshot.status))
            : t("system.overview.health.active");
    header.append(copy, health);
    view.append(header);
  };

  const renderSectionNavigation = (view) => {
    const navigation = node(documentObject, "nav", "ordax-system-navigation ordax-section-navigation");
    navigation.setAttribute("aria-label", t("system.navigation.aria"));
    for (const section of SYSTEM_SECTIONS) {
      const button = node(
        documentObject,
        "button",
        "ordax-system-navigation-item ordax-section-navigation-item",
        t(section.messageId),
      );
      button.type = "button";
      button.dataset.systemSection = section.id;
      const active = activeSection === section.id;
      button.dataset.active = String(active);
      button.setAttribute("aria-current", active ? "page" : "false");
      navigation.append(button);
    }
    view.append(navigation);
  };

  const renderSummary = (view) => {
    const grid = node(documentObject, "section", "ordax-system-summary");
    grid.setAttribute("aria-label", t("system.overview.aria"));

    appendMetricCard(documentObject, grid, {
      label: t("system.overview.card.productVersion"),
      value: productVersionLabel(),
      detail: t("system.overview.card.productVersionDetail"),
    });

    const deliveryNumber = updateSnapshot?.deliveryNumber ?? null;
    const deliveryValue = Number.isSafeInteger(deliveryNumber) && deliveryNumber > 0
      ? t("system.overview.delivery.number", { value: deliveryNumber })
      : t("system.overview.delivery.unnumbered");
    appendMetricCard(documentObject, grid, {
      label: t("system.overview.card.delivery"),
      value: updateSnapshot ? deliveryValue : "—",
      detail: updateSnapshot
        ? t("system.overview.card.deliveryDetail", {
            sha: shortSha(updateSnapshot.sourceSha),
            mode: t(overviewUpdateModeMessageId(updateSnapshot.applyMode)),
          })
        : t("system.overview.card.deliveryUnavailable"),
    });

    const updateDetailMessageId = overviewUpdateDetailMessageId(updateSnapshot);
    const checkedAt = updateSnapshot?.checkedAt && updateSnapshot.checkedAt !== "unknown"
      ? formatOverviewTimestamp(updateSnapshot.checkedAt, localization.getLocale(), regionalTimeZone())
      : null;
    appendMetricCard(documentObject, grid, {
      label: t("system.overview.card.update"),
      value: updateSnapshot
        ? t(overviewUpdateSummaryMessageId(updateSnapshot))
        : t("system.overview.card.unavailable"),
      detail: updateDetailMessageId
        ? t(updateDetailMessageId)
        : checkedAt
          ? t("system.overview.card.updateChecked", { value: checkedAt })
          : t("system.overview.card.updateUnpublished"),
    });

    const connectivityMessageId = hostSnapshot.connectivity === "online"
      ? "system.overview.connectivity.online"
      : hostSnapshot.connectivity === "offline"
        ? "system.overview.connectivity.offline"
        : "system.overview.connectivity.unknown";
    appendMetricCard(documentObject, grid, {
      label: t("system.overview.card.connectivity"),
      value: t(connectivityMessageId),
      detail: t("system.overview.card.capabilities", {
        count: hostSnapshot.capabilityIds.length,
      }),
    });

    if (productRuntimePort) {
      const state = desktopMcpStatusPresentation(productRuntimeSnapshot, productRuntimeFailed);
      appendMetricCard(documentObject, grid, {
        label: t("system.overview.mcp.card"),
        value: t(state.valueId),
        detail: t(state.detailId),
      });
    }
    const receivedAt = formatOverviewReceivedAt(
      metricsLastSuccessAt,
      localization.getLocale(),
      regionalTimeZone(),
    ) ?? t("system.overview.time.unknown");
    appendMetricCard(documentObject, grid, {
      label: t("system.overview.card.uptime"),
      value: metricsSnapshot ? formatUptime(metricsSnapshot.uptimeSeconds) : "—",
      detail: !metricsPort
        ? t("system.overview.card.metricsUnavailable")
        : metricsReadFailed && metricsSnapshot
          ? t("system.overview.card.metricsPrevious", { time: receivedAt })
          : metricsSnapshot
            ? t("system.overview.card.metricsCurrent", { time: receivedAt })
            : t("system.overview.card.metricsWaiting"),
    });

    view.append(grid);
  };

  const renderMemory = (view) => {
    const section = node(documentObject, "section", "ordax-system-section");
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.resources.memory.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.resources.memory.title")),
    );
    const refresh = node(
      documentObject,
      "button",
      "ordax-system-action",
      metricsPending ? t("system.resources.action.refreshing") : t("system.resources.action.refresh"),
    );
    refresh.type = "button";
    refresh.dataset.systemOverviewRefresh = "";
    refresh.disabled = metricsPending || !metricsPort;
    heading.append(headingCopy, refresh);
    section.append(heading);

    if (!metricsPort || !metricsSnapshot) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          metricsPort
            ? metricsPending
              ? t("system.resources.memory.reading")
              : (metricsMessageId ? t(metricsMessageId) : t("system.resources.waiting"))
            : t("system.resources.memory.unavailable"),
        ),
      );
      view.append(section);
      return;
    }

    if (metricsReadFailed) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-warning",
          t("system.resources.stale", { time: formatOverviewReceivedAt(metricsLastSuccessAt, localization.getLocale(), regionalTimeZone()) ?? t("system.overview.time.unknown") }),
        ),
      );
    }

    const memoryUsed = metricsSnapshot.memoryTotalBytes - metricsSnapshot.memoryAvailableBytes;
    const resourceGrid = node(documentObject, "div", "ordax-system-resource-grid");
    appendMetricCard(documentObject, resourceGrid, {
      label: t("system.resources.memory.used"),
      value: formatByteSize(memoryUsed, localization.getLocale()),
      detail: t("system.resources.memory.availableOf", { available: formatByteSize(metricsSnapshot.memoryAvailableBytes, localization.getLocale()), total: formatByteSize(metricsSnapshot.memoryTotalBytes, localization.getLocale()) }),
      progress: ratio(memoryUsed, metricsSnapshot.memoryTotalBytes),
    });
    section.append(resourceGrid);
    if (metricsMessageId) section.append(markSurfaceFeedback(
      node(documentObject, "p", "ordax-system-warning", t(metricsMessageId)), "attention"));
    view.append(section);
  };

  const renderStorage = (view) => {
    const section = node(documentObject, "section", "ordax-system-section");
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.resources.storage.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.resources.storage.title")),
    );
    const refresh = node(
      documentObject,
      "button",
      "ordax-system-action",
      metricsPending ? t("system.resources.action.refreshing") : t("system.resources.action.refresh"),
    );
    refresh.type = "button";
    refresh.dataset.systemOverviewRefresh = "";
    refresh.disabled = metricsPending || !metricsPort;
    heading.append(headingCopy, refresh);
    section.append(heading);

    if (!metricsPort || !metricsSnapshot) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          metricsPort
            ? metricsPending
              ? t("system.resources.storage.reading")
              : (metricsMessageId ? t(metricsMessageId) : t("system.resources.waiting"))
            : t("system.resources.storage.unavailable"),
        ),
      );
      view.append(section);
      return;
    }

    if (metricsReadFailed) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-warning",
          t("system.resources.stale", { time: formatOverviewReceivedAt(metricsLastSuccessAt, localization.getLocale(), regionalTimeZone()) ?? t("system.overview.time.unknown") }),
        ),
      );
    }

    const storageUsed = metricsSnapshot.userStorageTotalBytes - metricsSnapshot.userStorageFreeBytes;
    const resourceGrid = node(documentObject, "div", "ordax-system-resource-grid");
    appendMetricCard(documentObject, resourceGrid, {
      label: t("system.resources.storage.used"),
      value: formatByteSize(storageUsed, localization.getLocale()),
      detail: t("system.resources.storage.freeOf", { free: formatByteSize(metricsSnapshot.userStorageFreeBytes, localization.getLocale()), total: formatByteSize(metricsSnapshot.userStorageTotalBytes, localization.getLocale()) }),
      progress: ratio(storageUsed, metricsSnapshot.userStorageTotalBytes),
    });
    section.append(resourceGrid);
    section.append(
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t("system.resources.storage.scope"),
      ),
    );
    if (metricsMessageId) section.append(markSurfaceFeedback(
      node(documentObject, "p", "ordax-system-warning", t(metricsMessageId)), "attention"));
    view.append(section);
  };

  const renderUpdateDetails = (view) => {
    const section = node(documentObject, "section", "ordax-system-section");
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.updates.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.updates.title")),
    );
    if (updateSnapshot?.manualCheckAvailable === true && typeof updatePort?.requestCheck === "function") {
      const action = node(
        documentObject,
        "button",
        "ordax-system-action",
        manualUpdatePending || updateSnapshot.manualCheckPending
          ? t("system.updates.manual.pending")
          : t("system.updates.manual.action"),
      );
      action.type = "button";
      action.dataset.systemManualUpdate = "";
      action.disabled = manualUpdatePending || updateSnapshot.manualCheckPending ||
        updateSnapshot.phase === "restart-required";
      heading.append(headingCopy, action);
    } else {
      heading.append(headingCopy);
    }
    section.append(heading);
    if (updateSnapshot?.phase === "restart-required") {
      section.append(node(
        documentObject, "p", "ordax-system-section-copy",
        t("system.updates.manual.restartDetail"),
      ));
    }
    if (manualUpdateMessageId) {
      const message = node(
        documentObject, "p",
        manualUpdateMessageId === "system.updates.manual.failed" ? "ordax-system-warning" : "ordax-system-message",
        t(manualUpdateMessageId),
      );
      section.append(markSurfaceFeedback(message,
        manualUpdateMessageId === "system.updates.manual.failed" ? "attention" : "information"));
    }

    if (!updateSnapshot) {
      section.append(
        node(documentObject, "p", "ordax-system-placeholder", t("system.updates.unavailable")),
      );
      view.append(section);
      return;
    }

    const locale = localization.getLocale();
    const formatTimestamp = (value) => formatOverviewTimestamp(value, locale, regionalTimeZone()) ?? "—";
    const checking = manualUpdatePending || updateSnapshot.manualCheckPending
      || updateSnapshot.phase === "checking";
    const alerting = updateIsAlerting(updateSnapshot);
    // Hero: the human state first, network + last check beside it, announced
    // politely so a state change is heard without reopening the page.
    const hero = node(documentObject, "div", "ordax-system-update-hero");
    hero.dataset.state = checking ? "checking" : alerting ? "attention" : "ok";
    hero.setAttribute("aria-live", "polite");
    const heroTitle = checking
      ? t("system.updates.phase.checking")
      : !alerting && ["running", "applied"].includes(updateSnapshot.status)
        && updateSnapshot.phase === "idle"
        ? t("system.updates.hero.upToDate")
        : t(overviewUpdateSummaryMessageId(updateSnapshot));
    hero.append(node(documentObject, "strong", "ordax-system-update-hero-title", heroTitle));
    const connectivityMessageId = hostSnapshot.connectivity === "online"
      ? "system.updates.hero.networkOnline"
      : hostSnapshot.connectivity === "offline"
        ? "system.updates.hero.networkOffline"
        : "system.updates.hero.networkUnknown";
    const checkedLabel = updateSnapshot.checkedAt && updateSnapshot.checkedAt !== "unknown"
      ? t("system.updates.hero.lastChecked", { value: formatTimestamp(updateSnapshot.checkedAt) })
      : t("system.updates.hero.neverChecked");
    hero.append(node(
      documentObject, "span", "ordax-system-update-hero-detail",
      `${t(connectivityMessageId)} · ${checkedLabel}`,
    ));
    section.append(hero);
    if (manualUpdateResult) {
      const result = node(
        documentObject, "p",
        manualUpdateResult.ok ? "ordax-system-message" : "ordax-system-warning",
        t(manualUpdateResult.ok
          ? "system.updates.manual.resultOk"
          : "system.updates.manual.resultFailed", { value: manualUpdateResult.at }),
      );
      section.append(markSurfaceFeedback(result, manualUpdateResult.ok ? "information" : "attention"));
    }
    if (!manualUpdateResult && updateSnapshot.manualCheckCompletedAt) {
      const completedAt = formatOverviewTimeWithSeconds(
        updateSnapshot.manualCheckCompletedAt, locale, regionalTimeZone(),
      );
      if (completedAt) {
        const ok = !alerting;
        const result = node(
          documentObject, "p",
          ok ? "ordax-system-message" : "ordax-system-warning",
          t(ok
            ? "system.updates.manual.resultOk"
            : "system.updates.manual.resultFailed", { value: completedAt }),
        );
        section.append(markSurfaceFeedback(result, ok ? "information" : "attention"));
      }
    }

    const updateReasonMessageId = updateDiagnosticMessageId(updateSnapshot.lastError);
    const updateReasonText = updateDiagnosticText(updateSnapshot, locale, t);
    if (updateReasonText) {
      const explanation = node(
        documentObject, "p",
        alerting ? "ordax-system-warning" : "ordax-system-message",
        updateReasonText,
      );
      section.append(markSurfaceFeedback(explanation, alerting ? "attention" : "information"));
    }

    const facts = node(documentObject, "dl", "ordax-system-facts");
    const addFact = (label, value) => {
      const item = node(documentObject, "div", "ordax-system-fact");
      item.append(
        node(documentObject, "dt", "", label),
        node(documentObject, "dd", "", value),
      );
      facts.append(item);
    };
    const statusMessageId = overviewUpdateStatusMessageId(updateSnapshot.status);
    const modeMessageId = overviewUpdateModeMessageId(updateSnapshot.applyMode);
    const phaseMessageId = UPDATE_PHASE_MESSAGE_IDS[updateSnapshot.phase] ?? "system.updates.phase.idle";
    const basePhaseMessageId = BASE_PHASE_MESSAGE_IDS[updateSnapshot.baseUpdatePhase] ?? "system.updates.basePhase.none";
    const bootMessageId = updateSnapshot.bootRefreshRequired
      ? (BOOT_MESSAGE_IDS[updateSnapshot.baseUpdatePhase] ?? "system.updates.boot.pendingActivation")
      : "system.updates.boot.none";

    addFact(
      t("system.updates.fact.delivery"),
      Number.isSafeInteger(updateSnapshot.deliveryNumber) && updateSnapshot.deliveryNumber > 0
        ? t("system.overview.delivery.number", { value: updateSnapshot.deliveryNumber })
        : t("system.overview.delivery.unnumbered"),
    );
    addFact(t("system.updates.fact.commit"), shortSha(updateSnapshot.sourceSha));
    if (updateSnapshot.runtimeSurfaceSha) {
      addFact(t("system.updates.fact.runtimeSurface"), shortSha(updateSnapshot.runtimeSurfaceSha));
    }
    addFact(t("system.updates.fact.status"), t(statusMessageId));
    addFact(t("system.updates.fact.phase"), t(phaseMessageId));
    addFact(t("system.updates.fact.applyMode"), t(modeMessageId));
    const transportMessageId = UPDATE_TRANSPORT_MESSAGE_IDS[updateSnapshot.updateTransport];
    if (transportMessageId) {
      addFact(t("system.updates.fact.transport"), t(transportMessageId));
    }
    if (updateSnapshot.targetSha) {
      addFact(t("system.updates.fact.target"), shortSha(updateSnapshot.targetSha));
    }
    if (updateSnapshot.attemptId) {
      addFact(t("system.updates.fact.attempt"), updateSnapshot.attemptId);
    }
    if (updateSnapshot.checkedAt && updateSnapshot.checkedAt !== "unknown") {
      addFact(t("system.updates.fact.checkedAt"), formatTimestamp(updateSnapshot.checkedAt));
    }
    if (updateSnapshot.lastError) {
      addFact(t("system.updates.fact.diagnostic"), updateReasonText ?? t(updateReasonMessageId));
    }
    if (updateSnapshot.lastAppliedAt !== "unknown") {
      addFact(t("system.updates.fact.lastApplied"), formatTimestamp(updateSnapshot.lastAppliedAt));
      addFact(
        t("system.updates.fact.duration"),
        t("system.updates.duration", {
          apply: updateSnapshot.lastApplyDurationSeconds,
          stage: updateSnapshot.lastStageDurationSeconds,
        }),
      );
    }
    if (updateSnapshot.rejectedSha) {
      addFact(t("system.updates.fact.blockedCommit"), shortSha(updateSnapshot.rejectedSha));
    }
    if (updateSnapshot.bootRefreshRequired) {
      addFact(t("system.updates.fact.baseProgress"), t(basePhaseMessageId));
      if (updateSnapshot.baseUpdateSha) {
        addFact(t("system.updates.fact.baseCandidate"), shortSha(updateSnapshot.baseUpdateSha));
      }
    }
    const baseResolution = baseResolutionOf(updateSnapshot);
    const baseResolutionLabel = baseResolutionText(baseResolution, t);
    if (baseResolutionLabel) {
      addFact(t("system.updates.fact.baseResolution"), baseResolutionLabel);
      if (baseResolution.chosen && baseResolution.chosen !== updateSnapshot.baseUpdateSha) {
        addFact(t("system.updates.fact.baseCandidate"), shortSha(baseResolution.chosen));
      }
    }
    addFact(t("system.updates.fact.boot"), t(bootMessageId));
    section.append(facts);
    // Raw diagnostic codes live collapsed, for support, never as the headline.
    // These are stable, privacy-safe Owner/Dev keys mirrored by ordax-diagnose.
    const technicalLines = [];
    if (updateSnapshot.lastError) {
      technicalLines.push(`${t("system.updates.technical.code")}: ${updateSnapshot.lastError}`);
    }
    if (remoteCheckReasonOf(updateSnapshot)) {
      technicalLines.push(`remote_check_reason: ${remoteCheckReasonOf(updateSnapshot)}`);
    }
    if (updateSnapshot.manualCheckCompletedAt) {
      technicalLines.push(`manual_check_completed_at: ${updateSnapshot.manualCheckCompletedAt}`);
    }
    const technicalBaseResolution = baseResolutionOf(updateSnapshot);
    if (technicalBaseResolution) {
      if (technicalBaseResolution.requested) {
        technicalLines.push(`base_resolution_requested: ${technicalBaseResolution.requested}`);
      }
      if (technicalBaseResolution.chosen) {
        technicalLines.push(`base_resolution_chosen: ${technicalBaseResolution.chosen}`);
      }
      if (technicalBaseResolution.relation) {
        technicalLines.push(`base_resolution_relation: ${technicalBaseResolution.relation}`);
      }
      if (technicalBaseResolution.reason) {
        technicalLines.push(`base_resolution_reason: ${technicalBaseResolution.reason}`);
      }
      if (technicalBaseResolution.ageSeconds !== null) {
        technicalLines.push(`base_resolution_age_seconds: ${technicalBaseResolution.ageSeconds}`);
      }
    }
    if (updateSnapshot.hostPower) {
      for (const [label, value] of [
        ["power.last_action", updateSnapshot.hostPower.lastAction],
        ["power.last_status", updateSnapshot.hostPower.lastStatus],
        ["power.last_stage", updateSnapshot.hostPower.lastStage],
        ["power.last_failure", updateSnapshot.hostPower.lastFailure],
        ["power.last_mount_error", updateSnapshot.hostPower.lastMountError],
      ]) {
        if (value && value !== "unavailable" && value !== "unknown") {
          technicalLines.push(`${label}: ${value}`);
        }
      }
    }
    if (technicalLines.length > 0) {
      const details = node(documentObject, "details", "ordax-system-technical");
      details.append(node(documentObject, "summary", "", t("system.updates.technical.title")));
      for (const line of technicalLines) {
        details.append(node(documentObject, "p", "ordax-system-technical-line", line));
      }
      section.append(details);
    }
    if (updateSnapshot.runtimeSurfaceSha) {
      section.append(node(
        documentObject, "p", "ordax-system-section-copy",
        t("system.updates.identity.explainer"),
      ));
    }
    if (isRepositoryOnlyUpdate(updateSnapshot)) {
      section.append(node(
        documentObject, "p", "ordax-system-message",
        t("system.updates.identity.repositoryOnly"),
      ));
    } else if (
      updateSnapshot.runtimeSurfaceSha &&
      updateSnapshot.runtimeSurfaceSha !== updateSnapshot.sourceSha
    ) {
      section.append(node(
        documentObject, "p", "ordax-system-section-copy",
        t("system.updates.identity.pending"),
      ));
    }

    if (updateIsAlerting(updateSnapshot)) {
      const warningText = updateSnapshot.bootRefreshRequired
        ? t(overviewUpdateDetailMessageId(updateSnapshot) ?? "system.overview.update.detail.pending")
        : t("system.updates.attention.generic");
      if (!updateReasonMessageId) {
        section.append(node(documentObject, "p", "ordax-system-warning", warningText));
      }
    }

    view.append(section);
  };

  const renderRecovery = (view) => {
    const section = node(documentObject, "section", "ordax-system-section");
    section.dataset.systemRecovery = "";
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.recovery.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.recovery.title")),
    );
    const refresh = node(
      documentObject,
      "button",
      "ordax-system-action",
      recoveryPending ? t("system.recovery.refreshing") : t("system.recovery.refresh"),
    );
    refresh.type = "button";
    refresh.dataset.systemRecoveryRefresh = "";
    refresh.disabled = recoveryPending || recoveryPort === null;
    heading.append(headingCopy, refresh);
    section.append(heading);

    section.append(
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t("system.recovery.policy"),
      ),
    );

    if (!recoveryPort) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          t("system.recovery.unavailableMode"),
        ),
      );
      view.append(section);
      return;
    }

    if (!recoverySnapshot) {
      section.append(
        node(
          documentObject,
          "p",
          recoveryMessageId ? "ordax-system-warning" : "ordax-system-placeholder",
          recoveryMessageId ? t(recoveryMessageId) : t("system.recovery.reading"),
        ),
      );
      view.append(section);
      return;
    }

    const facts = node(documentObject, "dl", "ordax-system-facts");
    const addFact = (label, value) => {
      const item = node(documentObject, "div", "ordax-system-fact");
      item.append(
        node(documentObject, "dt", "", label),
        node(documentObject, "dd", "", value),
      );
      facts.append(item);
    };
    const shaValue = (value) => value ? shortSha(value) : t("system.recovery.notObserved");
    const slotLabel = {
      current: t("system.recovery.slot.current"),
      "known-good": t("system.recovery.slot.knownGood"),
      candidate: t("system.recovery.slot.candidate"),
      unknown: t("system.recovery.slot.unknown"),
    }[recoverySnapshot.bootSlot] ?? recoverySnapshot.bootSlot;
    const entryLabel = {
      verified: t("system.recovery.entry.verified"),
      missing: t("system.recovery.entry.missing"),
      invalid: t("system.recovery.entry.invalid"),
      unavailable: t("system.recovery.entry.unavailable"),
    }[recoverySnapshot.recoveryEntryStatus] ?? recoverySnapshot.recoveryEntryStatus;

    addFact(t("system.recovery.fact.runningSlot"), slotLabel);
    addFact(t("system.recovery.fact.runningSource"), shaValue(recoverySnapshot.runningSourceSha));
    addFact(t("system.recovery.fact.current"), shaValue(recoverySnapshot.currentSha));
    addFact(t("system.recovery.fact.knownGood"), shaValue(recoverySnapshot.knownGoodSha));
    addFact(t("system.recovery.fact.candidate"), shaValue(recoverySnapshot.candidateSha));
    addFact(
      t("system.recovery.fact.transaction"),
      recoverySnapshot.transactionPresent
        ? t("system.recovery.transaction.present")
        : t("system.recovery.transaction.absent"),
    );
    addFact(t("system.recovery.fact.entry"), entryLabel);
    section.append(facts);

    if (recoverySnapshot.recoveryEntryStatus !== "verified") {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-warning",
          t("system.recovery.entryWarning"),
        ),
      );
    }
    if (recoveryMessageId) {
      section.append(markSurfaceFeedback(
        node(documentObject, "p", "ordax-system-warning", t(recoveryMessageId)), "attention"));
    }
    view.append(section);
  };

  const localizedMappedValue = (messages, value) => {
    const messageId = messages[value];
    return messageId ? t(messageId) : String(value ?? "");
  };

  const componentReleaseLabel = (mode) =>
    localizedMappedValue(COMPONENT_RELEASE_MODE_MESSAGE_IDS, mode);

  const componentKindLabel = (kind) =>
    localizedMappedValue(COMPONENT_KIND_MESSAGE_IDS, kind);

  const componentHealthLabel = (health) =>
    localizedMappedValue(COMPONENT_HEALTH_MESSAGE_IDS, health);

  const componentFailureDomainLabel = (domain) =>
    localizedMappedValue(COMPONENT_FAILURE_DOMAIN_MESSAGE_IDS, domain);

  const componentTitleLabel = (id, fallback) => {
    const messageId = COMPONENT_TITLE_MESSAGE_IDS[id];
    return messageId ? t(messageId) : fallback;
  };

  const componentChannelLabel = (channel) => {
    const messageId = COMPONENT_CHANNEL_MESSAGE_IDS[channel?.id];
    return messageId ? t(messageId) : String(channel?.label ?? channel?.id ?? "");
  };

  const renderComponentUpdateScopes = (view) => {
    const section = node(documentObject, "section", "ordax-system-section");
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.components.scope.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.components.scope.title")),
    );
    heading.append(headingCopy);
    section.append(heading);

    if (!componentSnapshot) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          t("system.components.unavailable"),
        ),
      );
      view.append(section);
      return;
    }

    const scopes = createComponentUpdateScopes(componentSnapshot);
    section.append(
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t("system.components.scope.description"),
      ),
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t("system.components.scope.productionBoundary"),
      ),
    );

    const renderScope = (titleMessageId, components, scopeId) => {
      const group = node(documentObject, "div", "ordax-system-history");
      group.dataset.updateScope = scopeId;
      group.append(node(documentObject, "h5", "ordax-system-history-title", t(titleMessageId)));
      const list = node(documentObject, "div", "ordax-system-version-grid");

      for (const component of components) {
        const item = node(documentObject, "div", "ordax-system-version-item");
        item.dataset.componentId = component.id;
        item.dataset.releaseMode = component.releaseMode;
        item.dataset.updateChannel = component.updateChannel.id;
        const maturityMessageId = COMPONENT_STAGE_MESSAGE_IDS[component.versionStage];
        const maturity = maturityMessageId ? t(maturityMessageId) : "";
        item.append(
          node(documentObject, "strong", "", componentTitleLabel(component.id, component.title)),
          node(
            documentObject,
            "span",
            "",
            t("system.components.versionLine", {
              version: component.version,
              maturity,
              channel: componentChannelLabel(component.updateChannel),
            }),
          ),
          node(
            documentObject,
            "small",
            "ordax-system-component-health",
            t("system.components.healthLine", {
              health: componentHealthLabel(component.health),
            }),
          ),
        );

        const detailMessageId = {
          "base-ab": "system.components.scope.detail.baseAb",
          "component-slot": "system.components.scope.detail.componentSlot",
          "git-app": "system.components.scope.detail.gitApp",
          bundled: "system.components.scope.detail.bundled",
        }[component.releaseMode] ?? "system.components.scope.detail.bundled";
        item.append(
          node(
            documentObject,
            "small",
            "ordax-system-component-slots",
            t(detailMessageId),
          ),
        );

        if (component.independentUpdate) {
          item.append(
            node(
              documentObject,
              "small",
              "ordax-system-component-slots",
              t("system.components.slots", {
                previous: component.previousVersion ? `v${component.previousVersion}` : "—",
                pending: component.pendingVersion ? `v${component.pendingVersion}` : "—",
              }),
            ),
          );
        }
        list.append(item);
      }
      group.append(list);
      section.append(group);
    };

    renderScope("system.components.scope.system", scopes.system, "system");
    renderScope("system.components.scope.applications", scopes.applications, "applications");
    section.append(
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t(
          scopes.persistence === "device"
            ? "system.components.persistence.device"
            : "system.components.persistence.session",
        ),
      ),
    );
    view.append(section);
  };

  const renderComponentVersions = (view) => {
    const versionSection = node(documentObject, "section", "ordax-system-section");
    const versionHeading = node(documentObject, "div", "ordax-system-section-heading");
    const versionHeadingCopy = node(documentObject, "div");
    versionHeadingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.about.productVersion.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", productVersionLabel()),
    );
    versionHeading.append(versionHeadingCopy);
    versionSection.append(versionHeading);
    versionSection.append(
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t("system.about.productVersion.description"),
      ),
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        PRODUCT_VERSION.stableRelease
          ? t("system.about.productVersion.stable")
          : t("system.about.productVersion.prototype"),
      ),
    );
    view.append(versionSection);

    const deliverySection = node(documentObject, "section", "ordax-system-section");
    const deliveryHeading = node(documentObject, "div", "ordax-system-section-heading");
    const deliveryHeadingCopy = node(documentObject, "div");
    deliveryHeadingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.about.delivery.kicker")),
      node(
        documentObject,
        "h4",
        "ordax-system-section-title",
        updateSnapshot?.deliveryNumber
          ? t("system.overview.delivery.number", { value: updateSnapshot.deliveryNumber })
          : shortSha(updateSnapshot?.sourceSha) !== "—"
            ? t("system.overview.delivery.unnumbered")
            : t("system.about.delivery.unavailableTitle"),
      ),
    );
    deliveryHeading.append(deliveryHeadingCopy);
    deliverySection.append(deliveryHeading);
    deliverySection.append(
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t("system.about.delivery.description"),
      ),
    );
    // The About copy states the SHA identifies the exact build, so the
    // technical commit is shown whenever the host reports one, even when
    // no human delivery number exists yet.
    const commit = shortSha(updateSnapshot?.sourceSha);
    if (commit !== "—") {
      const facts = node(documentObject, "dl", "ordax-system-facts");
      const item = node(documentObject, "div", "ordax-system-fact");
      item.append(
        node(documentObject, "dt", "", t("system.updates.fact.commit")),
        node(documentObject, "dd", "", commit),
      );
      facts.append(item);
      deliverySection.append(facts);
    } else if (!updateSnapshot?.deliveryNumber) {
      deliverySection.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          t("system.about.delivery.unavailable"),
        ),
      );
    }
    view.append(deliverySection);

    const section = node(documentObject, "section", "ordax-system-section");
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.components.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.components.versionsTitle")),
    );
    heading.append(headingCopy);
    section.append(heading);

    if (!componentSnapshot) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          t("system.components.managerUnavailable"),
        ),
      );
      view.append(section);
      return;
    }

    section.append(
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t(
          componentSnapshot.persistence === "device"
            ? "system.components.persistence.device"
            : "system.components.persistence.session",
        ),
      ),
    );

    const list = node(documentObject, "div", "ordax-system-version-grid");
    for (const component of componentSnapshot.components) {
      const { manifest, state, independentUpdate } = component;
      const item = node(documentObject, "div", "ordax-system-version-item");
      item.dataset.componentId = manifest.id;
      item.dataset.releaseMode = manifest.releaseMode;
      const title = node(
        documentObject,
        "strong",
        "",
        componentTitleLabel(manifest.id, manifest.title),
      );
      const identity = node(
        documentObject,
        "span",
        "",
        t("system.components.identityLine", {
          kind: componentKindLabel(manifest.kind),
          version: state.currentVersion,
          release: componentReleaseLabel(manifest.releaseMode),
        }),
      );
      const health = node(
        documentObject,
        "small",
        "ordax-system-component-health",
        t("system.components.healthFailureDomain", {
          health: componentHealthLabel(state.currentHealth),
          domain: componentFailureDomainLabel(manifest.failureDomain),
        }),
      );
      item.append(title, identity, health);

      if (independentUpdate) {
        item.append(
          node(
            documentObject,
            "small",
            "ordax-system-component-slots",
            t("system.components.slots", {
              previous: state.previousVersion ? `v${state.previousVersion}` : "—",
              pending: state.pendingVersion ? `v${state.pendingVersion}` : "—",
            }),
          ),
        );
      } else {
        const detailMessageId = manifest.releaseMode === "base-ab"
          ? "system.components.version.detail.baseAb"
          : manifest.releaseMode === "git-app"
            ? "system.components.version.detail.gitApp"
            : "system.components.version.detail.bundled";
        item.append(
          node(
            documentObject,
            "small",
            "ordax-system-component-slots",
            t(detailMessageId),
          ),
        );
      }
      list.append(item);
    }
    section.append(list);
    view.append(section);
  };

  const renderHistory = (view) => {
    if (!historyPort) return;
    const section = node(documentObject, "section", "ordax-system-section");
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.history.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.history.title")),
    );
    const refresh = node(documentObject, "button", "ordax-system-action", t("system.history.refresh"));
    refresh.type = "button";
    refresh.dataset.systemHistoryRefresh = "";
    heading.append(headingCopy, refresh);
    section.append(heading);

    if (!historySnapshot) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          historyMessageId ? t(historyMessageId) : t("system.history.reading"),
        ),
      );
      view.append(section);
      return;
    }

    const formatHistoryTimestamp = (value) =>
      formatOverviewTimestamp(value, localization.getLocale(), regionalTimeZone()) ?? "—";
    const deliveryText = (value) =>
      Number.isSafeInteger(value) && value > 0
        ? t("system.overview.delivery.number", { value })
        : t("system.overview.delivery.unnumbered");

    const applications = node(documentObject, "div", "ordax-system-history");
    applications.append(node(documentObject, "h5", "ordax-system-history-title", t("system.history.applications")));
    if (historySnapshot.applications.length === 0) {
      applications.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          t("system.history.applications.empty"),
        ),
      );
    } else {
      // Long list rule: history is contract-bounded and scrolls; a
      // silent cap made older deliveries unreachable with no disclosure.
      const applicationItems = node(documentObject, "div", "ordax-system-history-items");
      applications.append(applicationItems);
      for (const entry of historySnapshot.applications) {
        const item = node(documentObject, "article", "ordax-system-history-item");
        const result = entry.result === "applied"
          ? t("system.history.result.applied")
          : t("system.history.result.rolledBack");
        item.append(
          node(documentObject, "strong", "", t("system.history.application.title", {
            delivery: deliveryText(entry.deliveryNumber),
            result,
          })),
          node(documentObject, "span", "", formatHistoryTimestamp(entry.appliedAt)),
          node(
            documentObject,
            "small",
            "",
            t("system.history.application.detail", {
              sha: shortSha(entry.sourceSha),
              mode: t(overviewUpdateModeMessageId(entry.applyMode)),
              apply: entry.applyDurationSeconds,
              stage: entry.stageDurationSeconds,
            }),
          ),
        );
        applicationItems.append(item);
      }
    }

    const releases = node(documentObject, "div", "ordax-system-history");
    releases.append(node(documentObject, "h5", "ordax-system-history-title", t("system.history.releases")));
    const releaseItems = node(documentObject, "div", "ordax-system-history-items");
    releases.append(releaseItems);
    for (const entry of historySnapshot.releases) {
      const item = node(documentObject, "article", "ordax-system-history-item");
      item.append(
        node(documentObject, "strong", "", t("system.history.release.title", {
          delivery: deliveryText(entry.deliveryNumber),
          title: entry.title,
        })),
        node(documentObject, "span", "", formatHistoryTimestamp(entry.releasedAt)),
        node(documentObject, "small", "", t("system.history.release.sha", {
          sha: shortSha(entry.sourceSha),
        })),
      );
      releaseItems.append(item);
    }

    section.append(applications, releases);
    if (historyMessageId) section.append(markSurfaceFeedback(
      node(documentObject, "p", "ordax-system-warning", t(historyMessageId)), "attention"));
    view.append(section);
  };

  const renderCapabilities = (view) => {
    const section = node(documentObject, "section", "ordax-system-section");
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.capabilities.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.capabilities.title")),
    );
    heading.append(headingCopy);
    section.append(heading);

    const list = node(documentObject, "div", "ordax-system-capabilities");
    if (hostSnapshot.capabilityIds.length === 0) {
      list.append(
        node(
          documentObject,
          "p",
          "ordax-system-placeholder",
          t("system.capabilities.empty"),
        ),
      );
    } else {
      for (const capabilityId of hostSnapshot.capabilityIds) {
        const messageId = CAPABILITY_MESSAGE_IDS[capabilityId];
        const item = node(documentObject, "div", "ordax-system-capability");
        item.append(
          node(documentObject, "span", "ordax-system-capability-dot"),
          node(documentObject, "strong", "", messageId ? t(messageId) : capabilityId),
          node(documentObject, "small", "", capabilityId),
        );
        list.append(item);
      }
    }
    section.append(list);
    view.append(section);
  };

  const renderIntelligence = (view) => {
    const section = node(documentObject, "section", "ordax-system-section");
    const heading = node(documentObject, "div", "ordax-system-section-heading");
    const headingCopy = node(documentObject, "div");
    headingCopy.append(
      node(documentObject, "span", "ordax-system-section-kicker", t("system.intelligence.kicker")),
      node(documentObject, "h4", "ordax-system-section-title", t("system.intelligence.title")),
    );
    const action = node(
      documentObject,
      "button",
      "ordax-system-action",
      intelligencePending
        ? t("system.intelligence.action.pending")
        : t("system.intelligence.action.explain"),
    );
    action.type = "button";
    action.dataset.systemIntelligenceExplain = "";
    const ready = intelligenceSnapshot?.state === "ready";
    action.disabled = !ready || intelligencePending;
    action.title = ready
      ? t("system.intelligence.action.readyTitle")
      : t("system.intelligence.action.unavailableTitle");
    heading.append(headingCopy, action);
    section.append(heading);

    const stateLabel = intelligenceSnapshot === null
      ? t("system.intelligence.state.unexposed")
      : t(
          INTELLIGENCE_STATE_MESSAGE_IDS[intelligenceSnapshot.state]
            ?? "system.intelligence.state.error",
        );
    const detail = intelligenceSnapshot?.modelId
      ? t("system.intelligence.stateWithModel", {
          state: stateLabel,
          model: intelligenceSnapshot.modelId,
        })
      : stateLabel;
    section.append(
      node(
        documentObject,
        "p",
        "ordax-system-section-copy",
        t("system.intelligence.description", { state: detail }),
      ),
    );

    if (intelligenceMessageId) {
      const message = node(
        documentObject,
        "p",
        intelligenceAnswer ? "ordax-system-message" : "ordax-system-warning",
        t(intelligenceMessageId),
      );
      section.append(markSurfaceFeedback(message,
        intelligenceAnswer ? "information" : "attention"));
    }
    if (intelligenceAnswer) {
      const answer = node(documentObject, "article", "ordax-system-history-item");
      answer.dataset.state = "info";
      answer.append(
        node(documentObject, "strong", "", t("system.intelligence.answer.title")),
        node(documentObject, "p", "ordax-system-section-copy", intelligenceAnswer),
        node(documentObject, "small", "", t("system.intelligence.answer.provenance")),
      );
      section.append(answer);
    }
    view.append(section);
  };

  const renderDiagnosticReviewMount = (view) => {
    if (diagnosticReviewController === null) return null;
    const mount = node(documentObject, "div", "");
    mount.dataset.systemDiagnosticsReviewMount = "";
    view.append(mount);
    return mount;
  };

  const paint = (slot, interaction = null) => {
    disposeDiagnosticsReview();
    slot.replaceChildren();
    slot.dataset.ordaxSystemOverviewView = "";
    slot.dataset.systemActiveSection = activeSection;

    const view = node(documentObject, "div", "ordax-system-view");
    renderHeader(view);
    renderSectionNavigation(view);
    let diagnosticMount = null;

    if (activeSection === "overview") {
      renderSummary(view);
      renderMemory(view);
    } else if (activeSection === "updates") {
      renderUpdateDetails(view);
      renderRecovery(view);
      renderComponentUpdateScopes(view);
      renderHistory(view);
    } else if (activeSection === "storage") {
      renderStorage(view);
    } else if (activeSection === "diagnostics") {
      diagnosticMount = renderDiagnosticReviewMount(view);
      renderIntelligence(view);
      renderCapabilities(view);
    } else if (activeSection === "about") {
      renderComponentVersions(view);
    }
    slot.append(view);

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
    const repaint = force || paintPending;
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
    if (["overview", "storage", "diagnostics"].includes(activeSection)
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
