import { captureSectionNavigationScroll, restoreSectionNavigationScroll, restoreSectionFocusFallback } from "./section-navigation.mjs";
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
      native: Object.freeze({
        label: "settings.preference.appearance.option.native",
        description: "settings.preference.appearance.option.native.description",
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
  let displayControls = null;
  let audioControls = null;
  let accessibilityControls = null;
  let bluetoothControls = null;
  let ownerSystemControls = null;
  let captiveOrdinal = 0;

  // Host-backed display/audio controls own in-flight reads, DOM listeners,
  // and (for display previews) a confirmation countdown. Detaching their
  // DOM alone does not stop these effects.
  const releaseDeviceControls = () => {
    displayControls?.destroy();
    displayControls = null;
    audioControls?.destroy();
    audioControls = null;
    accessibilityControls?.destroy();
    accessibilityControls = null;
    bluetoothControls?.destroy();
    bluetoothControls = null;
    ownerSystemControls?.destroy();
    ownerSystemControls = null;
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

  const renderHeader = (view) => {
    const header = node(documentObject, "header", "ordax-settings-header");
    header.append(
      node(documentObject, "span", "ordax-settings-eyebrow", t("settings.eyebrow")),
      node(documentObject, "h3", "ordax-settings-title", t(`settings.section.${activeSection}`)),
      node(
        documentObject,
        "p",
        "ordax-settings-subtitle",
        t(`settings.section.${activeSection}.subtitle`),
      ),
    );
    view.append(header);
  };

  const renderSectionNavigation = (view) => {
    const navigation = node(documentObject, "nav", "ordax-settings-navigation ordax-section-navigation");
    navigation.setAttribute("aria-label", t("settings.navigation.aria"));
    for (const section of SETTINGS_SECTIONS) {
      const button = node(
        documentObject,
        "button",
        "ordax-settings-navigation-item ordax-section-navigation-item",
        t(section.messageId),
      );
      button.type = "button";
      button.dataset.settingsSection = section.id;
      const active = activeSection === section.id;
      button.dataset.active = String(active);
      button.setAttribute("aria-current", active ? "page" : "false");
      navigation.append(button);
    }
    view.append(navigation);
  };

  const renderPreferences = (view, sectionId) => {
    for (const definition of listPreferenceDefinitions()) {
      if (definition.sectionId !== sectionId) continue;
      const presentation = PREFERENCE_PRESENTATION_IDS[definition.id] ?? null;
      const section = node(documentObject, "section", "ordax-settings-section");
      section.dataset.settingsPreference = definition.id;
      section.append(
        node(
          documentObject,
          "span",
          "ordax-settings-section-kicker",
          presentation?.label
            ? t(presentation.label)
            : (definition.label ?? t("settings.preference.fallbackLabel")),
        ),
        node(
          documentObject,
          "h4",
          "ordax-settings-section-title",
          presentation?.title ? t(presentation.title) : (definition.title ?? definition.id),
        ),
        node(
          documentObject,
          "p",
          "ordax-settings-section-copy",
          presentation?.description
            ? t(presentation.description)
            : (definition.description ?? definition.id),
        ),
      );

      const themePreference = definition.id === "appearance.theme";
      const choices = themePreference ? COLOR_THEME_OPTIONS : definition.options;
      if (definition.id === "regional.time-zone" && Array.isArray(choices) && choices.length > 0) {
        // Hundreds of IANA zones belong in a select, not option buttons.
        // Same single source as the welcome selector; a saved alias the
        // primary list omits stays present and selected.
        const selectedValue = preferenceSnapshot[definition.id];
        const entries = choices.some((option) => option.value === selectedValue)
          ? choices
          : [...choices, { value: selectedValue, label: selectedValue }];
        const select = node(documentObject, "select", "ordax-settings-time-zone-select");
        select.dataset.settingsTimeZoneSelect = "";
        select.setAttribute("aria-label", t("settings.preference.timeZone.title"));
        for (const option of entries) {
          const element = node(documentObject, "option", "", option.label);
          element.value = option.value;
          element.selected = option.value === selectedValue;
          select.append(element);
        }
        section.append(select);
      } else if (Array.isArray(choices) && choices.length > 0) {
        const options = node(documentObject, "div", "ordax-settings-options");
        if (themePreference) {
          // One exclusive color choice: a radio group, not toggle buttons.
          options.setAttribute("role", "radiogroup");
          options.setAttribute("aria-label", presentation?.title ? t(presentation.title) : t("settings.preference.appearance.title"));
        } else {
          // Every other choice set is one named group.
          options.setAttribute("role", "group");
          options.setAttribute("aria-label", presentation?.title ? t(presentation.title) : (definition.title ?? definition.id));
        }
        for (const option of choices) {
          const selectedValue = themePreference ? resolveColorAppearance(preferenceSnapshot).colorTheme : preferenceSnapshot[definition.id];
          const selected = selectedValue === option.value;
          const optionPresentation = presentation?.options?.[option.value] ?? null;
          const button = node(documentObject, "button", "ordax-settings-option");
          button.type = "button";
          button.dataset.settingsPreferenceId = definition.id;
          button.dataset.settingsPreferenceValue = option.value;
          button.dataset.selected = String(selected);
          if (themePreference) {
            button.setAttribute("role", "radio");
            button.setAttribute("aria-checked", String(selected));
            button.tabIndex = selected ? 0 : -1;
          } else {
            button.setAttribute("aria-pressed", String(selected));
          }

          const preview = node(documentObject, "span", "ordax-settings-theme-preview");
          preview.dataset.themePreview = option.value === "native" ? "dark" : option.value;
          if (definition.id === "display.scale" || definition.id === "workspace.startup-presentation") preview.hidden = true;
          if (themePreference) {
            preview.dataset.materialPreview = option.value === "light" ? "paper" : "ink";
            preview.dataset.ordaxPalette = option.value === "native" ? "native" : "standard";
            preview.dataset.palettePreview = option.value === "native" ? "native" : "standard-" + option.value;
          }
          preview.setAttribute("aria-hidden", "true");
          const previewRail = node(documentObject, "span", "ordax-settings-theme-rail");
          const previewBody = node(documentObject, "span", "ordax-settings-theme-body");
          preview.append(previewRail, previewBody);

          const copy = node(documentObject, "span", "ordax-settings-option-copy");
          const optionDescription = optionPresentation?.description
            ? t(optionPresentation.description)
            : definition.id === "regional.time-zone"
              ? t("settings.preference.timeZone.option.description", { value: option.value })
              : definition.id === "regional.locale" && option.value === "pt-BR"
                ? t("settings.preference.locale.option.ptBr.description")
                : String(option.value);
          copy.append(
            node(
              documentObject,
              "strong",
              "",
              optionPresentation?.label ? t(optionPresentation.label) : option.label,
            ),
            node(documentObject, "small", "", optionDescription),
          );
          const marker = node(
            documentObject,
            "span",
            "ordax-settings-option-marker",
            selected ? t("settings.preference.active") : "",
          );
          button.append(preview, copy, marker);
          options.append(button);
        }
        section.append(options);
      }
      view.append(section);
    }
    // Current device durability is observed, never inferred from a selected value.
    const persistence = typeof preferences.getPersistenceSnapshot === "function"
      ? preferences.getPersistenceSnapshot()
      : null;
    if (["pending", "saved", "session-only"].includes(persistence)) {
      const status = node(
        documentObject,
        "p",
        "ordax-settings-preference-persistence",
        t(`settings.preference.persistence.${persistence}`),
      );
      status.dataset.settingsPreferencePersistence = persistence;
      view.append(markSurfaceFeedback(status));
    }
  };

  const renderKeyboardLayout = (view) => {
    if (!keyboardLayoutPort) return;

    const section = node(documentObject, "section", "ordax-settings-section");
    section.dataset.settingsKeyboardLayoutSection = "";
    section.append(
      node(documentObject, "span", "ordax-settings-section-kicker", t("settings.keyboard.kicker")),
      node(documentObject, "h4", "ordax-settings-section-title", t("settings.keyboard.title")),
      node(
        documentObject,
        "p",
        "ordax-settings-section-copy",
        t("settings.keyboard.description"),
      ),
    );

    if (keyboardLayoutMessageId) {
      const status = node(
        documentObject,
        "p",
        "ordax-settings-keyboard-message",
        t(keyboardLayoutMessageId),
      );
      section.append(markSurfaceFeedback(status));
    }

    if (keyboardLayoutReadFailed && keyboardLayoutSnapshot === null) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-settings-empty",
          t("settings.keyboard.unavailable"),
        ),
      );
      view.append(section);
      return;
    }

    if (keyboardLayoutSnapshot === null) {
      section.append(
        node(documentObject, "p", "ordax-settings-empty", t("settings.keyboard.reading")),
      );
      view.append(section);
      return;
    }

    const stateCopy = keyboardLayoutSnapshot.restartRequired
      ? t("settings.keyboard.state.restartRequired")
      : t("settings.keyboard.state.applied");
    const state = node(documentObject, "p", "ordax-settings-keyboard-state", stateCopy);
    state.dataset.restartRequired = String(keyboardLayoutSnapshot.restartRequired);
    section.append(state);

    const options = node(documentObject, "div", "ordax-settings-keyboard-options");
    options.setAttribute("role", "group");
    options.setAttribute("aria-label", t("settings.keyboard.title"));
    for (const option of KEYBOARD_LAYOUT_OPTIONS) {
      if (!keyboardLayoutSnapshot.supportedLayoutIds.includes(option.id)) continue;
      const selected = keyboardLayoutSnapshot.configuredLayoutId === option.id;
      const applied = keyboardLayoutSnapshot.appliedLayoutId === option.id;
      const presentation = KEYBOARD_LAYOUT_PRESENTATION_IDS[option.id];
      const button = node(documentObject, "button", "ordax-settings-keyboard-option");
      button.type = "button";
      button.dataset.settingsKeyboardLayout = option.id;
      button.dataset.selected = String(selected);
      button.setAttribute("aria-pressed", String(selected));
      button.disabled = keyboardLayoutPending;

      const copy = node(documentObject, "span", "ordax-settings-keyboard-copy");
      copy.append(
        node(
          documentObject,
          "strong",
          "",
          presentation?.label ? t(presentation.label) : option.label,
        ),
        node(
          documentObject,
          "small",
          "",
          presentation?.description ? t(presentation.description) : option.description,
        ),
      );
      const markerLabel = selected
        ? applied
          ? t("settings.keyboard.marker.inUse")
          : t("settings.keyboard.marker.nextStart")
        : applied
          ? t("settings.keyboard.marker.current")
          : "";
      button.append(
        copy,
        node(documentObject, "span", "ordax-settings-keyboard-marker", markerLabel),
      );
      options.append(button);
    }
    section.append(options);
    // Applying now restarts the graphical session (Cage reads XKB only at
    // startup); the host endpoint + broker exist for exactly this, so the
    // owner never has to reboot the stick by hand to change layout.
    if (keyboardLayoutSnapshot.restartRequired
      && typeof keyboardLayoutPort?.apply === "function") {
      const applyButton = node(
        documentObject,
        "button",
        "ordax-settings-action ordax-settings-keyboard-apply",
        t("settings.keyboard.action.applyNow"),
      );
      applyButton.type = "button";
      applyButton.dataset.settingsKeyboardApply = keyboardLayoutSnapshot.configuredLayoutId;
      applyButton.disabled = keyboardLayoutPending;
      section.append(applyButton);
    }
    view.append(section);
  };

  const renderDisplayCapability = (view) => {
    const mountPoint = node(documentObject, "div", "ordax-settings-display-host-mount");
    view.append(mountPoint);
    displayControls = mountDisplayOutputControls(mountPoint, {
      documentObject,
      translate: t,
      locale: localization.getLocale(),
      port: displayOutputsPort,
      mode: "native",
      onExamples: () => settingsExamples?.open("display"),
      actionTimeoutMs: settingsActionTimeoutMs,
    });
    if (typeof displayOutputsPort?.layout === "function") {
      const layoutRow = node(documentObject, "div", "ordax-display-layout");
      const layoutStatus = node(documentObject, "p", "");
      layoutStatus.setAttribute("role", "status");
      layoutStatus.setAttribute("aria-live", "polite");
      for (const [mode, label] of [["extend", t("settings.display.layout.extend")], ["mirror", t("settings.display.layout.mirror")]]) {
        const button = node(documentObject, "button", "ordax-settings-action", label);
        button.type = "button";
        button.dataset.displayLayout = mode;
        button.addEventListener("click", async () => {
          button.disabled = true;
          try {
            await runSettingsActionWithDeadline(
              () => displayOutputsPort.layout(mode),
              settingsActionTimeoutMs,
            );
            layoutStatus.textContent = t(mode === "extend" ? "settings.display.layout.extended" : "settings.display.layout.mirrored");
          } catch {
            layoutStatus.textContent = t("settings.display.layout.failed");
          } finally { button.disabled = false; }
        });
        layoutRow.append(button);
      }
      layoutRow.append(layoutStatus);
      view.append(layoutRow);
    }
  };

  const renderAccessibilityCapability = (view) => {
    const mountPoint = node(documentObject, "div", "ordax-settings-accessibility-host-mount");
    view.append(mountPoint);
    accessibilityControls = mountAccessibilityControls(mountPoint, { documentObject });
  };

  const renderBluetoothAndCaptive = (view) => {
    const captiveMount = node(documentObject, "div", "ordax-settings-captive-host-mount");
    view.append(captiveMount);
    if (typeof ownerPorts?.captivePortal === "function") {
      const ordinal = ++captiveOrdinal;
      ownerPorts.captivePortal().then((probe) => {
        if (destroyed || ordinal !== captiveOrdinal) return;
        const banner = captivePortalBanner(documentObject, probe, {
          translate: t,
          onOpenPortal: (url) => { try { documentObject.defaultView?.open?.(url, "_blank", "noopener"); } catch { /* fail-soft */ } },
        });
        if (banner) captiveMount.replaceChildren(banner);
      }).catch(() => { /* offline/unknown: no banner */ });
    }
    const mountPoint = node(documentObject, "div", "ordax-settings-bluetooth-host-mount");
    view.append(mountPoint);
    bluetoothControls = mountBluetoothControls(mountPoint, {
      documentObject,
      translate: t,
      port: ownerPorts?.bluetooth ?? null,
    });
  };

  // Owner host ports (devices/disk/DNS/WireGuard/accounts/routines/
  // backup/Secure Boot/local apps/saved notifications): one panel per
  // Settings section, ports injected by native composition.
  const renderOwnerSystem = (view, group) => {
    const mountPoint = node(documentObject, "div", "ordax-settings-owner-system-host-mount");
    view.append(mountPoint);
    ownerSystemControls = mountOwnerSystemControls(mountPoint, {
      documentObject,
      translate: t,
      ports: ownerPorts ?? null,
      group,
      activation: activationPort,
    });
  };

  const renderAudioCapability = (view) => {
    const mountPoint = node(documentObject, "div", "ordax-settings-audio-host-mount");
    view.append(mountPoint);
    audioControls = mountAudioOutputControls(mountPoint, {
      documentObject,
      translate: t,
      formatPercent: (value) => formatting.formatPercent(value / 100, { maximumFractionDigits: 0 }),
      port: audioOutputsPort,
      mode: "native",
      onExamples: () => settingsExamples?.open("audio"),
      actionTimeoutMs: settingsActionTimeoutMs,
    });
  };

  const renderConnector = (view) => {
    const section = node(documentObject, "section", "ordax-settings-section");
    section.dataset.settingsConnector = "";
    section.append(
      node(documentObject, "h4", "ordax-settings-section-title", t("settings.connector.title")),
      node(documentObject, "p", "ordax-settings-section-copy", t("settings.connector.description")),
    );
    // Loading, read failure and a resolved unavailable snapshot are three
    // different states; never present the first two as "unavailable here".
    // A failed re-read keeps the last snapshot for the toggle below, so an
    // enabled discovery is never stranded, but the status names the failure.
    const status = connectorReadFailed ? "settings.connector.readFailed"
      : connectorSnapshot?.available === true
        ? connectorSnapshot.enabled
          ? "settings.connector.enabled" : "settings.connector.disabled"
        : connectorSnapshot === null && connectorPort ? "settings.connector.reading"
          : "settings.connector.unavailable";
    const statusNode = node(documentObject, "p", "ordax-settings-section-copy", t(status));
    statusNode.dataset.settingsConnectorState = status;
    section.append(statusNode);
    if (connectorReadFailed) {
      const retry = node(
        documentObject, "button", "ordax-settings-action",
        t("settings.connector.refresh"),
      );
      retry.type = "button";
      retry.dataset.settingsConnectorRefresh = "";
      retry.disabled = connectorPending;
      section.append(retry);
    }
    if (!connectorReadFailed && connectorSnapshot?.available === true && connectorSnapshot.enabled) {
      section.append(node(
        documentObject, "p", "ordax-settings-section-copy",
        t("settings.connector.presence." + connectorSnapshot.presenceState),
      ));
      const refresh = node(
        documentObject, "button", "ordax-settings-action",
        t("settings.connector.refresh"),
      );
      refresh.type = "button";
      refresh.dataset.settingsConnectorRefresh = "";
      refresh.disabled = connectorPending;
      section.append(refresh);
    }
    if (connectorSnapshot?.available === true && !connectorSnapshot.accountAuthenticated && !connectorSnapshot.canEnableWithoutLogin && !connectorSnapshot.enabled) {
      section.append(node(documentObject, "p", "ordax-settings-section-copy", t("settings.connector.loginRequired")));
    }
    const control = node(
      documentObject, "button", "ordax-settings-action",
      connectorPending ? t("settings.connector.pending")
        : t(connectorSnapshot?.enabled ? "settings.connector.disable" : "settings.connector.enable"),
    );
    control.type = "button";
    control.dataset.settingsConnectorToggle = "";
    control.disabled = connectorPending || connectorSnapshot?.available !== true
      || (!connectorSnapshot.accountAuthenticated && !connectorSnapshot.canEnableWithoutLogin && !connectorSnapshot.enabled);
    section.append(control);
    if (connectorError) section.append(markSurfaceFeedback(node(
      documentObject, "p", "ordax-settings-section-copy", t("settings.connector.error"),
    ), "attention"));
    section.append(node(documentObject, "p", "ordax-settings-section-copy", t("settings.connector.note")));
    view.append(section);
  };

  const renderSecurity = (view) => {
    const section = node(documentObject, "section", "ordax-settings-section");
    section.dataset.settingsSecurity = "";
    section.append(
      node(
        documentObject,
        "span",
        "ordax-settings-section-kicker",
        t("settings.security.kicker"),
      ),
      node(
        documentObject,
        "h4",
        "ordax-settings-section-title",
        t("settings.security.title"),
      ),
      node(
        documentObject,
        "p",
        "ordax-settings-section-copy",
        t("settings.security.description"),
      ),
    );

    if (!localSessionPort || !localSessionSnapshot) {
      section.append(
        node(
          documentObject,
          "p",
          "ordax-settings-empty",
          t("settings.security.unavailable"),
        ),
      );
      view.append(section);
      return;
    }

    section.append(
      node(
        documentObject,
        "p",
        "ordax-settings-section-copy",
        localSessionSnapshot.credentialConfigured
          ? t("settings.security.configured")
          : t("settings.security.notConfigured"),
      ),
    );

    const form = node(documentObject, "div", "ordax-settings-security-form");
    if (!localSessionSnapshot.credentialConfigured) {
      const secret = documentObject.createElement("input");
      secret.type = "password";
      secret.autocomplete = "new-password";
      secret.minLength = 6;
      secret.maxLength = 128;
      secret.placeholder = t("settings.security.placeholder.new");
      secret.setAttribute("aria-label", t("settings.security.placeholder.new"));
      secret.dataset.settingsLocalSessionSecret = "";
      if (localSessionMessageId) secret.setAttribute("aria-describedby", "ordax-settings-local-session-feedback");
      if (localSessionMessageId === "settings.security.message.validation") secret.setAttribute("aria-invalid", "true");
      secret.disabled = localSessionPending;
      const confirm = documentObject.createElement("input");
      confirm.type = "password";
      confirm.autocomplete = "new-password";
      confirm.minLength = 6;
      confirm.maxLength = 128;
      confirm.placeholder = t("settings.security.placeholder.confirm");
      confirm.setAttribute("aria-label", t("settings.security.placeholder.confirm"));
      confirm.dataset.settingsLocalSessionConfirm = "";
      if (localSessionMessageId) confirm.setAttribute("aria-describedby", "ordax-settings-local-session-feedback");
      if (localSessionMessageId === "settings.security.message.validation") confirm.setAttribute("aria-invalid", "true");
      confirm.disabled = localSessionPending;
      const configure = node(
        documentObject,
        "button",
        "ordax-settings-notification-action",
        localSessionPending
          ? t("settings.security.action.saving")
          : t("settings.security.action.configure"),
      );
      configure.type = "button";
      configure.dataset.settingsLocalSessionAction = "configure";
      configure.disabled = localSessionPending;
      form.append(secret, confirm, configure);
    } else {
      const lock = node(
        documentObject,
        "button",
        "ordax-settings-notification-action",
        t("settings.security.action.lock"),
      );
      lock.type = "button";
      lock.dataset.settingsLocalSessionAction = "lock";
      lock.disabled = localSessionPending;
      const current = documentObject.createElement("input");
      current.type = "password";
      current.autocomplete = "current-password";
      current.minLength = 6;
      current.maxLength = 128;
      current.placeholder = t("settings.security.placeholder.current");
      current.setAttribute("aria-label", t("settings.security.placeholder.current"));
      current.dataset.settingsLocalSessionCurrent = "";
      if (localSessionMessageId) current.setAttribute("aria-describedby", "ordax-settings-local-session-feedback");
      if (["settings.security.message.currentRequired", "settings.security.message.incorrect"].includes(localSessionMessageId)) {
        current.setAttribute("aria-invalid", "true");
      }
      current.disabled = localSessionPending;
      const remove = node(
        documentObject,
        "button",
        "ordax-settings-notification-action",
        t("settings.security.action.remove"),
      );
      remove.type = "button";
      remove.dataset.settingsLocalSessionAction = "remove";
      remove.disabled = localSessionPending;
      form.append(lock, current, remove);
    }
    section.append(form);

    if (localSessionMessageId) {
      const message = node(
        documentObject,
        "p",
        "ordax-settings-section-copy",
        t(localSessionMessageId),
      );
      message.id = "ordax-settings-local-session-feedback";
      section.append(markSurfaceFeedback(message));
    }
    view.append(section);
  };

  const renderNotifications = (view) => {
    const policySection = node(documentObject, "section", "ordax-settings-section");
    policySection.dataset.settingsNotifications = "";
    policySection.append(
      node(
        documentObject,
        "span",
        "ordax-settings-section-kicker",
        t("settings.notifications.presentation.kicker"),
      ),
      node(
        documentObject,
        "h4",
        "ordax-settings-section-title",
        t("settings.notifications.dnd.title"),
      ),
      node(
        documentObject,
        "p",
        "ordax-settings-section-copy",
        t("settings.notifications.dnd.description"),
      ),
    );

    if (!notificationPort || !notificationSnapshot) {
      policySection.append(
        node(
          documentObject,
          "p",
          "ordax-settings-empty",
          t("settings.notifications.unavailable"),
        ),
      );
      view.append(policySection);
      return;
    }

    const dndRow = node(documentObject, "div", "ordax-settings-notification-row");
    const dndCopy = node(documentObject, "span", "ordax-settings-notification-copy");
    dndCopy.append(
      node(
        documentObject,
        "strong",
        "",
        notificationSnapshot.doNotDisturb
          ? t("settings.notifications.dnd.active")
          : t("settings.notifications.dnd.inactive"),
      ),
      node(
        documentObject,
        "small",
        "",
        notificationSnapshot.doNotDisturb
          ? t("settings.notifications.dnd.activeDetail")
          : t("settings.notifications.dnd.inactiveDetail"),
      ),
    );
    const dndButton = node(
      documentObject,
      "button",
      "ordax-settings-notification-action",
      notificationSnapshot.doNotDisturb
        ? t("settings.notifications.action.disable")
        : t("settings.notifications.action.enable"),
    );
    dndButton.type = "button";
    dndButton.dataset.settingsNotificationDnd = "";
    // The visible label is a bare Enable/Disable shared with every source
    // row; the accessible name names the toggle it actually flips.
    dndButton.setAttribute(
      "aria-label",
      t(notificationSnapshot.doNotDisturb
        ? "notifications.dnd.disable"
        : "notifications.dnd.enable"),
    );
    dndButton.setAttribute("aria-pressed", String(notificationSnapshot.doNotDisturb));
    dndCopy.classList.add("ordax-settings-notification-copy-toggle");
    dndCopy.addEventListener("click", () => dndButton.click());
    dndRow.append(dndCopy, dndButton);
    policySection.append(dndRow);

    const sourceSection = node(documentObject, "section", "ordax-settings-section");
    sourceSection.append(
      node(
        documentObject,
        "span",
        "ordax-settings-section-kicker",
        t("settings.notifications.sources.kicker"),
      ),
      node(
        documentObject,
        "h4",
        "ordax-settings-section-title",
        t("settings.notifications.sources.title"),
      ),
      node(
        documentObject,
        "p",
        "ordax-settings-section-copy",
        t("settings.notifications.sources.description"),
      ),
    );

    for (const source of listNotificationSources()) {
      const enabled = !notificationSnapshot.disabledSources.includes(source.id);
      const row = node(documentObject, "div", "ordax-settings-notification-row");
      row.dataset.enabled = String(enabled);
      const copy = node(documentObject, "span", "ordax-settings-notification-copy");
      copy.append(
        node(documentObject, "strong", "", notificationSourceLabel(source.id, t)),
        node(documentObject, "small", "", notificationSourceDescription(source.id, t)),
      );
      const action = node(
        documentObject,
        "button",
        "ordax-settings-notification-action",
        enabled
          ? t("settings.notifications.action.disable")
          : t("settings.notifications.action.enable"),
      );
      action.type = "button";
      action.dataset.settingsNotificationSource = source.id;
      action.setAttribute(
        "aria-label",
        t(enabled
          ? "settings.notifications.source.disable"
          : "settings.notifications.source.enable",
        { source: notificationSourceLabel(source.id, t) }),
      );
      action.setAttribute("aria-pressed", String(enabled));
      copy.classList.add("ordax-settings-notification-copy-toggle");
      copy.addEventListener("click", () => action.click());
      row.append(copy, action);
      sourceSection.append(row);
    }

    sourceSection.append(
      node(
        documentObject,
        "p",
        "ordax-settings-notification-persistence",
        notificationSnapshot.policyPersistence === "device"
          ? t("settings.notifications.persistence.device")
          : t("settings.notifications.persistence.session"),
      ),
    );
    view.append(policySection, sourceSection);
  };

  const renderNetworkManagement = (section) => {
    if (!networkManagementPort) return;

    const panel = node(documentObject, "div", "ordax-settings-wifi");
    panel.dataset.settingsWifi = "";

    const heading = node(documentObject, "div", "ordax-settings-wifi-heading");
    const headingCopy = node(documentObject, "div", "ordax-settings-wifi-heading-copy");
    const summary = networkManagementSnapshot?.currentSsid
      ? t("settings.network.wifi.connectedTo", {
          ssid: networkManagementSnapshot.currentSsid,
        })
      : networkManagementSnapshot?.savedSsid
        ? t("settings.network.wifi.saved", {
            ssid: networkManagementSnapshot.savedSsid,
          })
        : t("settings.network.wifi.none");
    const headingSummary = node(documentObject, "span", "", summary);
    headingSummary.title = summary;
    headingCopy.append(
      node(documentObject, "strong", "", "Wi-Fi"),
      headingSummary,
    );

    const actions = node(documentObject, "div", "ordax-settings-wifi-actions");
    const addAction = (action, messageId) => {
      const button = node(
        documentObject,
        "button",
        "ordax-settings-network-action",
        t(messageId),
      );
      button.type = "button";
      button.dataset.settingsNetworkAction = action;
      button.disabled =
        networkManagementPending
        || (networkManagementReadFailed && action !== "scan");
      actions.append(button);
    };
    addAction(
      "scan",
      networkManagementPending
        ? "network.quick.action.wait"
        : "network.quick.action.scan",
    );
    if (networkManagementSnapshot?.currentSsid) {
      addAction("disconnect", "network.quick.action.disconnect");
    }
    if (networkManagementSnapshot?.savedSsid) {
      if (!networkManagementSnapshot.currentSsid) {
        addAction("reconnect", "network.quick.action.reconnect");
      }
      if (networkForgetConfirmationSsid === networkManagementSnapshot.savedSsid) {
        // Forgetting erases the saved credential: name the target and let
        // cancel own initial focus so Enter never confirms by accident.
        actions.append(node(
          documentObject,
          "span",
          "ordax-settings-network-forget-prompt",
          t("settings.network.forget.prompt", {
            ssid: networkManagementSnapshot.savedSsid,
          }),
        ));
        addAction("forget-confirm", "settings.network.forget.confirm");
        addAction("forget-cancel", "settings.network.forget.cancel");
      } else {
        addAction("forget", "settings.network.action.forget");
      }
    }
    heading.append(headingCopy, actions);
    panel.append(heading);

    if (networkManagementMessageId) {
      const message = node(
        documentObject,
        "p",
        "ordax-settings-network-message",
        t(networkManagementMessageId),
      );
      message.id = "ordax-settings-network-feedback";
      panel.append(markSurfaceFeedback(message));
    }

    if (networkManagementReadFailed && networkManagementSnapshot === null) {
      panel.append(
        node(
          documentObject,
          "p",
          "ordax-settings-empty",
          t("settings.network.management.unavailable"),
        ),
      );
      section.append(panel);
      return;
    }

    if (networkManagementReadFailed && networkManagementSnapshot !== null) {
      const receivedAt =
        formatReceivedAt(networkManagementLastSuccessAt, localization.getLocale(),
          resolveRegionalTimeZone(preferenceSnapshot))
        ?? t("network.time.unknown");
      panel.append(
        node(
          documentObject,
          "p",
          "ordax-settings-network-message",
          t("settings.network.management.stale", { time: receivedAt }),
        ),
      );
    }

    if (networkManagementSnapshot === null) {
      panel.append(
        node(documentObject, "p", "ordax-settings-empty", t("settings.network.management.reading")),
      );
      section.append(panel);
      return;
    }

    const networks = node(documentObject, "div", "ordax-settings-wifi-list");
    networks.setAttribute("role", "group");
    networks.setAttribute("aria-label", "Wi-Fi");
    if (networkManagementSnapshot.networks.length === 0) {
      networks.append(
        node(
          documentObject,
          "p",
          "ordax-settings-empty",
          // No adapter is a live, re-probable state (hotplug), not an
          // empty scan: say so, and Scan above re-checks on demand.
          networkManagementSnapshot.wifiInterface === null
            ? t("network.management.error.noInterface")
            : t("network.quick.empty"),
        ),
      );
    } else {
      for (const entry of networkManagementSnapshot.networks) {
        const button = node(documentObject, "button", "ordax-settings-wifi-network");
        button.type = "button";
        button.dataset.settingsWifiSsid = entry.ssid;
        button.dataset.selected = String(selectedNetworkSsid === entry.ssid);
        button.dataset.connected = String(entry.connected);
        button.disabled = networkManagementPending || networkManagementReadFailed;
        button.setAttribute("aria-pressed", String(selectedNetworkSsid === entry.ssid));

        const stateMessageId = entry.connected
          ? "network.quick.state.connected"
          : entry.saved
            ? "network.quick.state.saved"
            : "network.quick.state.available";
        const copy = node(documentObject, "span", "ordax-settings-wifi-network-copy");
        const ssidNode = node(documentObject, "strong", "", entry.ssid);
        ssidNode.title = entry.ssid;
        const detailNode = node(
          documentObject,
          "small",
          "",
          t("settings.network.wifi.detail", {
            state: t(stateMessageId),
            signal: entry.signalDbm,
          }),
        );
        detailNode.title = detailNode.textContent;
        copy.append(ssidNode, detailNode);
        button.append(
          node(documentObject, "span", "ordax-settings-network-dot"),
          copy,
        );
        networks.append(button);
      }
    }
    panel.append(networks);

    const selected = networkManagementSnapshot.networks.find(
      (entry) => entry.ssid === selectedNetworkSsid,
    );
    if (selected && !selected.connected && !selected.saved) {
      const form = node(documentObject, "div", "ordax-settings-wifi-connect");
      const label = node(
        documentObject,
        "label",
        "ordax-settings-wifi-password-label",
        t("network.quick.passwordLabel", { ssid: selected.ssid }),
      );
      const input = node(documentObject, "input", "ordax-settings-wifi-password");
      input.type = "password";
      input.autocomplete = "off";
      input.spellcheck = false;
      input.disabled = networkManagementPending || networkManagementReadFailed;
      input.dataset.settingsWifiPassword = "";
      input.dataset.settingsWifiPasswordFor = selected.ssid;
      if (networkManagementMessageId) {
        input.setAttribute("aria-describedby", "ordax-settings-network-feedback");
        if (networkManagementMessageId === "network.quick.passwordRequired") input.setAttribute("aria-invalid", "true");
      }
      input.setAttribute(
        "aria-label",
        t("network.quick.passwordLabel", { ssid: selected.ssid }),
      );
      label.append(input);

      const connect = node(
        documentObject,
        "button",
        "ordax-settings-network-action ordax-settings-network-primary",
        t(
          networkManagementPending
            ? "network.management.connect.pending"
            : "network.quick.action.connect",
        ),
      );
      connect.type = "button";
      connect.dataset.settingsNetworkAction = "connect";
      connect.dataset.settingsWifiSsid = selected.ssid;
      connect.disabled = networkManagementPending || networkManagementReadFailed;
      form.append(label, connect);
      panel.append(form);
    }

    section.append(panel);
  };

  const renderNetwork = (view) => {
    const section = node(documentObject, "section", "ordax-settings-section");
    section.dataset.settingsNetwork = "";
    section.append(
      node(documentObject, "span", "ordax-settings-section-kicker", t("settings.network.kicker")),
      node(documentObject, "h4", "ordax-settings-section-title", t("settings.network.title")),
      node(
        documentObject,
        "p",
        "ordax-settings-section-copy",
        t(
          networkManagementPort
            ? "settings.network.description.management"
            : "settings.network.description.observation",
        ),
      ),
    );

    const service = node(documentObject, "div", "ordax-settings-network-service");
    service.dataset.state = hostSnapshot.connectivity;
    const connectivityMessageId =
      NETWORK_CONNECTIVITY_MESSAGE_IDS[hostSnapshot.connectivity]
      ?? NETWORK_CONNECTIVITY_MESSAGE_IDS.unknown;
    service.append(
      node(documentObject, "span", "ordax-settings-network-dot"),
      node(documentObject, "strong", "", t(connectivityMessageId)),
    );
    section.append(service);

    if (networkPort) {
      if (networkReadFailed && networkSnapshot === null) {
        section.append(
          node(
            documentObject,
            "p",
            "ordax-settings-empty",
            t("settings.network.interfaces.unavailable"),
          ),
        );
      } else {
        if (networkReadFailed && networkSnapshot !== null) {
          const receivedAt =
            formatReceivedAt(networkLastSuccessAt, localization.getLocale(),
              resolveRegionalTimeZone(preferenceSnapshot))
            ?? t("network.time.unknown");
          section.append(
            node(
              documentObject,
              "p",
              "ordax-settings-network-message",
              t("settings.network.interfaces.stale", { time: receivedAt }),
            ),
          );
        }
        if (networkSnapshot === null) {
          section.append(
            node(documentObject, "p", "ordax-settings-empty", t("settings.network.interfaces.reading")),
          );
        } else {
          const interfaces = node(documentObject, "div", "ordax-settings-network-list");
          if (networkSnapshot.interfaces.length === 0) {
            interfaces.append(
              node(
                documentObject,
                "p",
                "ordax-settings-empty",
                t("settings.network.interfaces.empty"),
              ),
            );
          } else {
            for (const entry of networkSnapshot.interfaces) {
              const item = node(documentObject, "div", "ordax-settings-network-item");
              item.dataset.state = entry.state;
              const copy = node(documentObject, "span", "ordax-settings-network-copy");
              const kindMessageId = {
                wifi: "network.kind.wifi",
                ethernet: "network.kind.ethernet",
                other: "network.kind.other",
              }[entry.kind] ?? "network.kind.other";
              const stateMessageId =
                NETWORK_INTERFACE_STATE_MESSAGE_IDS[entry.state]
                ?? NETWORK_INTERFACE_STATE_MESSAGE_IDS.unknown;
              const detail = entry.signalDbm === null
                ? t("settings.network.interface.detail", {
                    name: entry.name,
                    state: t(stateMessageId),
                  })
                : t("settings.network.interface.detailSignal", {
                    name: entry.name,
                    state: t(stateMessageId),
                    signal: entry.signalDbm,
                  });
              const interfaceDetail = node(documentObject, "small", "", detail);
              interfaceDetail.title = detail;
              copy.append(
                node(documentObject, "strong", "", t(kindMessageId)),
                interfaceDetail,
              );
              item.append(node(documentObject, "span", "ordax-settings-network-dot"), copy);
              interfaces.append(item);
            }
          }
          section.append(interfaces);
        }
      }
    }
    renderNetworkManagement(section);
    view.append(section);
  };

  const renderIntelligence = (view) => {
    const section = node(documentObject, "section", "ordax-settings-section");
    section.dataset.settingsIntelligence = "";
    section.append(
      node(documentObject, "span", "ordax-settings-section-kicker", t("settings.intelligence.kicker")),
      node(documentObject, "h4", "ordax-settings-section-title", t("settings.intelligence.title")),
      node(documentObject, "p", "ordax-settings-section-description", t("settings.intelligence.description")),
    );

    // Candidate metadata is a signed-release *source pin*, not active proof.
    const pinned = BUNDLED_LOCAL_AI_MODEL_CANDIDATE;
    const pinnedInfo = node(documentObject, "p", "", t("settings.intelligence.pinned", {
      modelId: pinned.id,
      engineId: pinned.engine,
    }));
    section.append(pinnedInfo);

    const state = localAiSnapshot?.state ?? "unavailable";
    const status = node(documentObject, "p", "", t("settings.intelligence.state." + state));
    status.dataset.settingsLocalAiState = state;
    section.append(markSurfaceFeedback(status, state === "unavailable" || state === "error"
      ? "attention" : "information"));

    if (["ready", "busy"].includes(state) && localAiSnapshot?.modelId && localAiSnapshot?.engineId) {
      section.append(node(documentObject, "p", "", t("settings.intelligence.active", {
        modelId: localAiSnapshot.modelId,
        engineId: localAiSnapshot.engineId,
      })));
    } else {
      section.append(node(documentObject, "p", "", t("settings.intelligence.notActive")));
    }
    section.append(node(documentObject, "p", "", t("settings.intelligence.selectionPolicy")));
    const open = node(documentObject, "button", "ordax-settings-intelligence-action",
      t("settings.intelligence.openStoreModels"));
    open.type = "button";
    open.dataset.settingsOpenModelStore = "true";
    open.disabled = activationPort === null;
    section.append(open);
    view.append(section);
  };

  const paint = (slot) => {
    const interaction = captureInteractionState(slot);
    releaseDeviceControls();
    slot.replaceChildren();
    slot.dataset.ordaxSettingsOverviewView = "";
    slot.dataset.settingsActiveSection = activeSection;
    const view = node(documentObject, "div", "ordax-settings-view");
    renderHeader(view);
    renderSectionNavigation(view);
    if (activeSection === "appearance") {
      const examples = node(documentObject, "div", "wm-shared-native-settings");
      settingsExamples ??= mountSettingsJourneys(root, {getLocale:localization.getLocale});
      examples.innerHTML = settingsExamples.overview();
      view.append(examples);
    }
    if (["appearance", "display", "accessibility", "regional"].includes(activeSection)) {
      renderPreferences(view, activeSection);
      if (activeSection === "display") renderDisplayCapability(view);
      if (activeSection === "accessibility") renderAccessibilityCapability(view);
      if (activeSection === "regional") renderKeyboardLayout(view);
    } else if (activeSection === "network") {
      renderNetwork(view);
      renderBluetoothAndCaptive(view);
      renderOwnerSystem(view, "network");
    } else if (activeSection === "audio") {
      renderAudioCapability(view);
    } else if (activeSection === "intelligence") {
      renderIntelligence(view);
    } else if (activeSection === "security") {
      renderSecurity(view);
      renderConnector(view);
      renderOwnerSystem(view, "system");
    } else if (activeSection === "notifications") {
      renderNotifications(view);
      renderOwnerSystem(view, "notifications");
    }
    slot.append(view);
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
