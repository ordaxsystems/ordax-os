import { hasNativeHostBridge, postNativeHostMessage } from "../../adapters/native/host-bridge.mjs";
import { mountOwnerToolShortcuts } from "../../adapters/native/owner-tools.mjs";
import { createNativeIsolatedComponentModuleImporter } from "../../adapters/native/isolated-component-executor.mjs";
import { mountNativeSidebarAccount } from "../../surface/ui/sidebar-account.mjs";
import {
  createNativeClientDiagnostics,
  renderedSourceSha,
  sanitizeClientDiagnostic,
} from "../../adapters/native/client-diagnostics.mjs";
import { createNativeBrowserSession } from "../../adapters/native/browser-session.mjs";
import { hasDesktopBrowserTransport } from "../../adapters/native/browser-host-transport.mjs";
import { createNativeComponentStateStore } from "../../adapters/native/component-state.mjs";
import { createNativeDiagnosticJournalStore } from "../../adapters/native/diagnostic-journal-store.mjs";
import { createNativeFileSpace } from "../../adapters/native/file-space.mjs";
import { createNativePersonalOrdaxFileActions } from "../../adapters/native/personal-ordax-file-actions.mjs";
import { createNativeRecentFilesStore } from "../../adapters/native/recent-files.mjs";
import { createNativeFileSearchStore } from "../../adapters/native/file-search.mjs";
import { createNativeProjectStore } from "../../adapters/native/projects.mjs";
import { createNativeProjectStateTransport } from "../../adapters/native/project-state.mjs";
import { createNativeProjectCloudLinkStore } from "../../adapters/native/project-cloud-links.mjs";
import { createNativeProjectWebReferenceStore } from "../../adapters/native/project-web-references.mjs";
import { createNativeNetworkManagement } from "../../adapters/native/network-management.mjs";
import { createNativeProductConnector } from "../../adapters/native/product-connector.mjs";
import { createNativeKeyboardLayout } from "../../adapters/native/keyboard-layout.mjs";
import { createNativeDisplayOutputs } from "../../adapters/native/display-outputs.mjs";
import { createNativeAudioOutputs } from "../../adapters/native/audio-outputs.mjs";
import { createNativeDeviceProfile } from "../../adapters/native/device-profile.mjs";
import { createNativeNotificationStore } from "../../adapters/native/notifications.mjs";
import { createNativeNetworkStatus } from "../../adapters/native/network-status.mjs";
import { createNativePowerActions } from "../../adapters/native/power-actions.mjs";
import { createNativePowerStatus } from "../../adapters/native/power-status.mjs";
import { createNativePreferenceStore } from "../../adapters/native/preferences.mjs";
import { createNativeFirstRunStateStore } from "../../adapters/native/first-run-state.mjs";
import { createNativeLocalSession } from "../../adapters/native/local-session.mjs";
import { createNativeMemoryStore } from "../../adapters/native/memory.mjs";
import { createNativeProfileComponentInventory } from "../../adapters/native/profile-component-inventory.mjs";
import { createNativeProfileActivationState } from "../../adapters/native/profile-activation-state.mjs";
import { createNativeProfileContentContext } from "../../adapters/native/profile-content-context.mjs";
import { readNativeProfileContentContextCapability } from "../../adapters/native/profile-content-context-capability.mjs";
import { createNativeSpaceSelectionStore } from "../../adapters/native/space-selection.mjs";
import { createSessionProfileComponentInventory } from "../../services/profile-packs/inventory.mjs";
import { createNativeSurfaceHost } from "../../adapters/native/runtime.mjs";
import { createNativeSystemMetrics } from "../../adapters/native/system-metrics.mjs";
import { readNativeHardwareInventory } from "../../adapters/native/hardware-inventory.mjs";
import { createNativeRecoveryStatus } from "../../adapters/native/recovery-status.mjs";
import { createNativeUpdateHistory } from "../../adapters/native/update-history.mjs";
import { createNativeUpdateWatcher } from "../../adapters/native/update-runtime.mjs";
import { createNativeWorkspaceStore } from "../../adapters/native/workspace.mjs";
import { createNativeVerifiedComponentPackageSource } from "../../adapters/native/verified-component-package-source.mjs";
import { createNativeVerifiedComponentArtifactIdentity } from "../../adapters/native/verified-component-artifact-identity.mjs";
import { createNativeAppLifecycleDelegate } from "../../adapters/native/app-lifecycle-delegate.mjs";
import { createNativeSyncStateStore } from "../../adapters/native/sync-state.mjs";
import { createNativeSyncCheckpointStore } from "../../adapters/native/sync-checkpoint.mjs";
import { createNativeSurfaceHeartbeat } from "../../adapters/native/surface-heartbeat.mjs";
import { createWebIdentityActions } from "../../adapters/web/identity-actions.mjs";
import { createSameOriginIdentityCredentials } from "../../adapters/web/identity-credentials.mjs";
import { createSameOriginAccountLifecycle } from "../../adapters/web/account-lifecycle.mjs";
import { createWebIdentitySession } from "../../adapters/web/identity.mjs";
import { createWebSpacesCatalog } from "../../adapters/web/spaces.mjs";
import { createWebSyncTransport } from "../../adapters/web/sync-transport.mjs";
import { createWebJsonReader } from "../../adapters/web/json-read.mjs";
import { validateAccountRuntime } from "../../services/account/runtime.mjs";
import { createAccountConnectivityRecovery } from "../../services/account/connectivity-recovery.mjs";
import { createAppActivationChannel } from "../../services/apps/activation.mjs";
import { createAppLifecycleRequestService } from "../../services/apps/store-lifecycle-request-service.mjs";
import { listFirstRunDefaultAppIds, planFirstRunAppSelectionFromStore } from "../../services/apps/first-run-selection.mjs";
import { createUnavailableAppStoreCatalogPort } from "../../contracts/app-store.mjs";
import { listSystemComponents } from "../../apps/component-catalog.mjs";
import { listFirstPartyApps } from "../../apps/catalog.mjs";
import { discoverVerifiedExternalApplications } from "../../services/apps/verified-external-app-catalog.mjs";
import { createNativeComponentSlotSource } from "../../adapters/native/component-slot-source.mjs";
import { createNativeSignedCurrentCompatibilityResolver } from "../../adapters/native/signed-current-compatibility.mjs";
import {
  createNativeVerifiedInstalledAppCatalog,
  mountNativeVerifiedInstalledApps,
} from "./verified-installed-apps.mjs";
import {
  createNativeVerifiedInstalledAppRefresh,
  hasUnreconciledVerifiedCurrentMounts,
  verifiedCurrentInstallationFingerprint,
} from "./verified-installed-app-refresh.mjs";
import { listBundledFirstPartyIntelligenceManifests } from "../../apps/intelligence-catalog.mjs";
import { createComponentManager } from "../../services/components/manager.mjs";
import { createRecentFilesRuntime } from "../../services/files/recent-files.mjs";
import { createFileSearchRuntime } from "../../services/files/file-search.mjs";
import { createNativeProjectCatalogCasRuntime } from "../../services/files/native-project-catalog-runtime.mjs";
import { createProjectNativeStateMigration } from "../../services/files/native-project-state-migration.mjs";
import { createProjectCloudLinksRuntime } from "../../services/projects/cloud-links.mjs";
import { createProjectBindingReviewRuntime } from "../../services/projects/binding-review.mjs";
import { createProjectCloudLinksReader } from "../../services/projects/cloud-links-reader.mjs";
import { createProjectWebReferenceRuntime } from "../../services/projects/web-references.mjs";
import { createProjectContinuityFileSpace } from "../../services/files/project-continuity-file-space.mjs";
import { installTrustedComponentContextProvider } from "../../services/components/runtime-loader.mjs";
import { createNativeWorkspacePendingBootstrap, installNativeWorkspaceVerifiedContext } from "./component-workspace-ports.mjs";
import {
  createNativeIntelligenceClientTrustedContextProvider,
  createNativeIntelligenceClientPendingBootstrap,
} from "./intelligence-client-trusted-context.mjs";
import { createPersonalActionCatalog } from "../../services/personal-ordax/action-catalog.mjs";
import { createNotificationsRuntime } from "../../services/notifications/runtime.mjs";
import { applyScalePreferences } from "../../services/preferences/scale.mjs";
import { createUpdateNotificationBridge } from "../../services/notifications/update-bridge.mjs";
import { createDiagnosticJournalRuntime } from "../../services/diagnostics/runtime.mjs";
import { createLocalAiRuntime } from "../../services/local-ai/runtime.mjs";
import { createLocalAiProbeSupervisor } from "../../services/local-ai/probe-supervisor.mjs";
import { LOCAL_AI_NATIVE_ENDPOINT } from "../../contracts/local-ai.mjs";
import { createIntelligenceRuntime } from "../../services/intelligence/runtime.mjs";
import { createApplicationContextIntelligence } from "../../services/intelligence/application-context.mjs";
import {
  createLiveVerifiedApplicationSemantics,
  createVerifiedSemanticsRefresh,
} from "../../services/intelligence/live-verified-app-semantics.mjs";
import { createCapabilityDiscovery } from "../../services/system-foundation/capability-discovery.mjs";

import {
  EXTERNAL_FIRST_PARTY_COMPONENT_IDS,
  EXTERNAL_FIRST_PARTY_OWNER,
  hasNativeExternalFirstPartyModuleRead,
} from "../../services/apps/external-first-party-policy.mjs";
import { loadVerifiedFirstPartyApplicationSemantics } from "../../services/intelligence/verified-app-semantics.mjs";
import { createSelectedSpaceProfileContentIntelligence } from "../../services/intelligence/profile-content.mjs";
import { createMemoryRuntime } from "../../services/memory/runtime.mjs";
import { createMemoryMutationPort } from "../../services/memory/mutation-port.mjs";
import { createIdentityBoundMemoryIntelligence } from "../../services/intelligence/authorized-memory.mjs";
import { createMemoryReviewSession } from "../../services/memory/review-session.mjs";
import { createMemoryReviewViewModel } from "../../services/memory/review-view-model.mjs";
import { createProfileProvisioningRuntime } from "../../services/profile-packs/provisioning.mjs";
import { createSpaceSelectionRuntime } from "../../services/spaces/selection.mjs";
import { createSpaceExperienceSource } from "../../services/spaces/composition.mjs";
import { createIdentityBoundSpaceExperienceSource } from "../../services/spaces/identity-bound-experience.mjs";
import { createSelectedSpaceAuraCapabilityProvider } from "../../services/spaces/aura-provider.mjs";
import { loadBundledProfilePacks } from "../../services/profile-packs/bundled-source.mjs";
import { loadBundledProfileTaxonomy } from "../../services/profile-packs/taxonomy-source.mjs";
import { createProfilePackCatalogFromPacks } from "../../services/profile-packs/catalog.mjs";
import { createProfileTaxonomyView } from "../../services/profile-packs/taxonomy.mjs";
import { resolveProfilePackRestore } from "../../services/profile-packs/restore.mjs";
import { createLocalProfileDistributions } from "../../profile-packs/distributions.mjs";
import { createUpdateDiagnosticRecorder } from "../../services/diagnostics/update-recorder.mjs";
import { createPreferenceSyncRuntime } from "../../services/sync/preference-runtime.mjs";
import { applyAccessibilityPreferences } from "../../services/preferences/accessibility.mjs";
import { createSyncStateNamespaceRegistry } from "../../services/sync/state-store-registry.mjs";
import { createWorkspaceMetadataBridge } from "../../services/sync/workspace-metadata.mjs";
import { createMemoryConflictReviewRuntime } from "../../services/sync/memory-conflict-review.mjs";
import { seedMissingRegionalPreferencesFromFirstRun } from "../../services/state/first-run.mjs";
import { applyColorAppearance } from "../../services/preferences/color-palette.mjs";
import { recoverPreferenceSnapshot } from "../../services/preferences/catalog.mjs";
import { PINNED_APPS_PREFERENCE_ID, readPinnedAppIds, togglePinnedAppValue } from "../../services/preferences/pinned-apps.mjs";
import { translateSurfaceMessage } from "../../services/i18n/surface.mjs";
import { createNativeDiagnosticReviewComposition } from "./diagnostics.mjs";
import { createNativeAccountMemoryFoundation } from "./account-memory-foundation.mjs";
import { createNativeAccountSyncRuntime } from "./account-sync.mjs";
import { createNativePersonalOrdaxComposition } from "./personal-ordax.mjs";
import { createNativeStoreCatalogComposition } from "./store-catalog.mjs";
import { installNativeIntelligenceHostBridge } from "./intelligence-host-bridge.mjs";
import { mountNetworkQuickPanel } from "../../surface/ui/network-quick-panel.mjs";
import { attachOnScreenKeyboard } from "../../surface/ui/osk.mjs";
import { mountNetworkTrayControls } from "../../surface/ui/network-tray-controls.mjs";
import { createLocaleFormatting } from "../../services/i18n/formatting.mjs";
import { mountAudioQuickPanel } from "../../surface/ui/audio-quick-panel.mjs";
import { mountBatteryQuickPanel } from "../../surface/ui/battery-quick-panel.mjs";
import { mountBatteryTrayControls } from "../../surface/ui/battery-tray-controls.mjs";
import { mountHomeContinuation } from "../../surface/ui/home-continuation.mjs";
import { mountHomePending } from "../../surface/ui/home-pending.mjs";
import { mountHomeSpaceCard } from "../../surface/ui/home-space-card.mjs";
import { mountHomeStatus } from "../../surface/ui/home-status.mjs";
import { mountPowerControls } from "../../surface/ui/power-controls.mjs";
import { mountSurface } from "../../surface/ui/surface.mjs";
import { mountAudioVolumeKeys } from "../../surface/ui/audio-volume-keys.mjs";
import { mountAudioVolumeOsd } from "../../surface/ui/audio-volume-osd.mjs";
import { mountBrightnessKeys } from "../../surface/ui/brightness-keys.mjs";
import { installFileDropGuard } from "../../surface/ui/file-drop-guard.mjs";
import { createSurfaceBootScreen } from "../../surface/ui/boot-screen.mjs";
import { ensureStylesheetsLoaded } from "../../surface/ui/stylesheet-load.mjs";
import { createNativeFirstRunCursor } from "../../adapters/native/first-run-cursor.mjs";
import { mountLocalSessionLock } from "../../surface/ui/local-session-lock.mjs";
// Screens outside the first paint load lazily (see lazy-screens.mjs):
// account/settings/system/space-switcher/notifications/store/terminal
// after boot is ready, first-run only when its receipt is pending.
import {
  activateDeferredStylesheets,
  FIRST_RUN_STYLESHEET_HREF,
  FIRST_RUN_STYLESHEET_ID,
  loadStylesheetOnce,
  scheduleAfterFirstPaint,
} from "./lazy-screens.mjs";
import {
  createOwnerIdentitySession,
  createOwnerLocalInstallPort,
  createOwnerSpacesCatalog,
  createOwnerSystemPorts,
  resolveOwnerDirectIdentity,
} from "./owner-direct.mjs";
import { createNativeDesktopProductRuntimeStatus } from "../../adapters/native/desktop-product-runtime-status.mjs";
import { mountNativeDesktopSurfaceStateReport } from "../../adapters/native/desktop-surface-state-report.mjs";
import { mountNativeDesktopIntelligenceMcp } from "../../adapters/native/desktop-intelligence-mcp.mjs";
import { mountSystemTrayQuickPanels } from "../../surface/ui/system-tray-quick-panels.mjs";
import { mountUpdateControls } from "../../surface/ui/update-controls.mjs";
import {
  applyAccessibilitySettings,
  createAnnouncer,
  loadAccessibilitySettings,
  normalizeAccessibilitySettings,
  saveAccessibilitySettings,
} from "../../surface/ui/accessibility-controls.mjs";
import { attachTouchpadGestures } from "../../surface/ui/touchpad-gestures.mjs";
import { createBrowserOwnerBridge } from "../../adapters/native/browser-owner-bridge.mjs";

async function optionalNativeProbe(label, factory) {
  try {
    return await factory();
  } catch (error) {
    console.warn(label, error);
    return null;
  }
}

function blockedAccountMemoryMutations() {
  const fail = async () => {
    throw new Error("Native Account Memory protected provider is unavailable");
  };
  return Object.freeze({
    remember: fail,
    forget: fail,
    recover: fail,
  });
}

// Imports resolved: the module-failure watchdog loaded by index.html stands
// down and this composition owns boot failure from here on.
window.__ordaxModuleAlive = true;

// Installed before boot/first-run/lock mount: a file or link dropped on any
// of those screens must not navigate the host away from the Surface.
const disposeFileDropGuard = installFileDropGuard(window);
const bootScreen = createSurfaceBootScreen(document);
let bootLocale = "pt-BR";
let workspaceComponentBootstrap = null;
let assistantPendingBootstrap = null;
const bootText = (messageId) => translateSurfaceMessage(bootLocale, messageId);

async function start() {
  // Pending probation providers install synchronously, before boot can
  // yield: a Files/Aura probe that arrives while stylesheets are still
  // loading must queue on the pending bootstrap, never observe a missing
  // provider. Boot failure below rejects them via fail(error).
  workspaceComponentBootstrap = createNativeWorkspacePendingBootstrap();
  assistantPendingBootstrap = createNativeIntelligenceClientPendingBootstrap();
  // A stylesheet that failed to load must never mount a half-styled Surface
  // whose controls lie; retry once in cascade position, then fail closed
  // through the boot screen below.
  const stylesheets = await ensureStylesheetsLoaded(document);
  if (stylesheets.failed.length > 0) {
    throw new Error(`Surface stylesheet failed to load: ${stylesheets.failed.join(", ")}`);
  }
  let externalAppRefresh = null;
  let deferredExternalAppRefresh = false;
  let initialStoreCurrentPass = true;
  let lastInstalledCurrentFingerprint = null;
  const root = document.querySelector("#ordax-root");
  if (!root) {
    throw new Error("OrdaX composition root is missing #ordax-root");
  }
  // Owner accessibility applies from first paint: persisted zoom/contrast/
  // motion, one screen-reader announcer, touchpad gestures (pinch = zoom,
  // 3-finger swipe = switch window, up = launcher). Fail-soft, no gate.
  let accessibilitySettings = loadAccessibilitySettings();
  applyAccessibilitySettings(document.documentElement, accessibilitySettings);
  const announcer = createAnnouncer(document, root);
  const updateAccessibilityZoom = (delta) => {
    accessibilitySettings = normalizeAccessibilitySettings({
      ...accessibilitySettings, zoom: accessibilitySettings.zoom + delta,
    });
    applyAccessibilitySettings(document.documentElement, accessibilitySettings);
    saveAccessibilitySettings(accessibilitySettings);
    if (accessibilitySettings.announce) {
      announcer.announce(`Zoom ${Math.round(accessibilitySettings.zoom * 100)}%`);
    }
  };
  const gestures = attachTouchpadGestures(root, {
    onGesture(gesture) {
      if (gesture.type === "pinch") {
        updateAccessibilityZoom(gesture.direction === "out" ? 0.1 : -0.1);
        return;
      }
      if (gesture.type !== "swipe") return;
      if (gesture.direction === "up" || gesture.direction === "down") {
        root.querySelector("[data-launcher-toggle]")?.click?.();
        return;
      }
      const buttons = [...root.querySelectorAll("[data-open-window]")];
      if (buttons.length < 2) return;
      const active = buttons.findIndex((button) => button.dataset.active === "true");
      const step = gesture.direction === "right" ? 1 : -1;
      const next = buttons[(Math.max(active, 0) + step + buttons.length) % buttons.length];
      next?.click?.();
    },
  });
  void gestures;

  const browserSession = createNativeBrowserSession(window);
  const windowsDesktopHost = hasDesktopBrowserTransport(window);
  const verifiedComponentPackageSource = createNativeVerifiedComponentPackageSource(window);
  const verifiedComponentFetch = typeof window.fetch === "function"
    ? window.fetch.bind(window)
    : async () => {
        throw new Error("Native loopback fetch is unavailable");
      };
  const verifiedComponentArtifactIdentity = createNativeVerifiedComponentArtifactIdentity(window);
  const storeCatalogCompositionPromise = optionalNativeProbe(
    "OrdaX Native Store catalog composition unavailable",
    () => createNativeStoreCatalogComposition({
      windowRef: window,
      componentSource: verifiedComponentPackageSource,
      fetchImpl: verifiedComponentFetch,
    }),
  );
  const verifiedAppSemanticsPromise = optionalNativeProbe(
    "OrdaX verified App Intelligence semantics unavailable",
    () => loadVerifiedFirstPartyApplicationSemantics({
      // The Native component-module broker can verify/read only the
      // policy-authorized subset. Asking it for other component ids returns
      // 404 and would suppress every boot-time verified App semantic.
      appIds: EXTERNAL_FIRST_PARTY_COMPONENT_IDS.filter(
        hasNativeExternalFirstPartyModuleRead,
      ),
      source: verifiedComponentPackageSource,
      fetchImpl: verifiedComponentFetch,
    }),
  );
  const verifiedInstalledAppEntriesPromise = optionalNativeProbe(
    "OrdaX Native verified installed app catalog unavailable",
    () => discoverVerifiedExternalApplications({
      source: verifiedComponentPackageSource,
      fetchImpl: verifiedComponentFetch,
      onError(error, appId) {
        console.warn(`OrdaX installed app ${appId} discovery rejected`, error);
      },
    }),
  );
  // One bounded bootstrap deadline for installed Windows Native reads.
  // All persistent writes remain unbounded until the host acknowledges them.
  const desktopBootstrapSignal = windowsDesktopHost ? AbortSignal.timeout(15000) : null;
  const preferenceStorePromise = createNativePreferenceStore(window, {
    signal: desktopBootstrapSignal,
  });
  const firstRunStateStorePromise = createNativeFirstRunStateStore(window, {
    requireDurableRead: windowsDesktopHost,
    signal: desktopBootstrapSignal,
  });
  const localSessionPromise = optionalNativeProbe(
    "OrdaX native local session unavailable",
    () => createNativeLocalSession(window, { signal: desktopBootstrapSignal }),
  );
  const bundledProfilePacksPromise = optionalNativeProbe(
    "OrdaX bundled Profile manifests unavailable",
    () => loadBundledProfilePacks({
      fetchImpl: typeof window.fetch === "function" ? window.fetch.bind(window) : null,
    }),
  );
  // Taxonomy is independent read-only navigation metadata. Once the verified
  // Profile catalog exists, load it concurrently with the remaining Native
  // capabilities. Never fetch it if the canonical catalog is unavailable.
  const bundledProfileTaxonomyPromise = bundledProfilePacksPromise.then((packs) => (
    packs === null
      ? null
      : optionalNativeProbe(
          "OrdaX Profile taxonomy unavailable; preserving ungrouped catalog",
          () => loadBundledProfileTaxonomy({
            fetchImpl: typeof window.fetch === "function" ? window.fetch.bind(window) : null,
          }),
        )
  ));
  // Profile inventory is a read-only, independent Native Host observation.
  // Start it with the other optional probes instead of serializing it after
  // Intelligence, app semantics and Personal OrdaX composition.
  const profileComponentInventoryPromise = optionalNativeProbe(
    "OrdaX Profile component inventory unavailable; using empty session inventory",
    () => createNativeProfileComponentInventory(window),
  );
  // First Run's read-only Device Profile and cursor must not hang any Native
  // welcome screen if their optional routes stop answering. Use one shared
  // deadline on Desktop and USB; do not bound writes/rename because they must
  // receive an actual durable acknowledgement from their owner.
  const firstRunOptionalReadSignal = AbortSignal.timeout(5000);
  const deviceProfilePromise = optionalNativeProbe(
    "OrdaX native device profile unavailable",
    () => createNativeDeviceProfile(window, { signal: firstRunOptionalReadSignal }),
  );
  const firstRunCursorPromise = optionalNativeProbe(
    "OrdaX native First Run cursor unavailable",
    () => createNativeFirstRunCursor(window, { signal: firstRunOptionalReadSignal }),
  );
  const optionalPortsPromise = Promise.all([
    optionalNativeProbe(
      "OrdaX native client diagnostics unavailable",
      () => createNativeClientDiagnostics(window),
    ),
    optionalNativeProbe(
      "OrdaX native diagnostic journal persistence unavailable",
      () => createNativeDiagnosticJournalStore(window),
    ),
    optionalNativeProbe(
      "OrdaX native Intelligence memory persistence unavailable",
      () => createNativeMemoryStore(window),
    ),
    optionalNativeProbe(
      "OrdaX native update history unavailable",
      () => createNativeUpdateHistory(window),
    ),
    optionalNativeProbe(
      "OrdaX native sync state persistence unavailable",
      () => createNativeSyncStateStore(window),
    ),
    optionalNativeProbe(
      "OrdaX native sync checkpoint persistence unavailable",
      () => createNativeSyncCheckpointStore(window),
    ),
    optionalNativeProbe(
      "OrdaX native component state persistence unavailable",
      () => createNativeComponentStateStore(window),
    ),
    optionalNativeProbe(
      "OrdaX native Profile activation state unavailable",
      () => createNativeProfileActivationState(window),
    ),
    optionalNativeProbe(
      "OrdaX Profile content context capability unavailable",
      () => readNativeProfileContentContextCapability(window),
    ),
    optionalNativeProbe(
      "OrdaX native power actions unavailable",
      () => createNativePowerActions(window),
    ),
    optionalNativeProbe(
      "OrdaX native user file-space unavailable",
      () => createNativeFileSpace(window),
    ),
    optionalNativeProbe(
      "OrdaX native network status unavailable",
      () => createNativeNetworkStatus(window),
    ),
    // Windows owns Wi-Fi connection management; Native retains read-only network status.
    windowsDesktopHost ? Promise.resolve(null) : optionalNativeProbe(
      "OrdaX native network management unavailable",
      () => createNativeNetworkManagement(window),
    ),
    optionalNativeProbe(
      "OrdaX native Product Connector unavailable",
      () => createNativeProductConnector(window),
    ),
    // The Linux keyboard-layout port manages physical XKB and session
    // restarts. The installed Desktop has no equivalent Windows owner yet.
    // Keep it explicitly unavailable rather than calling the emulator's
    // generic 503 fallback or advertising a fabricated keyboard layout.
    windowsDesktopHost ? Promise.resolve(null) : optionalNativeProbe(
      "OrdaX native keyboard layout unavailable",
      () => createNativeKeyboardLayout(window),
    ),
    optionalNativeProbe(
      "OrdaX native display output controls unavailable",
      () => createNativeDisplayOutputs(window, {
        deferInitialRead: windowsDesktopHost,
      }),
    ),
    // Linux/USB owns the ALSA/PipeWire audio provider. Windows Desktop
    // does not have a Native audio owner yet, so do not probe a capability the
    // host cannot authorize. Keep Settings truthful with a null port.
    windowsDesktopHost ? Promise.resolve(null) : optionalNativeProbe(
      "OrdaX native audio output controls unavailable",
      () => createNativeAudioOutputs(window),
    ),
    optionalNativeProbe(
      "OrdaX native system metrics unavailable",
      () => createNativeSystemMetrics(window),
    ),
    // Portable-v2 recovery belongs to Linux USB. Windows observes its own
    // distinct Desktop recovery journal at /__ordax/desktop/recovery; never
    // ask a Windows host for a fictitious Linux boot-slot receipt.
    windowsDesktopHost ? Promise.resolve(null) : optionalNativeProbe(
      "OrdaX native recovery status unavailable",
      () => createNativeRecoveryStatus(window),
    ),
    optionalNativeProbe(
      "OrdaX native power status unavailable",
      () => createNativePowerStatus(window),
    ),
  ]);

  const bootState = Promise.all([
    preferenceStorePromise,
    firstRunStateStorePromise,
    localSessionPromise,
    bundledProfilePacksPromise,
  ]);
  // An unresponsive mandatory Native service must not leave an installed
  // Windows Desktop indefinitely behind a boot curtain or claim healthy.
  // The deadline rejects before Surface mount; no guest/empty PIN fallback.
  const [preferenceStore, firstRunStateStore, localSession, bundledProfilePacks] =
    desktopBootstrapSignal === null ? await bootState : await new Promise((resolve, reject) => {
      const timeout = () => reject(new Error("Windows Native bootstrap timed out; Surface remains locked"));
      if (desktopBootstrapSignal.aborted) return timeout();
      desktopBootstrapSignal.addEventListener("abort", timeout, { once: true });
      bootState.then(
        value => { desktopBootstrapSignal.removeEventListener("abort", timeout); resolve(value); },
        error => { desktopBootstrapSignal.removeEventListener("abort", timeout); reject(error); },
      );
    });
  // A desktop without a verified local session must not expose the Surface
  // as unlocked. Its durable PIN may be corrupt or the protected host down.
  // USB/emulator capabilities remain optional by their existing contracts.
  if (windowsDesktopHost && localSession === null) {
    throw new Error("Windows Native local session unavailable; Surface remains locked");
  }
  const regionalRecovery = seedMissingRegionalPreferencesFromFirstRun(
    preferenceStore.load(),
    firstRunStateStore.load(),
  );
  // Saved contrast/motion apply as soon as the durable store resolves, before
  // boot leaves and before lock/first-run mount outside the Surface root.
  applyAccessibilityPreferences(document.documentElement, preferenceStore.load());
  if (regionalRecovery.changed) {
    preferenceStore.save(regionalRecovery.snapshot);
  }
  bootLocale = regionalRecovery.snapshot["regional.locale"] ?? "pt-BR";
  // The boot screen stays visible while the remaining stores load; project
  // the saved scale and appearance now instead of waiting for the Surface
  // mount. Boot, lock and first-run live outside the Surface root, so the
  // document element is the projection target; contrast/motion go through
  // the accessibility owner (validated), not raw dataset writes.
  applyScalePreferences(document.documentElement, regionalRecovery.snapshot);
  const bootAppearance = recoverPreferenceSnapshot(regionalRecovery.snapshot);
  applyColorAppearance(document.documentElement, bootAppearance);
  applyAccessibilityPreferences(document.documentElement, bootAppearance);
  bootScreen.setStage(bootText("surface.boot.loadingSurface"));
  const [
    clientDiagnostics,
    diagnosticJournalStore,
    memoryStore,
    updateHistory,
    syncStateStore,
    syncCheckpointStore,
    componentStateStore,
    profileActivationState,
    profileContentContextCapability,
    powerActions,
    fileSpace,
    networkStatus,
    networkManagement,
    productConnector,
    keyboardLayout,
    displayOutputs,
    audioOutputs,
    systemMetrics,
    recoveryStatus,
    powerStatus,
  ] = await optionalPortsPromise;

  const installedAppEntries = await verifiedInstalledAppEntriesPromise ?? [];
  const installedAppCatalog = await optionalNativeProbe(
    "OrdaX installed app presentation catalog rejected",
    () => createNativeVerifiedInstalledAppCatalog(installedAppEntries),
  );
  const componentManager = createComponentManager({
    manifests: listSystemComponents(),
    store: componentStateStore,
  });
  const localAiFetch = typeof window.fetch === "function"
    ? window.fetch.bind(window)
    : async () => {
        throw new Error("Native loopback fetch is unavailable");
      };
  const localAi = createLocalAiRuntime({
    fetchImpl: localAiFetch,
    endpoint: LOCAL_AI_NATIVE_ENDPOINT,
  });
  const intelligence = createIntelligenceRuntime({
    inferencePort: localAi,
    // Read the same durable regional preference used by the Surface, including
    // changes made after first run; no second language setting or cached guess.
    getLocale: () => preferenceStore.load()["regional.locale"] ?? "pt-BR",
  });
  const memory = memoryStore === null
    ? null
    : createMemoryRuntime({ store: memoryStore });
  const updateLocalAiHealth = (snapshot) => {
    componentManager.setCurrentHealth(
      "local-ai-service",
      snapshot.state === "ready" || snapshot.state === "busy" ? "healthy" : "failed",
    );
  };
  const updateIntelligenceHealth = (snapshot) => {
    componentManager.setCurrentHealth(
      "ordax-intelligence",
      snapshot.state === "ready" || snapshot.state === "busy" ? "healthy" : "failed",
    );
  };
  const unsubscribeLocalAiHealth = localAi.subscribe(updateLocalAiHealth);
  const unsubscribeIntelligenceHealth = intelligence.subscribe(updateIntelligenceHealth);
  updateLocalAiHealth(localAi.getSnapshot());
  updateIntelligenceHealth(intelligence.getSnapshot());
  const localAiProbeSupervisor = createLocalAiProbeSupervisor({ localPort: localAi });

  const identitySession = createWebIdentitySession(window);
  // Owner-direct (sem barreiras): local Memory/sync, Spaces and Store
  // install never wait for an account on the owner's stick. Fail-soft:
  // without a host owner subject / owner USB mode this stays off.
  const ownerDirectIdentity = await resolveOwnerDirectIdentity(window);
  const ownerIdentitySession = createOwnerIdentitySession(
    identitySession,
    ownerDirectIdentity.ownerSubjectId,
  );
  const localWorkspaceStore = createNativeWorkspaceStore(window);
  localWorkspaceStore.selectOwner(identitySession.getSnapshot());
  const recentFiles = fileSpace === null ? null : createRecentFilesRuntime({
    store: createNativeRecentFilesStore(window),
  });
  // Local name+content search over the same device file space: no account,
  // no cloud; the index persists only in the native local store.
  const fileSearch = fileSpace === null ? null : createFileSearchRuntime({
    fileSpace,
    store: createNativeFileSearchStore(window),
  });
  let projects = null;
  let projectMutations = null;
  if (fileSpace !== null) {
    const nativeProjectRuntime = await optionalNativeProbe(
      "OrdaX Native Project catalog unavailable",
      async () => {
        const nativeTransport = createNativeProjectStateTransport(window);
        const migration = createProjectNativeStateMigration({
          legacyStore: createNativeProjectStore(window),
          nativeTransport,
        });
        await migration.migrate();
        return await createNativeProjectCatalogCasRuntime({ transport: nativeTransport });
      },
    );
    projects = nativeProjectRuntime?.reader ?? null;
    projectMutations = nativeProjectRuntime?.mutations ?? null;
  }
  const projectCloudLinks = projects === null ? null : createProjectCloudLinksRuntime({
    projects,
    store: createNativeProjectCloudLinkStore(window),
  });
  const projectCloudLinksReader = projectCloudLinks === null
    ? null
    : createProjectCloudLinksReader(projectCloudLinks);
  const projectReferences = projects === null ? null : createProjectWebReferenceRuntime({
    store: createNativeProjectWebReferenceStore(window),
    projects,
  });
  const workspaceMetadata = createWorkspaceMetadataBridge(localWorkspaceStore);
  const workspaceStore = workspaceMetadata.store;
  const syncStateRegistry = syncStateStore === null
    ? null
    : createSyncStateNamespaceRegistry(syncStateStore, { legacyNamespace: "appearance" });

  let accountMemoryFoundation = null;
  let protectedAccountMutations = null;
  if (memory !== null) {
    try {
      let memoryCoordinationOrdinal = 0;
      accountMemoryFoundation = createNativeAccountMemoryFoundation({
        windowRef: window,
        identitySession,
        memoryPort: memory,
        syncStateRegistry,
        ownerDirect: ownerDirectIdentity.ownerDirect,
        ownerSubjectId: ownerDirectIdentity.ownerSubjectId,
        createIdempotencyKey(kind = "state") {
          memoryCoordinationOrdinal += 1;
          const uuid = window.crypto?.randomUUID?.();
          return `memory:${kind}:${uuid ? uuid.replaceAll("-", "") : `${Date.now().toString(36)}:${memoryCoordinationOrdinal}`}`;
        },
        onStageError(error, context) {
          console.warn(
            `OrdaX Account Memory local coordination degraded: ${context?.kind ?? "unknown"}`,
            error,
          );
        },
      });
      protectedAccountMutations = accountMemoryFoundation.protectedMutations;
    } catch (error) {
      console.warn("OrdaX Account Memory protected provider unavailable", error);
      protectedAccountMutations = blockedAccountMemoryMutations();
    }
  }

  const memoryMutations = memory === null
    ? null
    : createMemoryMutationPort({
        memoryPort: memory,
        protectedAccountMutations,
      });

  const recoverProtectedAccountMemory = async ({ refreshAuthorization = false } = {}) => {
    if (
      accountMemoryFoundation?.accountMemory == null
      || typeof accountMemoryFoundation.protectedMutations?.recover !== "function"
    ) {
      return null;
    }
    if (refreshAuthorization) {
      await accountMemoryFoundation.accountMemory.refreshAuthorization();
    } else {
      await accountMemoryFoundation.settled();
    }
    return accountMemoryFoundation.protectedMutations.recover();
  };
  const unsubscribeAccountMemoryRecovery = accountMemoryFoundation?.accountMemory == null
    ? () => {}
    : identitySession.subscribe((snapshot) => {
        if (snapshot.state !== "signed-in") return;
        void recoverProtectedAccountMemory().catch((error) => {
          console.warn("OrdaX Account Memory crash recovery remains pending", error);
        });
      });

  const memoryReviewSession = memory === null
    ? null
    : createMemoryReviewSession({
        memoryPort: memory,
        mutationPort: memoryMutations,
        identitySessionPort: identitySession,
      });
  const memoryReview = memoryReviewSession === null
    ? null
    : createMemoryReviewViewModel(memoryReviewSession);
  const memoryConflictReview = accountMemoryFoundation?.memorySync == null
    ? null
    : createMemoryConflictReviewRuntime(accountMemoryFoundation.memorySync);
  const identityCredentials = createSameOriginIdentityCredentials(window);
  const accountLifecycle = createSameOriginAccountLifecycle(window, identitySession);
  const identityActions = createWebIdentityActions(window, identitySession, {
    registrationPolicy: () => identityCredentials.registrationPolicy(),
  });
  const spaces = createOwnerSpacesCatalog(
    createWebSpacesCatalog(window),
    ownerDirectIdentity.ownerSubjectId,
  );
  const spaceSelection = createSpaceSelectionRuntime({
    identitySession: ownerIdentitySession,
    spaces,
    store: await createNativeSpaceSelectionStore(window),
  });
  const verifiedAppSemantics = await verifiedAppSemanticsPromise ?? [];
  // One verified generation supplies the SAME stable Awareness, Actions and
  // semantic router ports. Store events can replace it atomically after
  // re-verifying signed CURRENT packages; a boot-time frozen list cannot.
  let storeCatalogComposition = null;
  const liveAppSemantics = createLiveVerifiedApplicationSemantics({
    initialVerifiedSemantics: verifiedAppSemantics,
    baseApplications: listFirstPartyApps(),
    bundledManifests: listBundledFirstPartyIntelligenceManifests(),
    getCurrentObservations: () =>
      storeCatalogComposition?.getCurrentObservations() ?? [],
  });
  const appAwareness = liveAppSemantics.awarenessPort;
  const appActionCapabilities = liveAppSemantics.actionRegistryPort;
  const appSemanticRouter = liveAppSemantics.semanticRouterPort;
  // Declared before Intelligence composition, mounted later from the real
  // Surface Host. Aura and Personal read the SAME live discovery instance.
  let nativeCapabilityDiscovery = null;
  const appAwareIntelligence = createApplicationContextIntelligence({
    intelligencePort: intelligence,
    awarenessPort: appAwareness,
    actionCapabilityRegistryPort: appActionCapabilities,
    semanticRouterPort: appSemanticRouter,
    getCapabilityDiscovery: () => nativeCapabilityDiscovery,
    // An AI manifest can change without changing the public action catalog.
    // Fence in-flight inference against the SAME verified semantic owner.
    getApplicationSemanticsGeneration: () => liveAppSemantics.getGeneration(),
    // Capture one CURRENT view for the whole synchronous Aura context.
    // Pending inference and consent checks still re-attest the live Store.
    withCurrentAppSnapshot: callback => liveAppSemantics.withCurrentSnapshot(callback),
  });
  const consumerIntelligence = (
    profileContentContextCapability?.available === true && profileActivationState !== null
  )
    ? createSelectedSpaceProfileContentIntelligence({
        intelligencePort: appAwareIntelligence,
        profileContentContextPort: createNativeProfileContentContext(window),
        spaceSelectionPort: spaceSelection,
        identitySessionPort: identitySession,
        spacesPort: spaces,
        profileActivationStatePort: profileActivationState,
      })
    : appAwareIntelligence;
  const selectedSpaceIntelligence = memory === null
    ? consumerIntelligence
    : createIdentityBoundMemoryIntelligence({
        intelligencePort: consumerIntelligence,
        memoryPort: memory,
        identitySessionPort: identitySession,
        spaceSelectionPort: spaceSelection,
      });
  // Aura is the first promoted Space capability provider because its existing owner
  // is already current-Space-bound. Transactional vertical capabilities remain unavailable
  // until their own Space-scoped SSOTs exist. No synthetic dashboard metric is emitted here.
  // H3 trigger (owner decision 2026-12-11): wiring the first transactional provider here
  // requires, in the same PR and before it publishes any metric, label_id + five-locale
  // keys for navigation/dashboard/card-metric items -- they still carry raw pt labels.
  // Guarded by tests/test_space_taxonomy_h3_trigger.mjs; see docs/SPACES-AND-PROFILES.md.
  const selectedSpaceAuraCapability = createSelectedSpaceAuraCapabilityProvider({
    spaceSelectionPort: spaceSelection,
    intelligencePort: selectedSpaceIntelligence,
  });
  const spaceExperience = createIdentityBoundSpaceExperienceSource({
    experienceSource: createSpaceExperienceSource({
      providers: [selectedSpaceAuraCapability],
    }),
    identitySessionPort: ownerIdentitySession,
    spaceSelectionPort: spaceSelection,
    spacesPort: spaces,
  });
  // The privileged Intelligence bridge is installed only after the same
  // Fabric source used by Aura and Personal has mounted. Announcing ready
  // here would permit a host request before live Native capabilities exist.
  const personalOrdaxFileActions = fileSpace === null
    ? null
    : await optionalNativeProbe(
        "OrdaX Personal Native file actions unavailable",
        () => createNativePersonalOrdaxFileActions({
          windowRef: window,
          fileSpace,
        }),
      );
  const personalOrdaxActionCatalog = createPersonalActionCatalog({
    registrations: personalOrdaxFileActions?.actionRegistrations ?? [],
  });
  // Created after the real Native Surface Host has mounted. Personal OrdaX
  // obtains only a resolver to this same read-only source, never another
  // registry, executor, grant store or independently inferred capability.
  let unsubscribeStoreCapabilityDiscovery = null;
  const personalOrdax = await optionalNativeProbe(
    "OrdaX Personal runtime unavailable",
    () => createNativePersonalOrdaxComposition({
      windowRef: window,
      identitySession,
      spaceSelection,
      projects,
      intelligence: selectedSpaceIntelligence,
      toolResolver: personalOrdaxFileActions?.toolResolver ?? (() => null),
      adapterResolver: personalOrdaxFileActions?.adapterResolver ?? (() => null),
      actionCatalog: personalOrdaxActionCatalog,
      applicationActionCapabilityRegistry: appActionCapabilities,
      getCapabilityDiscovery: () => nativeCapabilityDiscovery,
      applicationSemanticRouter: appSemanticRouter,
      resolveVerifiedApplicationSemantics: async (appId) => {
        const entries = await loadVerifiedFirstPartyApplicationSemantics({
          appIds: [appId],
          source: verifiedComponentPackageSource,
          fetchImpl: verifiedComponentFetch,
        });
        return entries[0] ?? null;
      },
      verifiedComponentPackageSource,
      verifiedComponentFetch,
      applicationActionProviderArtifactIdentity: verifiedComponentArtifactIdentity,
      expectedApplicationActionProviderOwner: EXTERNAL_FIRST_PARTY_OWNER,
    }),
  );
  const profileComponentInventory = await profileComponentInventoryPromise
    ?? createSessionProfileComponentInventory();
  let profileDistributions = [];
  let profileTaxonomy = null;
  if (bundledProfilePacks !== null) {
    try {
      profileDistributions = createLocalProfileDistributions(bundledProfilePacks.packs);
      const taxonomy = await bundledProfileTaxonomyPromise;
      if (taxonomy !== null) {
        try {
          profileTaxonomy = Object.freeze({
            catalogPort: createProfilePackCatalogFromPacks({ packs: bundledProfilePacks.packs }),
            taxonomy,
          });
          // Fail closed on unknown categories before the UI can open.
          createProfileTaxonomyView({
            catalogPort: profileTaxonomy.catalogPort,
            taxonomy: profileTaxonomy.taxonomy,
          });
        } catch (error) {
          profileTaxonomy = null;
          console.warn("OrdaX Profile taxonomy unavailable; preserving ungrouped catalog", error);
        }
      }
    } catch (error) {
      console.warn("OrdaX Profile distribution metadata unavailable; continuing without Profiles", error);
    }
  }
  const profileProvisioning = createProfileProvisioningRuntime({
    distributions: profileDistributions,
    inventory: profileComponentInventory,
    readNetworkAvailable: () => window.navigator?.onLine === true,
  });
  const profileRestore = (
    bundledProfilePacks !== null
    && profileActivationState !== null
  )
    ? (() => {
        try {
          const snapshot = resolveProfilePackRestore({
            packs: bundledProfilePacks.packs,
            provisioning: profileProvisioning,
            activationState: profileActivationState,
          });
          for (const entry of snapshot.entries) {
            if (entry.state === "disabled-safe") {
              console.warn(
                `OrdaX Profile restore disabled safely for ${entry.spaceId}: ${entry.reason}`,
              );
            }
          }
          return snapshot;
        } catch (error) {
          console.warn("OrdaX Profile restore metadata unavailable", error);
          return null;
        }
      })()
    : null;
  if (profileRestore?.entries.some((entry) => entry.state === "resolved")) {
    console.info("OrdaX Profile restore metadata resolved; capability application remains disabled");
  }
  const syncTransport = createWebSyncTransport(window);
  const appActivation = createAppActivationChannel();
  const updateWatcher = createNativeUpdateWatcher(window);
  const notifications = createNotificationsRuntime({
    store: createNativeNotificationStore(window),
  });
  const updateNotificationBridge = createUpdateNotificationBridge(updateWatcher, notifications);
  const diagnosticJournal = await createDiagnosticJournalRuntime({
    store: diagnosticJournalStore,
  });
  const updateDiagnosticRecorder = createUpdateDiagnosticRecorder(
    updateWatcher,
    diagnosticJournal,
  );
  const reportClientDiagnostic = (stage, error) => {
    console.error(`OrdaX Surface diagnostic: ${stage}`, error);
    if (clientDiagnostics) {
      void clientDiagnostics.report(renderedSourceSha(window), stage, error);
    }
  };
  const onWindowError = (event) => {
    reportClientDiagnostic("window-error", event.error ?? new Error("window-error"));
  };
  const onUnhandledRejection = (event) => {
    const reason = event.reason instanceof Error ? event.reason : new Error("unhandled-rejection");
    reportClientDiagnostic("unhandled-rejection", reason);
  };
  window.addEventListener("error", onWindowError);
  window.addEventListener("unhandledrejection", onUnhandledRejection);
  const bootControlAvailable = Boolean(
    powerActions?.getSnapshot().supportedActions.length,
  );
  const userFileSpaceAvailable = fileSpace !== null;
  const systemMetricsAvailable = systemMetrics !== null;
  const powerStatusAvailable = powerStatus !== null;
  const networkStatusAvailable = networkStatus !== null;
  const networkManagementAvailable = networkManagement !== null;
  const keyboardLayoutAvailable = keyboardLayout !== null;
  const browserWebContentAvailable = browserSession.getSnapshot().supported;
  const intelligenceSystemAvailable = true;
  const profileContentContextAvailable = (
    profileContentContextCapability?.available === true && profileActivationState !== null
  );
  const localSessionAvailable = localSession !== null;
  const readIdentityAvailable = () => identitySession.getSnapshot().state !== "unavailable";
  const host = createNativeSurfaceHost(window, {
    bootControlAvailable,
    userFileSpaceAvailable,
    systemMetricsAvailable,
    powerStatusAvailable,
    networkStatusAvailable,
    networkManagementAvailable,
    keyboardLayoutAvailable,
    browserWebContentAvailable,
    intelligenceSystemAvailable,
    profileContentContextAvailable,
    localSessionAvailable,
    readAccountIdentityAvailable: readIdentityAvailable,
    readSyncSafeStateAvailable: readIdentityAvailable,
  });
  const unsubscribeHostIdentity = identitySession.subscribe(() => host.refresh());

  validateAccountRuntime(
    host.getSnapshot(),
    identitySession.getSnapshot(),
    identityActions.getSnapshot(),
  );
  const diagnosticReviewController = createNativeDiagnosticReviewComposition({
    host,
    updateStatus: updateWatcher,
    systemMetrics,
    updateHistory,
    diagnosticJournal,
    fileSpace,
  });
  const surface = mountSurface(
    root,
    host,
    preferenceStore,
    workspaceStore,
    appActivation,
  );
  // Notebook volume/mute keys land on the Surface document (cage is a
  // kiosk compositor); without this owner they did nothing anywhere.
  const audioVolumeOsd = mountAudioVolumeOsd(document);
  let audioQuickPanel = null;
  let ownerDevApps = null;
  let releaseScreenshotNotice = null;
  let askControls = null;
  mountAudioVolumeKeys(document, { port: audioOutputs, onResult: (snapshot) => {
    audioVolumeOsd.show(snapshot);
    audioQuickPanel?.show(snapshot);
  } });
  // Select the verified workspace partition before downstream Account Sync
  // subscribers, and make the mounted Surface adopt that owner's record:
  // keeping the previous owner's windows would show them to the new owner
  // and save them into the new owner's partition.
  const unsubscribeWorkspaceIdentity = identitySession.subscribe((snapshot) => {
    if (localWorkspaceStore.selectOwner(snapshot)) surface.reloadWorkspace();
  });
  let unsubscribeCapabilityDiscovery = null;
  const reportCapabilityFabricFailure = (stage, error) => {
    // Failed source reads cannot emit a valid catalog revision. Invalidate
    // already-approved grants through the existing Personal authority
    // reconciler rather than waiting for a user to attempt execution.
    try {
      personalOrdax?.reconcileApprovedAuthority();
    } catch (revocationError) {
      reportClientDiagnostic("capability-fabric-revocation", revocationError);
    }
    reportClientDiagnostic(stage, error);
  };
  try {
    nativeCapabilityDiscovery = createCapabilityDiscovery({
      getSurfaceHost: () => host,
      // This is the SAME live-verified registry passed to Personal and Aura.
      // Do not check Native current metadata twice for each catalog read.
      getApplicationActions: () => appActionCapabilities,
      // Project the already-registered Native file action; the real catalog,
      // approval flow and typed executor remain owned by Personal OrdaX.
      getNativeActions: () => personalOrdaxActionCatalog,
    });
    // Validate the same bounded projection exposed to the read-only Personal
    // OS consumer. Declared actions remain non-executable without the Gateway.
    const snapshot = personalOrdax?.discoverCapabilities()
      ?? nativeCapabilityDiscovery.snapshot();
    console.info("OrdaX Capability Fabric mounted", {
      observedHost: snapshot.entries.filter(item => item.kind === "system-state").length,
      declaredActions: snapshot.entries.filter(item => item.kind === "application-action").length,
      toolExecution: snapshot.toolExecution,
    });
    unsubscribeCapabilityDiscovery = nativeCapabilityDiscovery.subscribe(
      (current) => {
        // Native Host notifications drive only changed catalog revisions.
        // No second polling loop, app inventory or grant authority is added.
        if (current.toolExecution !== false) {
          throw new Error("Native Capability Fabric cannot grant execution");
        }
        // This is the SAME Personal grant reconciler already used before
        // foreground dispatch. Store/Host notifications proactively revoke
        // stale Native grants through its canonical Work lifecycle.
        personalOrdax?.reconcileApprovedAuthority();
      },
      (error) => reportCapabilityFabricFailure("capability-fabric-discovery", error),
    );
  } catch (error) {
    nativeCapabilityDiscovery = null;
    reportCapabilityFabricFailure("capability-fabric-mount", error);
  }
  // The Native host readiness event is an Intelligence transport signal,
  // never MCP attestation. Do not send it until the Fabric mounting decision
  // is complete. When discovery is unavailable, Aura can still answer without
  // falsely advertising Native capabilities or executable tools.
  const nativeIntelligenceHostBridge = hasNativeHostBridge(window)
    ? installNativeIntelligenceHostBridge({
        windowRef: window,
        intelligencePort: selectedSpaceIntelligence,
        identitySessionPort: identitySession,
        spaceSelectionPort: spaceSelection,
      })
    : null;
  // The Windows Desktop Product Runtime consults the identical final Aura
  // port through its authenticated Native Host. No separate Intelligence,
  // inference instance, model selector, Space or Memory source is created.
  const desktopIntelligenceMcp = windowsDesktopHost
    ? mountNativeDesktopIntelligenceMcp({
        windowRef: window,
        intelligencePort: selectedSpaceIntelligence,
        identitySessionPort: identitySession,
        spaceSelectionPort: spaceSelection,
      })
    : null;
  const sidebarAccount = mountNativeSidebarAccount(root, identitySession, host, surface);
  bootLocale = surface.localization.getLocale();
  // Touchscreen/mouse typing for the whole desktop, not only the screens
  // that happened to attach the OSK themselves (first-run, lock, network
  // panel): a fresh boot straight to the desktop left every search/notes/
  // mail field untypable by touch. Attach is once-per-document; when an
  // earlier screen already installed it, this only swaps in the live
  // Surface localization so labels follow locale changes.
  attachOnScreenKeyboard(document, {
    touchOnly: true,
    translate: (id, params) => surface.localization.translate(id, params),
  });
  let notificationCenter = null; // lazy: mounted after first paint
  let quickPanelControls = null;
  try {
    quickPanelControls = mountSystemTrayQuickPanels(root);
  } catch (error) {
    reportClientDiagnostic("system-tray-quick-panels", error);
  }
  let networkQuickPanel = null;
  try {
    networkQuickPanel = mountNetworkQuickPanel(root, networkStatus, networkManagement, surface);
  } catch (error) {
    reportClientDiagnostic("network-quick-panel", error);
  }
  let batteryTrayControls = null;
  if (powerStatus) {
    try {
      batteryTrayControls = mountBatteryTrayControls(root, powerStatus, surface);
    } catch (error) {
      reportClientDiagnostic("battery-tray-status", error);
    }
  }
  if (audioOutputs) {
    try {
      audioQuickPanel = mountAudioQuickPanel(root, audioOutputs, {
        translate: surface.localization.translate,
        formatPercent: (value) => createLocaleFormatting(surface.localization)
          .formatPercent(value / 100, { maximumFractionDigits: 0 }),
      });
    } catch (error) {
      reportClientDiagnostic("audio-quick-panel", error);
    }
  }
  let batteryQuickPanel = null;
  if (powerStatus) {
    try {
      batteryQuickPanel = mountBatteryQuickPanel(root, powerStatus, surface);
    } catch (error) {
      reportClientDiagnostic("battery-quick-panel", error);
    }
  }
  // The Surface owns the Network Tray; the OS observes its existing Native
  // status reads, not a Surface callback or another network polling loop.
  // Local loopback may stay online while physical USB Wi-Fi is disconnected.
  let onAccountNetworkObservation = () => {};
  const observedNetworkStatus = networkStatus ? Object.freeze({
    ...networkStatus,
    async read() {
      const snapshot = await networkStatus.read();
      onAccountNetworkObservation(snapshot);
      return snapshot;
    },
  }) : null;
  let networkTrayControls = null;
  if (observedNetworkStatus) {
    try {
      networkTrayControls = mountNetworkTrayControls(root, observedNetworkStatus, surface);
    } catch (error) {
      reportClientDiagnostic("network-tray-status", error);
    }
  }
  const appearanceSyncStateStore = syncStateRegistry?.open("appearance") ?? null;
  let syncMutationOrdinal = 0;
  const preferenceSync = createPreferenceSyncRuntime(surface.preferences, {
    syncStateStore: appearanceSyncStateStore,
    createIdempotencyKey() {
      syncMutationOrdinal += 1;
      const uuid = window.crypto?.randomUUID?.();
      return `pref:${uuid ? uuid.replaceAll("-", "") : `${Date.now().toString(36)}:${syncMutationOrdinal}`}`;
    },
  });
  let accountSyncOrdinal = 0;
  const accountSync = createNativeAccountSyncRuntime({
    accountMemoryFoundation,
    identitySession,
    transport: syncTransport,
    checkpointStore: syncCheckpointStore,
    preferenceSync,
    preferences: surface.preferences,
    workspaceMetadataSource: workspaceMetadata.source,
    workspaceStore,
    createIdempotencyKey(kind = "state") {
      accountSyncOrdinal += 1;
      const uuid = window.crypto?.randomUUID?.();
      return `sync:${kind}:${uuid ? uuid.replaceAll("-", "") : `${Date.now().toString(36)}:${accountSyncOrdinal}`}`;
    },
  });
  // The Native Home and Space switcher share the one authenticated catalog.
  // Boot and reconnect must refresh it even when Account > Spaces was never
  // opened. Only the current signed-in identity can authorize this read.
  let currentSpacesRefresh = null;
  const refreshCurrentSpaceCatalog = ({ force = false } = {}) => {
    if (identitySession.getSnapshot().state !== "signed-in") return null;
    // A session transition may start the read before the boot continuation
    // resumes. Reuse that one in-flight read, including its final result.
    // Same-subject reconnect explicitly supersedes a stale read.
    if (!force && spaces.ownerLocalFallback !== true && ["loading", "ready"].includes(spaces.getSnapshot().state)) {
      return currentSpacesRefresh;
    }
    const pending = spaces.refresh();
    currentSpacesRefresh = pending;
    void pending.then(
      (snapshot) => {
        if (currentSpacesRefresh === pending) currentSpacesRefresh = null;
        if (identitySession.getSnapshot().state === "signed-in" && snapshot.state !== "ready") {
          console.error("OrdaX authenticated Spaces catalog unavailable: " + snapshot.state);
        }
      },
      (error) => {
        if (currentSpacesRefresh === pending) currentSpacesRefresh = null;
        console.warn("OrdaX current Spaces catalog refresh remains unavailable", error);
      },
    );
    return pending;
  };
  const unsubscribeSpacesIdentity = identitySession.subscribe((snapshot) => {
    if (snapshot.state === "signed-in") refreshCurrentSpaceCatalog();
  });
  const resumeAccountConnectivity = async () => {
    const priorIdentity = identitySession.getSnapshot();
    await identitySession.refresh();
    const currentIdentity = identitySession.getSnapshot();
    if (currentIdentity.state === "signed-in") {
      // Resolve the same authenticated catalog even if an earlier identity
      // observer ran before Spaces was ready. No second read when loading or
      // ready; a same-user reconnect still supersedes the stale generation.
      const sameAccount = priorIdentity.state === "signed-in"
        && priorIdentity.subjectId === currentIdentity.subjectId;
      await refreshCurrentSpaceCatalog({ force: sameAccount });
      if (spaces.getSnapshot().state !== "ready") {
        console.error("OrdaX Spaces remain unavailable after identity refresh: " + spaces.getSnapshot().state);
      }
    }
    await identityActions.refresh();
    await accountLifecycle.refresh();
    await accountSync.refresh();
  };
  const accountConnectivityRecovery = createAccountConnectivityRecovery({
    // A signed gateway file missing on this exact USB release cannot be
    // repaired by repeated HTTPS retries. Retry ONLY transport failures.
    readIdentityState: () => identitySession.getUnavailableReason() === "gateway-unreachable"
      ? identitySession.getSnapshot().state : "not-retryable",
    refresh: resumeAccountConnectivity,
  });
  onAccountNetworkObservation = (snapshot) => {
    void accountConnectivityRecovery.observe(snapshot).catch((error) => {
      reportClientDiagnostic("account-network-recovery", error);
    });
  };
  const onOnline = () => {
    void resumeAccountConnectivity().then(undefined, (error) => {
      console.warn("OrdaX Account reconnection remains pending", error);
    });
    void recoverProtectedAccountMemory({ refreshAuthorization: true }).catch((error) => {
      console.warn("OrdaX Account Memory online recovery remains pending", error);
    });
  };
  window.addEventListener("online", onOnline, { passive: true });
  let spaceSwitcherControls = null; // lazy: mounted after first paint
  // OS composition owns platform adapters. The Surface consumes only the
  // authenticated command contract, and Linux/Web never construct this port.
  const spaceCreatePort = windowsDesktopHost
    ? await optionalNativeProbe(
        "OrdaX Windows Space creation unavailable",
        async () => {
          const { createDesktopSpaceCreatePort } =
            await import("../../adapters/desktop/space-create.mjs");
          return createDesktopSpaceCreatePort(window, identitySession);
        },
      )
    : null;
  const desktopProductRuntimeStatus = windowsDesktopHost
    ? createNativeDesktopProductRuntimeStatus(window)
    : null;
  const projectBindingReview = windowsDesktopHost
      && desktopProductRuntimeStatus !== null
      && projects !== null
      && projectCloudLinks !== null
    ? createProjectBindingReviewRuntime({
        reader: createWebJsonReader(window),
        productRuntimeStatus: desktopProductRuntimeStatus,
        projects,
        projectCloudLinks,
      })
    : null;
  let accountOverviewControls = null; // lazy: mounted after first paint
  const homeContinuation = mountHomeContinuation(root, { projects, recentFiles, surfaceLifecycle: surface });
  const homePending = mountHomePending(root, { notifications, syncRuntime: accountSync, surfaceLifecycle: surface });
  const homeStatus = mountHomeStatus(root, {
    networkStatus,
    identitySession,
    syncRuntime: accountSync,
    systemMetrics,
    updateStatus: updateWatcher,
    surfaceLifecycle: surface,
  });
  const homeSpaceCard = mountHomeSpaceCard(root, { spaceSelection, surfaceLifecycle: surface });
  const filesOwnerSpace = fileSpace === null
    ? null
    : createProjectContinuityFileSpace(fileSpace, projects, {
        projectMutations,
        onContinuityError(error) {
          reportClientDiagnostic("files-project-continuity", error);
        },
      });
  try {
    workspaceComponentBootstrap?.bind({
      root,
      ports: { fileSpace: filesOwnerSpace, recentFiles, fileSearch, projects, projectMutations, appActivation },
    });
  } catch (error) {
    console.warn("OrdaX optional workspace component probation unavailable", error);
    workspaceComponentBootstrap?.fail(error);
  }
  try {
    // Pre-publication Aura probation receives only a synthetic, data-free
    // lifecycle. All real ports remain exclusive to verified-current slots.
    assistantPendingBootstrap?.bind({ root, ports: {} });
  } catch (error) {
    console.warn("OrdaX optional Aura component probation unavailable", error);
    assistantPendingBootstrap?.fail(error);
  }
  // Verified-current slot metadata is the only authority for workspace ports.
  installNativeWorkspaceVerifiedContext({
    installed: installedAppCatalog?.installed ?? [],
    fileSpace: filesOwnerSpace, recentFiles, fileSearch, projects, projectMutations, appActivation,
  });
  // The existing verified-current loader revalidates this same slot before
  // import and mount. Missing/removed Aura cannot obtain these host ports.
  if (hasNativeExternalFirstPartyModuleRead("assistant")
    && !listFirstPartyApps().some((app) => app.id === "assistant")) {
    installTrustedComponentContextProvider(
      createNativeIntelligenceClientTrustedContextProvider({
        verifiedCurrent: installedAppCatalog?.installed.find(
          (entry) => entry.component.id === "assistant",
        )?.metadata ?? null,
        identitySessionPort: identitySession,
        spaceSelectionPort: spaceSelection,
        intelligencePort: selectedSpaceIntelligence,
      }),
    );
  }
  const ownerSystemPorts = createOwnerSystemPorts(window);
  // Notebook brightness keys land on the Surface document too; they
  // drive the same owner-devices brightness port as the Settings
  // slider and share the volume level OSD for confirmed feedback.
  mountBrightnessKeys(document, {
    port: ownerSystemPorts?.devices ?? null,
    onResult: (result) => audioVolumeOsd.showLevel({
      icon: result.kind === "keyboard" ? "⌨" : "☀",
      percent: result.percent,
    }),
  });
  let settingsOverviewControls = null; // lazy: mounted after first paint
  // Store is optional: its asynchronous verified projection must not prevent
  // the visible shell from requesting legitimate Surface health.
  let storeCatalog = createUnavailableAppStoreCatalogPort();
  let storeOverviewControls = null;
  let systemOverviewControls = null; // lazy: mounted after first paint
  // Owner terminal inside the System window extension slot, mounted when
  // the window first renders (slot is created by the shell on open).
  let terminalControls = null;
  let ownerNotesControls = null;
  let fileSearchControls = null;
  let browserVaultControls = null;
  let devtoolsControls = null;
  let ownerSlotControlsMounted = false;
  let ownerSlotControlsLoading = false;
  let fileSearchLoading = false;
  let browserVaultLoading = false;
  const browserOwnerBridge = createBrowserOwnerBridge(window);
  let terminalLoading = false;
  // Owner slot controls (media/notes/backup/calendar/devtools/apps,
  // file search, browser vault) only mount inside a window slot the
  // shell creates on open, so their modules must not be parsed before
  // first paint either -- the same rule the terminal already followed.
  // Each loads through dynamic import() when its slot first exists;
  // the MutationObserver below re-runs on the next render if the
  // window closed while the module was loading, and a failed load is
  // reported by name and retried on the next render instead of
  // leaving the slot silently empty forever.
  const mountTerminalWhenReady = () => {
    // Files consome o fileSearch na própria janela quando ela existe;
    // senão cai no slot do Sistema (sempre alcançável, sem duplicar).
    if (!fileSearchControls && !fileSearchLoading) {
      const filesSlot = (ownerDevApps?.has("files") ? null : root.querySelector(
        '[data-window-id="files"] [data-app-extension], [data-window-id="files"] .ordax-app-panel',
      )) ?? root.querySelector('[data-window-id="system"] [data-app-extension="system-overview"]');
      if (filesSlot) {
        fileSearchLoading = true;
        void import("../../surface/ui/file-search-controls.mjs")
          .then(({ mountFileSearchControls }) => {
            if (!filesSlot.isConnected || fileSearchControls) return;
            fileSearchControls = mountFileSearchControls(filesSlot, {
              documentObject: root.ownerDocument,
              port: fileSearch,
              translate: (id, params) => surface.localization.translate(id, params),
            });
          })
          .catch((error) => reportClientDiagnostic("file-search-controls", error))
          .finally(() => { fileSearchLoading = false; });
      }
    }
    // Senhas/extensões na janela Internet quando existe; senão Sistema.
    if (!browserVaultControls && !browserVaultLoading) {
      const internetSlot = (ownerDevApps?.has("internet") ? null : root.querySelector(
        '[data-window-id="internet"] [data-app-extension], [data-window-id="internet"] .ordax-app-panel',
      )) ?? root.querySelector('[data-window-id="system"] [data-app-extension="system-overview"]');
      if (internetSlot) {
        browserVaultLoading = true;
        void import("../../surface/ui/browser-vault-controls.mjs")
          .then(({ mountBrowserVaultControls }) => {
            if (!internetSlot.isConnected || browserVaultControls) return;
            browserVaultControls = mountBrowserVaultControls(internetSlot, {
              documentObject: root.ownerDocument,
              translate: (id, params) => surface.localization.translate(id, params),
              bridge: browserOwnerBridge,
              getActiveTabId: () => browserSession.getSnapshot().activeTabId,
            });
          })
          .catch((error) => reportClientDiagnostic("browser-vault-controls", error))
          .finally(() => { browserVaultLoading = false; });
      }
    }
    const slot = root.querySelector('[data-window-id="system"] [data-app-extension="system-overview"]');
    if (!slot) return;
    // Labels from the i18n catalog (terminal.*/media.*, 5 locales).
    const translate = (id, params) => surface.localization.translate(id, params);
    if (!ownerSlotControlsMounted && !ownerSlotControlsLoading) {
      ownerSlotControlsLoading = true;
      void Promise.all([
        import("../../surface/ui/owner-media-controls.mjs"),
        import("../../surface/ui/owner-notes-controls.mjs"),
        import("../../surface/ui/owner-backup-controls.mjs"),
        import("../../surface/ui/calendar-contacts-controls.mjs"),
        import("../../surface/ui/devtools-controls.mjs"),
      ]).then(([mediaModule, notesModule, backupModule, calendarModule, devtoolsModule]) => {
        if (!slot.isConnected || ownerSlotControlsMounted) return;
        ownerSlotControlsMounted = true;
        mediaModule.mountOwnerMediaControls(slot, { documentObject: root.ownerDocument, translate });
        // Notas/tarefas locais do dono, sem conta, no mesmo slot do Sistema.
        ownerNotesControls = notesModule.mountOwnerNotesControls(slot, {
          documentObject: root.ownerDocument,
          port: ownerSystemPorts?.notesTasks ?? null,
          translate,
        });
        // Backup do dono: consumidor UI da porta owner-backup (export/
        // inspect/restore), mesmo slot, sem conta. Sem port diz indisponível.
        backupModule.mountOwnerBackupControls(slot, {
          documentObject: root.ownerDocument,
          port: ownerSystemPorts?.backup ?? null,
          translate,
        });
        // Calendário/contatos locais do dono, sem conta/sync, mesmo slot.
        calendarModule.mountCalendarContactsControls(slot, {
          documentObject: root.ownerDocument,
          port: ownerSystemPorts?.calendarContacts ?? null,
          translate,
        });
        // Devtools do dono (git/editor/containers/vm/ssh/sync), mesmo slot;
        // sem ownerSystemPorts.devtools monta honesto como indisponível.
        devtoolsControls = devtoolsModule.mountDevtoolsControls(slot, {
          documentObject: root.ownerDocument,
          port: typeof ownerSystemPorts?.devtools === "function"
            ? { devtools: ownerSystemPorts.devtools }
            : null,
          translate,
        });
      })
        .catch((error) => reportClientDiagnostic("owner-slot-controls", error))
        .finally(() => { ownerSlotControlsLoading = false; });
    }
    if (terminalControls || terminalLoading) return;
    terminalLoading = true;
    void import("../../surface/ui/terminal-controls.mjs")
      .then(({ mountTerminalControls }) => {
        // The System window may have closed while the module loaded; the
        // observer re-runs on the next render and mounts into the live slot.
        if (!slot.isConnected || terminalControls) return;
        terminalControls = mountTerminalControls(slot, {
          documentObject: root.ownerDocument,
          port: ownerSystemPorts?.terminal ?? null,
          translate,
        });
      })
      .catch((error) => reportClientDiagnostic("terminal-controls", error))
      .finally(() => { terminalLoading = false; });
  };
  mountTerminalWhenReady();
  let ownerAppsControls = null;
  let ownerAppsLoading = false;
  const mountOwnerAppsWhenReady = () => {
    const slot = root.querySelector('[data-window-id="system"] [data-app-extension="system-overview"]');
    if (!slot || ownerAppsControls || ownerAppsLoading) return;
    ownerAppsLoading = true;
    void import("../../surface/ui/owner-apps-controls.mjs")
      .then(({ mountOwnerAppsControls }) => {
        if (!slot.isConnected || ownerAppsControls) return;
        ownerAppsControls = mountOwnerAppsControls(slot, {
          documentObject: root.ownerDocument,
          translate: (id, params) => surface.localization.translate(id, params),
          port: ownerSystemPorts?.apps ?? null,
        });
      })
      .catch((error) => reportClientDiagnostic("owner-apps-controls", error))
      .finally(() => { ownerAppsLoading = false; });
  };
  mountOwnerAppsWhenReady();
  const terminalObserver = new MutationObserver(() => { mountTerminalWhenReady(); mountOwnerAppsWhenReady(); });
  terminalObserver.observe(root, { childList: true, subtree: true });
  const updateControls = mountUpdateControls(root, updateWatcher, appActivation, surface);
  const powerControls = mountPowerControls(root, powerActions, surface, updateWatcher);

  // A configured PIN must cover the Surface before the boot screen is hidden
  // or a healthy shell is reported. Otherwise the already-rendered workspace
  // can be visible briefly while First Run and optional apps finish loading.
  let localSessionLock = null;
  if (localSession) {
    try {
      localSessionLock = mountLocalSessionLock(root, localSession, surface);
    } catch (error) {
      reportClientDiagnostic("local-session-lock", error);
      // Windows owns a mandatory verified local session: if its lock screen
      // cannot mount, do not expose the workspace as an unlocked Surface.
      if (windowsDesktopHost) throw error;
    }
  }

  // Reaching this point proves that the shared Surface composition mounted.
  // Optional app runtimes load only after this acknowledgement so an app-level
  // import or mount failure cannot turn into a failed OrdaX cold boot.
  // The already-mounted shell is visible before asking the official
  // Supervisor to acknowledge its identity. No synthetic heartbeat is sent.
  // An incomplete First Run owns the foreground until its modal is ready.
  // If a PIN is already configured, the lock is above this still-active boot
  // screen and must be unlocked before any onboarding modal is created.

  // Screens outside the first paint: dynamic-import and mount them only
  // after the shell painted and health was acknowledged below. Each mount
  // subscribes to Surface renders, so a window opened before its module
  // arrives fills in on mount. Failures stay isolated per screen and are
  // reported, never turning into a failed boot.
  let deferredScreensStarted = false;
  const mountDeferredScreens = async () => {
    if (deferredScreensStarted) return;
    deferredScreensStarted = true;
    // Deferred screen CSS was preloaded without blocking first paint;
    // activate it (same cascade position) alongside the module imports
    // and settle it before mounting, so a screen never paints unstyled.
    // A failed sheet is reported and degrades that screen, never boot.
    const deferredStylesheets = activateDeferredStylesheets(document)
      .then(({ failed }) => {
        for (const href of failed) {
          reportClientDiagnostic("deferred-stylesheet", new Error(href));
        }
      })
      .catch((error) => reportClientDiagnostic("deferred-stylesheet", error));
    const [accountModule, settingsModule, systemModule, spaceModule, notificationModule] =
      await Promise.all([
        import("../../surface/ui/account-overview-controls.mjs"),
        import("../../surface/ui/settings-overview-controls.mjs"),
        import("../../surface/ui/system-overview-controls.mjs"),
        import("../../surface/ui/space-switcher-controls.mjs"),
        import("../../surface/ui/notification-center-controls.mjs"),
      ]);
    await deferredStylesheets;
    try {
      notificationCenter = notificationModule.mountNotificationCenterControls(
        root, notifications, appActivation, surface,
      );
    } catch (error) {
      reportClientDiagnostic("notification-center", error);
    }
    try {
      spaceSwitcherControls = spaceModule.mountSpaceSwitcherControls(
        root, identitySession, spaces, spaceSelection, appActivation, surface,
        profileActivationState,
      );
    } catch (error) {
      reportClientDiagnostic("space-switcher", error);
    }
    try {
      accountOverviewControls = accountModule.mountAccountOverviewControls(

      root,
      identitySession,
      identityActions,
      surface,
      accountSync,
      workspaceMetadata.source,
      appActivation,
      identityCredentials,
      spaces,
      profileProvisioning,
      memoryReview,
      spaceSelection,
      surface.preferences,
      profileActivationState,
      memoryConflictReview,
      accountLifecycle,
      profileTaxonomy,
      spaceExperience,
      { isAvailable: hasNativeHostBridge, postMessage: postNativeHostMessage },
      spaceCreatePort,
      projectBindingReview,
      );
    } catch (error) {
      reportClientDiagnostic("account-overview", error);
    }
    // Settings keeps its network-management fallback retry.
    try {
      settingsOverviewControls = settingsModule.mountSettingsOverviewControls(
        root,
        host,
        surface.preferences,
        surface,
        networkStatus,
        networkManagement,
        appActivation,
        notifications,
        keyboardLayout,
        localSession,
        localAi,
        productConnector,
        displayOutputs,
        audioOutputs,
        ownerSystemPorts,
      );
    } catch (error) {
      reportClientDiagnostic("settings-network-management", error);
      settingsOverviewControls = settingsModule.mountSettingsOverviewControls(
        root,
        host,
        surface.preferences,
        surface,
        networkStatus,
        null,
        appActivation,
        notifications,
        keyboardLayout,
        localSession,
        localAi,
        productConnector,
        null,
        audioOutputs,
        ownerSystemPorts,
      );
    }
    try {
      systemOverviewControls = systemModule.mountSystemOverviewControls(

      root,
      host,
      updateWatcher,
      systemMetrics,
      surface,
      updateHistory,
      appActivation,
      diagnosticReviewController,
      componentManager,
      selectedSpaceIntelligence,
      recoveryStatus,
      desktopProductRuntimeStatus,
      );
    } catch (error) {
      reportClientDiagnostic("system-overview", error);
    }
  };
  const firstRunPending = !firstRunStateStore.load().completed;
  if (!firstRunPending) bootScreen.ready();
  const desktopSurfaceReporter = windowsDesktopHost
    ? mountNativeDesktopSurfaceStateReport(
        window, surface, appActivation, projectCloudLinksReader, projects,
      )
    : null;
  componentManager.setCurrentHealth("surface-shell", "healthy");
  scheduleAfterFirstPaint(window, () => {
    void mountDeferredScreens().catch((error) =>
      reportClientDiagnostic("deferred-screens", error));
  });
  void updateWatcher.markHealthy();
  const surfaceHeartbeat = createNativeSurfaceHeartbeat(window);
  // WebKit's load-finished event precedes ES module composition. Starting
  // component probation at that point can seal the context-provider registry
  // before its canonical Native providers have installed. Reuse the single
  // privileged host bridge after the real shell/heartbeat is established.
  // This message never claims Supervisor health or grants component access.
  if (hasNativeHostBridge(window)) {
    mountOwnerToolShortcuts(window, root, {
      getTimeZone: () => preferenceStore.load()["regional.time-zone"] ?? "America/Sao_Paulo",
      openApp(appId) {
        if (!ownerDevApps?.has(appId)) return false;
        appActivation.publish({ appId, target: null });
        return true;
      },
    });
    try {
      postNativeHostMessage(window, { type: "surface.shell.ready" });
    } catch (error) {
      reportClientDiagnostic("component-probation-start", error);
    }
  }

  // Optional Aura discovery can compete for the Native Host while booting.
  // Keep its existing bounded, read-only retry supervisor; start it only
  // after the shared shell and official health/heartbeat paths are live.
  localAiProbeSupervisor.start();

  // Account/continuity is online enrichment, not a boot-health dependency.
  // Start it only after the real shared Surface has mounted and acknowledged
  // health so an unreachable gateway cannot roll back an otherwise healthy,
  // offline-capable Stable/MVP candidate.
  void resumeAccountConnectivity().catch((error) => {
    console.warn("OrdaX account connectivity refresh remains pending after Surface health", error);
  });

  // Populate the Store after the core shell and official health request.
  // Optional catalog failure stays isolated from the signed boot gate.
  storeCatalogComposition = await storeCatalogCompositionPromise;
  storeCatalog = storeCatalogComposition?.port ?? createUnavailableAppStoreCatalogPort();
  // Store CURRENT is still the only authority for installed component slots.
  // Re-verify an updated signed package and atomically replace the ONE
  // Awareness/Action/Router generation. Current-slot withdrawal happens
  // immediately, even while package verification is in flight.
  // One fail-closed notification path for normal signed publication and
  // malformed/withdrawn CURRENT. A descriptive projection failure must
  // never prevent Personal from reconciling its existing approvals.
  const reconcileCurrentStoreActionAuthority = () => {
    try {
      nativeCapabilityDiscovery?.refresh();
    } catch (error) {
      reportCapabilityFabricFailure("capability-fabric-current-slot", error);
    }
    try {
      personalOrdax?.reconcileApprovedAuthority();
    } catch (error) {
      reportCapabilityFabricFailure("capability-fabric-authority-reconcile", error);
    }
  };
  let verifiedSemanticsRefresh = null;
  try {
    verifiedSemanticsRefresh = createVerifiedSemanticsRefresh({
      liveSemantics: liveAppSemantics,
      getCurrentObservations: () =>
        storeCatalogComposition?.getCurrentObservations() ?? [],
      source: verifiedComponentPackageSource,
      fetchImpl: verifiedComponentFetch,
      initialVerifiedSemantics: verifiedAppSemantics,
      onPublished() {
        reconcileCurrentStoreActionAuthority();
      },
      onError(error) {
        reportCapabilityFabricFailure("capability-fabric-verified-semantics", error);
      },
    });
    const onStoreCurrentChanged = () => {
      // Withdraw and reconcile synchronously before any new signed load.
      reconcileCurrentStoreActionAuthority();
      verifiedSemanticsRefresh?.refresh();
      // A Store snapshot is only a notification; compare its verified CURRENT
      // observations before remounting. A short, expected read-in-progress
      // state must not restart an already verified running application.
      const storeSnapshot = storeCatalog.getSnapshot();
      if (storeSnapshot.state !== "ready") {
        // Native catalog verification and projection verification are two
        // successive bounded reads. Both emit a transient unavailable state;
        // neither one may cause a needless teardown on every window focus.
        if ([
          "verified-store-projection-refreshing",
          "native-store-catalog-refreshing",
          "verified-store-projection-loading",
          "native-store-catalog-loading",
        ].includes(storeSnapshot.reason)) return;
        // A terminal signed-catalog failure has no trustworthy CURRENT
        // observations. Invalidate the deduplication key and make the Native
        // owner withdraw/reverify installed mounts, never keep stale launch
        // rights based on the previously successful catalog.
        lastInstalledCurrentFingerprint = null;
        if (externalAppRefresh) void externalAppRefresh.refresh();
        else if (!initialStoreCurrentPass) deferredExternalAppRefresh = true;
        return;
      }
      const fingerprint = verifiedCurrentInstallationFingerprint(
        storeCatalogComposition?.getCurrentObservations() ?? [],
      );
      if (fingerprint === lastInstalledCurrentFingerprint) return;
      lastInstalledCurrentFingerprint = fingerprint;
      // Store changes trigger a fresh verified CURRENT read, not a catalog guess.
      if (externalAppRefresh) void externalAppRefresh.refresh();
      else if (!initialStoreCurrentPass) deferredExternalAppRefresh = true;
    };
    if (typeof storeCatalog.subscribe === "function") {
      unsubscribeStoreCapabilityDiscovery = storeCatalog.subscribe(onStoreCurrentChanged);
    }
    onStoreCurrentChanged();
    initialStoreCurrentPass = false;
  } catch (error) {
    reportCapabilityFabricFailure("capability-fabric-current-slot", error);
  }
  let storeLifecycleRequests = null;
  if (storeCatalogComposition?.verifiedCatalogPort) {
    try {
      storeLifecycleRequests = createAppLifecycleRequestService({
        catalogPort: storeCatalog,
        verifiedCatalogPort: storeCatalogComposition.verifiedCatalogPort,
        // Read the exact ephemeral Native observations belonging to the
        // currently published Store projection, never a second inventory.
        getCurrentObservations: () => storeCatalogComposition.getCurrentObservations(),
        lifecycleDelegate: createNativeAppLifecycleDelegate(window, {
          // The Go receipt may reflect a removal immediately or a staged
          // install/update still pending Supervisor health. Re-read the SAME
          // signed Store/current-slot source; never assume CURRENT from
          // acceptance or create a second installed-app inventory.
          onAccepted() {
            return storeCatalogComposition.refresh();
          },
        }),
      });
    } catch (error) {
      reportClientDiagnostic("store-lifecycle-composition", error);
    }
  }
  const { mountNativeStoreWindows } = await import("./store-windows.mjs");
  storeOverviewControls = mountNativeStoreWindows(
    root,
    storeCatalog,
    surface,
    storeLifecycleRequests,
    (options) => readNativeHardwareInventory(window, options),
    systemMetrics,
    appActivation,
    ownerDirectIdentity.ownerDirect ? createOwnerLocalInstallPort(window) : null,
    {
      list: () => readPinnedAppIds(surface.preferences.getSnapshot()[PINNED_APPS_PREFERENCE_ID] ?? ""),
      toggle: (appId) => {
        const next = togglePinnedAppValue(
          surface.preferences.getSnapshot()[PINNED_APPS_PREFERENCE_ID] ?? "", appId);
        if (next !== null) surface.preferences.set(PINNED_APPS_PREFERENCE_ID, next);
        return next !== null;
      },
    },
  );




  // External app code receives only its own App Data binding and the
  // documented Surface lifecycle, never a generic host file or AI port.
  const externalAppSurfaceLifecycle = Object.freeze({
    schema: surface.schema,
    localization: surface.localization,
    subscribeRender: surface.subscribeRender,
    getAppTarget: surface.getAppTarget,
    setAppTarget: surface.setAppTarget,
  });
  const nativeCurrentSlotSource = createNativeComponentSlotSource(window);
  // The same Native verifier and isolated importer serve cold boot and
  // verified CURRENT changes. No second inventory or unsigned module path.
  const signedExternalAppCompatibility = windowsDesktopHost
    ? createNativeSignedCurrentCompatibilityResolver({
        source: verifiedComponentPackageSource,
        fetchImpl: verifiedComponentFetch,
      })
    : null;
  const nativeExternalAppImporter = createNativeIsolatedComponentModuleImporter({
    windowRef: window,
    allowedComponentIds: EXTERNAL_FIRST_PARTY_COMPONENT_IDS.filter(
      (appId) => hasNativeExternalFirstPartyModuleRead(appId),
    ),
    currentSlotSource: nativeCurrentSlotSource,
    fetchImpl: verifiedComponentFetch,
  });
  const mountVerifiedExternalApps = (installed) => mountNativeVerifiedInstalledApps({
    installed,
    source: nativeCurrentSlotSource,
    fetchImpl: verifiedComponentFetch,
    signedCurrentCompatibility: signedExternalAppCompatibility,
    importModule: nativeExternalAppImporter,
    context: { root, surfaceLifecycle: externalAppSurfaceLifecycle },
    onError(error, appId) {
      reportClientDiagnostic('installed-app-runtime:' + appId, error);
    },
  });
  const externalAppMounts = await optionalNativeProbe(
    "OrdaX installed component runtime mounting unavailable",
    () => mountVerifiedExternalApps(installedAppCatalog?.installed ?? []),
  );
  const mountedExternalIds = new Set(externalAppMounts?.mountedIds ?? []);
  // A failed cold mount must not poison deduplication: the next verified
  // CURRENT notification must retry even when its signed revision is unchanged.
  // Only actually mounted slots enter the published app catalog below.
  if (hasUnreconciledVerifiedCurrentMounts(installedAppEntries, mountedExternalIds)) {
    lastInstalledCurrentFingerprint = null;
  }
  const activeExternalCatalog = createNativeVerifiedInstalledAppCatalog(
    installedAppEntries.filter((entry) => mountedExternalIds.has(entry.component.id)),
  );
  let signedAppCatalog = activeExternalCatalog.catalog;
  const publishAppCatalog = (next = signedAppCatalog) => {
    signedAppCatalog = next;
    surface.replaceAppCatalog(ownerDevApps?.extend(next) ?? next);
  };
  publishAppCatalog();
  if (hasNativeHostBridge(window)) {
    void import("./owner-ask.mjs").then(async ({ mountOwnerAsk }) => {
      askControls = await mountOwnerAsk(window, root, {
        ports: { audio: audioOutputs, networkStatus, networkManagement, metrics: systemMetrics, fileSearch },
        appActivation,
        browserSession,
        hasInternetApp: () => ownerDevApps?.has("internet") === true,
        getTimeZone: () => preferenceStore.load()["regional.time-zone"] ?? "America/Sao_Paulo",
        notifications,
        preferences: surface.preferences,
        onError: (error) => reportClientDiagnostic("owner-ask", error),
      });
    }).catch((error) => reportClientDiagnostic("owner-ask", error));
    void import("./owner-screenshot.mjs").then(({ mountScreenshotNotice }) => {
      releaseScreenshotNotice = mountScreenshotNotice(window, notifications);
    }).catch((error) => reportClientDiagnostic("owner-screenshot", error));
    // Loaded after the shell: these apps never hold up the desktop.
    void import("./owner-dev-apps.mjs").then(({ createInternetContext, createProjectsPort, mountOwnerDevApps }) => {
      ownerDevApps = mountOwnerDevApps({
        windowRef: window,
        root,
        surface,
        appActivation,
        recentFiles,
        contextFor(appId) {
          if (appId === "internet") {
            return createInternetContext(window, {
              browserSession,
              projects,
              projectMutations,
              projectReferences,
              intelligence: selectedSpaceIntelligence,
              identitySessionPort: identitySession,
              spaceSelectionPort: spaceSelection,
              reportDiagnostic: reportClientDiagnostic,
            });
          }
          if (appId === "calculator") return {};
          if (filesOwnerSpace === null) return null;
          return appId === "files"
            ? { fileSpace: filesOwnerSpace, recentFiles, projects: createProjectsPort(projects, projectMutations) }
            : { fileSpace: filesOwnerSpace };
        },
        onReady: () => publishAppCatalog(),
        onError: (appId, error) => reportClientDiagnostic("owner-dev-app:" + appId, error),
      });
    }).catch((error) => reportClientDiagnostic("owner-dev-apps", error));
  }
  externalAppRefresh = createNativeVerifiedInstalledAppRefresh({
    initialMounts: externalAppMounts,
    discover: () => discoverVerifiedExternalApplications({
      source: verifiedComponentPackageSource,
      fetchImpl: verifiedComponentFetch,
      onError(error, appId) {
        // Discovery intentionally isolates per-app read failures. Those
        // failures must not be mistaken for an empty, fully reconciled
        // installed set: retry on the next signed Store observation.
        lastInstalledCurrentFingerprint = null;
        reportClientDiagnostic('installed-app-discovery:' + appId, error);
      },
    }),
    createCatalog: createNativeVerifiedInstalledAppCatalog,
    mount: mountVerifiedExternalApps,
    publish(nextCatalog) { publishAppCatalog(nextCatalog); },
    onError(error) {
      // A transient Native read/import failure must not poison the fingerprint
      // indefinitely. The next verified Store observation may retry safely.
      lastInstalledCurrentFingerprint = null;
      reportClientDiagnostic("installed-app-refresh", error);
    },
  });
  // Cold discovery and Store CURRENT reads are independent and may race while
  // the Surface starts. Reconcile once if the latest verified Native state
  // changed between the initial discovery and the first completed mounts.
  const coldInstalledFingerprint = verifiedCurrentInstallationFingerprint(
    installedAppEntries.map(entry => entry.metadata),
  );
  if (deferredExternalAppRefresh
    || (storeCatalog.getSnapshot().state === "ready"
      && lastInstalledCurrentFingerprint !== null
      && lastInstalledCurrentFingerprint !== coldInstalledFingerprint)) {
    void externalAppRefresh.refresh();
  }

  // First Run reads the already-verified Store projection and its matching
  // ephemeral Native current observations. It has NO installation authority.
  let firstRunAppSelection = null;
  try {
    firstRunAppSelection = planFirstRunAppSelectionFromStore({
      initialProvisioning: !firstRunStateStore.load().completed,
      explicitlyRemovedAppIds: [],
      storeCatalogSnapshot: storeCatalog.getSnapshot(),
      nativeCurrentMetadata: (storeCatalogComposition?.getCurrentObservations() ?? [])
        .filter((entry) => listFirstRunDefaultAppIds().includes(entry.componentId)),
    });
  } catch (error) {
    // Conflicting Store/Native observations must not become install intents
    // or prevent first boot. First Run proceeds without a guessed plan.
    reportClientDiagnostic("first-run-app-selection", error);
  }
  // The slow/missing optional Device Profile can no longer delay the real
  // shell health acknowledgement. First Run still receives the verified port.
  // Completed receipt (the owner-image default): First Run code, CSS and
  // its device-profile/cursor probes are never needed on this boot.
  const deviceProfile = firstRunPending ? await deviceProfilePromise : null;
  const resumeFirstRunCursor = firstRunPending ? await firstRunCursorPromise : null;
  let firstRun = null;
  let firstRunMounting = false;
  let unsubscribeFirstRunUnlock = null;
  const mountFirstRunNow = async () => {
    if (firstRun || firstRunMounting || !firstRunPending) return;
    firstRunMounting = true;
    try {
      // Module and its 143 KB stylesheet load only for a pending receipt,
      // in parallel, while the boot screen still covers the shell. A CSS
      // failure degrades to an unstyled wizard instead of no wizard.
      const [{ mountFirstRunExperience }] = await Promise.all([
        import("../../surface/ui/first-run.mjs"),
        loadStylesheetOnce(document, FIRST_RUN_STYLESHEET_HREF, FIRST_RUN_STYLESHEET_ID)
          .catch((error) => reportClientDiagnostic("first-run-stylesheet", error)),
      ]);
      firstRun = mountFirstRunExperience(root, {
        stateStore: firstRunStateStore,
        firstRunAppSelection,
        preferences: surface.preferences,
        networkManagement,
        identitySession,
        identityActions,
        identityCredentials,
        localSession,
        deviceProfile,
        keyboardLayout,
        productMode: windowsDesktopHost ? "desktop" : "usb",
        resumeCursor: resumeFirstRunCursor,
        hostedSignupBridge: {
          isAvailable: hasNativeHostBridge,
          postMessage: postNativeHostMessage,
        },
      });
      if (firstRunPending && windowsDesktopHost && firstRun?.shown !== true) {
        throw new Error("Windows incomplete First Run did not mount its verified modal");
      }
      if (firstRunPending) bootScreen.ready();
    } finally {
      firstRunMounting = false;
    }
  };
  const onFirstRunFailure = error => {
    reportClientDiagnostic("first-run", error);
    // A failed Windows first-run mount must leave the boot screen visible,
    // never expose the already rendered desktop below an absent dialog.
    if (firstRunPending && windowsDesktopHost) bootScreen.fail(bootText("surface.boot.failed"));
    else if (firstRunPending) bootScreen.ready();
  };
  try {
    if (!firstRunPending) {
      // Nothing to mount: no First Run module or CSS was loaded.
    } else if (localSession?.getSnapshot().state !== "locked") {
      await mountFirstRunNow();
    } else {
      // Locked users resume the same incomplete first-use receipt only after
      // authenticating. Never stack the higher-z First Run over the PIN dialog.
      unsubscribeFirstRunUnlock = localSession.subscribe(snapshot => {
        if (snapshot.state !== "unlocked" || firstRun) return;
        unsubscribeFirstRunUnlock?.();
        unsubscribeFirstRunUnlock = null;
        mountFirstRunNow().catch(onFirstRunFailure);
      });
    }
  } catch (error) {
    onFirstRunFailure(error);
  }
  window.addEventListener(
    "pagehide",
    () => {
      window.removeEventListener("error", onWindowError);
      window.removeEventListener("unhandledrejection", onUnhandledRejection);
      window.removeEventListener("online", onOnline);
      unsubscribeFirstRunUnlock?.();
      unsubscribeWorkspaceIdentity();
      unsubscribeHostIdentity();
      nativeIntelligenceHostBridge?.dispose();
      desktopIntelligenceMcp?.dispose();
      unsubscribeCapabilityDiscovery?.();
      unsubscribeStoreCapabilityDiscovery?.();
      verifiedSemanticsRefresh?.dispose();
      nativeCapabilityDiscovery = null;
      terminalObserver.disconnect();
      terminalControls?.destroy?.();
      localSessionLock?.destroy();
      firstRun?.destroy();
      disposeFileDropGuard();
      surfaceHeartbeat.dispose();
      desktopSurfaceReporter?.dispose();
      homePending.dispose();
      homeContinuation.dispose();
      homeStatus.dispose();
      homeSpaceCard.dispose();
      powerControls.destroy();
      updateControls.destroy();
      systemOverviewControls?.destroy();
      storeOverviewControls?.destroy();
      storeCatalogComposition?.destroy();
      settingsOverviewControls?.destroy();
      accountConnectivityRecovery.dispose();
      networkTrayControls?.destroy();
      networkQuickPanel?.destroy();
      quickPanelControls?.destroy();
      notificationCenter?.destroy();
      batteryTrayControls?.destroy();
      batteryQuickPanel?.destroy();
      audioQuickPanel?.destroy();
      workspaceComponentBootstrap?.destroy();
      assistantPendingBootstrap?.destroy();
      void externalAppRefresh?.destroy();
      projectReferences?.destroy();
      projectBindingReview?.dispose();
      projectCloudLinks?.destroy();
      accountOverviewControls?.destroy();
      spaceSwitcherControls?.destroy();
      accountLifecycle.dispose();
      memoryReview?.dispose();
      memoryReviewSession?.dispose();
      unsubscribeAccountMemoryRecovery();
      accountMemoryFoundation?.destroy();
      profileProvisioning.dispose();
      profileActivationState?.dispose();
      profileComponentInventory.dispose();
      personalOrdax?.dispose();
      unsubscribeSpacesIdentity();
      spaceSelection.dispose();
      spaceExperience.dispose();
      spaces.dispose();
      accountSync.destroy();
      preferenceSync.destroy();
      ownerDevApps?.destroy();
      releaseScreenshotNotice?.();
      askControls?.destroy();
      browserSession.dispose();
      updateNotificationBridge.destroy();
      updateDiagnosticRecorder.dispose();
      updateWatcher.dispose();
      unsubscribeIntelligenceHealth();
      unsubscribeLocalAiHealth();
      localAiProbeSupervisor.dispose();
      intelligence.dispose();
      liveAppSemantics.dispose();
      localAi.dispose();
      localSession?.dispose();
      componentManager.destroy();
      sidebarAccount.destroy();
      surface.destroy();
      identityActions.dispose();
      identitySession.dispose();
      host.dispose();
    },
    { once: true },
  );
}

start().catch((error) => {
  workspaceComponentBootstrap?.fail(error);
  assistantPendingBootstrap?.fail(error);
  bootScreen.fail(bootText("surface.boot.failed"));
  // The Native diagnostic POST may be unavailable during a failed bootstrap.
  // Keep only its existing sanitized, bounded identity on the local boot
  // element so the isolated Owner QEMU WebKit probe can report the real
  // failure without accessing page text, tokens or untrusted URLs.
  const { errorName, source } = sanitizeClientDiagnostic("composition-bootstrap", error);
  const bootElement = document.getElementById("ordax-boot-screen");
  if (bootElement) {
    bootElement.dataset.errorName = errorName;
    bootElement.dataset.errorSource = source;
  }
  console.error("OrdaX native composition failed", error);
  // A failed composition may never reach the normal diagnostic port binding.
  // Reuse the authorized Native diagnostic token and its redacted error schema
  // so the next offline audit can identify the exception behind a rollback.
  // This is observation only: never assert healthy or retry boot here.
  void createNativeClientDiagnostics(window)
    .then((diagnostics) => diagnostics.report(renderedSourceSha(window), "composition-bootstrap", error))
    .catch(() => {});
});
