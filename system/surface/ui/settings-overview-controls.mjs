import { createPageKit } from "./page-kit.mjs";
import { createSectionPage, captureSectionNavigationScroll, restoreSectionNavigationScroll, restoreSectionFocusFallback } from "./section-navigation.mjs";
import { sameHostPresentationSnapshot } from "./host-presentation-snapshot.mjs";
import { markSurfaceFeedback } from "./surface-feedback.mjs";
import { shouldSubmitTextInputOnEnter } from "./keyboard-submit.mjs";
import {mountSettingsJourneys} from './journeys/settings-mount.mjs';
import { assertAppActivationPort } from "../../contracts/app-activation.mjs";
import { assertLocalAiPort, validateLocalAiSnapshot } from "../../contracts/local-ai.mjs";
import { BUNDLED_LOCAL_AI_MODEL_CANDIDATE } from "../../services/local-ai/model-candidate.generated.mjs";
import { assertNotificationsPort } from "../../contracts/notifications.mjs";
import {
  assertLocalSessionPort,
  validateLocalSessionSecret,
  validateLocalSessionSnapshot,
} from "../../contracts/local-session.mjs";
import {
  assertKeyboardLayoutPort,
  validateKeyboardLayoutSnapshot,
} from "../../contracts/keyboard-layout.mjs";
import {
  assertNetworkManagementPort,
  validateNetworkManagementSnapshot,
} from "../../contracts/network-management.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import {
  assertNetworkStatusPort,
  validateNetworkStatusSnapshot,
} from "../../contracts/network-status.mjs";
import {
  assertSurfaceHost,
  validateSurfaceSnapshot,
} from "../../contracts/surface-host.mjs";
import {
  networkManagementActionMessageId,
  isNetworkConnectTerminalFailure,
  isNetworkConnectTimedOut,
  networkManagementFailureMessageId,
  runNetworkManagementAction,
} from "../../services/network/management-runtime.mjs";
import {
  listNotificationSources,
  notificationSourceDescription,
  notificationSourceLabel,
} from "../../services/notifications/catalog.mjs";
import { KEYBOARD_LAYOUT_OPTIONS } from "../../services/input/keyboard-layout.mjs";
import { COLOR_THEME_OPTIONS, resolveColorAppearance, selectColorTheme } from "../../services/preferences/color-palette.mjs";
import { listPreferenceDefinitions } from "../../services/preferences/catalog.mjs";
import { resolveRegionalTimeZone } from "../../services/preferences/regional.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import {
  assertProductConnectorPort,
  validateProductConnectorActionResult,
  validateProductConnectorSnapshot,
} from "../../contracts/product-connector.mjs";
import { assertDisplayOutputsPort } from "../../contracts/display-outputs.mjs";
import { mountDisplayOutputControls } from "./display-output-controls.mjs";
import { assertAudioOutputsPort } from "../../contracts/audio-outputs.mjs";
import { mountAudioOutputControls } from "./audio-output-controls.mjs";
import { mountAccessibilityControls } from "./accessibility-controls.mjs";
import { mountBluetoothControls, captivePortalBanner } from "./bluetooth-controls.mjs";
import { mountOwnerSystemControls } from "./owner-system-controls.mjs";
import { runSettingsActionWithDeadline } from "./settings-action-deadline.mjs";
import { SETTINGS_SECTIONS, isSettingsSection as validSettingsSection } from "../../services/surface/settings-sections.mjs";
import { createLocaleFormatting } from "../../services/i18n/formatting.mjs";

const SETTINGS_WINDOW_SELECTOR = '[data-window-id="settings"]';
const SETTINGS_EXTENSION_SELECTOR = '[data-app-extension="settings-overview"]';

function node(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function formatReceivedAt(value, locale, timeZone) {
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

const PREFERENCE_PRESENTATION_IDS = Object.freeze({
  "appearance.theme": Object.freeze({
    label: "settings.preference.appearance.label",
    title: "settings.preference.appearance.title",
    description: "settings.preference.appearance.description",
    options: Object.freeze({
      light: Object.freeze({
        label: "settings.preference.appearance.option.light",
        description: "settings.preference.appearance.option.light.description",
      }),
      dark: Object.freeze({
        label: "settings.preference.appearance.option.dark",
        description: "settings.preference.appearance.option.dark.description",
      }),
    }),
  }),
  "workspace.startup-presentation": Object.freeze({
    label: "settings.preference.startup.label",
    title: "settings.preference.startup.title",
    description: "settings.preference.startup.description",
    options: Object.freeze({
      central: Object.freeze({
        label: "settings.preference.startup.option.central",
        description: "settings.preference.startup.option.central.description",
      }),
      desktop: Object.freeze({
        label: "settings.preference.startup.option.desktop",
        description: "settings.preference.startup.option.desktop.description",
      }),
      last: Object.freeze({
        label: "settings.preference.startup.option.last",
        description: "settings.preference.startup.option.last.description",
      }),
    }),
  }),
  "display.scale": Object.freeze({
    label: "settings.preference.display.label",
    title: "settings.preference.display.title",
    description: "settings.preference.display.description",
    options: Object.freeze({
      automatic: Object.freeze({
        label: "settings.preference.display.option.automatic",
        description: "settings.preference.display.option.automatic.description",
      }),
      compact: Object.freeze({
        label: "settings.preference.display.option.compact",
        description: "settings.preference.display.option.compact.description",
      }),
      standard: Object.freeze({
        label: "settings.preference.display.option.standard",
        description: "settings.preference.display.option.standard.description",
      }),
      comfortable: Object.freeze({
        label: "settings.preference.display.option.comfortable",
        description: "settings.preference.display.option.comfortable.description",
      }),
      large: Object.freeze({
        label: "settings.preference.display.option.large",
        description: "settings.preference.display.option.large.description",
      }),
    }),
  }),
  "accessibility.contrast": Object.freeze({
    label: "settings.preference.accessibility.label",
    title: "settings.preference.contrast.title",
    description: "settings.preference.contrast.description",
    options: Object.freeze({
      standard: Object.freeze({
        label: "settings.preference.contrast.option.standard",
        description: "settings.preference.contrast.option.standard.description",
      }),
      high: Object.freeze({
        label: "settings.preference.contrast.option.high",
        description: "settings.preference.contrast.option.high.description",
      }),
    }),
  }),
  "accessibility.motion": Object.freeze({
    label: "settings.preference.accessibility.label",
    title: "settings.preference.motion.title",
    description: "settings.preference.motion.description",
    options: Object.freeze({
      standard: Object.freeze({
        label: "settings.preference.motion.option.standard",
        description: "settings.preference.motion.option.standard.description",
      }),
      reduced: Object.freeze({
        label: "settings.preference.motion.option.reduced",
        description: "settings.preference.motion.option.reduced.description",
      }),
    }),
  }),
  "accessibility.text-scale": Object.freeze({
    label: "settings.preference.accessibility.label",
    title: "settings.preference.textScale.title",
    description: "settings.preference.textScale.description",
    options: Object.freeze({
      standard: Object.freeze({
        label: "settings.preference.textScale.option.standard",
        description: "settings.preference.textScale.option.standard.description",
      }),
      large: Object.freeze({
        label: "settings.preference.textScale.option.large",
        description: "settings.preference.textScale.option.large.description",
      }),
      "extra-large": Object.freeze({
        label: "settings.preference.textScale.option.extraLarge",
        description: "settings.preference.textScale.option.extraLarge.description",
      }),
    }),
  }),
  "regional.locale": Object.freeze({
    label: "settings.preference.regional.label",
    title: "settings.preference.locale.title",
    description: "settings.preference.locale.description",
  }),
  "regional.time-zone": Object.freeze({
    label: "settings.preference.regional.label",
    title: "settings.preference.timeZone.title",
    description: "settings.preference.timeZone.description",
  }),
});

const KEYBOARD_LAYOUT_PRESENTATION_IDS = Object.freeze({
  "br-abnt2": Object.freeze({
    label: "settings.keyboard.option.brAbnt2.label",
    description: "settings.keyboard.option.brAbnt2.description",
  }),
  us: Object.freeze({
    label: "settings.keyboard.option.us.label",
    description: "settings.keyboard.option.us.description",
  }),
});

const NETWORK_CONNECTIVITY_MESSAGE_IDS = Object.freeze({
  online: "settings.network.connectivity.online",
  offline: "settings.network.connectivity.offline",
  unknown: "settings.network.connectivity.unknown",
});

const NETWORK_INTERFACE_STATE_MESSAGE_IDS = Object.freeze({
  connected: "settings.network.interface.state.connected",
  disconnected: "settings.network.interface.state.disconnected",
  unknown: "settings.network.interface.state.unknown",
});

export function mountSettingsOverviewControls(
  root,
  host,
  preferenceRuntime,
  surfaceLifecycle = null,
  networkStatus = null,
  networkManagement = null,
  appActivation = null,
  notifications = null,
  keyboardLayout = null,
  localSession = null,
  localAiPort = null,
  productConnectorPort = null,
  displayOutputs = null,
  audioOutputs = null,
  ownerPorts = null,
  settingsActionTimeoutMs = undefined,
) {
  if (!(root instanceof Element)) {
    throw new TypeError("Settings overview controls require a Surface root Element");
  }
  const hostPort = assertSurfaceHost(host);
  const preferences = assertPreferenceRuntimePort(preferenceRuntime);
  const lifecycle = assertSurfaceRenderLifecycle(surfaceLifecycle);
  const localization = lifecycle.localization;
  const t = localization.translate;
  const formatting = createLocaleFormatting(localization);
  const networkPort = networkStatus === null ? null : assertNetworkStatusPort(networkStatus);
  const networkManagementPort =
    networkManagement === null ? null : assertNetworkManagementPort(networkManagement);
  const activationPort = appActivation === null ? null : assertAppActivationPort(appActivation);
  const notificationPort = notifications === null ? null : assertNotificationsPort(notifications);
  const keyboardLayoutPort =
    keyboardLayout === null ? null : assertKeyboardLayoutPort(keyboardLayout);
  const localSessionPort =
    localSession === null ? null : assertLocalSessionPort(localSession);
  const localAi = localAiPort === null ? null : assertLocalAiPort(localAiPort);
  const connectorPort = productConnectorPort === null ? null : assertProductConnectorPort(productConnectorPort);
  const displayOutputsPort = displayOutputs === null ? null : assertDisplayOutputsPort(displayOutputs);
  const audioOutputsPort = audioOutputs === null ? null : assertAudioOutputsPort(audioOutputs);
  const documentObject = root.ownerDocument;
  let settingsExamples = null;

  let hostSnapshot = validateSurfaceSnapshot(hostPort.getSnapshot());
  let preferenceSnapshot = preferences.getSnapshot();
  let networkSnapshot = null;
  let networkReadFailed = false;
  let networkLastSuccessAt = null;
  let networkManagementSnapshot = null;
  let notificationSnapshot = notificationPort?.getSnapshot() ?? null;
  let keyboardLayoutSnapshot = null;
  let keyboardLayoutReadFailed = false;
  let keyboardLayoutPending = false;
  let keyboardLayoutMessageId = null;
  let keyboardLayoutOrdinal = 0;
  let keyboardLayoutWasVisible = false;
  let localSessionSnapshot = localSessionPort === null
    ? null
    : validateLocalSessionSnapshot(localSessionPort.getSnapshot());
  let localAiSnapshot = localAi === null ? null : validateLocalAiSnapshot(localAi.getSnapshot());
  let localSessionPending = false;
  let localSessionOrdinal = 0;
  let localSessionMessageId = null;
  let connectorSnapshot = null;
  let connectorReadFailed = false;
  let connectorPending = false;
  let connectorError = false;
  let connectorOrdinal = 0;
  let networkManagementReadFailed = false;
  let networkManagementLastSuccessAt = null;
  let networkManagementPending = false;
  let networkConnecting = null; // {action, ssid, since} async connect in flight
  let networkManagementMessageId = null;
  let networkReadOrdinal = 0;
  let networkManagementReadOrdinal = 0;
  let networkReadInFlight = false;
  let networkManagementReadInFlight = false;
  let networkActionOrdinal = 0;
  let networkPoll = null;
  let networkForgetConfirmationSsid = null;
  let selectedNetworkSsid = null;
  let activeSection = validSettingsSection(lifecycle.getAppTarget("settings"))
    ? lifecycle.getAppTarget("settings")
    : "appearance";
  let destroyed = false;
  let mountedSlot = null;
  let paintPending = false;
  const mountedControls = [];
  let captiveOrdinal = 0;

  // Host-backed display/audio controls own in-flight reads, DOM listeners,
  // and (for display previews) a confirmation countdown. Detaching their
  // DOM alone does not stop these effects.
  const releaseDeviceControls = () => {
    for (const control of mountedControls.splice(0)) control.destroy?.();
    captiveOrdinal += 1;
  };

  const findSlot = () =>
    root.querySelector(`${SETTINGS_WINDOW_SELECTOR} ${SETTINGS_EXTENSION_SELECTOR}`);

  const focusIdentity = (element) => {
    if (!element || !element.dataset) return null;
    if (element.dataset.settingsWifiPasswordFor) {
      return Object.freeze({
        kind: "wifi-password",
        value: element.dataset.settingsWifiPasswordFor,
      });
    }
    if (element.dataset.settingsSection) {
      return Object.freeze({ kind: "section", value: element.dataset.settingsSection });
    }
    if (element.dataset.settingsWifiSsid && !element.dataset.settingsNetworkAction) {
      return Object.freeze({ kind: "wifi-network", value: element.dataset.settingsWifiSsid });
    }
    if (element.dataset.settingsNetworkAction) {
      return Object.freeze({
        kind: "network-action",
        value: element.dataset.settingsNetworkAction,
        ssid: element.dataset.settingsWifiSsid ?? null,
      });
    }
    if (element.dataset.settingsKeyboardApply) {
      return Object.freeze({
        kind: "keyboard-apply",
        value: element.dataset.settingsKeyboardApply,
      });
    }
    if (element.dataset.settingsKeyboardLayout) {
      return Object.freeze({
        kind: "keyboard-layout",
        value: element.dataset.settingsKeyboardLayout,
      });
    }
    if (element.dataset.settingsLocalSessionSecret !== undefined) {
      return Object.freeze({ kind: "local-session-secret", value: "secret" });
    }
    if (element.dataset.settingsLocalSessionConfirm !== undefined) {
      return Object.freeze({ kind: "local-session-confirm", value: "confirm" });
    }
    if (element.dataset.settingsLocalSessionCurrent !== undefined) {
      return Object.freeze({ kind: "local-session-current", value: "current" });
    }
    if (element.dataset.settingsConnectorToggle !== undefined) {
      return Object.freeze({ kind: "connector-toggle", value: "discovery" });
    }
    if (element.dataset.settingsLocalSessionAction) {
      return Object.freeze({
        kind: "local-session-action",
        value: element.dataset.settingsLocalSessionAction,
      });
    }
    if (element.dataset.settingsNotificationDnd !== undefined) {
      return Object.freeze({ kind: "notification-dnd", value: "dnd" });
    }
    if (element.dataset.settingsNotificationSource) {
      return Object.freeze({
        kind: "notification-source",
        value: element.dataset.settingsNotificationSource,
      });
    }
    if (element.dataset.settingsPreferenceId) {
      return Object.freeze({
        kind: "preference",
        value: element.dataset.settingsPreferenceId,
        option: element.dataset.settingsPreferenceValue ?? "",
      });
    }
    return null;
  };

  const findFocusTarget = (slot, identity) => {
    if (!identity) return null;
    const candidates = Array.from(slot.querySelectorAll("button, input"));
    return candidates.find((element) => {
      const candidate = focusIdentity(element);
      return candidate
        && candidate.kind === identity.kind
        && candidate.value === identity.value
        && (candidate.ssid ?? null) === (identity.ssid ?? null)
        && (candidate.option ?? "") === (identity.option ?? "");
    }) ?? null;
  };

  const captureInteractionState = (slot) => {
    const windowBody = slot.closest(".ordax-window-body");
    const passwordInput = slot.querySelector("[data-settings-wifi-password]");
    const localSessionInputs = Array.from(
      slot.querySelectorAll(
        "[data-settings-local-session-secret], [data-settings-local-session-confirm], [data-settings-local-session-current]",
      ),
    ).filter((element) => element instanceof HTMLInputElement).map((element) => ({
      identity: focusIdentity(element),
      value: element.value,
      selectionStart: element.selectionStart,
      selectionEnd: element.selectionEnd,
    }));
    const activeElement = documentObject.activeElement;
    const activeInside = activeElement && slot.contains(activeElement);
    return {
      section: slot.dataset.settingsActiveSection ?? "",
      navigationScrollLeft: captureSectionNavigationScroll(slot),
      scrollTop: windowBody?.scrollTop ?? 0,
      scrollLeft: windowBody?.scrollLeft ?? 0,
      focus: activeInside ? focusIdentity(activeElement) : null,
      password:
        passwordInput instanceof HTMLInputElement
          ? {
              ssid: passwordInput.dataset.settingsWifiPasswordFor ?? "",
              value: passwordInput.value,
              selectionStart: passwordInput.selectionStart,
              selectionEnd: passwordInput.selectionEnd,
            }
          : null,
      localSessionInputs,
    };
  };

  const restoreInteractionState = (slot, snapshot) => {
    if (!snapshot) return;
    restoreSectionNavigationScroll(slot, snapshot.navigationScrollLeft, snapshot.section === activeSection);
    const windowBody = slot.closest(".ordax-window-body");
    if (windowBody) {
      windowBody.scrollTop = snapshot.scrollTop;
      windowBody.scrollLeft = snapshot.scrollLeft;
    }

    if (snapshot.password?.ssid) {
      const passwordInput = slot.querySelector("[data-settings-wifi-password]");
      if (
        passwordInput instanceof HTMLInputElement
        && passwordInput.dataset.settingsWifiPasswordFor === snapshot.password.ssid
      ) {
        passwordInput.value = snapshot.password.value;
        if (
          snapshot.password.selectionStart !== null
          && snapshot.password.selectionEnd !== null
        ) {
          passwordInput.setSelectionRange(
            snapshot.password.selectionStart,
            snapshot.password.selectionEnd,
          );
        }
      }
    }

    for (const inputState of snapshot.localSessionInputs ?? []) {
      const input = findFocusTarget(slot, inputState.identity);
      if (!(input instanceof HTMLInputElement) || input.disabled) continue;
      input.value = inputState.value;
      if (
        inputState.selectionStart !== null
        && inputState.selectionEnd !== null
      ) {
        input.setSelectionRange(inputState.selectionStart, inputState.selectionEnd);
      }
    }

    const focusTarget = findFocusTarget(slot, snapshot.focus);
    if (focusTarget && !focusTarget.disabled && !focusTarget.hidden
        && !focusTarget.closest?.("[hidden]")) {
      focusTarget.focus({ preventScroll: true });
    } else if (snapshot.section === activeSection) {
      restoreSectionFocusFallback(slot, snapshot.focus, focusTarget);
    }
  };

  const kit = createPageKit(documentObject);
  const note = (text, kind = "information") => markSurfaceFeedback(node(documentObject, "p", "ordax-page-note", text), kind);
  const passwordInput = (placeholderId, name, autocomplete, invalid) => {
    const input = node(documentObject, "input", "ordax-page-input");
    Object.assign(input, { type: "password", autocomplete, minLength: 6, maxLength: 128, placeholder: t(placeholderId), disabled: localSessionPending });
    input.setAttribute("aria-label", t(placeholderId));
    input.dataset[name] = "";
    if (localSessionMessageId) input.setAttribute("aria-describedby", "ordax-settings-local-session-feedback");
    if (invalid) input.setAttribute("aria-invalid", "true");
    return input;
  };
  /** Mounts a control that owns its own drawing and tells it when to stop. */
  const mount = (view, run) => {
    const place = node(documentObject, "div", "ordax-page-mount");
    view.append(place);
    const mounted = run(place);
    if (mounted) mountedControls.push(mounted);
    return place;
  };

  const renderPreferences = (view, sectionId) => {
    const rows = [];
    for (const definition of listPreferenceDefinitions()) {
      if (definition.sectionId !== sectionId) continue;
      const presentation = PREFERENCE_PRESENTATION_IDS[definition.id] ?? null;
      const title = presentation?.title ? t(presentation.title) : (definition.title ?? definition.id);
      const theme = definition.id === "appearance.theme";
      const choices = theme ? COLOR_THEME_OPTIONS : definition.options;
      if (!Array.isArray(choices) || choices.length === 0) continue;
      const current = theme ? resolveColorAppearance(preferenceSnapshot).scheme : preferenceSnapshot[definition.id];
      if (definition.id === "regional.time-zone") {
        // Hundreds of IANA zones belong in a select, not option buttons.
        // Same single source as the welcome selector; a saved alias the
        // primary list omits stays present and selected.
        const entries = choices.some((option) => option.value === current) ? choices : [...choices, { value: current, label: current }];
        const select = node(documentObject, "select", "ordax-page-input");
        select.dataset.settingsTimeZoneSelect = "";
        select.setAttribute("aria-label", title);
        for (const option of entries) {
          const element = node(documentObject, "option", "", option.label);
          element.value = option.value;
          element.selected = option.value === current;
          select.append(element);
        }
        rows.push(kit.row({ label: title, control: select, data: { settingsPreference: definition.id } }));
        continue;
      }
      const buttons = choices.map((option) => {
        const words = presentation?.options?.[option.value] ?? null;
        const selected = option.value === current;
        const button = kit.choice(words?.label ? t(words.label) : option.label, {
          selected,
          radio: theme,
          title: words?.description ? t(words.description) : "",
          data: { settingsPreferenceId: definition.id, settingsPreferenceValue: option.value },
        });
        if (theme) button.prepend(kit.preview(option.value));
        return button;
      });
      // The chosen option explains itself; the others keep theirs as a tip.
      const chosen = presentation?.options?.[current]?.description;
      const control = kit.choices(title, buttons, { radio: theme, tiles: theme });
      if (theme) {
        const group = kit.group(title, []);
        group.dataset.settingsPreference = definition.id;
        group.querySelector(".ordax-page-rows").replaceWith(control);
        view.append(group);
      } else {
        rows.push(kit.row({ label: title, detail: chosen ? t(chosen) : "", control, data: { settingsPreference: definition.id } }));
      }
    }
    if (rows.length) view.append(kit.group("", rows));
    // Current device durability is observed, never inferred from a selected value.
    const persistence = typeof preferences.getPersistenceSnapshot === "function"
      ? preferences.getPersistenceSnapshot()
      : null;
    if (["pending", "session-only"].includes(persistence)) {
      const status = note(t(`settings.preference.persistence.${persistence}`));
      status.dataset.settingsPreferencePersistence = persistence;
      view.append(status);
    }
  };

  const renderKeyboardLayout = (view) => {
    if (!keyboardLayoutPort) return;
    const rows = [];
    if (keyboardLayoutSnapshot === null) {
      rows.push(kit.row({ label: t("settings.keyboard.title"), detail: t(keyboardLayoutReadFailed ? "settings.keyboard.unavailable" : "settings.keyboard.reading") }));
    } else {
      const { configuredLayoutId, appliedLayoutId, supportedLayoutIds, restartRequired } = keyboardLayoutSnapshot;
      const buttons = KEYBOARD_LAYOUT_OPTIONS.filter((option) => supportedLayoutIds.includes(option.id)).map((option) => {
        const words = KEYBOARD_LAYOUT_PRESENTATION_IDS[option.id];
        const waiting = configuredLayoutId === option.id && appliedLayoutId !== option.id;
        return kit.choice(words?.label ? t(words.label) : option.label, {
          selected: configuredLayoutId === option.id,
          title: `${words?.description ? t(words.description) : option.description}${waiting ? ` · ${t("settings.keyboard.marker.nextStart")}` : ""}`,
          data: { settingsKeyboardLayout: option.id },
          disabled: keyboardLayoutPending,
        });
      });
      const state = kit.row({
        label: t("settings.keyboard.title"),
        detail: t(restartRequired ? "settings.keyboard.state.restartRequired" : "settings.keyboard.state.applied"),
        control: kit.choices(t("settings.keyboard.title"), buttons),
      });
      state.dataset.restartRequired = String(restartRequired);
      rows.push(state);
      // Applying now restarts the graphical session (Cage reads XKB only at
      // startup); the host endpoint + broker exist for exactly this, so the
      // owner never has to reboot the stick by hand to change layout.
      if (restartRequired && typeof keyboardLayoutPort?.apply === "function") {
        rows.push(kit.row({
          label: t("settings.keyboard.description"),
          control: kit.button(t("settings.keyboard.action.applyNow"), {
            primary: true, data: { settingsKeyboardApply: configuredLayoutId }, disabled: keyboardLayoutPending,
          }),
        }));
      }
    }
    const group = kit.group("", rows);
    group.dataset.settingsKeyboardLayoutSection = "";
    view.append(group);
    if (keyboardLayoutMessageId) view.append(note(t(keyboardLayoutMessageId)));
  };

  const renderDisplayCapability = (view) => {
    mount(view, (place) => mountDisplayOutputControls(place, {
      documentObject,
      translate: t,
      locale: localization.getLocale(),
      port: displayOutputsPort,
      mode: "native",
      actionTimeoutMs: settingsActionTimeoutMs,
    }));
    if (typeof displayOutputsPort?.layout !== "function") return;
    const layoutStatus = node(documentObject, "p", "ordax-page-note");
    layoutStatus.setAttribute("role", "status");
    layoutStatus.setAttribute("aria-live", "polite");
    const buttons = ["extend", "mirror"].map((mode) => {
      const button = kit.button(t(`settings.display.layout.${mode}`), { data: { displayLayout: mode } });
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          await runSettingsActionWithDeadline(() => displayOutputsPort.layout(mode), settingsActionTimeoutMs);
          layoutStatus.textContent = t(mode === "extend" ? "settings.display.layout.extended" : "settings.display.layout.mirrored");
        } catch {
          layoutStatus.textContent = t("settings.display.layout.failed");
        } finally { button.disabled = false; }
      });
      return button;
    });
    const actions = node(documentObject, "div", "ordax-page-actions");
    actions.append(...buttons);
    view.append(kit.group("", [kit.row({ label: t("settings.page.secondScreen"), control: actions })]), layoutStatus);
  };

  // Contrast and motion are preferences above; here only what they do not have.
  const renderAccessibilityCapability = (view) => mount(view, (place) => mountAccessibilityControls(place, { documentObject, translate: t, parts: ["zoom"] }));

  const renderCaptivePortal = (view) => {
    if (typeof ownerPorts?.captivePortal !== "function") return;
    const place = node(documentObject, "div", "ordax-page-mount");
    view.append(place);
    const ordinal = ++captiveOrdinal;
    ownerPorts.captivePortal().then((probe) => {
      if (destroyed || ordinal !== captiveOrdinal) return;
      const banner = captivePortalBanner(documentObject, probe, {
        translate: t,
        onOpenPortal: (url) => { try { documentObject.defaultView?.open?.(url, "_blank", "noopener"); } catch { /* fail-soft */ } },
      });
      if (banner) place.replaceChildren(banner);
    }).catch(() => { /* offline/unknown: no banner */ });
  };

  const renderBluetooth = (view) => mount(view, (place) => mountBluetoothControls(place, {
    documentObject, translate: t, port: ownerPorts?.bluetooth ?? null,
  }));

  // Owner host ports, each on the page where the person looks for it.
  const renderOwnerSystem = (view, group, cards) => mount(view, (place) => mountOwnerSystemControls(place, {
    documentObject, translate: t, ports: ownerPorts ?? null, group, cards, heading: "", activation: activationPort,
    getTimeZone: () => resolveRegionalTimeZone(preferenceSnapshot),
  }));

  const renderAudioCapability = (view) => mount(view, (place) => mountAudioOutputControls(place, {
    documentObject,
    translate: t,
    formatPercent: (value) => formatting.formatPercent(value / 100, { maximumFractionDigits: 0 }),
    port: audioOutputsPort,
    mode: "native",
    actionTimeoutMs: settingsActionTimeoutMs,
  }));

  const renderConnector = (view) => {
    // Loading, read failure and a resolved unavailable snapshot are three
    // different states; never present the first two as "unavailable here".
    // A failed re-read keeps the last snapshot for the toggle below, so an
    // enabled discovery is never stranded, but the status names the failure.
    const available = connectorSnapshot?.available === true;
    const status = connectorReadFailed ? "settings.connector.readFailed"
      : available ? connectorSnapshot.enabled ? "settings.connector.enabled" : "settings.connector.disabled"
        : connectorSnapshot === null && connectorPort ? "settings.connector.reading"
          : "settings.connector.unavailable";
    const needsLogin = available && !connectorSnapshot.accountAuthenticated && !connectorSnapshot.canEnableWithoutLogin && !connectorSnapshot.enabled;
    const row = kit.row({
      label: t("settings.connector.title"),
      detail: needsLogin ? t("settings.connector.loginRequired") : t(status),
      control: kit.button(connectorPending ? t("settings.connector.pending")
        : t(connectorSnapshot?.enabled ? "settings.connector.disable" : "settings.connector.enable"), {
        data: { settingsConnectorToggle: "" }, disabled: connectorPending || !available || needsLogin, title: t("settings.connector.note"),
      }),
      data: { settingsConnectorState: status },
    });
    const rows = [row];
    if (connectorReadFailed || (available && connectorSnapshot.enabled)) {
      rows.push(kit.row({
        label: connectorReadFailed ? t("settings.connector.readFailed") : t("settings.connector.presence." + connectorSnapshot.presenceState),
        control: kit.button(t("settings.connector.refresh"), { data: { settingsConnectorRefresh: "" }, disabled: connectorPending }),
      }));
    }
    const group = kit.group(t("settings.page.assistants"), rows);
    group.dataset.settingsConnector = "";
    view.append(group);
    if (connectorError) view.append(note(t("settings.connector.error"), "attention"));
  };

  const renderSecurity = (view) => {
    if (!localSessionPort || !localSessionSnapshot) {
      view.append(kit.status({ state: "attention", title: t("settings.security.title"), detail: t("settings.security.unavailable") }));
      return;
    }
    const configured = localSessionSnapshot.credentialConfigured;
    const action = (name, id, primary = false) => kit.button(t(id), {
      primary, data: { settingsLocalSessionAction: name }, disabled: localSessionPending,
    });
    const feedback = [];
    if (localSessionMessageId) {
      const message = note(t(localSessionMessageId));
      message.id = "ordax-settings-local-session-feedback";
      feedback.push(message);
    }
    view.append(kit.status({
      state: configured ? "ok" : "attention",
      title: t(configured ? "settings.page.lock.on" : "settings.page.lock.off"),
      detail: t("settings.security.description"),
      notes: feedback,
      action: configured ? action("lock", "settings.security.action.lock", true) : null,
    }));
    const form = node(documentObject, "div", "ordax-page-form");
    if (configured) {
      const wrong = ["settings.security.message.currentRequired", "settings.security.message.incorrect"].includes(localSessionMessageId);
      form.append(passwordInput("settings.security.placeholder.current", "settingsLocalSessionCurrent", "current-password", wrong),
        action("remove", "settings.security.action.remove"));
    } else {
      const wrong = localSessionMessageId === "settings.security.message.validation";
      form.append(
        passwordInput("settings.security.placeholder.new", "settingsLocalSessionSecret", "new-password", wrong),
        passwordInput("settings.security.placeholder.confirm", "settingsLocalSessionConfirm", "new-password", wrong),
        action("configure", localSessionPending ? "settings.security.action.saving" : "settings.security.action.configure", true),
      );
    }
    const group = kit.group(t(configured ? "settings.page.lock.remove" : "settings.page.lock.create"), [form]);
    group.dataset.settingsSecurity = "";
    view.append(group);
  };

  const renderNotifications = (view) => {
    if (!notificationPort || !notificationSnapshot) {
      view.append(note(t("settings.notifications.unavailable"), "attention"));
      return;
    }
    const quiet = notificationSnapshot.doNotDisturb;
    const dnd = kit.group("", [kit.row({
      label: t("settings.notifications.dnd.title"),
      detail: t(quiet ? "settings.notifications.dnd.activeDetail" : "settings.notifications.dnd.inactiveDetail"),
      control: kit.toggle({ on: quiet, name: t("settings.notifications.dnd.title"), label: t(quiet ? "notifications.dnd.disable" : "notifications.dnd.enable"), data: { settingsNotificationDnd: "" } }),
    })]);
    dnd.dataset.settingsNotifications = "";
    const sources = kit.group(t("settings.notifications.sources.title"), listNotificationSources().map((source) => {
      const enabled = !notificationSnapshot.disabledSources.includes(source.id);
      const name = notificationSourceLabel(source.id, t);
      return kit.row({
        label: name,
        detail: notificationSourceDescription(source.id, t),
        data: { enabled: String(enabled) },
        control: kit.toggle({
          on: enabled, name, data: { settingsNotificationSource: source.id },
          label: t(enabled ? "settings.notifications.source.disable" : "settings.notifications.source.enable", { source: name }),
        }),
      });
    }), { className: "ordax-page-scroll" });
    const saved = node(documentObject, "div", "");
    view.append(dnd);
    const main = kit.columns(sources, saved);
    main.classList.add("ordax-page-fill");
    view.append(main);
    renderOwnerSystem(saved, "notifications", null);
    if (notificationSnapshot.policyPersistence !== "device") view.append(note(t("settings.notifications.persistence.session")));
  };

  const networkButton = (action, messageId, primary = false, data = {}) => kit.button(t(messageId), {
    primary, data: { settingsNetworkAction: action, ...data },
    disabled: networkManagementPending || (networkManagementReadFailed && action !== "scan"),
  });

  /** The networks around; the chosen one asks for its password right there. */
  const renderWifi = () => {
    const snapshot = networkManagementSnapshot;
    const rows = [];
    if (snapshot === null) {
      rows.push(kit.row({ label: t(networkManagementReadFailed ? "settings.network.management.unavailable" : "settings.network.management.reading") }));
    } else if (snapshot.networks.length === 0) {
      // No adapter is a live, re-probable state (hotplug), not an
      // empty scan: say so, and Scan above re-checks on demand.
      rows.push(kit.row({ label: t(snapshot.wifiInterface === null ? "network.management.error.noInterface" : "network.quick.empty") }));
    } else {
      for (const entry of snapshot.networks) {
        const chosen = selectedNetworkSsid === entry.ssid;
        const state = t(entry.connected ? "network.quick.state.connected" : entry.saved ? "network.quick.state.saved" : "network.quick.state.available");
        const button = node(documentObject, "button", "ordax-page-row ordax-page-network");
        button.type = "button";
        button.dataset.settingsWifiSsid = entry.ssid;
        button.dataset.selected = String(chosen);
        button.dataset.connected = String(entry.connected);
        button.disabled = networkManagementPending || networkManagementReadFailed;
        button.setAttribute("aria-pressed", String(chosen));
        button.setAttribute("aria-label", `${entry.ssid} · ${t("settings.network.wifi.detail", { state, signal: entry.signalDbm })}`);
        button.append(kit.bars(entry.signalDbm), node(documentObject, "strong", "", entry.ssid), node(documentObject, "span", "ordax-page-row-value", state));
        button.title = entry.ssid;
        rows.push(button);
        if (!chosen || entry.connected || entry.saved) continue;
        const form = node(documentObject, "div", "ordax-page-form ordax-settings-wifi-connect");
        const input = node(documentObject, "input", "ordax-page-input");
        const label = t("network.quick.passwordLabel", { ssid: entry.ssid });
        Object.assign(input, { type: "password", autocomplete: "off", spellcheck: false, placeholder: label, disabled: button.disabled });
        input.dataset.settingsWifiPassword = "";
        input.dataset.settingsWifiPasswordFor = entry.ssid;
        input.setAttribute("aria-label", label);
        if (networkManagementMessageId) {
          input.setAttribute("aria-describedby", "ordax-settings-network-feedback");
          if (networkManagementMessageId === "network.quick.passwordRequired") input.setAttribute("aria-invalid", "true");
        }
        form.append(input, networkButton("connect", networkManagementPending ? "network.management.connect.pending" : "network.quick.action.connect",
          true, { settingsWifiSsid: entry.ssid }));
        rows.push(form);
      }
    }
    const group = kit.group("Wi-Fi", rows, {
      className: "ordax-page-scroll",
      action: networkButton("scan", networkManagementPending ? "network.quick.action.wait" : "network.quick.action.scan"),
    });
    group.dataset.settingsWifi = "";
    return group;
  };

  /** The network in use: what to do with it, and the wires and radios behind it. */
  const renderConnection = () => {
    const rows = [];
    const snapshot = networkManagementSnapshot;
    const saved = snapshot?.savedSsid;
    if (snapshot?.currentSsid || saved) {
      const actions = node(documentObject, "div", "ordax-page-actions");
      let detail = "";
      if (saved && networkForgetConfirmationSsid === saved) {
        // Forgetting erases the saved credential: name the target and let
        // cancel own initial focus so Enter never confirms by accident.
        detail = t("settings.network.forget.prompt", { ssid: saved });
        actions.append(networkButton("forget-confirm", "settings.network.forget.confirm"), networkButton("forget-cancel", "settings.network.forget.cancel"));
      } else {
        actions.append(snapshot.currentSsid ? networkButton("disconnect", "network.quick.action.disconnect") : networkButton("reconnect", "network.quick.action.reconnect"));
        if (saved) actions.append(networkButton("forget", "settings.network.action.forget"));
      }
      rows.push(kit.row({ label: snapshot.currentSsid ?? saved, detail, control: actions }));
    }
    if (networkPort && networkSnapshot === null) {
      rows.push(kit.row({ label: t(networkReadFailed ? "settings.network.interfaces.unavailable" : "settings.network.interfaces.reading") }));
    } else if (networkSnapshot) {
      for (const entry of networkSnapshot.interfaces) {
        const kind = ["wifi", "ethernet"].includes(entry.kind) ? entry.kind : "other";
        rows.push(kit.row({
          label: t(`network.kind.${kind}`),
          detail: entry.name,
          value: t(NETWORK_INTERFACE_STATE_MESSAGE_IDS[entry.state] ?? NETWORK_INTERFACE_STATE_MESSAGE_IDS.unknown),
          data: { state: entry.state === "connected" ? "here" : entry.state },
        }));
      }
      if (networkSnapshot.interfaces.length === 0) rows.push(kit.row({ label: t("settings.network.interfaces.empty") }));
    }
    return kit.group(t("settings.page.connection"), rows);
  };

  const renderNetwork = (view) => {
    const zone = () => resolveRegionalTimeZone(preferenceSnapshot);
    const late = (at) => formatReceivedAt(at, localization.getLocale(), zone()) ?? t("network.time.unknown");
    const notes = [];
    if (networkManagementMessageId) {
      const message = note(t(networkManagementMessageId));
      message.id = "ordax-settings-network-feedback";
      notes.push(message);
    }
    if (networkManagementReadFailed && networkManagementSnapshot) notes.push(note(t("settings.network.management.stale", { time: late(networkManagementLastSuccessAt) })));
    if (networkReadFailed && networkSnapshot) notes.push(note(t("settings.network.interfaces.stale", { time: late(networkLastSuccessAt) })));
    const online = hostSnapshot.connectivity === "online";
    const ssid = networkManagementSnapshot?.currentSsid;
    view.append(kit.status({
      state: networkManagementPending ? "working" : online ? "ok" : "attention",
      title: online && ssid ? t("settings.network.wifi.connectedTo", { ssid })
        : t(NETWORK_CONNECTIVITY_MESSAGE_IDS[hostSnapshot.connectivity] ?? NETWORK_CONNECTIVITY_MESSAGE_IDS.unknown),
      detail: t(networkManagementPort ? "settings.network.description.management" : "settings.network.description.observation"),
      notes,
    }));
    renderCaptivePortal(view);
    const main = networkManagementPort ? kit.columns(renderWifi(), renderConnection()) : renderConnection();
    main.classList.add("ordax-page-fill");
    main.dataset.settingsNetwork = "";
    view.append(main);
    const advanced = node(documentObject, "div", "");
    renderOwnerSystem(advanced, "network", null);
    view.append(kit.details(t("settings.page.advanced"), [advanced]));
  };

  const renderIntelligence = (view) => {
    const state = localAiSnapshot?.state ?? "unavailable";
    const active = ["ready", "busy"].includes(state) && localAiSnapshot?.modelId && localAiSnapshot?.engineId;
    const pinned = BUNDLED_LOCAL_AI_MODEL_CANDIDATE;
    const status = kit.status({
      state: active ? "ok" : "attention",
      title: t("settings.intelligence.state." + state),
      detail: t("settings.intelligence.description"),
      action: kit.button(t("settings.intelligence.openStoreModels"), {
        data: { settingsOpenModelStore: "true" }, disabled: activationPort === null,
      }),
    });
    status.dataset.settingsLocalAiState = state;
    const group = kit.group(t("settings.intelligence.title"), [
      // Candidate metadata is a signed-release *source pin*, not active proof.
      kit.row({ label: t("settings.page.model.included"), detail: pinned.engine, value: pinned.id }),
      kit.row({
        label: t("settings.page.model.running"),
        detail: active ? localAiSnapshot.engineId : t("settings.intelligence.notActive"),
        value: active ? localAiSnapshot.modelId : "—",
      }),
    ]);
    group.dataset.settingsIntelligence = "";
    view.append(status, group);
  };

  const paint = (slot) => {
    const interaction = captureInteractionState(slot);
    releaseDeviceControls();
    slot.replaceChildren();
    slot.dataset.ordaxSettingsOverviewView = "";
    slot.dataset.settingsActiveSection = activeSection;
    const { page, content: view } = createSectionPage(documentObject, {
      name: "settings",
      navigationLabel: t("settings.navigation.aria"),
      dataKey: "settingsSection",
      items: SETTINGS_SECTIONS.map(({ id, messageId }) => ({ id, label: t(messageId), active: activeSection === id })),
      title: t(`settings.section.${activeSection}`),
    });
    if (["appearance", "display", "accessibility", "regional"].includes(activeSection)) {
      renderPreferences(view, activeSection);
      if (activeSection === "display") {
        renderDisplayCapability(view);
        renderOwnerSystem(view, "system", ["brightness"]);
      }
      if (activeSection === "accessibility") renderAccessibilityCapability(view);
      if (activeSection === "regional") renderKeyboardLayout(view);
    } else if (activeSection === "network") {
      renderNetwork(view);
    } else if (activeSection === "devices") {
      renderBluetooth(view);
      renderOwnerSystem(view, "system", ["devices"]);
      const advanced = node(documentObject, "div", "");
      renderOwnerSystem(advanced, "system", ["installer"]);
      view.append(kit.details(t("settings.page.advanced"), [advanced]));
    } else if (activeSection === "audio") {
      renderAudioCapability(view);
    } else if (activeSection === "intelligence") {
      renderIntelligence(view);
    } else if (activeSection === "security") {
      renderSecurity(view);
      renderConnector(view);
      renderOwnerSystem(view, "system", ["local-accounts"]);
      const advanced = node(documentObject, "div", "");
      renderOwnerSystem(advanced, "system", ["secure-boot", "power-capabilities"]);
      view.append(kit.details(t("settings.page.advanced"), [advanced]));
    } else if (activeSection === "backup") {
      renderOwnerSystem(view, "system", ["backup", "routines", "disk", "local-apps"]);
    } else if (activeSection === "notifications") {
      renderNotifications(view);
    }
    slot.append(page);
    restoreInteractionState(slot, interaction);
  };

  // Report only a changed, actionable mount reason while Settings is active.
  // A missing slot never authorizes a fake preference view or extra polling.
  let lastMountFailure = null;
  const reportMountFailure = (reason) => {
    if (lifecycle.getActiveAppId() !== "settings" || lastMountFailure === reason) return;
    lastMountFailure = reason;
    console.error("OrdaX Settings controller failed to mount: " + reason);
  };
  const renderView = (force = false) => {
    if (destroyed) return;
    const slot = findSlot();
    if (!slot) {
      reportMountFailure("extension-slot-missing");
      releaseDeviceControls();
      mountedSlot = null;
      paintPending = false;
      return;
    }
    const windowNode = slot.closest(SETTINGS_WINDOW_SELECTOR);
    // Inactive windows retain their controls without background DOM rebuilds.
    // The existing Surface render callback flushes deferred state on focus.
    if (!windowNode || windowNode.hidden || windowNode.dataset.active !== "true") {
      reportMountFailure("window-not-active");
      paintPending = paintPending || force || slot !== mountedSlot;
      return;
    }
    if (!force && !paintPending && slot === mountedSlot) return;
    mountedSlot = slot;
    paintPending = false;
    try {
      paint(slot);
      lastMountFailure = null;
    } catch (error) {
      reportMountFailure("paint-exception:" + (error?.name ?? "Error"));
      throw error;
    }
  };

  const replaceView = () => renderView(true);

  const refreshConnector = async () => {
    if (destroyed || !connectorPort || connectorPending) return;
    const ordinal = ++connectorOrdinal;
    try {
      const value = validateProductConnectorSnapshot(await runSettingsActionWithDeadline(
        () => connectorPort.status(),
        settingsActionTimeoutMs,
      ));
      if (destroyed || connectorOrdinal !== ordinal) return;
      connectorSnapshot = value;
      connectorReadFailed = false;
    } catch {
      if (destroyed || connectorOrdinal !== ordinal) return;
      // Keep the last known snapshot: a failed re-read must not strand
      // an enabled discovery with the stop control disabled.
      connectorReadFailed = true;
    }
    if (activeSection === "security") replaceView();
  };

  const configureConnector = async () => {
    if (!connectorPort || !connectorSnapshot?.available || connectorPending || destroyed) return;
    if (!connectorSnapshot.accountAuthenticated && !connectorSnapshot.canEnableWithoutLogin && !connectorSnapshot.enabled) return;
    const requested = !connectorSnapshot.enabled;
    // Configuring supersedes any in-flight status read; its stale result
    // must not overwrite the configured snapshot.
    const ordinal = ++connectorOrdinal;
    connectorPending = true;
    connectorError = false;
    replaceView();
    try {
      const nextSnapshot = validateProductConnectorActionResult(
        await runSettingsActionWithDeadline(
          () => connectorPort.configure(requested),
          settingsActionTimeoutMs,
        ),
        requested,
      );
      if (destroyed || ordinal !== connectorOrdinal) return;
      connectorSnapshot = nextSnapshot;
      connectorReadFailed = false;
    } catch {
      if (destroyed || ordinal !== connectorOrdinal) return;
      connectorError = true;
    } finally {
      if (ordinal === connectorOrdinal) {
        connectorPending = false;
        if (!destroyed) replaceView();
      }
    }
  };

  const refreshKeyboardLayout = async () => {
    if (!keyboardLayoutPort || destroyed || keyboardLayoutPending) return;
    const ordinal = ++keyboardLayoutOrdinal;
    try {
      const nextSnapshot = validateKeyboardLayoutSnapshot(
        await runSettingsActionWithDeadline(
          () => keyboardLayoutPort.read(),
          settingsActionTimeoutMs,
        ),
      );
      if (destroyed || ordinal !== keyboardLayoutOrdinal) return;
      const changed =
        keyboardLayoutReadFailed
        || JSON.stringify(nextSnapshot) !== JSON.stringify(keyboardLayoutSnapshot);
      keyboardLayoutSnapshot = nextSnapshot;
      keyboardLayoutReadFailed = false;
      if (changed && activeSection === "regional") replaceView();
    } catch {
      if (destroyed || ordinal !== keyboardLayoutOrdinal) return;
      const changed = !keyboardLayoutReadFailed;
      keyboardLayoutReadFailed = true;
      if (changed && activeSection === "regional") replaceView();
    }
  };

  const refreshVisibleKeyboardLayout = () => {
    const windowNode = findSlot()?.closest(SETTINGS_WINDOW_SELECTOR);
    // Keyboard preferences are not a global boot requirement. The native
    // adapter already proved its capability; fetch its live state on each
    // arrival at the visible regional section, like the display/audio
    // owners read on mount. A transient first-read failure or a layout
    // changed outside this mount must not stay stale for the session.
    const visible = !destroyed && keyboardLayoutPort !== null
      && activeSection === "regional" && windowNode && !windowNode.hidden
      && windowNode.dataset.active === "true";
    const arrived = visible && !keyboardLayoutWasVisible;
    keyboardLayoutWasVisible = visible;
    if (arrived) void refreshKeyboardLayout();
  };

  const configureKeyboardLayout = async (layoutId) => {
    if (!keyboardLayoutPort || keyboardLayoutPending || destroyed) return;
    const ordinal = ++keyboardLayoutOrdinal;
    keyboardLayoutPending = true;
    keyboardLayoutMessageId = "settings.keyboard.message.saving";
    replaceView();
    try {
      keyboardLayoutSnapshot = validateKeyboardLayoutSnapshot(
        await runSettingsActionWithDeadline(
          () => keyboardLayoutPort.configure(layoutId),
          settingsActionTimeoutMs,
        ),
      );
      if (destroyed || ordinal !== keyboardLayoutOrdinal) return;
      keyboardLayoutReadFailed = false;
      keyboardLayoutMessageId = keyboardLayoutSnapshot.restartRequired
        ? "settings.keyboard.message.savedRestart"
        : "settings.keyboard.message.savedActive";
    } catch {
      if (destroyed || ordinal !== keyboardLayoutOrdinal) return;
      keyboardLayoutMessageId = "settings.keyboard.message.saveFailed";
    } finally {
      if (!destroyed && ordinal === keyboardLayoutOrdinal) {
        keyboardLayoutPending = false;
        replaceView();
      }
    }
  };

  const applyKeyboardLayout = async (layoutId) => {
    if (!keyboardLayoutPort || typeof keyboardLayoutPort.apply !== "function"
      || keyboardLayoutPending || destroyed) return;
    const ordinal = ++keyboardLayoutOrdinal;
    keyboardLayoutPending = true;
    keyboardLayoutMessageId = "settings.keyboard.message.applying";
    replaceView();
    try {
      keyboardLayoutSnapshot = validateKeyboardLayoutSnapshot(
        await runSettingsActionWithDeadline(
          () => keyboardLayoutPort.apply(layoutId),
          settingsActionTimeoutMs,
        ),
      );
      if (destroyed || ordinal !== keyboardLayoutOrdinal) return;
      keyboardLayoutReadFailed = false;
      // restartRequired in the reply means the session restart is queued;
      // this Surface is about to be replaced by one with the new layout.
      keyboardLayoutMessageId = keyboardLayoutSnapshot.restartRequired
        ? "settings.keyboard.message.applying"
        : "settings.keyboard.message.savedActive";
    } catch {
      if (destroyed || ordinal !== keyboardLayoutOrdinal) return;
      keyboardLayoutMessageId = "settings.keyboard.message.applyFailed";
    } finally {
      if (!destroyed && ordinal === keyboardLayoutOrdinal) {
        keyboardLayoutPending = false;
        replaceView();
      }
    }
  };

  const refreshNetwork = async () => {
    if (!networkPort || destroyed || networkReadInFlight) return;
    networkReadInFlight = true;
    const ordinal = ++networkReadOrdinal;
    let changed = false;
    try {
      const nextSnapshot = validateNetworkStatusSnapshot(
        await runSettingsActionWithDeadline(() => networkPort.read(), settingsActionTimeoutMs),
      );
      if (destroyed || ordinal !== networkReadOrdinal) return;
      changed =
        networkReadFailed ||
        JSON.stringify(nextSnapshot) !== JSON.stringify(networkSnapshot);
      networkSnapshot = nextSnapshot;
      networkReadFailed = false;
      networkLastSuccessAt = Date.now();
    } catch {
      if (destroyed || ordinal !== networkReadOrdinal) return;
      changed = !networkReadFailed;
      networkReadFailed = true;
    } finally {
      networkReadInFlight = false;
    }
    if (changed && !destroyed && ordinal === networkReadOrdinal && activeSection === "network") replaceView();
  };

  const refreshNetworkManagement = async () => {
    if (!networkManagementPort || destroyed || networkManagementPending || networkManagementReadInFlight) return;
    networkManagementReadInFlight = true;
    const ordinal = ++networkManagementReadOrdinal;
    let changed = false;
    try {
      const nextSnapshot = validateNetworkManagementSnapshot(
        await runSettingsActionWithDeadline(
          () => networkManagementPort.status(),
          settingsActionTimeoutMs,
        ),
      );
      if (destroyed || ordinal !== networkManagementReadOrdinal) return;
      changed =
        networkManagementReadFailed
        || JSON.stringify(nextSnapshot) !== JSON.stringify(networkManagementSnapshot);
      networkManagementSnapshot = nextSnapshot;
      networkManagementReadFailed = false;
      networkManagementLastSuccessAt = Date.now();
      if (networkConnecting) {
        const done = networkConnecting.action === "reconnect"
          ? Boolean(nextSnapshot.currentSsid)
          : nextSnapshot.currentSsid === networkConnecting.ssid;
        if (done) {
          networkManagementMessageId = networkManagementActionMessageId(networkConnecting.action, 1);
          networkConnecting = null;
          selectedNetworkSsid = null;
          changed = true;
          void refreshNetwork();
        } else if (isNetworkConnectTerminalFailure(nextSnapshot.linkState?.state)) {
          networkManagementMessageId = networkManagementFailureMessageId(
            networkConnecting.action,
            { status: 503, networkReason: nextSnapshot.linkState.state });
          networkConnecting = null;
          changed = true;
        } else if (isNetworkConnectTimedOut(networkConnecting)) {
          networkManagementMessageId = networkManagementFailureMessageId(networkConnecting.action, {
            status: 503, networkReason: "network-broker-timeout",
          });
          networkConnecting = null;
          changed = true;
        }
      }
      if (
        selectedNetworkSsid !== null
        && !nextSnapshot.networks.some((entry) => entry.ssid === selectedNetworkSsid)
      ) {
        selectedNetworkSsid = null;
        changed = true;
      }
    } catch {
      if (destroyed || ordinal !== networkManagementReadOrdinal) return;
      if (isNetworkConnectTimedOut(networkConnecting)) {
        networkManagementMessageId = networkManagementFailureMessageId(
          networkConnecting.action,
          { status: 503, networkReason: "network-broker-timeout" });
        networkConnecting = null;
        changed = true;
      }
      changed = changed || !networkManagementReadFailed;
      networkManagementReadFailed = true;
    } finally {
      networkManagementReadInFlight = false;
    }
    if (changed && !destroyed && ordinal === networkManagementReadOrdinal && activeSection === "network") replaceView();
  };

  // A network poll exists only while Settings/Network is the visible focused
  // window. Stopping it on section changes avoids idle wakeups in other apps.
  const networkWindowIsActive = () => {
    const windowNode = findSlot()?.closest(SETTINGS_WINDOW_SELECTOR);
    return !destroyed && activeSection === "network" && windowNode
      && !windowNode.hidden && windowNode.dataset.active === "true"
      && documentObject.visibilityState !== "hidden";
  };
  const refreshActiveNetwork = () => {
    if (!networkWindowIsActive()) return;
    if (networkPort) void refreshNetwork();
    if (networkManagementPort) void refreshNetworkManagement();
  };
  const syncNetworkPoll = () => {
    const shouldPoll = Boolean(networkPort || networkManagementPort)
      && Boolean(networkWindowIsActive());
    if (shouldPoll && networkPoll === null) {
      networkPoll = setInterval(refreshActiveNetwork, 5000);
      refreshActiveNetwork();
    } else if (!shouldPoll && networkPoll !== null) {
      clearInterval(networkPoll);
      networkPoll = null;
    }
  };

  const runNetworkAction = async (action, { ssid = null, password = null } = {}) => {
    if (!networkManagementPort || networkManagementPending || destroyed) return;
    const ordinal = ++networkActionOrdinal;
    networkManagementReadOrdinal += 1;
    networkManagementPending = true;
    networkManagementMessageId = networkManagementActionMessageId(action, 0);
    replaceView();

    try {
      const nextSnapshot = validateNetworkManagementSnapshot(
        await runSettingsActionWithDeadline(
          () => runNetworkManagementAction(
            networkManagementPort,
            action,
            action === "connect" ? { ssid, password } : null,
          ),
          settingsActionTimeoutMs,
        ),
      );
      if (destroyed || ordinal !== networkActionOrdinal) return;
      networkManagementSnapshot = nextSnapshot;
      networkManagementReadFailed = false;
      networkManagementLastSuccessAt = Date.now();
      if (action === "connect" || action === "reconnect") {
        // Host answers "connecting" at once; completion arrives via the
        // 5s status poll, like the quick panel. Not success yet.
        const already = action === "reconnect"
          ? Boolean(nextSnapshot.currentSsid)
          : nextSnapshot.currentSsid === ssid;
        if (already) {
          networkManagementMessageId = networkManagementActionMessageId(action, 1);
          selectedNetworkSsid = null;
        } else {
          networkConnecting = { action, ssid, since: Date.now() };
          networkManagementMessageId = networkManagementActionMessageId(action, 0);
        }
      } else {
        networkManagementMessageId = networkManagementActionMessageId(action, 1);
        if (action === "forget") selectedNetworkSsid = null;
      }
      void refreshNetwork();
    } catch (error) {
      if (destroyed || ordinal !== networkActionOrdinal) return;
      networkManagementMessageId = networkManagementFailureMessageId(action, error);
    } finally {
      if (!destroyed && ordinal === networkActionOrdinal) {
        networkManagementPending = false;
        replaceView();
      }
    }
  };

  const onClick = (event) => {
    const connectorRefresh = event.target.closest("[data-settings-connector-refresh]");
    if (connectorRefresh && root.contains(connectorRefresh)) {
      void refreshConnector();
      return;
    }
    const connectorToggle = event.target.closest("[data-settings-connector-toggle]");
    if (connectorToggle && root.contains(connectorToggle)) {
      void configureConnector();
      return;
    }
    const openModels = event.target.closest("[data-settings-open-model-store]");
    if (openModels && root.contains(openModels) && activeSection === "intelligence"
      && activationPort !== null) {
      activationPort.publish({ appId: "store", target: "models" });
      return;
    }
    const displayExamplesButton = event.target.closest("[data-settings-display-examples]");
    if (displayExamplesButton && root.contains(displayExamplesButton)) {
      settingsExamples ??= mountSettingsJourneys(root, {
        getLocale: localization.getLocale,
      });
      settingsExamples.open("display");
      return;
    }
    const sectionButton = event.target.closest("[data-settings-section]");
    if (
      sectionButton
      && root.contains(sectionButton)
      && validSettingsSection(sectionButton.dataset.settingsSection)
    ) {
      const nextSection = sectionButton.dataset.settingsSection;
      if (nextSection === "security") void refreshConnector();
      selectedNetworkSsid = null;
      networkManagementMessageId = null;
      if (activationPort) {
        activationPort.publish({ appId: "settings", target: nextSection });
      } else {
        activeSection = nextSection;
        replaceView();
        syncNetworkPoll();
        refreshVisibleKeyboardLayout();
      }
      return;
    }

    const localSessionButton = event.target.closest("[data-settings-local-session-action]");
    if (
      localSessionButton
      && root.contains(localSessionButton)
      && localSessionPort
      && localSessionSnapshot
      && !localSessionPending
    ) {
      const action = localSessionButton.dataset.settingsLocalSessionAction;
      if (action === "lock") {
        // Lock shares the pending/ordinal owner with configure/remove: a
        // late lock failure must not overwrite a newer operation's feedback.
        const ordinal = ++localSessionOrdinal;
        localSessionPending = true;
        localSessionMessageId = null;
        replaceView();
        void runSettingsActionWithDeadline(
          () => localSessionPort.lock(),
          settingsActionTimeoutMs,
        ).catch(() => {
          if (!destroyed && ordinal === localSessionOrdinal) {
            localSessionMessageId = "settings.security.message.lockFailed";
          }
        }).finally(() => {
          if (ordinal === localSessionOrdinal) {
            localSessionPending = false;
            if (!destroyed) replaceView();
          }
        });
        return;
      }

      let secret = "";
      if (action === "configure") {
        const input = root.querySelector("[data-settings-local-session-secret]");
        const confirm = root.querySelector("[data-settings-local-session-confirm]");
        if (!(input instanceof HTMLInputElement) || !(confirm instanceof HTMLInputElement)) return;
        secret = input.value;
        const confirmation = confirm.value;
        input.value = "";
        confirm.value = "";
        // Contract rule (6-128 chars, never only whitespace), not a
        // weaker local copy: whitespace-only must fail here, not at host.
        let invalidSecret = false;
        try { validateLocalSessionSecret(secret); } catch { invalidSecret = true; }
        if (invalidSecret || secret !== confirmation) {
          secret = "";
          localSessionMessageId = "settings.security.message.validation";
          replaceView();
          return;
        }
      } else if (action === "remove") {
        const input = root.querySelector("[data-settings-local-session-current]");
        if (!(input instanceof HTMLInputElement)) return;
        secret = input.value;
        input.value = "";
        let invalidCurrent = false;
        try { validateLocalSessionSecret(secret); } catch { invalidCurrent = true; }
        if (invalidCurrent) {
          secret = "";
          localSessionMessageId = "settings.security.message.currentRequired";
          replaceView();
          return;
        }
      } else {
        return;
      }

      const ordinal = ++localSessionOrdinal;
      localSessionPending = true;
      localSessionMessageId = action === "configure"
        ? "settings.security.message.creating"
        : "settings.security.message.removing";
      replaceView();
      const operationSecret = secret;
      secret = "";
      void runSettingsActionWithDeadline(
        () => (action === "configure"
          ? localSessionPort.configureCredential(operationSecret)
          : localSessionPort.removeCredential(operationSecret)),
        settingsActionTimeoutMs,
      ).then(() => {
        if (destroyed || ordinal !== localSessionOrdinal) return;
        localSessionMessageId = action === "configure"
          ? "settings.security.message.configured"
          : "settings.security.message.removed";
      }).catch((error) => {
        if (destroyed || ordinal !== localSessionOrdinal) return;
        localSessionMessageId = error?.status === 401
          ? "settings.security.message.incorrect"
          : "settings.security.message.changeFailed";
      }).finally(() => {
        if (ordinal === localSessionOrdinal) {
          localSessionPending = false;
          if (!destroyed) replaceView();
        }
      });
      return;
    }

    const dndButton = event.target.closest("[data-settings-notification-dnd]");
    if (dndButton && root.contains(dndButton) && notificationPort && notificationSnapshot) {
      notificationPort.setDoNotDisturb(!notificationSnapshot.doNotDisturb);
      return;
    }

    const notificationSourceButton = event.target.closest("[data-settings-notification-source]");
    if (
      notificationSourceButton
      && root.contains(notificationSourceButton)
      && notificationPort
      && notificationSnapshot
    ) {
      const sourceId = notificationSourceButton.dataset.settingsNotificationSource;
      const enabled = !notificationSnapshot.disabledSources.includes(sourceId);
      notificationPort.setSourceEnabled(sourceId, !enabled);
      return;
    }

    const keyboardLayoutButton = event.target.closest("[data-settings-keyboard-layout]");
    if (keyboardLayoutButton && root.contains(keyboardLayoutButton)) {
      void configureKeyboardLayout(keyboardLayoutButton.dataset.settingsKeyboardLayout);
      return;
    }

    const keyboardApplyButton = event.target.closest("[data-settings-keyboard-apply]");
    if (keyboardApplyButton && root.contains(keyboardApplyButton)) {
      void applyKeyboardLayout(keyboardApplyButton.dataset.settingsKeyboardApply);
      return;
    }

    const preferenceButton = event.target.closest("[data-settings-preference-id]");
    if (preferenceButton && root.contains(preferenceButton)) {
      const preferenceId = preferenceButton.dataset.settingsPreferenceId;
      const value = preferenceButton.dataset.settingsPreferenceValue;
      if (preferenceId === "appearance.theme") selectColorTheme(preferences, value);
      else preferences.set(preferenceId, value);
      return;
    }

    const networkButton = event.target.closest("[data-settings-wifi-ssid]");
    if (
      networkButton
      && root.contains(networkButton)
      && !networkButton.matches("[data-settings-network-action]")
    ) {
      selectedNetworkSsid = networkButton.dataset.settingsWifiSsid ?? null;
      networkManagementMessageId = null;
      replaceView();
      return;
    }

    const actionButton = event.target.closest("[data-settings-network-action]");
    if (!actionButton || !root.contains(actionButton)) return;
    const action = actionButton.dataset.settingsNetworkAction;

    if (action === "connect") {
      const ssid = actionButton.dataset.settingsWifiSsid;
      const input = root.querySelector("[data-settings-wifi-password]");
      if (
        !(input instanceof HTMLInputElement)
        || input.dataset.settingsWifiPasswordFor !== ssid
      ) return;
      let password = input.value;
      input.value = "";
      if (!password) {
        networkManagementMessageId = "network.quick.passwordRequired";
        password = "";
        replaceView();
        return;
      }
      const operationPassword = password;
      password = "";
      void runNetworkAction("connect", { ssid, password: operationPassword });
      return;
    }

    if (action === "forget") {
      networkForgetConfirmationSsid =
        networkManagementSnapshot?.savedSsid ?? null;
      replaceView();
      root.querySelector('[data-settings-network-action="forget-cancel"]')
        ?.focus({ preventScroll: true });
      return;
    }
    if (action === "forget-cancel") {
      networkForgetConfirmationSsid = null;
      replaceView();
      root.querySelector('[data-settings-network-action="forget"]')
        ?.focus({ preventScroll: true });
      return;
    }
    if (action === "forget-confirm") {
      if (
        networkForgetConfirmationSsid === null
        || networkForgetConfirmationSsid
          !== networkManagementSnapshot?.savedSsid
      ) return;
      networkForgetConfirmationSsid = null;
      void runNetworkAction("forget");
      return;
    }

    void runNetworkAction(action);
  };

  const onChange = (event) => {
    const select = event.target.closest?.("[data-settings-time-zone-select]");
    if (!select || !root.contains(select)) return;
    preferences.set("regional.time-zone", select.value);
  };

  const onKeyDown = (event) => {
    const themeOption = event.target.closest?.('[data-settings-preference-id="appearance.theme"]');
    if (themeOption && root.contains(themeOption)
      && ["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const group = [...root.querySelectorAll('[data-settings-preference-id="appearance.theme"]')];
      const index = group.indexOf(themeOption);
      const rtl = documentObject.documentElement?.dir === "rtl";
      const forward = event.key === "ArrowDown" || (event.key === "ArrowRight") !== rtl;
      const next = event.key === "Home" ? group[0]
        : event.key === "End" ? group[group.length - 1]
        : group[(index + (forward ? 1 : -1) + group.length) % group.length];
      if (next && next !== themeOption) {
        selectColorTheme(preferences, next.dataset.settingsPreferenceValue);
        root.querySelector(
          `[data-settings-preference-id="appearance.theme"][data-settings-preference-value="${next.dataset.settingsPreferenceValue}"]`,
        )?.focus({ preventScroll: true });
      }
      return;
    }
    if (event.key === "Escape" && networkForgetConfirmationSsid !== null) {
      event.preventDefault();
      networkForgetConfirmationSsid = null;
      replaceView();
      root.querySelector('[data-settings-network-action="forget"]')
        ?.focus({ preventScroll: true });
      return;
    }
    const input = event.target.closest("[data-settings-wifi-password]");
    if (!input || !root.contains(input)) return;
    if (shouldSubmitTextInputOnEnter(event)) {
      event.preventDefault();
      const connect = root.querySelector(
        '[data-settings-network-action="connect"]',
      );
      connect?.click();
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      input.value = "";
      selectedNetworkSsid = null;
      networkManagementMessageId = null;
      replaceView();
    }
  };

  root.addEventListener("click", onClick);
  root.addEventListener("change", onChange);
  root.addEventListener("keydown", onKeyDown);
  // Hiding the document stops the network poll; returning restarts it with
  // one immediate refresh through syncNetworkPoll, never a burst.
  const onVisibilityChange = () => syncNetworkPoll();
  documentObject.addEventListener?.("visibilitychange", onVisibilityChange, { passive: true });
  const unsubscribeRender = lifecycle.subscribeRender(() => {
    const persistedTarget = lifecycle.getAppTarget("settings");
    const nextSection = validSettingsSection(persistedTarget) ? persistedTarget : "appearance";
    if (nextSection !== activeSection) {
      selectedNetworkSsid = null;
      networkManagementMessageId = null;
    }
    const sectionChanged = activeSection !== nextSection;
    activeSection = nextSection;
    renderView(sectionChanged);
    syncNetworkPoll();
    refreshVisibleKeyboardLayout();
  });
  const unsubscribeActivation = activationPort?.subscribe((activation) => {
    if (
      activation.appId === "settings"
      && activation.target !== null
      && validSettingsSection(activation.target)
    ) {
      activeSection = activation.target;
      selectedNetworkSsid = null;
      networkManagementMessageId = null;
      replaceView();
      syncNetworkPoll();
      refreshVisibleKeyboardLayout();
    }
  });
  const unsubscribeHost = hostPort.subscribe((snapshot) => {
    const nextSnapshot = validateSurfaceSnapshot(snapshot);
    // Keep the latest trusted observation without repainting an unchanged view.
    const presentationChanged = !sameHostPresentationSnapshot(hostSnapshot, nextSnapshot);
    hostSnapshot = nextSnapshot;
    if (presentationChanged) replaceView();
  });
  const unsubscribePreferences = preferences.subscribe((snapshot) => {
    preferenceSnapshot = snapshot;
    replaceView();
  });
  const unsubscribeLocalSession = localSessionPort?.subscribe((snapshot) => {
    localSessionSnapshot = validateLocalSessionSnapshot(snapshot);
    if (activeSection === "security") replaceView();
  });
  const unsubscribeLocalAi = localAi?.subscribe((snapshot) => {
    localAiSnapshot = validateLocalAiSnapshot(snapshot);
    if (activeSection === "intelligence") replaceView();
  });
  const unsubscribeNotifications = notificationPort?.subscribe((snapshot) => {
    notificationSnapshot = snapshot;
    if (activeSection === "notifications") replaceView();
  });
  if (activeSection === "security") void refreshConnector();
  refreshVisibleKeyboardLayout();
  syncNetworkPoll();

  return Object.freeze({
    destroy() {
      destroyed = true;
      releaseDeviceControls();
      settingsExamples?.destroy();
      networkReadOrdinal += 1;
      networkManagementReadOrdinal += 1;
      networkActionOrdinal += 1;
      keyboardLayoutOrdinal += 1;
      connectorOrdinal += 1;
      localSessionOrdinal += 1;
      if (networkPoll !== null) clearInterval(networkPoll);
      unsubscribeNotifications?.();
      unsubscribeLocalAi?.();
      unsubscribeLocalSession?.();
      unsubscribePreferences?.();
      unsubscribeHost?.();
      unsubscribeActivation?.();
      unsubscribeRender();
      root.removeEventListener("click", onClick);
      root.removeEventListener("change", onChange);
      root.removeEventListener("keydown", onKeyDown);
      documentObject.removeEventListener?.("visibilitychange", onVisibilityChange);
      const slot = findSlot();
      if (slot?.dataset.ordaxSettingsOverviewView !== undefined) {
        slot.replaceChildren();
        delete slot.dataset.ordaxSettingsOverviewView;
      }
      mountedSlot = null;
    },
  });
}
