import { assertDeviceProfilePort } from "../../contracts/device-profile.mjs";
import { assertFirstRunCursorPort, safeFirstRunResumeStep } from "../../contracts/first-run-cursor.mjs";
import { assertKeyboardLayoutPort, validateKeyboardLayoutSnapshot } from "../../contracts/keyboard-layout.mjs";
import { keyboardLayoutOption } from "../../services/input/keyboard-layout.mjs";
import { assertFirstRunStateStore } from "../../contracts/first-run-state-store.mjs";
import { FIRST_RUN_APP_SELECTION_SCHEMA } from "../../services/apps/first-run-selection.mjs";
import {
  assertIdentityActionsPort,
  isIdentityActionSupported,
} from "../../contracts/identity-actions.mjs";
import { assertIdentitySessionPort } from "../../contracts/identity-session.mjs";
import {
  assertIdentityCredentialsPort,
  normalizeIdentityEmail,
  sameRegistrationLegalPolicy,
  validateIdentityCredentialInput,
  validateIdentityRegistrationInput,
} from "../../contracts/identity-credentials.mjs";
import { readRememberedLoginEmail } from "../../services/account/remembered-login-email.mjs";
import { normalizeDisplayName } from "../../services/surface/name-normalization.mjs";
import { HOSTED_ACCOUNT_SIGNUP_URL, isHostedSignupEnabled, requestNativeHostedSignup } from "../../services/account/hosted-signup.mjs";
import {
  assertLocalSessionPort,
  validateLocalSessionSecret,
  validateLocalSessionSnapshot,
} from "../../contracts/local-session.mjs";
import { assertNetworkManagementPort, validateWifiCredentials } from "../../contracts/network-management.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import { createLocaleProfile } from "../../contracts/locale-profile.mjs";
import {
  REGIONAL_LOCALE_OPTIONS,
  REGIONAL_LOCALE_PREFERENCE_ID,
  REGIONAL_TIME_ZONE_OPTIONS,
  REGIONAL_TIME_ZONE_PREFERENCE_ID,
  isSupportedRegionalTimeZone,
} from "../../services/preferences/regional.mjs";
import { icon } from "./meridian/icons.mjs";
import { trapFirstRunKeyboardFocus } from "./first-run-keyboard-focus.mjs";
import { attachOnScreenKeyboard } from "./osk.mjs";
import { markSurfaceFeedback } from "./surface-feedback.mjs";
import { captureFirstRunFocus, restoreFirstRunFocus, resolveFirstRunNetworkSelection,
  captureFirstRunReadingState, restoreFirstRunReadingState } from "./first-run-presentation-state.mjs";
import { shouldSubmitTextInputOnEnter } from "./keyboard-submit.mjs";
import { withIdentityActionTimeout } from "./identity-action-timeout.mjs";
import { SYSTEM_TERMS_DOCUMENT, createSystemTermsAcceptance } from "../../contracts/system-terms.mjs";
import { translateFirstRunText } from "../../services/i18n/first-run.mjs";
import { translateSurfaceMessage } from "../../services/i18n/surface.mjs";
import { FIRST_RUN_JOURNEY } from "../../services/first-run/journey.mjs";
import { deriveFirstRunCapabilities } from "../../services/first-run/capabilities.mjs";
import { completeFirstRunState, matchesFirstRunIdentitySelection, validateFirstRunState, verifyFirstRunIdentitySession } from "../../services/state/first-run.mjs";
import {
  networkManagementActionMessage,
  isNetworkConnectTerminalFailure,
  isNetworkConnectTimedOut,
  networkManagementFailureMessage,
  runNetworkManagementAction,
} from "../../services/network/management-runtime.mjs";
import { createVisibilityPoll } from "../../services/surface/visibility-poll.mjs";


function syncFirstRunDocumentLocale(documentObject, locale) {
  const profile = createLocaleProfile(locale);
  documentObject.documentElement.lang = profile.locale;
  documentObject.documentElement.dir = profile.direction;
  return profile;
}

function el(documentObject, tag, className = "", text = undefined) {
  const node = documentObject.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) {
    const locale = documentObject.documentElement?.lang || "pt-BR";
    node.textContent = translateFirstRunText(locale, text);
  }
  return node;
}

function action(documentObject, label, id, primary = false) {
  const button = el(
    documentObject,
    "button",
    primary ? "ordax-first-run-action ordax-first-run-action-primary" : "ordax-first-run-action",
    label,
  );
  button.type = "button";
  button.dataset.firstRunAction = id;
  return button;
}

function availabilityPanel(documentObject, title, detail) {
  const panel = el(documentObject, "article", "ordax-first-run-availability");
  panel.append(el(documentObject, "strong", "", title), el(documentObject, "p", "", detail));
  return panel;
}

function signalLabel(dbm) {
  if (dbm >= -50) return "Sinal forte";
  if (dbm >= -60) return "Sinal bom";
  if (dbm >= -70) return "Sinal regular";
  return "Sinal fraco";
}

const FIRST_RUN_HEADER_STEPS = Object.freeze([
  Object.freeze({ id: "idioma", label: "Idioma" }),
  Object.freeze({ id: "rede", label: "Rede" }),
  Object.freeze({ id: "conta", label: "Conta" }),
  Object.freeze({ id: "protecao", label: "Proteção" }),
  Object.freeze({ id: "espacos", label: "Espaços" }),
  Object.freeze({ id: "aura", label: "Aura" }),
  Object.freeze({ id: "pronto", label: "Pronto" }),
]);

export function mountFirstRunExperience(
  root,
  {
    stateStore,
    firstRunAppSelection = null,
    preferences,
    networkManagement = null,
    identitySession,
    identityActions,
    identityCredentials = null,
    localSession = null,
    deviceProfile = null,
    keyboardLayout = null,
    productMode = "usb",
    resumeCursor = null,
    hostedSignupBridge = null,
    localSpaces = null,
  },
) {
  if (!(root instanceof Element)) {
    throw new TypeError("First-run experience requires the Surface root Element");
  }
  if (!["usb", "native-disk", "desktop"].includes(productMode)) {
    throw new TypeError("Unsupported First Run product mode");
  }
  // Both presentations consume OS-owned journey metadata. Windows manages
  // its own connectivity, so the device Wi-Fi setup is not a Desktop step.
  const journey = productMode === "desktop"
    ? FIRST_RUN_JOURNEY.filter((step) => step.id !== "network" && step.id !== "name")
    : FIRST_RUN_JOURNEY;
  const STEPS = journey.map((step) => step.id);
  const headerStepByJourneyId = Object.freeze({
    welcome: "idioma",
    network: "rede",
    account: "conta",
    security: "protecao",
    spaces: "espacos",
    aura: "aura",
    ready: "pronto",
  });
  const stepIndexFor = (id) => journey.findIndex((step) => step.id === id);
  // Single owner of step numbering: the rail and the eyebrow both derive
  // from the active journey, so a filtered step (Desktop has no network
  // step) never leaves the eyebrow counting a step the rail does not show.
  const headerStepsForJourney = () => FIRST_RUN_HEADER_STEPS.filter(({ id }) =>
    journey.some((step) => headerStepByJourneyId[step.id] === id));
  const stepEyebrow = (journeyId, label) => {
    const index = headerStepsForJourney()
      .findIndex(({ id }) => id === headerStepByJourneyId[journeyId]);
    return `Etapa ${index + 1} · ${label}`;
  };
  const store = assertFirstRunStateStore(stateStore);
  const initial = validateFirstRunState(store.load());
  // The completed receipt is the authority: a stale or legacy resume
  // cursor (or any other optional port) must never reopen the wizard
  // or make a finished device throw on mount.
  if (initial.completed) {
    return Object.freeze({ shown: false, destroy() {} });
  }
  const preferencePort = assertPreferenceRuntimePort(preferences);
  const networkPort = networkManagement === null ? null : assertNetworkManagementPort(networkManagement);
  const sessionPort = assertIdentitySessionPort(identitySession);
  const actionsPort = assertIdentityActionsPort(identityActions);
  const credentialsPort = identityCredentials === null ? null : assertIdentityCredentialsPort(identityCredentials);
  const localSessionPort = localSession === null ? null : assertLocalSessionPort(localSession);
  const deviceProfilePort = deviceProfile === null ? null : assertDeviceProfilePort(deviceProfile);
  const keyboardLayoutPort = keyboardLayout === null ? null : assertKeyboardLayoutPort(keyboardLayout);
  const cursorPort = resumeCursor === null ? null : assertFirstRunCursorPort(resumeCursor);
  if (firstRunAppSelection !== null && (
    firstRunAppSelection.schema !== FIRST_RUN_APP_SELECTION_SCHEMA
    || firstRunAppSelection.authority !== "none"
    || firstRunAppSelection.installedByThisPlan !== false
    || firstRunAppSelection.mayInstallWithoutVerifiedLifecycle !== false
    || !Array.isArray(firstRunAppSelection.alreadyInstalledAppIds)
    || !Array.isArray(firstRunAppSelection.eligibleCandidateAppIds)
    || !Array.isArray(firstRunAppSelection.suppressedAppIds)
    || !Array.isArray(firstRunAppSelection.unavailableAppIds)
  )) {
    throw new TypeError("First Run application overview requires a verified authority-free plan");
  }

  const documentObject = root.ownerDocument;
  const previouslyFocused = documentObject.activeElement;
  let detectedTimeZone = null;
  try {
    detectedTimeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  } catch {
    detectedTimeZone = null;
  }

  const storedRegional = preferencePort.getSnapshot();
  const resumedStep = safeFirstRunResumeStep(cursorPort?.load().step);
  const savedLocale = storedRegional[REGIONAL_LOCALE_PREFERENCE_ID];
  const savedTimeZone = storedRegional[REGIONAL_TIME_ZONE_PREFERENCE_ID];
  // Regional preferences are confirmed state with their own owner: they
  // survive an interruption at any step, including going back to welcome
  // (cursor "welcome") or a legacy "regional" cursor. Gating them on the
  // resumed step silently reset a confirmed locale/time zone to defaults.
  const draft = {
    locale: REGIONAL_LOCALE_OPTIONS.some((entry) => entry.value === savedLocale)
      ? savedLocale : initial.locale,
    timeZone: isSupportedRegionalTimeZone(savedTimeZone)
      ? savedTimeZone
      : isSupportedRegionalTimeZone(detectedTimeZone) ? detectedTimeZone : initial.timeZone,
    accountMode: null,
  };
  const selectedSpaces = new Set(["work", "personal", "creation"]);
  // Only a choice the person confirmed becomes real; "Usar agora" skips it.
  let spacesChosen = false;
  const auraDraft = {
    processOnDevice: true,
    readOpenedFiles: true,
    summarizeNotifications: true,
    useInternet: false,
  };
  let spacesMessage = "";

  syncFirstRunDocumentLocale(documentObject, draft.locale);
  const oskTranslate = (id, params) => translateSurfaceMessage(draft.locale, id, params);
  attachOnScreenKeyboard(root.ownerDocument, { translate: oskTranslate });

  const previousInert = root.inert;
  const previousAriaHidden = root.getAttribute("aria-hidden");
  root.inert = true;
  root.setAttribute("aria-hidden", "true");

  const overlay = el(documentObject, "section", "ordax-first-run");
  overlay.tabIndex = -1;
  overlay.setAttribute("role", "dialog");
  overlay.setAttribute("aria-modal", "true");
  overlay.setAttribute("aria-labelledby", "ordax-first-run-title");
  const shell = el(documentObject, "div", "ordax-first-run-shell");
  const progress = el(documentObject, "div", "ordax-first-run-progress");
  const card = el(documentObject, "main", "ordax-first-run-card");
  shell.append(progress, card);
  // PF1: the guidance is shell chrome; create once, update text
  // per render, otherwise every re-render appended stale duplicates.
  const progressGuidance = el(documentObject, "p", "ordax-first-run-guidance");
  shell.append(progressGuidance);
  overlay.append(shell);
  documentObject.body.append(overlay);

  // The cursor is observed once: locale selection and initial navigation must agree.
  // A cursor step this mode does not have (Desktop has no network step)
  // resumes at the next journey step after it, never back at welcome:
  // confirmed progress is not silently rewound by a mode change.
  const resumedCanonicalIndex = FIRST_RUN_JOURNEY.findIndex((step) => step.id === resumedStep);
  let stepIndex = stepIndexFor(resumedStep);
  if (stepIndex < 0) {
    stepIndex = journey.findIndex(
      (step) => FIRST_RUN_JOURNEY.findIndex((entry) => entry.id === step.id) > resumedCanonicalIndex,
    );
  }
  stepIndex = Math.max(0, stepIndex);
  let cursorQueue = Promise.resolve();
  let destroyed = false;
  let finishing = false;
  let networkSnapshot = null;
  let networkPending = false;
  let networkMessage = "";
  let networkValidationInvalid = false;
  let networkFeedbackTone = "information";
  let networkOrdinal = 0;
  let networkConnecting = null; // {ssid, since} async connect in flight
  let networkConnectPoll = null;
  let selectedSsid = null;
  let selectedNetworkEntry = null; // entry captured at selection time; survives transient scans
  let passwordDraft = "";
  let wifiPasswordVisible = false;
  let sessionSnapshot = sessionPort.getSnapshot();
  let actionsSnapshot = actionsPort.getSnapshot();
  let identityPending = null;
  let identityActionOrdinal = 0;
  let identityAvailabilityPending = false;
  let identityMessage = "";
  let identityValidationInvalid = false;
  let identityFeedbackTone = "information";
  let identityEmailDraft = readRememberedLoginEmail(documentObject.defaultView);
  let identityPasswordDraft = "";
  let identityFormMode = "sign-in";
  let passwordVisible = false;
  let accountLocalRequested = false;
  let selectedIdentitySubjectId = null;
  let registrationPolicy = null;
  let hostedSignupAllowed = false;
  let registrationLegalAccepted = false;
  let registrationPolicyPending = false;
  let registrationPolicyOrdinal = 0;
  let localSessionSnapshot = localSessionPort === null
    ? null
    : validateLocalSessionSnapshot(localSessionPort.getSnapshot());
  let deviceProfileSnapshot = deviceProfilePort === null ? null : deviceProfilePort.getSnapshot();
  let capabilitySnapshot = deriveFirstRunCapabilities({
    networkManagement: networkPort,
    localSession: localSessionPort,
    deviceProfile: deviceProfilePort,
    identityCredentials: credentialsPort,
    identityActionsSnapshot: actionsSnapshot,
  });
  // Single place that applies an identity-actions snapshot: the account
  // footer/switch and the derived capabilities must never read different
  // generations of it.
  const applyActionsSnapshot = (snapshot) => {
    actionsSnapshot = snapshot;
    capabilitySnapshot = deriveFirstRunCapabilities({
      networkManagement: networkPort,
      localSession: localSessionPort,
      deviceProfile: deviceProfilePort,
      identityCredentials: credentialsPort,
      identityActionsSnapshot: actionsSnapshot,
    });
    if (!capabilitySnapshot.identityRegister) {
      registrationPolicy = null;
      registrationLegalAccepted = false;
    }
  };
  let localSessionPending = false;
  let localSessionMessage = "";
  let localSessionValidationInvalid = false;
  let localSessionFeedbackTone = "information";
  let localSessionSecretDraft = "";
  let localSessionConfirmDraft = "";
  let securityMethod = "pin";
  let deviceNameDraft = deviceProfileSnapshot?.displayName ?? "";
  let deviceNamePending = false;
  let deviceNameMessage = "";
  let keyboardLayoutSnapshot = null;
  let keyboardLayoutReadFailed = false;
  let keyboardLayoutOrdinal = 0;
  let completionError = "";
  let systemTermsAccepted = false;
  let unsubscribeSession = null;
  let unsubscribeActions = null;
  let unsubscribeLocalSession = null;

  const restoreRoot = () => {
    root.inert = previousInert;
    if (previousAriaHidden === null) root.removeAttribute("aria-hidden");
    else root.setAttribute("aria-hidden", previousAriaHidden);
  };

  const close = () => {
    if (destroyed) return;
    destroyed = true;
    networkOrdinal += 1;
    networkConnectPoll?.destroy();
    networkConnectPoll = null;
    networkConnecting = null;
    selectedNetworkEntry = null;
    keyboardLayoutOrdinal += 1;
    registrationPolicyOrdinal += 1;
    identityActionOrdinal += 1;
    passwordDraft = "";
    identityPasswordDraft = "";
    selectedIdentitySubjectId = null;
    localSessionSecretDraft = "";
    localSessionConfirmDraft = "";
    unsubscribeLocalSession?.();
    unsubscribeSession?.();
    unsubscribeActions?.();
    overlay.removeEventListener("click", onClick);
    overlay.removeEventListener("input", onInput);
    overlay.removeEventListener("change", onChange);
    overlay.removeEventListener("keydown", onKeyDown);
    overlay.remove();
    restoreRoot();
    if (previouslyFocused?.isConnected && root.contains(previouslyFocused)) {
      previouslyFocused.focus?.({ preventScroll: true });
    }
  };

  // The OrdaX ring (ring-look.css) is the one ornament of every step.
  const ring = () => {
    const node = el(documentObject, "span", "ordax-ring");
    node.setAttribute("aria-hidden", "true");
    return node;
  };

  const heading = (eyebrow, title, detail) => {
    const header = el(documentObject, "header", "ordax-first-run-header");
    const titleNode = el(documentObject, "h1", "", title);
    titleNode.id = "ordax-first-run-title";
    titleNode.tabIndex = -1;
    header.append(
      ring(),
      el(documentObject, "span", "ordax-first-run-eyebrow", eyebrow),
      titleNode,
      el(documentObject, "p", "", detail),
    );
    return header;
  };

  const renderProgress = () => {
    progress.replaceChildren();
    const brand = el(documentObject, "div", "ordax-first-run-brand");
    const mark = el(documentObject, "div", "ordax-first-run-brand-mark");
    mark.append(ring(), el(documentObject, "strong", "", "OrdaX"));
    brand.append(mark, el(documentObject, "span", "", "Primeiro uso"));
    const list = el(documentObject, "ol", "ordax-first-run-steps");
    list.setAttribute("role", "list");
    const activeJourneyStep = journey[stepIndex]?.id;
    const currentHeaderStep = headerStepByJourneyId[activeJourneyStep] ?? "idioma";
    // The rail shows only the steps of the active journey. Desktop has no
    // network step (Windows manages connectivity), so "Rede" must not appear
    // there — and must not be marked done for a step the journey never visits.
    const headerSteps = headerStepsForJourney();
    const completedHeaderSteps = new Set(
      (Number.isInteger(stepIndex) ? journey.slice(0, stepIndex) : [])
        .map((step) => headerStepByJourneyId[step.id]));
    headerSteps.forEach(({ id, label }) => {
      const item = el(documentObject, "li", "", label);
      item.dataset.state = id === currentHeaderStep ? "current" : completedHeaderSteps.has(id) ? "done" : "pending";
      if (id === currentHeaderStep) item.setAttribute("aria-current", "step");
      // Done is named, not only colored: assistive tech reads the state.
      if (item.dataset.state === "done") {
        item.append(el(documentObject, "span", "ordax-first-run-sr-only", " — Concluído"));
      }
      list.append(item);
    });
    progressGuidance.textContent = translateFirstRunText(draft.locale,
      "Você pode mudar tudo isso depois em Ajustes.");
    progress.append(brand, list);
  };

  const localeField = () => {
    const field = el(documentObject, "label", "ordax-first-run-field ordax-first-run-locale");
    field.append(el(documentObject, "span", "", "Idioma"));
    const select = documentObject.createElement("select");
    select.dataset.firstRunLocale = "";
    REGIONAL_LOCALE_OPTIONS.forEach((entry) => {
      const option = documentObject.createElement("option");
      option.value = entry.value;
      option.textContent = entry.label;
      option.selected = entry.value === draft.locale;
      select.append(option);
    });
    field.append(select);
    const check = el(documentObject, "span", "ordax-first-run-field-check", "✓");
    check.setAttribute("aria-hidden", "true");
    field.append(check);
    return field;
  };

  const timeZoneOptionLabel = (entry) => {
    const region = entry.value === "America/Bahia" ? "Salvador, Bahia" : entry.label;
    let offset = "";
    try {
      const part = new Intl.DateTimeFormat("en", {
        timeZone: entry.value,
        timeZoneName: "shortOffset",
      }).formatToParts(new Date()).find((item) => item.type === "timeZoneName")?.value;
      offset = part?.replace(/^GMT$/, "UTC").replace(/^GMT([+-])/, "UTC$1").replace("-", "−") ?? "";
    } catch {
      offset = "";
    }
    return `${region}${offset ? ` · ${offset}` : ""}`;
  };

  const timeZoneField = () => {
    const field = el(documentObject, "label", "ordax-first-run-field");
    field.append(el(documentObject, "span", "", "Região e fuso"));
    const zone = documentObject.createElement("select");
    zone.dataset.firstRunTimeZone = "";
    // A detected IANA alias can be valid without being in the primary
    // platform list; keep it selectable so the select shows the draft.
    const entries = REGIONAL_TIME_ZONE_OPTIONS.some((entry) => entry.value === draft.timeZone)
      ? REGIONAL_TIME_ZONE_OPTIONS
      : [...REGIONAL_TIME_ZONE_OPTIONS, { value: draft.timeZone, label: draft.timeZone }];
    entries.forEach((entry) => {
      const option = documentObject.createElement("option");
      option.value = entry.value;
      option.textContent = timeZoneOptionLabel(entry);
      option.selected = entry.value === draft.timeZone;
      zone.append(option);
    });
    field.append(zone);
    return field;
  };

  const renderWelcome = (body) => {
    const greetings = el(documentObject, "p", "ordax-first-run-greetings", "Hello　Hola　Bonjour　Ciao");
    greetings.setAttribute("aria-hidden", "true");
    body.append(greetings);
    body.append(heading(
      "Boas-vindas",
      "Olá.",
      "Este é o seu OrdaX. Em alguns minutos ele fica com a sua cara, o seu idioma e os seus mundos.",
    ));
    const settings = el(documentObject, "section", "ordax-first-run-welcome-settings");
    settings.setAttribute("aria-label", translateFirstRunText(draft.locale, "Idioma e região"));
    settings.append(el(documentObject, "h2", "ordax-first-run-settings-title", "Idioma e região"));
    const form = el(documentObject, "div", "ordax-first-run-form");
    form.append(localeField(), timeZoneField());
    settings.append(form);
    renderKeyboardStatus(settings);
    body.append(settings);
  };

  const renderKeyboardStatus = (body) => {
    if (keyboardLayoutPort) {
      const status = el(documentObject, "details", "ordax-first-run-notice ordax-first-run-keyboard");
      status.dataset.firstRunKeyboardStatus = "";
      const summary = el(documentObject, "summary", "ordax-first-run-keyboard-summary", "Teclado");
      // The summary names the layout this session actually types with
      // (applied), never the configured one waiting for the next start:
      // the password fields below follow the applied layout.
      const summaryValue = keyboardLayoutSnapshot
        ? `${translateFirstRunText(draft.locale, keyboardLayoutOption(keyboardLayoutSnapshot.appliedLayoutId)?.label ?? keyboardLayoutSnapshot.appliedLayoutId)} · ${translateFirstRunText(draft.locale, "em uso nesta sessão")}`
        : keyboardLayoutReadFailed ? "Não disponível" : "Detectando…";
      summary.append(el(documentObject, "span", "ordax-first-run-keyboard-value", summaryValue));
      status.append(summary);
      if (keyboardLayoutSnapshot) {
        const configured = translateFirstRunText(draft.locale,
          keyboardLayoutOption(keyboardLayoutSnapshot.configuredLayoutId)?.label
          ?? keyboardLayoutSnapshot.configuredLayoutId);
        const applied = translateFirstRunText(draft.locale,
          keyboardLayoutOption(keyboardLayoutSnapshot.appliedLayoutId)?.label
          ?? keyboardLayoutSnapshot.appliedLayoutId);
        const configuredLine = el(documentObject, "p");
        configuredLine.append(
          el(documentObject, "span", "", "Layout configurado:"),
          documentObject.createTextNode(" " + configured),
        );
        const appliedLine = el(documentObject, "p");
        appliedLine.append(
          el(documentObject, "span", "", "Layout informado para esta sessão:"),
          documentObject.createTextNode(" " + applied),
        );
        status.append(configuredLine, appliedLine);
        if (keyboardLayoutSnapshot.restartRequired) {
          status.append(el(documentObject, "p", "", "A nova configuração será usada no próximo início da Surface."));
        }
      } else {
        status.append(el(
          documentObject,
          "p",
          "",
          keyboardLayoutReadFailed
            ? "Não foi possível consultar o teclado nesta sessão."
            : "Lendo configuração do teclado…",
        ));
      }
      status.append(el(
        documentObject,
        "p",
        "",
        "Informação do host nativo. Este assistente ainda não altera o teclado.",
      ));
      body.append(status);
    } else {
      const status = el(documentObject, "div", "ordax-first-run-notice ordax-first-run-keyboard");
      const summary = el(documentObject, "div", "ordax-first-run-keyboard-summary", "Teclado");
      summary.append(el(documentObject, "span", "ordax-first-run-keyboard-value", "Não disponível"));
      status.append(summary);
      body.append(status);
    }
  };

  const renderNetwork = (body) => {
    body.append(heading(
      stepEyebrow("network", "Rede"),
      "Conecte seu OrdaX.",
      "Com internet, o sistema confere atualizações e você pode entrar na sua conta. Sem rede também funciona: dá para conectar depois.",
    ));
    const panel = el(documentObject, "section", "ordax-first-run-step-panel ordax-first-run-network-panel");
    panel.append(el(documentObject, "h2", "ordax-first-run-panel-title", "Redes Wi-Fi"));
    if (!capabilitySnapshot.networkManagement) {
      const unavailable = availabilityPanel(
        documentObject,
        "Wi-Fi indisponível",
        "Não é possível configurar o Wi-Fi nesta sessão. Você pode continuar; nenhuma conexão será alterada.",
      );
      unavailable.classList.add("ordax-first-run-network-unavailable");
      const symbol = el(documentObject, "span", "ordax-first-run-network-unavailable-icon");
      symbol.innerHTML = icon("wifi", 23);
      symbol.setAttribute("aria-hidden", "true");
      unavailable.prepend(symbol);
      panel.append(unavailable);
      body.append(panel);
      return;
    }

    const toolbar = el(documentObject, "div", "ordax-first-run-network-toolbar");
    const current = el(documentObject, "div", "ordax-first-run-network-current");
    current.append(
      el(documentObject, "span", "", networkSnapshot?.currentSsid ? "Conectado" : "Wi-Fi"),
      el(documentObject, "strong", "", networkSnapshot?.currentSsid ?? (networkSnapshot ? "Sem rede conectada" : "Lendo estado…")),
    );
    const scan = action(documentObject, networkPending ? "Aguarde…" : "Procurar redes", "network-scan");
    scan.disabled = networkPending;
    toolbar.append(current, scan);
    panel.append(toolbar);

    if (networkMessage) {
      const status = markSurfaceFeedback(
        el(documentObject, "p", "ordax-first-run-status", translateFirstRunText(draft.locale, networkMessage)),
        networkFeedbackTone);
      status.id = "ordax-first-run-network-feedback";
      panel.append(status);
    }
    if (!networkSnapshot) {
      body.append(panel);
      return;
    }

    const list = el(documentObject, "div", "ordax-first-run-network-list");
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", translateFirstRunText(draft.locale, "Redes Wi-Fi"));
    // Long list rule: contract-bounded (32) and scrollable below; never
    // hide the connected/saved network behind a signal-ranked cap.
    const networks = [...networkSnapshot.networks]
      .sort((left, right) => right.signalDbm - left.signalDbm);
    if (networks.length === 0) {
      // No adapter yet is re-probable: inserting one and tapping
      // “Procurar redes” re-checks without restarting First Run.
      list.append(el(documentObject, "p", "ordax-first-run-empty",
        networkSnapshot.wifiInterface === null
          ? "Nenhuma interface Wi-Fi foi detectada. Conecte o adaptador e use “Procurar redes”."
          : "Nenhuma rede listada. Use “Procurar redes”."));
    }
    networks.forEach((entry) => {
      const button = action(documentObject, entry.ssid, "network-select");
      button.dataset.firstRunSsid = entry.ssid;
      button.dataset.selected = String(selectedSsid === entry.ssid);
      button.setAttribute("aria-pressed", String(selectedSsid === entry.ssid));
      button.disabled = networkPending || entry.connected;
      button.append(el(
        documentObject,
        "small",
        "",
        `${translateFirstRunText(draft.locale, entry.connected ? "Conectada" : entry.saved ? "Salva" : "Disponível")} · ${translateFirstRunText(draft.locale, signalLabel(entry.signalDbm))}`,
      ));
      list.append(button);
    });
    panel.append(list);

    const selected = resolveFirstRunNetworkSelection(selectedSsid, selectedNetworkEntry, networkSnapshot);
    if (selected && !selected.connected) {
      const connectForm = el(documentObject, "div", "ordax-first-run-connect");
      // Open networks carry no credential: the network-management
      // contract, the Native adapter and the broker all treat an empty
      // password as key_mgmt=NONE, and the quick panel already joins
      // them that way. A mandatory password field here made open
      // networks impossible to join from First Run.
      const openNetwork = selected.security === "open";
      const passwordField = el(documentObject, "div", "ordax-first-run-field");
      const passwordLabel = el(documentObject, "label", "", `Senha de ${selected.ssid}`);
      passwordLabel.htmlFor = "ordax-first-run-wifi-password";
      const passwordRow = el(documentObject, "div", "ordax-first-run-password-row");
      const input = documentObject.createElement("input");
      input.id = "ordax-first-run-wifi-password";
      input.type = wifiPasswordVisible ? "text" : "password";
      input.autocomplete = "off";
      input.dataset.firstRunWifiPassword = "";
      input.value = passwordDraft;
      if (networkMessage) input.setAttribute("aria-describedby", "ordax-first-run-network-feedback");
      if (networkValidationInvalid) input.setAttribute("aria-invalid", "true");
      input.disabled = networkPending;
      const reveal = action(documentObject, "", "network-password");
      reveal.innerHTML = icon(wifiPasswordVisible ? "eye-off" : "eye", 18);
      reveal.setAttribute("aria-label", translateFirstRunText(draft.locale, wifiPasswordVisible ? "Ocultar senha" : "Mostrar senha"));
      reveal.setAttribute("aria-pressed", String(wifiPasswordVisible));
      reveal.setAttribute("aria-controls", input.id);
      reveal.disabled = networkPending;
      passwordRow.append(input, reveal);
      passwordField.append(passwordLabel, passwordRow);
      const connect = action(documentObject, "Conectar", "network-connect", true);
      connect.dataset.firstRunSsid = selected.ssid;
      connect.disabled = networkPending;
      if (openNetwork) {
        connectForm.append(el(documentObject, "p", "ordax-first-run-note",
          "Rede aberta: nenhuma senha é necessária."), connect);
      } else {
        connectForm.append(passwordField, connect);
      }
      panel.append(connectForm);
    }
    body.append(panel);
  };

  const renderSecurity = (body) => {
    body.append(heading(
      stepEyebrow("security", "Proteção"),
      "Só você entra aqui.",
      productMode === "desktop"
        ? "Use um PIN ou senha local para proteger o acesso ao OrdaX Desktop. Isso não criptografa os arquivos do computador."
        : "Use um PIN ou senha local para proteger a sessão do OrdaX. A credencial fica neste dispositivo e não criptografa os arquivos do pendrive.",
    ));

    const panel = el(documentObject, "section", "ordax-first-run-step-panel ordax-first-run-security-panel");
    panel.append(el(documentObject, "h2", "ordax-first-run-panel-title", "Como desbloquear"));
    const methods = el(documentObject, "div", "ordax-first-run-security-methods");
    methods.setAttribute("role", "group");
    methods.setAttribute("aria-label", translateFirstRunText(draft.locale, "Como desbloquear"));
    const securityOptions = [
      { id: "pin", icon: "lock", title: "PIN", detail: "6 dígitos, rápido no dia a dia." },
      { id: "password", icon: "shield", title: "Senha", detail: "Mais longa, mais forte." },
      { id: "phone", icon: "phone", title: "Celular", detail: "Aprova pelo celular." },
    ];
    for (const option of securityOptions) {
      const method = action(documentObject, "", "security-method");
      method.classList.add("ordax-first-run-security-method");
      method.dataset.securityMethod = option.id;
      const selected = securityMethod === option.id
        && Boolean(capabilitySnapshot.localSession)
        && !localSessionSnapshot?.credentialConfigured;
      method.dataset.selected = String(selected);
      method.setAttribute("aria-pressed", String(selected));
      if (option.id === "phone") method.setAttribute("aria-label", translateFirstRunText(draft.locale, "Celular, indisponível nesta versão"));
      if (!capabilitySnapshot.localSession || localSessionSnapshot?.credentialConfigured || option.id === "phone") method.disabled = true;
      const methodIcon = el(documentObject, "span", "ordax-first-run-security-method-icon");
      methodIcon.innerHTML = icon(option.icon, 23);
      method.append(methodIcon, el(documentObject, "strong", "", option.title), el(documentObject, "span", "", option.detail));
      methods.append(method);
    }
    panel.append(methods);
    if (productMode === "desktop") {
      panel.append(el(documentObject, "p", "ordax-first-run-security-help",
        "Opcional: configure a proteção agora ou depois em Ajustes."));
    }
    if (!capabilitySnapshot.localSession || !localSessionSnapshot) {
      panel.append(availabilityPanel(
        documentObject,
        "Segurança local",
        "O bloqueio local não está disponível nesta sessão. Nenhum PIN ou senha será criado ao continuar.",
      ));
      body.append(panel);
      return;
    }

    if (localSessionSnapshot.credentialConfigured) {
      const configured = el(documentObject, "article", "ordax-first-run-account");
      configured.append(
        el(documentObject, "strong", "", "Bloqueio local configurado"),
        el(documentObject, "p", "", "Na próxima inicialização, use seu PIN ou senha local para desbloquear o OrdaX."),
      );
      panel.append(configured);
      body.append(panel);
      return;
    }

    const form = el(documentObject, "div", "ordax-first-run-form");
    const pinMethod = securityMethod === "pin";
    const secretField = el(documentObject, "label", "ordax-first-run-field");
    secretField.append(el(documentObject, "span", "", pinMethod ? "Crie o PIN" : "Crie a senha"));
    const secret = documentObject.createElement("input");
    secret.type = "password";
    secret.autocomplete = "new-password";
    secret.minLength = 6;
    secret.maxLength = pinMethod ? 6 : 128;
    if (pinMethod) secret.inputMode = "numeric";
    secret.value = localSessionSecretDraft;
    secret.placeholder = translateFirstRunText(draft.locale, pinMethod ? "6 dígitos" : "Mínimo de 6 caracteres");
    secret.dataset.firstRunLocalSessionSecret = "";
    if (localSessionMessage) secret.setAttribute("aria-describedby", "ordax-first-run-local-feedback");
    if (localSessionValidationInvalid) secret.setAttribute("aria-invalid", "true");
    secret.disabled = localSessionPending;
    secretField.append(secret);

    const confirmField = el(documentObject, "label", "ordax-first-run-field");
    confirmField.append(el(documentObject, "span", "", pinMethod ? "Confirme o PIN" : "Confirme a senha"));
    const confirm = documentObject.createElement("input");
    confirm.type = "password";
    confirm.autocomplete = "new-password";
    confirm.minLength = 6;
    confirm.maxLength = pinMethod ? 6 : 128;
    if (pinMethod) confirm.inputMode = "numeric";
    confirm.value = localSessionConfirmDraft;
    confirm.placeholder = translateFirstRunText(draft.locale, pinMethod ? "Repita os 6 dígitos" : "Repita a senha");
    confirm.dataset.firstRunLocalSessionConfirm = "";
    if (localSessionMessage) confirm.setAttribute("aria-describedby", "ordax-first-run-local-feedback");
    if (localSessionValidationInvalid) confirm.setAttribute("aria-invalid", "true");
    confirm.disabled = localSessionPending;
    confirmField.append(confirm);
    form.append(secretField, confirmField);
    panel.append(form);

    panel.append(el(
      documentObject,
      "p",
      "ordax-first-run-note",
      pinMethod ? "Use 6 dígitos e repita exatamente o mesmo PIN." : "Use pelo menos 6 caracteres e repita exatamente a mesma senha.",
    ));
    if (productMode === "usb") {
      panel.append(el(
        documentObject,
        "p",
        "ordax-first-run-note",
        "Para manter a Conta OrdaX conectada após reiniciar o USB, use uma senha local forte com pelo menos 16 caracteres. PIN curto desbloqueia apenas a tela.",
      ));
    }
    panel.append(el(
      documentObject,
      "p",
      "ordax-first-run-note",
      "Deixe os dois campos vazios para continuar sem bloqueio autenticado. Você poderá configurar depois em Ajustes.",
    ));
    if (localSessionMessage) {
      const status = markSurfaceFeedback(
        el(documentObject, "p", "ordax-first-run-status", localSessionMessage), localSessionFeedbackTone);
      status.id = "ordax-first-run-local-feedback";
      panel.append(status);
    }
    body.append(panel);
  };

  const renderAccount = (body) => {
    const signedIn = sessionSnapshot.state === "signed-in";
    const registering = identityFormMode === "register" && capabilitySnapshot.identityRegister;
    const hero = heading(
      stepEyebrow("account", "Conta"),
      "Seu OrdaX, em todo lugar.",
      signedIn
        ? "Confira a conta que será usada neste OrdaX e continue a configuração."
        : productMode === "desktop" ? "Use o Desktop sem conta ou entre na sua Conta OrdaX." : "Entre com a mesma conta que você usa na Web. Se preferir, configure agora e entre depois.",
    );
    const devices = el(documentObject, "div", "ordax-first-run-account-devices");
    for (const [name, label] of [["desktop", "Notebook"], ["phone", "Celular"], ["globe", "Web"]]) {
      const device = el(documentObject, "span", "ordax-first-run-account-device");
      device.innerHTML = icon(name, 18);
      device.append(documentObject.createTextNode(translateFirstRunText(draft.locale, label)));
      devices.append(device);
    }
    hero.append(devices);
    body.append(hero);
    const panel = el(documentObject, "section", "ordax-first-run-step-panel ordax-first-run-account-panel");
    panel.append(el(documentObject, "h2", "ordax-first-run-panel-title",
      signedIn ? "Conta conectada" : registering ? "Criar conta" : "Como deseja começar?"));
    if (productMode === "desktop" && !signedIn) {
      const choice = el(documentObject, "section", "ordax-first-run-local-choice");
      choice.setAttribute("aria-label", translateFirstRunText(draft.locale, "Usar sem conta"));
      const description = el(documentObject, "div", "ordax-first-run-local-copy");
      description.append(
        el(documentObject, "strong", "", "Usar sem conta"),
        el(documentObject, "p", "", "Comece agora. Conecte sua conta depois em Ajustes."),
      );
      const local = action(documentObject, "Continuar sem conta", "account-local");
      local.classList.add("ordax-first-run-local-choice-action");
      local.disabled = identityPending !== null;
      choice.append(description, local);
      panel.append(choice);
    }
    if (signedIn) {
      const state = el(documentObject, "article", "ordax-first-run-account");
      const avatar = el(documentObject, "span", "ordax-first-run-avatar");
      avatar.textContent = Array.from(sessionSnapshot.displayName.trim())[0]?.toLocaleUpperCase() || "O";
      avatar.setAttribute("aria-hidden", "true");
      const identity = el(documentObject, "div", "ordax-first-run-account-identity");
      const name = el(documentObject, "strong");
      name.textContent = sessionSnapshot.displayName;
      identity.append(el(documentObject, "span", "ordax-first-run-connected", "Conta conectada"), name);
      if (sessionSnapshot.email) {
        const email = el(documentObject, "p");
        email.textContent = sessionSnapshot.email;
        identity.append(email);
      }
      state.append(avatar, identity);
      panel.append(state);
      // Keep account management accessible without a second setup dashboard.
      const manage = el(documentObject, "a", "ordax-first-run-account-link", "Abrir Minha conta na Web");
      manage.href = "https://ordax.com.br/conta/";
      manage.target = "_blank";
      manage.rel = "noopener noreferrer";
      panel.append(manage);
      panel.append(el(documentObject, "p", "ordax-first-run-account-help",
        "Sua conta está identificada. Agora você pode configurar a proteção local e revisar suas escolhas."));
      if (isIdentityActionSupported(actionsSnapshot, "sign-out")) {
        const change = action(documentObject, identityPending === "sign-out" ? "Saindo…" : "Usar outra conta", "account-switch");
        change.classList.add("ordax-first-run-action-quiet");
        change.disabled = identityPending !== null;
        panel.append(change);
      }
    } else if (sessionSnapshot.state === "signed-out" && capabilitySnapshot.identityCredentials) {
      const form = el(documentObject, "div", "ordax-first-run-form ordax-first-run-credentials");
      const emailField = el(documentObject, "label", "ordax-first-run-field");
      emailField.append(el(documentObject, "span", "", "E-mail"));
      const email = documentObject.createElement("input");
      email.type = "email";
      email.autocomplete = "username";
      email.inputMode = "email";
      email.spellcheck = false;
      email.required = true;
      email.maxLength = 320;
      email.value = identityEmailDraft;
      email.dataset.firstRunIdentityEmail = "";
      if (identityMessage) email.setAttribute("aria-describedby", "ordax-first-run-identity-feedback");
      if (identityValidationInvalid) email.setAttribute("aria-invalid", "true");
      email.disabled = identityPending !== null;
      emailField.append(email);
      const passwordField = el(documentObject, "div", "ordax-first-run-field");
      const passwordLabel = el(documentObject, "label", "", "Senha");
      passwordLabel.htmlFor = "ordax-first-run-password";
      const passwordRow = el(documentObject, "div", "ordax-first-run-password-row");
      const password = documentObject.createElement("input");
      password.id = "ordax-first-run-password";
      password.type = passwordVisible ? "text" : "password";
      password.autocomplete = registering ? "new-password" : "current-password";
      password.required = true;
      password.maxLength = 1024;
      password.value = identityPasswordDraft;
      password.dataset.firstRunIdentityPassword = "";
      if (identityMessage) password.setAttribute("aria-describedby", "ordax-first-run-identity-feedback");
      if (identityValidationInvalid) password.setAttribute("aria-invalid", "true");
      password.disabled = identityPending !== null;
      const reveal = action(documentObject, passwordVisible ? "Ocultar" : "Mostrar", "account-password");
      reveal.setAttribute("aria-label", translateFirstRunText(draft.locale, passwordVisible ? "Ocultar senha" : "Mostrar senha"));
      reveal.setAttribute("aria-pressed", String(passwordVisible));
      reveal.setAttribute("aria-controls", password.id);
      reveal.disabled = identityPending !== null;
      passwordRow.append(password, reveal);
      passwordField.append(passwordLabel, passwordRow);
      form.append(emailField, passwordField);
      if (registering) {
        if (registrationPolicy) {
          const legal = el(documentObject, "div", "ordax-first-run-legal");
          legal.append(el(documentObject, "strong", "", "Antes de criar sua conta"),
            el(documentObject, "p", "", "Leia os Termos e a Política de Privacidade. Este aceite pertence ao cadastro, não às preferências do dispositivo."));
          const links = el(documentObject, "div", "ordax-first-run-legal-links");
          for (const [label, doc] of [["Termos", registrationPolicy.terms], ["Privacidade", registrationPolicy.privacy]]) {
            const link = el(documentObject, "a", "", label);
            link.href = doc.url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            links.append(link);
          }
          const acceptance = el(documentObject, "label", "ordax-first-run-legal-acceptance");
          const checkbox = documentObject.createElement("input");
          checkbox.type = "checkbox";
          checkbox.checked = registrationLegalAccepted;
          checkbox.dataset.firstRunRegistrationLegalAcceptance = "";
          checkbox.disabled = identityPending !== null;
          acceptance.append(checkbox, el(documentObject, "span", "", "Li e aceito os documentos vigentes indicados acima."));
          legal.append(links, acceptance);
          form.append(legal);
        } else {
          form.append(el(documentObject, "p", "ordax-first-run-note",
            registrationPolicyPending ? "Carregando os documentos do cadastro…" : "Cadastro indisponível agora. Você pode entrar em uma conta existente ou continuar sem conta."));
        }
      }
      if (productMode === "desktop") {
        const login = el(documentObject, "section", "ordax-first-run-sign-in");
        login.append(
          el(documentObject, "h2", "ordax-first-run-sign-in-heading",
            registering ? "Criar conta" : "Entrar com a Conta OrdaX"),
          form,
        );
        panel.append(login);
      } else {
        panel.append(form);
      }
      if (capabilitySnapshot.identityRegister) {
        const mode = action(documentObject, registering ? "Já tenho conta" : "Criar conta", "account-mode");
        mode.classList.add("ordax-first-run-action-quiet");
        mode.disabled = identityPending !== null;
        panel.append(mode);
      } else if (hostedSignupAllowed) {
        const hostedRegistration = el(
          documentObject, "a", "ordax-first-run-action ordax-first-run-action-quiet", "Criar conta no site OrdaX",
        );
        hostedRegistration.href = HOSTED_ACCOUNT_SIGNUP_URL;
        hostedRegistration.target = "_blank";
        hostedRegistration.rel = "noopener noreferrer";
        hostedRegistration.dataset.firstRunHostedSignup = "";
        panel.append(hostedRegistration);
        panel.append(el(documentObject, "p", "ordax-first-run-account-help",
          "O cadastro é protegido pelo site oficial. Após confirmar seu e-mail, volte ao OrdaX e entre na sua conta. Você também pode continuar sem conta."));
      } else {
        panel.append(el(documentObject, "p", "ordax-first-run-account-help",
          "Novos cadastros ainda não estão disponíveis. Entre em uma conta existente ou continue sem conta."));
      }
    } else {
      panel.append(availabilityPanel(documentObject, "Conta indisponível no momento",
        "Verifique sua conexão e tente novamente. Você também pode terminar a configuração sem conta."));
      const retry = action(documentObject, identityAvailabilityPending ? "Verificando conta…" : "Tentar novamente", "account-refresh");
      retry.disabled = identityAvailabilityPending || identityPending !== null;
      const recovery = el(documentObject, "div", "ordax-first-run-account-actions");
      recovery.append(retry);
      if (STEPS.includes("network")) {
        const network = action(documentObject, "Revisar conexão", "account-network");
        network.disabled = identityPending !== null;
        recovery.append(network);
      }
      panel.append(recovery);
    }
    if (!registering) {
      const legal = el(documentObject, "details", "ordax-first-run-account-documents");
      legal.append(el(documentObject, "summary", "", "Termos e privacidade"));
      const links = el(documentObject, "div", "ordax-first-run-legal-links");
      for (const [label, url] of [[
        translateFirstRunText(draft.locale, "Termos"),
        "https://ordax.com.br/termos/",
      ], [
        translateFirstRunText(draft.locale, "Privacidade"),
        "https://ordax.com.br/privacidade/",
      ]]) {
        const link = el(documentObject, "a", "", label);
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        links.append(link);
      }
      legal.append(links, el(documentObject, "p", "", "Consulte os documentos da Conta OrdaX. As opções de Memória e privacidade do dispositivo ficam em Ajustes e nos recursos correspondentes."));
      panel.append(legal);
    }
    // First Run asks only for identity. Profile, plan and sync live in Account/Settings.
    if (identityAvailabilityPending) {
      const status = el(documentObject, "p", "ordax-first-run-status", "Verificando conta…");
      status.setAttribute("role", "status");
      status.setAttribute("aria-live", "polite");
      panel.append(status);
    }
    if (identityMessage) {
      const status = markSurfaceFeedback(
        el(documentObject, "p", "ordax-first-run-status", identityMessage), identityFeedbackTone);
      status.id = "ordax-first-run-identity-feedback";
      panel.append(status);
    }
    body.append(panel);
  };
  // Note: there is no standalone "device name" step in FIRST_RUN_JOURNEY
  // (it only has welcome/network/account/security/spaces/aura/ready, as
  // pinned by tests/test_first_run_journey_ssot.mjs). Device naming is
  // asked inline on the Ready step below; it is never its own page.

  const renderSpaces = (body) => {
    body.append(heading(
      stepEyebrow("spaces", "Espaços"),
      "Como você vai usar o OrdaX?",
      localSpaces
        ? "Cada escolha vira um Espaço, com a sua própria pasta de arquivos."
        : "Cada escolha vira um Espaço, com seus apps, arquivos e memória da Aura separados.",
    ));
    const gallery = el(documentObject, "section", "ordax-first-run-spaces");
    gallery.setAttribute("aria-label", translateFirstRunText(draft.locale, "Escolha seus Espaços"));
    const count = el(documentObject, "strong", "ordax-first-run-spaces-count", selectedSpaces.size === 1 ? "1 escolhido" : `${selectedSpaces.size} escolhidos`);
    gallery.append(count);
    const cards = el(documentObject, "div", "ordax-first-run-space-cards");
    const options = [
      { id: "work", title: "Trabalho", description: "Clientes, projetos e o Forge.", image: "ordax-web-wallpaper.jpg" },
      { id: "personal", title: "Pessoal", description: "Fotos, música e a casa.", image: "demo-salvador-3.jpg" },
      { id: "creation", title: "Criação", description: "Design, fotografia e som.", image: "demo-salvador-2.jpg" },
      { id: "study", title: "Estudo", description: "Cursos, leituras e anotações.", image: "ordax-landscape.jpg" },
      { id: "family", title: "Família", description: "Compartilhado com quem você convidar.", image: "demo-salvador-1.jpg" },
    ];
    for (const option of options) {
      const selected = selectedSpaces.has(option.id);
      const card = action(documentObject, "", "spaces-toggle");
      card.classList.add("ordax-first-run-space-card");
      card.dataset.spaceId = option.id;
      card.dataset.selected = String(selected);
      card.setAttribute("aria-pressed", String(selected));
      card.style.backgroundImage = `linear-gradient(180deg, rgb(8 14 15 / 38%) 0%, rgb(8 14 15 / 74%) 52%, rgb(8 14 15 / 92%) 100%), url("${new URL(`../workspace/assets/${option.image}`, import.meta.url).href}")`;
      const marker = el(documentObject, "span", "ordax-first-run-space-marker", selected ? "✓" : "");
      marker.setAttribute("aria-hidden", "true");
      card.append(marker, el(documentObject, "strong", "", option.title), el(documentObject, "span", "", option.description));
      cards.append(card);
    }
    gallery.append(cards);
    const prompt = el(documentObject, "div", "ordax-first-run-spaces-prompt");
    const promptIcon = el(documentObject, "span", "ordax-first-run-spaces-aura-icon");
    promptIcon.innerHTML = icon("aura", 22);
    prompt.append(
      promptIcon,
      el(documentObject, "p", "", "Prefere descrever? A entrada por voz ainda não está disponível nesta jornada."),
    );
    const describe = action(documentObject, "Descrever minha rotina", "spaces-describe");
    describe.classList.add("ordax-first-run-spaces-describe");
    describe.disabled = true;
    describe.title = translateFirstRunText(draft.locale, "Entrada por voz ainda não está disponível");
    prompt.append(describe);
    gallery.append(prompt);
    if (spacesMessage) gallery.append(el(documentObject, "p", "ordax-first-run-note", spacesMessage));
    body.append(gallery);
  };

  const renderAura = (body) => {
    const hero = heading(
      stepEyebrow("aura", "Aura e privacidade"),
      "Esta é a Aura.",
      "Ela resume, procura, organiza e faz por você dentro do OrdaX. Você decide até onde ela vai.",
    );
    const emblem = el(documentObject, "span", "ordax-first-run-step-emblem ordax-first-run-aura-emblem");
    emblem.innerHTML = icon("aura", 38);
    emblem.setAttribute("aria-hidden", "true");
    hero.querySelector(".ordax-ring").append(emblem);
    body.append(hero);
    const example = el(documentObject, "div", "ordax-first-run-aura-example");
    example.append(
      el(documentObject, "strong", "", "Experimente:"),
      documentObject.createTextNode(translateFirstRunText(draft.locale, " “Aura, organize as fotos do celular por lugar.”")),
    );
    body.append(example);
    const panel = el(documentObject, "section", "ordax-first-run-aura-panel");
    panel.append(el(documentObject, "h2", "", "O que a Aura pode fazer"));
    const rows = [
      { id: "processOnDevice", icon: "desktop", title: "Processar neste dispositivo", detail: "Quando possível, nada sai da sua máquina.", type: "toggle" },
      { id: "spaceMemory", icon: "central", title: "Memória separada por Espaço", detail: "O que ela aprende no Trabalho não aparece no Pessoal.", value: "sempre", type: "fixed" },
      { id: "readOpenedFiles", icon: "file", title: "Ler arquivos que você abrir", detail: "Outros arquivos sempre pedem permissão.", type: "toggle" },
      { id: "summarizeNotifications", icon: "bell", title: "Resumir notificações", detail: "Agrupa o que pode esperar.", type: "toggle" },
      { id: "useInternet", icon: "globe", title: "Usar a internet para responder", detail: "Mostra as fontes de cada resposta.", type: "toggle" },
      { id: "externalActions", icon: "shield", title: "Enviar algo para fora", detail: "Mensagens, compras e envios sempre pedem você.", value: "sempre", type: "fixed" },
    ];
    const list = el(documentObject, "div", "ordax-first-run-aura-list");
    for (const row of rows) {
      const item = el(documentObject, "div", "ordax-first-run-aura-row");
      const itemIcon = el(documentObject, "span", "ordax-first-run-aura-row-icon");
      itemIcon.innerHTML = icon(row.icon, 20);
      const copy = el(documentObject, "div", "ordax-first-run-aura-row-copy");
      copy.append(el(documentObject, "strong", "", row.title), el(documentObject, "p", "", row.detail));
      let control;
      if (row.type === "fixed") {
        control = el(documentObject, "span", "ordax-first-run-aura-fixed", row.value);
        const lockIcon = el(documentObject, "span", "ordax-first-run-aura-lock-icon");
        lockIcon.innerHTML = icon("lock", 14);
        control.insertBefore(lockIcon, control.firstChild);
      } else {
        const enabled = auraDraft[row.id] === true;
        control = action(documentObject, "", "aura-toggle");
        control.classList.add("ordax-first-run-switch");
        control.dataset.auraSetting = row.id;
        control.dataset.enabled = String(enabled);
        control.setAttribute("role", "switch");
        control.setAttribute("aria-checked", String(enabled));
        control.setAttribute("aria-label", translateFirstRunText(draft.locale, row.title));
        copy.classList.add("ordax-first-run-aura-row-copy-toggle");
        copy.addEventListener("click", () => control.click());
      }
      item.append(itemIcon, copy, control);
      list.append(item);
    }
    panel.append(list);
    panel.append(el(documentObject, "p", "ordax-first-run-aura-draft-note",
      "Estas opções são uma prévia desta jornada. Elas não concedem acesso nem alteram permissões do sistema."));
    body.append(panel);
  };

  // "Pessoal" is the computer's own Space and is always there.
  const SPACE_NAMES = Object.freeze({ work: "Trabalho", creation: "Criação", study: "Estudo", family: "Família" });
  const chosenSpaceNames = () => ["Pessoal", ...Object.keys(SPACE_NAMES).filter((id) => spacesChosen && selectedSpaces.has(id)).map((id) => SPACE_NAMES[id])]
    .map((name) => translateFirstRunText(draft.locale, name));
  const createChosenSpaces = async () => {
    for (const name of localSpaces ? chosenSpaceNames().slice(1) : []) {
      // One that cannot be made now never holds back the way in.
      try { await localSpaces.create(name); } catch { /* it can be made later, on the top line */ }
    }
  };

  const renderReady = (body) => {
    const hero = heading(
      "Tudo pronto",
      "Tudo pronto.",
      productMode === "desktop"
        ? "Confira suas escolhas para começar a usar o OrdaX Desktop."
        : "Confira suas escolhas. Ao concluir, o OrdaX registra a configuração neste pendrive.",
    );
    const emblem = el(documentObject, "span", "ordax-first-run-step-emblem ordax-first-run-ready-emblem", "✓");
    emblem.setAttribute("aria-hidden", "true");
    hero.querySelector(".ordax-ring").append(emblem);
    body.append(hero);
    const panel = el(documentObject, "section", "ordax-first-run-step-panel ordax-first-run-ready-panel");
    panel.append(el(documentObject, "h2", "ordax-first-run-panel-title", "Seu OrdaX"));
    const summary = el(documentObject, "dl", "ordax-first-run-summary");
    const localeLabel = REGIONAL_LOCALE_OPTIONS.find((entry) => entry.value === draft.locale)?.label ?? draft.locale;
    [
      ["Idioma", localeLabel],
      ["Fuso", draft.timeZone],
      ["Bloqueio", localSessionSnapshot?.credentialConfigured ? "PIN/senha local" : "Não configurado"],
      ["Conta", draft.accountMode === "identity" ? sessionSnapshot.displayName : "Somente local"],
      ["Espaços", localSpaces ? chosenSpaceNames().join(", ") : selectedSpaces.size === 1 ? "1 sugestão escolhida; ainda não criada" : `${selectedSpaces.size} sugestões escolhidas; ainda não criadas`],
      ["Aura", "Prévia de preferências; permissões inalteradas"],
      ...(STEPS.includes("name") ? [["Dispositivo", deviceProfileSnapshot?.displayName ?? "Nome gerenciado pelo sistema"]] : []),
      ["Execução", productMode === "desktop" ? "OrdaX Desktop" : productMode === "native-disk" ? "OrdaX instalado" : "Pendrive USB"],
    ].forEach(([key, value]) => {
      summary.append(el(documentObject, "dt", "", key), el(documentObject, "dd", "", value));
    });
    panel.append(summary);
    const preview = el(documentObject, "div", "ordax-first-run-ready-spaces");
    for (const option of [
      { id: "work", title: "Trabalho", image: "ordax-web-wallpaper.jpg" },
      { id: "personal", title: "Pessoal", image: "demo-salvador-3.jpg" },
      { id: "creation", title: "Criação", image: "demo-salvador-2.jpg" },
      { id: "study", title: "Estudo", image: "ordax-landscape.jpg" },
      { id: "family", title: "Família", image: "demo-salvador-1.jpg" },
    ]) {
      if (!selectedSpaces.has(option.id)) continue;
      const tile = el(documentObject, "div", "ordax-first-run-ready-space", option.title);
      tile.style.backgroundImage = `linear-gradient(0deg,rgb(7 13 17 / 88%),rgb(7 13 17 / 74%) 55%,transparent 92%), url("${new URL(`../workspace/assets/${option.image}`, import.meta.url).href}")`;
      preview.append(tile);
    }
    panel.append(el(documentObject, "strong", "ordax-first-run-ready-spaces-title", "Seus Espaços"), preview);
    if (!STEPS.includes("name") && capabilitySnapshot.deviceProfile && deviceProfilePort && deviceProfileSnapshot) {
      const field = el(documentObject, "label", "ordax-first-run-field");
      field.append(el(documentObject, "span", "", "Nome do dispositivo (opcional)"));
      const input = documentObject.createElement("input");
      input.type = "text";
      input.maxLength = 120;
      input.autocomplete = "off";
      input.setAttribute("spellcheck", "false");
      input.value = deviceNameDraft;
      input.dataset.firstRunDeviceName = "";
      input.disabled = finishing;
      field.append(input);
      panel.append(field);
    }
    const terms = el(documentObject, "section", "ordax-first-run-system-terms");
    terms.setAttribute("aria-labelledby", "ordax-system-terms-title");
    const title = el(documentObject, "strong", "", "Termos de Uso do OrdaX OS");
    title.id = "ordax-system-terms-title";
    const document = el(documentObject, "details", "ordax-first-run-terms-document");
    document.append(el(documentObject, "summary", "", "Ler os termos do sistema"));
    const version = el(documentObject, "p", "ordax-first-run-terms-version", "Versão provisória · documento em elaboração");
    version.id = "ordax-system-terms-version";
    const versionId = el(documentObject, "small");
    versionId.textContent = SYSTEM_TERMS_DOCUMENT.version;
    document.append(versionId);
    for (const section of SYSTEM_TERMS_DOCUMENT.sections) {
      document.append(el(documentObject, "h2", "", section.title), el(documentObject, "p", "", section.text));
    }
    const choice = el(documentObject, "label", "ordax-first-run-system-terms-choice");
    const checkbox = documentObject.createElement("input");
    checkbox.type = "checkbox";
    checkbox.required = false;
    checkbox.checked = systemTermsAccepted;
    checkbox.disabled = finishing;
    checkbox.dataset.firstRunSystemTermsAcceptance = "";
    checkbox.setAttribute("aria-describedby", version.id);
    choice.append(checkbox, el(documentObject, "span", "", "Li e aceito os Termos de Uso do OrdaX OS nesta versão provisória (opcional; não bloqueia a entrada)."));
    terms.append(title, version, document, choice);
    panel.append(terms);
    if (firstRunAppSelection !== null) {
      const appSummary = el(documentObject, "details", "ordax-first-run-essentials");
      appSummary.dataset.firstRunEssentials = "";
      appSummary.append(el(documentObject, "summary", "", "Aplicativos essenciais"));
      for (const [label, count] of [
        ["Aplicativos independentes verificados:", firstRunAppSelection.alreadyInstalledAppIds.length],
        ["Candidatos verificados para futura distribuição:", firstRunAppSelection.eligibleCandidateAppIds.length],
        ["Removidos ou fora desta configuração:", firstRunAppSelection.suppressedAppIds.length],
        ["Distribuição ainda não verificada:", firstRunAppSelection.unavailableAppIds.length],
      ]) {
        const line = el(documentObject, "p", "", label);
        line.append(documentObject.createTextNode(` ${count}`));
        appSummary.append(line);
      }
      appSummary.append(el(documentObject, "p", "",
        "Esta lista é informativa e não instala aplicativos. Aplicativos integrados fora do catálogo verificado não entram nesta contagem."
      ));
      panel.append(appSummary);
    }
    if (completionError) {
      const error = el(documentObject, "p", "ordax-first-run-error", completionError);
      error.setAttribute("role", "alert");
      panel.append(error);
    }
    body.append(panel);
  };

  const render = () => {
    if (destroyed) return;
    const sameStep = overlay.dataset.firstRunStep === STEPS[stepIndex];
    const previousReading = sameStep
      ? captureFirstRunReadingState(card.querySelector(".ordax-first-run-body")) : null;
    const previousRailScroll = progress.querySelector(".ordax-first-run-steps")?.scrollLeft ?? 0;
    const previousFocus = captureFirstRunFocus(overlay, documentObject.activeElement);
    renderProgress();
    card.replaceChildren();
    const body = el(documentObject, "div", "ordax-first-run-body");
    const step = STEPS[stepIndex];
    overlay.dataset.firstRunStep = step;
    if (step === "welcome") renderWelcome(body);
    else if (step === "network") renderNetwork(body);
    else if (step === "security") renderSecurity(body);
    else if (step === "account") renderAccount(body);
    else if (step === "spaces") renderSpaces(body);
    else if (step === "aura") renderAura(body);
    else renderReady(body);

    const footer = el(documentObject, "footer", "ordax-first-run-footer");
    // Network is optional in First Run. A slow status, scan, or connection
    // request must not prevent the user from continuing offline or opening
    // another step; network controls themselves remain disabled while pending.
    const busy = identityPending !== null || (step === "account" && identityAvailabilityPending) || localSessionPending || deviceNamePending;
    if (stepIndex > 0 && !finishing) {
      const back = action(documentObject, "Voltar", "back");
      back.disabled = busy;
      footer.append(back);
    }
    if (step === "account") {
      const signedIn = sessionSnapshot.state === "signed-in";
      const registering = identityFormMode === "register" && capabilitySnapshot.identityRegister;
      // Desktop provides one visible local-use action in the account body; USB retains its footer.
      if (signedIn || productMode !== "desktop") {
        const local = action(documentObject, signedIn ? "Sair e continuar sem conta" : "Continuar sem conta", "account-local",
        !signedIn && !capabilitySnapshot.identitySignIn && !capabilitySnapshot.identityRegister);
      // A slow or unavailable account probe must not hold the local setup path
      // hostage. Only an active identity action or a signed-in session that
      // cannot be ended should block this choice.
      local.disabled = identityPending !== null
        || (signedIn && !isIdentityActionSupported(actionsSnapshot, "sign-out"));
        footer.append(local);
      }
      if (signedIn || (sessionSnapshot.state === "signed-out"
        && (capabilitySnapshot.identitySignIn || capabilitySnapshot.identityRegister))) {
        const primary = action(documentObject,
          signedIn ? "Continuar com esta conta" : identityPending !== null ? "Aguarde…" : registering ? "Criar conta" : "Entrar",
          signedIn ? "account-identity" : registering ? "account-register" : "account-sign-in", true);
        primary.disabled = busy || (!signedIn && (registering
          ? !registrationPolicy || !registrationLegalAccepted || registrationPolicyPending
          : !capabilitySnapshot.identitySignIn));
        footer.append(primary);
      }
    } else {
      const label = step === "spaces"
        ? (selectedSpaces.size === 1 ? "Criar 1 Espaço" : `Criar ${selectedSpaces.size} Espaços`)
        : step === "ready"
        ? finishing ? "Salvando…" : productMode === "desktop" ? "Começar a usar o OrdaX" : "Entrar no OrdaX"
        : step === "welcome" ? "Começar"
        : step === "network" && !networkSnapshot?.currentSsid ? "Continuar offline" : "Continuar";
      const next = action(documentObject, label, step === "ready" ? "finish" : "next", true);
      next.disabled = finishing || busy;
      footer.append(next);
    }
    // Direct tool, zero typing: "Usar agora" is visible from the first
    // step and completes with the chosen locale/zone, local-only, no PIN.
    // After a save failure, "Entrar mesmo assim" is always available.
    if (!finishing && step !== "ready") {
      const useNow = action(documentObject, "Usar agora", "use-now");
      footer.prepend(useNow);
    }
    if (completionError && !finishing) {
      const enterAnyway = action(documentObject, "Entrar mesmo assim", "enter-anyway", true);
      footer.append(enterAnyway);
    }
    if (step === "welcome") {
      body.querySelector(".ordax-first-run-welcome-settings")?.append(footer);
      card.append(body);
    } else if (["network", "account", "security", "aura"].includes(step)) {
      body.querySelector(".ordax-first-run-step-panel, .ordax-first-run-aura-panel")?.append(footer);
      card.append(body);
    } else if (step === "ready") {
      card.append(body, footer);
    } else {
      card.append(body, footer);
    }
    if (sameStep) restoreFirstRunReadingState(body, previousReading);
    const rail = progress.querySelector(".ordax-first-run-steps");
    if (rail) rail.scrollLeft = previousRailScroll;
    restoreFirstRunFocus(overlay, previousFocus);
  };

  const refreshKeyboardLayout = async () => {
    if (!keyboardLayoutPort || destroyed) return;
    const ordinal = ++keyboardLayoutOrdinal;
    try {
      const snapshot = validateKeyboardLayoutSnapshot(await keyboardLayoutPort.read());
      if (destroyed || ordinal !== keyboardLayoutOrdinal) return;
      keyboardLayoutSnapshot = snapshot;
      keyboardLayoutReadFailed = false;
    } catch {
      if (destroyed || ordinal !== keyboardLayoutOrdinal) return;
      keyboardLayoutSnapshot = null;
      keyboardLayoutReadFailed = true;
    }
    if (!destroyed && STEPS[stepIndex] === "welcome") render();
  };

  // Wi-Fi may become available only after the initial account probe.
  // Refresh through the EXISTING identity/session owners when the account
  // step opens, and allow explicit retry after clock/DNS recover. Never
  // infer a session from Wi-Fi connectivity or cache provider credentials.
  const refreshIdentityAvailability = async () => {
    if (destroyed || identityPending !== null || identityAvailabilityPending) return;
    identityAvailabilityPending = true;
    if (STEPS[stepIndex] === "account") render();
    try {
      await sessionPort.refresh();
      await actionsPort.refresh();
    } catch {
      // Keep local/offline first use available, without a fake identity.
    } finally {
      if (!destroyed) {
        identityAvailabilityPending = false;
        if (STEPS[stepIndex] === "account") render();
      }
    }
  };

  const go = (nextIndex) => {
    if (STEPS[stepIndex] === "welcome" && nextIndex > stepIndex) {

      // Region data has one authority: the regular preference runtime.
      // The navigation cursor never duplicates these values.
      preferencePort.set(REGIONAL_LOCALE_PREFERENCE_ID, draft.locale);
      preferencePort.set(REGIONAL_TIME_ZONE_PREFERENCE_ID, draft.timeZone);
    }
    // AH=B: leaving a step clears its message; a result that arrives
    // during the absence sets it again and shows on return.
    if (STEPS[stepIndex] === "network") {
      passwordDraft = "";
      networkValidationInvalid = false;
      networkMessage = "";
    }
    if (STEPS[stepIndex] === "account") {
      identityPasswordDraft = "";
      passwordVisible = false;
      identityMessage = "";
      identityValidationInvalid = false;
    }
    if (STEPS[stepIndex] === "spaces") spacesMessage = "";
    if (STEPS[stepIndex] === "spaces" && nextIndex > stepIndex) spacesChosen = true;
    if (STEPS[stepIndex] === "name") deviceNameMessage = "";
    if (STEPS[stepIndex] === "security") {
      localSessionSecretDraft = "";
      localSessionConfirmDraft = "";
      localSessionMessage = "";
      localSessionValidationInvalid = false;
    }
    stepIndex = Math.max(0, Math.min(STEPS.length - 1, nextIndex));
    if (cursorPort) {
      const safeStep = safeFirstRunResumeStep(STEPS[stepIndex]);
      cursorQueue = cursorQueue.catch(() => {}).then(() => cursorPort.save(safeStep));
      void cursorQueue.catch(() => {});
    }
    completionError = "";
    render();
    overlay.querySelector("#ordax-first-run-title")?.focus({ preventScroll: true });
    if (STEPS[stepIndex] === "network" && networkPort && networkSnapshot === null) {
      void refreshNetwork(false);
    }
    if (STEPS[stepIndex] === "account" && sessionSnapshot.state === "unavailable") {
      void refreshIdentityAvailability();
    }
    if (STEPS[stepIndex] === "account" && sessionSnapshot.state === "signed-out" && capabilitySnapshot.registrationPolicy) {
      void refreshRegistrationPolicy();
    }
  };

  const refreshNetwork = async (scan) => {
    if (!networkPort || destroyed || networkPending) return;
    const ordinal = ++networkOrdinal;
    networkPending = true;
    networkFeedbackTone = "information";
    networkValidationInvalid = false;
    networkMessage = scan ? networkManagementActionMessage("scan", 0) : "Lendo estado do Wi-Fi…";
    render();
    try {
      networkSnapshot = await (scan ? networkPort.scan() : networkPort.status());
      if (destroyed || ordinal !== networkOrdinal) return;
      networkMessage = scan ? networkManagementActionMessage("scan", 1) : "";
      // A sample that omits the selected SSID is not proof the network is
      // gone (see resolveFirstRunNetworkSelection): never destroy the
      // selection or the typed password on a transient scan. Refresh the
      // retained entry when this sample does carry it.
      if (selectedSsid) {
        const live = networkSnapshot.networks.find((entry) => entry.ssid === selectedSsid);
        if (live) selectedNetworkEntry = live;
      }
    } catch (error) {
      if (destroyed || ordinal !== networkOrdinal) return;
      networkFeedbackTone = "attention";
      networkMessage = scan
        ? networkManagementFailureMessage("scan", error)
        : "O Wi-Fi não pôde ser lido. Você pode continuar offline.";
    } finally {
      if (!destroyed && ordinal === networkOrdinal) {
        networkPending = false;
        render();
      }
    }
  };

  const connectNetwork = async (ssid, password) => {
    if (!networkPort || destroyed || networkPending) return;
    const ordinal = ++networkOrdinal;
    networkPending = true;
    networkFeedbackTone = "information";
    networkValidationInvalid = false;
    networkMessage = networkManagementActionMessage("connect", 0);
    passwordDraft = "";
    wifiPasswordVisible = false;
    render();
    try {
      networkSnapshot = await runNetworkManagementAction(networkPort, "connect", { ssid, password });
      if (destroyed || ordinal !== networkOrdinal) return;
      if (networkSnapshot.currentSsid === ssid) {
        selectedSsid = null;
        selectedNetworkEntry = null;
        networkMessage = networkManagementActionMessage("connect", 1);
      } else {
        // Host answered "connecting": completion arrives via status poll,
        // like the quick panel; the step is not pending-travada.
        networkConnecting = { ssid, since: Date.now() };
        networkMessage = networkManagementActionMessage("connect", 0);
        networkConnectPoll?.destroy();
        // Hidden documents pause the status reads; returning runs one check
        // immediately, so a connect that finished (or timed out, by absolute
        // elapsed time) while hidden resolves on return, never in a burst.
        networkConnectPoll = createVisibilityPoll({
          documentObject,
          intervalMs: 5000,
          task: async () => {
          if (destroyed || !networkConnecting) {
            networkConnectPoll?.destroy(); networkConnectPoll = null; return;
          }
          try {
            const next = await networkPort.status();
            if (destroyed || !networkConnecting) return;
            networkSnapshot = next;
            if (selectedSsid) {
              const live = next.networks.find((entry) => entry.ssid === selectedSsid);
              if (live) selectedNetworkEntry = live;
            }
            if (next.currentSsid === networkConnecting.ssid) {
              networkConnecting = null;
              selectedSsid = null;
              selectedNetworkEntry = null;
              networkMessage = networkManagementActionMessage("connect", 1);
            } else if (isNetworkConnectTerminalFailure(next.linkState?.state)) {
              networkConnecting = null;
              networkFeedbackTone = "attention";
              networkMessage = networkManagementFailureMessage("connect", {
                status: 503, networkReason: next.linkState.state,
              });
            } else if (isNetworkConnectTimedOut(networkConnecting)) {
              networkConnecting = null;
              networkFeedbackTone = "attention";
              networkMessage = networkManagementFailureMessage("connect", {
                status: 503, networkReason: "network-broker-timeout",
              });
            } else {
              return;
            }
            networkConnectPoll?.destroy(); networkConnectPoll = null;
            render();
          } catch {
            // Timeout clears pending even when every poll itself fails.
            if (isNetworkConnectTimedOut(networkConnecting)) {
              networkConnecting = null;
              networkFeedbackTone = "attention";
              networkMessage = networkManagementFailureMessage("connect", {
                status: 503, networkReason: "network-broker-timeout",
              });
              networkConnectPoll?.destroy(); networkConnectPoll = null;
              render();
            }
          }
          },
        });
      }
    } catch (error) {
      if (destroyed || ordinal !== networkOrdinal) return;
      networkFeedbackTone = "attention";
      networkMessage = networkManagementFailureMessage("connect", error);
    } finally {
      if (!destroyed && ordinal === networkOrdinal) {
        networkPending = false;
        render();
      }
    }
  };

  const continueSecurity = async () => {
    if (destroyed || localSessionPending) return;
    if (!localSessionPort || !localSessionSnapshot || localSessionSnapshot.credentialConfigured) {
      go(stepIndex + 1);
      return;
    }
    if (!localSessionSecretDraft && !localSessionConfirmDraft) {
      go(stepIndex + 1);
      return;
    }
    const invalidPin = securityMethod === "pin" && !/^\d{6}$/.test(localSessionSecretDraft);
    // The contract owns the secret rule (6-128 chars, never only
    // whitespace); the wizard must not reimplement a weaker copy, or a
    // whitespace-only password passes here and only fails at the host.
    let invalidSecret = false;
    try {
      validateLocalSessionSecret(localSessionSecretDraft);
    } catch {
      invalidSecret = true;
    }
    if (invalidPin || invalidSecret || localSessionSecretDraft !== localSessionConfirmDraft) {
      localSessionValidationInvalid = true;
      localSessionFeedbackTone = "attention";
      localSessionMessage = securityMethod === "pin"
        ? "Use exatamente 6 dígitos e repita o mesmo PIN."
        : "Use pelo menos 6 caracteres e repita exatamente a mesma senha.";
      render();
      overlay.querySelector(invalidPin || invalidSecret
        ? "[data-first-run-local-session-secret]"
        : "[data-first-run-local-session-confirm]")?.focus({ preventScroll: true });
      return;
    }
    let secret = localSessionSecretDraft;
    localSessionSecretDraft = "";
    localSessionConfirmDraft = "";
    localSessionPending = true;
    localSessionValidationInvalid = false;
    localSessionFeedbackTone = "information";
    localSessionMessage = "Criando credencial local…";
    render();
    const operationSecret = secret;
    secret = "";
    try {
      const receipt = validateLocalSessionSnapshot(
        await localSessionPort.configureCredential(operationSecret),
      );
      if (destroyed) return;
      // A resolved configuration request alone is not evidence that a
      // credential protects this session. Both the host reply and the
      // currently published local-session authority must confirm it.
      // Never advance into Review after a no-op or stale positive receipt.
      const verified = validateLocalSessionSnapshot(localSessionPort.getSnapshot());
      localSessionSnapshot = verified;
      if (!receipt.credentialConfigured || !verified.credentialConfigured
          || verified.state !== "unlocked") {
        throw new Error("Local credential configuration was not confirmed");
      }
      localSessionMessage = "";
      go(stepIndex + 1);
    } catch {
      if (destroyed) return;
      localSessionFeedbackTone = "attention";
      localSessionMessage = "Não foi possível criar a credencial local. Nenhuma senha foi salva no First Run.";
      render();
    } finally {
      if (!destroyed) {
        localSessionPending = false;
        render();
      }
    }
  };

  const refreshRegistrationPolicy = async () => {
    if (
      destroyed
      || registrationPolicyPending
      || sessionSnapshot.state !== "signed-out"
      || !capabilitySnapshot.registrationPolicy
    ) {
      if (!capabilitySnapshot.identityRegister) {
        registrationPolicy = null;
        registrationLegalAccepted = false;
      }
      return;
    }
    const ordinal = ++registrationPolicyOrdinal;
    registrationPolicyPending = true;
    try {
      const policy = await credentialsPort.registrationPolicy();
      if (destroyed || ordinal !== registrationPolicyOrdinal
          || sessionSnapshot.state !== "signed-out" || !capabilitySnapshot.registrationPolicy) return;
      hostedSignupAllowed = isHostedSignupEnabled(policy);
      const nextPolicy = (
        policy.registrationEnabled === true
        && capabilitySnapshot.identityRegister
      ) ? policy : null;
      if (!sameRegistrationLegalPolicy(registrationPolicy, nextPolicy)) {
        registrationLegalAccepted = false;
      }
      registrationPolicy = nextPolicy;
    } catch {
      if (!destroyed && ordinal === registrationPolicyOrdinal
          && sessionSnapshot.state === "signed-out") {
        registrationPolicy = null;
        registrationLegalAccepted = false;
        hostedSignupAllowed = false;
      }
    } finally {
      if (!destroyed && ordinal === registrationPolicyOrdinal) {
        registrationPolicyPending = false;
        if (STEPS[stepIndex] === "account") render();
      }
    }
  };

  const runIdentity = async (kind) => {
    if (destroyed || identityPending || !isIdentityActionSupported(actionsSnapshot, kind)) return;
    if (kind === "register" && (!registrationPolicy || !registrationLegalAccepted)) return;
    if (kind === "sign-in" || kind === "register") {
      // The identity contract owns the credential grammar (single owner),
      // exactly as the security step delegates its secret rule to the
      // contract validator. The browser's type=email validity is a
      // DIFFERENT grammar: it refuses contract-valid Unicode addresses
      // (joão@exemplo.com, a@münchen.de), locking those owners out of
      // First Run while the same credentials work in Settings, and it
      // accepts contract-invalid ones (a..b@…, .a@…), which then reached
      // the adapter and surfaced as a generic action failure. Validate
      // with the contract here; never gate on the browser check.
      let credentialsValid = true;
      try {
        if (kind === "register") {
          validateIdentityRegistrationInput({
            email: identityEmailDraft,
            password: identityPasswordDraft,
            legalAccepted: registrationLegalAccepted,
          });
        } else {
          validateIdentityCredentialInput({
            email: identityEmailDraft,
            password: identityPasswordDraft,
          });
        }
      } catch {
        credentialsValid = false;
      }
      if (!credentialsValid) {
        // D2: validation that comes back marks the field aria-invalid —
        // the OFFENDING field, not whichever the browser grammar blamed.
        identityValidationInvalid = true;
        identityFeedbackTone = "attention";
        identityMessage = "Confira o e-mail e a senha e tente novamente.";
        render();
        const emailInvalid = normalizeIdentityEmail(identityEmailDraft) === null;
        for (const field of overlay.querySelectorAll(".ordax-first-run-credentials input")) {
          const offending = emailInvalid
            ? field.matches("[data-first-run-identity-email]")
            : field.matches("[data-first-run-identity-password]");
          if (offending) field.setAttribute("aria-invalid", "true");
          else field.removeAttribute("aria-invalid");
        }
        overlay.querySelector(emailInvalid
          ? "[data-first-run-identity-email]"
          : "[data-first-run-identity-password]")?.focus({ preventScroll: true });
        return;
      }
      identityValidationInvalid = false;
    }
    if (kind === "sign-out") {
      selectedIdentitySubjectId = null;
      draft.accountMode = null;
    }
    const credentialInput = credentialsPort && (kind === "sign-in" || kind === "register")
      ? {
          email: identityEmailDraft,
          password: identityPasswordDraft,
          ...(kind === "register" ? { legalAccepted: registrationLegalAccepted } : {}),
        }
      : null;
    identityPasswordDraft = "";
    passwordVisible = false;
    const ordinal = ++identityActionOrdinal;
    identityPending = kind;
    identityMessage = "";
    identityFeedbackTone = "information";
    render();
    try {
      let result = null;
      if (credentialInput) {
        result = kind === "sign-in"
          ? await withIdentityActionTimeout(credentialsPort.signIn(credentialInput))
          : await withIdentityActionTimeout(credentialsPort.register(credentialInput));
        // A newer authenticated subject can arrive while credentials are
        // in flight. Never refresh or annotate that subject for an old action.
        if (destroyed || ordinal !== identityActionOrdinal) return;
        if (typeof sessionPort.refresh === "function") {
          await withIdentityActionTimeout(sessionPort.refresh());
        }
      } else {
        await withIdentityActionTimeout(actionsPort.execute(kind));
      }
      if (destroyed || ordinal !== identityActionOrdinal) return;
      sessionSnapshot = sessionPort.getSnapshot();
      applyActionsSnapshot(actionsPort.getSnapshot());
      identityMessage = kind === "sign-out"
        ? sessionSnapshot.state === "signed-out" ? "" : "Não foi possível sair da conta. Tente novamente."
        : sessionSnapshot.state === "signed-in"
        ? ""
        : result?.confirmationRequired
          ? "Cadastro recebido. Confirme seu e-mail para entrar."
          : result?.authenticated === true
            ? "Não foi possível confirmar a sessão da Conta OrdaX. Verifique internet e horário e tente novamente."
            : "A autenticação não foi confirmada. O uso local continua disponível.";
      identityFeedbackTone = result?.confirmationRequired === true ? "information" : "attention";
    } catch (error) {
      if (!destroyed && ordinal === identityActionOrdinal) {
        identityMessage = error?.code === "identity-action-timeout"
          ? "A ação de conta demorou demais. O uso local continua disponível; tente novamente."
          : "A ação de conta não pôde ser concluída. O uso local continua disponível.";
        identityFeedbackTone = "attention";
      }
    } finally {
      if (!destroyed && ordinal === identityActionOrdinal) {
        identityPending = null;
        if (kind === "sign-out" && sessionSnapshot.state === "signed-out") {
          identityFormMode = "sign-in";
          identityEmailDraft = "";
          if (accountLocalRequested) {
            draft.accountMode = "local-only";
            accountLocalRequested = false;
            go(stepIndex + 1);
            return;
          }
        }
        accountLocalRequested = false;
        render();
        if (STEPS[stepIndex] === "account") {
          overlay.querySelector(sessionSnapshot.state === "signed-in"
            ? '[data-first-run-action="account-identity"]'
            : "[data-first-run-identity-email]")?.focus({ preventScroll: true });
        }
      }
    }
  };

  // An online login can appear after a person selected local-only use.
  // That previous choice must never silently become a signed-in setup.
  const revokeAccountSelection = () => {
    draft.accountMode = null;
    selectedIdentitySubjectId = null;
    stepIndex = stepIndexFor("account");
    identityMessage = "A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.";
    identityFeedbackTone = "attention";
  };

  const finish = async () => {
    if (destroyed || finishing || draft.accountMode === null) return;
    finishing = true;
    completionError = "";
    render();
    try {
      // When Device is not a separate step, persist its optional rename before
      // the completion receipt. A failed rename must never be presented as saved.
      if (!STEPS.includes("name") && deviceProfilePort && deviceProfileSnapshot) {
        const nextName = normalizeDisplayName(deviceNameDraft);
        if (nextName && nextName !== deviceProfileSnapshot.displayName) {
          try {
            deviceProfileSnapshot = await deviceProfilePort.rename(nextName);
            deviceNameDraft = deviceProfileSnapshot.displayName;
          } catch {
            throw new Error("Não foi possível salvar o nome do dispositivo.");
          }
        }
      }
      if (draft.accountMode === "identity") {
        // An optional device rename may wait on the Native host while the user
        // changes accounts. Verify the selected identity only AFTER all prior
        // awaited work and immediately before the completion receipt; an earlier
        // check cannot authorize a later persisted identity-mode First Run.
        const identityStillCurrent = await verifyFirstRunIdentitySession(sessionPort, selectedIdentitySubjectId);
        if (destroyed) return;
        if (!identityStillCurrent) {
          revokeAccountSelection();
          finishing = false;
          render();
          return;
        }
      }
      // Keep offline setup available if identity is unavailable, but do
      // not complete "without an account" when the Host is signed in.
      // This read is AFTER the optional awaited rename and immediately
      // BEFORE saving the first-use receipt.
      if (draft.accountMode === "local-only") {
        const currentSession = sessionPort.getSnapshot();
        if (destroyed) return;
        if (currentSession.state === "signed-in") {
          sessionSnapshot = currentSession;
          revokeAccountSelection();
          finishing = false;
          render();
          return;
        }
      }
      preferencePort.set(REGIONAL_LOCALE_PREFERENCE_ID, draft.locale);
      preferencePort.set(REGIONAL_TIME_ZONE_PREFERENCE_ID, draft.timeZone);
      draft.systemTerms = systemTermsAccepted ? createSystemTermsAcceptance(true) : undefined;
      await store.save(completeFirstRunState(draft));
      // A resolved save is not sufficient if a compatible port still
      // publishes an incomplete or different first-use receipt. Validate the
      // current canonical store projection before dismissing the wizard.
      // The Native adapter updates this projection only after HTTP success.
      const confirmed = validateFirstRunState(store.load());
      if (!confirmed.completed
          || confirmed.locale !== draft.locale
          || confirmed.timeZone !== draft.timeZone
          || confirmed.accountMode !== draft.accountMode
          || confirmed.systemTerms?.documentId !== draft.systemTerms?.documentId
          || confirmed.systemTerms?.version !== draft.systemTerms?.version
          || confirmed.systemTerms?.status !== draft.systemTerms?.status
          || confirmed.systemTerms?.accepted !== draft.systemTerms?.accepted) {
        throw new Error("First Run completion receipt was not confirmed");
      }
      await createChosenSpaces();
      close();
    } catch (error) {
      if (destroyed) return;
      finishing = false;
      stepIndex = stepIndexFor("ready");
      completionError = error?.message === "Não foi possível salvar o nome do dispositivo."
        ? error.message
        : productMode === "desktop"
          ? "Não foi possível salvar a configuração inicial. O assistente continua aberto para tentar novamente."
          : "Não foi possível confirmar a gravação do primeiro uso no pendrive. O assistente continua aberto para não perder a configuração.";
      render();
    }
  };

  const onClick = (event) => {
    const hostedSignup = event.target.closest("[data-first-run-hosted-signup]");
    if (hostedSignup && overlay.contains(hostedSignup)) {
      requestNativeHostedSignup(event, documentObject.defaultView, hostedSignupBridge);
      return;
    }
    const button = event.target.closest("[data-first-run-action]");
    if (!button || !overlay.contains(button) || button.disabled) return;
    const kind = button.dataset.firstRunAction;
    if (kind === "back") go(stepIndex - 1);
    else if (kind === "security-method") {
      if (!["pin", "password"].includes(button.dataset.securityMethod)) return;
      securityMethod = button.dataset.securityMethod;
      // The feedback of an in-flight configure belongs to that action,
      // not to the method selected while it resolves: switching methods
      // must not erase the pending outcome the user is waiting on. Only
      // stale validation feedback is cleared by a method switch.
      if (!localSessionPending) {
        localSessionValidationInvalid = false;
        localSessionMessage = "";
      }
      render();
      overlay.querySelector(`[data-security-method="${securityMethod}"]`)?.focus({ preventScroll: true });
    }
    else if (kind === "spaces-toggle") {
      const id = button.dataset.spaceId;
      if (!id) return;
      if (selectedSpaces.has(id)) selectedSpaces.delete(id);
      else selectedSpaces.add(id);
      spacesMessage = "";
      render();
    } else if (kind === "aura-toggle") {
      const id = button.dataset.auraSetting;
      if (!Object.prototype.hasOwnProperty.call(auraDraft, id)) return;
      auraDraft[id] = !auraDraft[id];
      render();
    }
    else if (kind === "next" && STEPS[stepIndex] === "security") void continueSecurity();
    else if (kind === "next") go(stepIndex + 1);
    else if (kind === "finish") void finish();
    else if (kind === "use-now") {
      // Zero-typing shortcut, not a locale reset: the draft already
      // carries the saved/chosen locale and time zone (pt-BR/detected
      // zone on a fresh device). Forcing pt-BR here discarded a
      // language the user had explicitly picked or resumed with.
      if (!isSupportedRegionalTimeZone(draft.timeZone)) draft.timeZone = "America/Sao_Paulo";
      const currentSession = sessionPort.getSnapshot();
      if (currentSession.state === "signed-in") {
        selectedIdentitySubjectId = currentSession.subjectId;
        draft.accountMode = "identity";
      } else {
        selectedIdentitySubjectId = null;
        draft.accountMode = "local-only";
      }
      void finish();
    }
    else if (kind === "enter-anyway") close();
    else if (kind === "network-scan") void refreshNetwork(true);
    else if (kind === "network-select") {
      const ssid = button.dataset.firstRunSsid ?? null;
      if (ssid !== selectedSsid) {
        passwordDraft = "";
        wifiPasswordVisible = false;
      }
      selectedSsid = ssid;
      selectedNetworkEntry = networkSnapshot?.networks.find((entry) => entry.ssid === ssid)
        ?? (selectedNetworkEntry?.ssid === ssid ? selectedNetworkEntry : null);
      networkMessage = "";
      networkValidationInvalid = false;
      networkFeedbackTone = "information";
      render();
      overlay.querySelector("[data-first-run-wifi-password]")?.focus();
    } else if (kind === "network-password") {
      wifiPasswordVisible = !wifiPasswordVisible;
      const input = overlay.querySelector("[data-first-run-wifi-password]");
      if (input) input.type = wifiPasswordVisible ? "text" : "password";
      button.innerHTML = icon(wifiPasswordVisible ? "eye-off" : "eye", 18);
      button.setAttribute("aria-label", translateFirstRunText(draft.locale, wifiPasswordVisible ? "Ocultar senha" : "Mostrar senha"));
      button.setAttribute("aria-pressed", String(wifiPasswordVisible));
    } else if (kind === "network-connect") {
      const input = overlay.querySelector("[data-first-run-wifi-password]");
      const ssid = button.dataset.firstRunSsid;
      if (!ssid) return;
      // Open networks render no password field: join with the empty
      // password the contract defines for them (key_mgmt=NONE at the
      // broker). A secured network still requires its field and a
      // non-empty password.
      const openNetwork = resolveFirstRunNetworkSelection(
        ssid, selectedNetworkEntry, networkSnapshot)?.security === "open";
      if (!openNetwork && !(input instanceof HTMLInputElement)) return;
      const password = openNetwork ? "" : input.value;
      if (input instanceof HTMLInputElement) input.value = "";
      passwordDraft = "";
      if (!password && !openNetwork) {
        networkValidationInvalid = true;
        networkFeedbackTone = "attention";
        networkMessage = "Digite a senha da rede Wi-Fi.";
        render();
        overlay.querySelector("[data-first-run-wifi-password]")?.focus({ preventScroll: true });
      } else {
        try {
          if (!openNetwork) validateWifiCredentials({ ssid, password });
        } catch {
          networkValidationInvalid = true;
          networkFeedbackTone = "attention";
          networkMessage = "A senha precisa ter de 8 a 63 bytes UTF-8 (ou ser um PSK de 64 hexadecimais) e não pode conter caracteres de controle.";
          render();
          overlay.querySelector("[data-first-run-wifi-password]")?.focus({ preventScroll: true });
          return;
        }
        void connectNetwork(ssid, password);
      }
    } else if (kind === "account-refresh") void refreshIdentityAvailability();
    else if (kind === "account-network" && STEPS.includes("network")) go(stepIndexFor("network"));
    else if (kind === "account-switch") void runIdentity("sign-out");
    else if (kind === "account-mode") {
      identityFormMode = identityFormMode === "register" ? "sign-in" : "register";
      identityPasswordDraft = "";
      passwordVisible = false;
      registrationLegalAccepted = false;
      identityMessage = "";
      render();
      if (identityFormMode === "register") void refreshRegistrationPolicy();
      overlay.querySelector("[data-first-run-identity-email]")?.focus();
    } else if (kind === "account-password") {
      passwordVisible = !passwordVisible;
      const input = overlay.querySelector("[data-first-run-identity-password]");
      if (input) input.type = passwordVisible ? "text" : "password";
      button.textContent = translateFirstRunText(draft.locale, passwordVisible ? "Ocultar" : "Mostrar");
      button.setAttribute("aria-label", translateFirstRunText(draft.locale, passwordVisible ? "Ocultar senha" : "Mostrar senha"));
      button.setAttribute("aria-pressed", String(passwordVisible));
    }
    else if (kind === "account-sign-in") void runIdentity("sign-in");
    else if (kind === "account-register") void runIdentity("register");
    else if (kind === "account-identity") {
      const currentSession = sessionPort.getSnapshot();
      if (currentSession.state !== "signed-in") {
        identityMessage = "A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.";
        identityFeedbackTone = "attention";
        render();
        return;
      }
      selectedIdentitySubjectId = currentSession.subjectId;
      draft.accountMode = "identity";
      go(stepIndex + 1);
    } else if (kind === "account-local") {
      if (identityPending !== null) return;
      // Use the live port, not an old render, when the user chooses local use.
      const currentSession = sessionPort.getSnapshot();
      sessionSnapshot = currentSession;
      if (currentSession.state === "signed-in") {
        if (!isIdentityActionSupported(actionsSnapshot, "sign-out")) {
          identityMessage = "Não foi possível sair da conta. Tente novamente.";
          identityFeedbackTone = "attention";
          render();
          return;
        }
        accountLocalRequested = true;
        void runIdentity("sign-out");
        return;
      }
      selectedIdentitySubjectId = null;
      draft.accountMode = "local-only";
      go(stepIndex + 1);
    }
  };

  const onInput = (event) => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !overlay.contains(input)) return;
    if (input.matches("[data-first-run-wifi-password]")) {
      passwordDraft = input.value;
      if (networkValidationInvalid || (networkMessage && !networkPending)) {
        networkValidationInvalid = false;
        networkMessage = "";
        input.removeAttribute("aria-invalid");
        input.removeAttribute("aria-describedby");
        overlay.querySelector("#ordax-first-run-network-feedback")?.remove();
      }
    } else if (input.matches("[data-first-run-identity-email]")) {
      identityEmailDraft = input.value;
    } else if (input.matches("[data-first-run-identity-password]")) {
      identityPasswordDraft = input.value;
    } else if (input.matches("[data-first-run-local-session-secret]")) {
      localSessionSecretDraft = input.value;
    } else if (input.matches("[data-first-run-local-session-confirm]")) {
      localSessionConfirmDraft = input.value;
    } else if (input.matches("[data-first-run-device-name]")) {
      deviceNameDraft = input.value;
      deviceNameMessage = "";
    }
    if (input.matches("[data-first-run-local-session-secret], [data-first-run-local-session-confirm]")
        && (localSessionValidationInvalid || (localSessionMessage && !localSessionPending))) {
      localSessionValidationInvalid = false;
      localSessionMessage = "";
      overlay.querySelector("#ordax-first-run-local-feedback")?.remove();
      for (const field of overlay.querySelectorAll(
        "[data-first-run-local-session-secret], [data-first-run-local-session-confirm]")) {
        field.removeAttribute("aria-invalid");
        field.removeAttribute("aria-describedby");
      }
    }
    if (input.matches("[data-first-run-identity-email], [data-first-run-identity-password]")
        && (identityMessage || identityValidationInvalid) && identityPending === null) {
      identityMessage = "";
      identityValidationInvalid = false;
      for (const field of overlay.querySelectorAll(".ordax-first-run-credentials input")) {
        field.removeAttribute("aria-invalid");
      }
      overlay.querySelector("#ordax-first-run-identity-feedback")?.remove();
      for (const field of overlay.querySelectorAll(".ordax-first-run-credentials input")) {
        if (field.getAttribute("aria-describedby") === "ordax-first-run-identity-feedback") {
          field.removeAttribute("aria-describedby");
        }
      }
    }
  };

  const onChange = (event) => {
    if (event.target.matches("[data-first-run-locale]")) {
      // Persist the choice when it is made, not only when leaving
      // welcome: an interruption on this step (power loss, kill,
      // "Usar agora" from a later visit) must resume in the language
      // the user already picked, never silently back at the default.
      if (!REGIONAL_LOCALE_OPTIONS.some((entry) => entry.value === event.target.value)) return;
      draft.locale = event.target.value;
      preferencePort.set(REGIONAL_LOCALE_PREFERENCE_ID, draft.locale);
      attachOnScreenKeyboard(root.ownerDocument, { translate: oskTranslate });
      syncFirstRunDocumentLocale(documentObject, draft.locale);
      render();
    } else if (event.target.matches("[data-first-run-time-zone]")) {
      if (!isSupportedRegionalTimeZone(event.target.value)) return;
      draft.timeZone = event.target.value;
      preferencePort.set(REGIONAL_TIME_ZONE_PREFERENCE_ID, draft.timeZone);
    } else if (event.target.matches("[data-first-run-system-terms-acceptance]")) {
      systemTermsAccepted = event.target.checked === true;
      render();
    } else if (event.target.matches("[data-first-run-registration-legal-acceptance]")) {
      registrationLegalAccepted = event.target.checked === true;
      render();
    }
  };

  const onKeyDown = (event) => {
    if (event.key === "Tab") {
      trapFirstRunKeyboardFocus(event, overlay, documentObject.activeElement);
      return;
    }
    if (!shouldSubmitTextInputOnEnter(event)) return;
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !overlay.contains(input)) return;
    if (input.matches("[data-first-run-wifi-password]")) {
      event.preventDefault();
      overlay.querySelector('[data-first-run-action="network-connect"]')?.click();
    } else if (input.matches("[data-first-run-identity-email], [data-first-run-identity-password]")) {
      event.preventDefault();
      overlay.querySelector(identityFormMode === "register" && capabilitySnapshot.identityRegister
        ? '[data-first-run-action="account-register"]'
        : '[data-first-run-action="account-sign-in"]')?.click();
    } else if (
      input.matches("[data-first-run-local-session-secret], [data-first-run-local-session-confirm]")
    ) {
      event.preventDefault();
      overlay.querySelector('[data-first-run-action="next"]')?.click();
    }
  };

  overlay.addEventListener("click", onClick);
  overlay.addEventListener("input", onInput);
  overlay.addEventListener("change", onChange);
  overlay.addEventListener("keydown", onKeyDown);

  unsubscribeSession = sessionPort.subscribe((snapshot) => {
    const previousSessionState = sessionSnapshot.state;
    const previousSubjectId = previousSessionState === "signed-in"
      ? sessionSnapshot.subjectId : null;
    sessionSnapshot = snapshot;
    // Supported actions are a function of the session, but a host may
    // publish the new session without republishing actions (a sign-in
    // resolving in flight does exactly that, and superseding the pending
    // action below means runIdentity never re-reads them). Re-read here
    // so the account footer/switch never render a stale snapshot.
    applyActionsSnapshot(actionsPort.getSnapshot());
    const currentSubjectId = sessionSnapshot.state === "signed-in"
      ? sessionSnapshot.subjectId : null;
    if (identityPending !== null && (
      (currentSubjectId !== null && currentSubjectId !== previousSubjectId)
      || (previousSessionState !== "unavailable" && sessionSnapshot.state === "unavailable")
    )) {
      // A new authenticated subject (or unavailable authority) supersedes
      // the old visual action. A normal sign-out A -> signed-out is NOT
      // revoked: it must still be able to finish the local-only handoff.
      identityActionOrdinal += 1;
      identityPending = null;
      accountLocalRequested = false;
      identityMessage = "";
      identityPasswordDraft = "";
      passwordVisible = false;
    }
    if (previousSessionState !== sessionSnapshot.state) {
      // Re-entering signed-out after a login is a NEW policy-read context.
      // Do not let a slow response from a prior visit overwrite the new terms
      // or keep the new registration controls blocked indefinitely.
      registrationPolicyOrdinal += 1;
      registrationPolicyPending = false;
      registrationPolicy = null;
      registrationLegalAccepted = false;
      hostedSignupAllowed = false;
    }
    if (
      draft.accountMode === "identity"
      && !finishing
      && !matchesFirstRunIdentitySelection(selectedIdentitySubjectId, sessionSnapshot)
    ) {
      draft.accountMode = null;
      selectedIdentitySubjectId = null;
      stepIndex = stepIndexFor("account");
      identityMessage = "A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.";
      identityFeedbackTone = "attention";
    }
    if (draft.accountMode === "local-only"
        && !finishing && sessionSnapshot.state === "signed-in") {
      revokeAccountSelection();
    }
    if (sessionSnapshot.state === "signed-in") {
      registrationPolicy = null;
      registrationLegalAccepted = false;
      hostedSignupAllowed = false;
    } else if (sessionSnapshot.state === "signed-out" && capabilitySnapshot.registrationPolicy) {
      void refreshRegistrationPolicy();
    }
    if (!destroyed && STEPS[stepIndex] === "account") render();
  });
  unsubscribeActions = actionsPort.subscribe((snapshot) => {
    applyActionsSnapshot(snapshot);
    if (!destroyed && STEPS[stepIndex] === "account") render();
    if (capabilitySnapshot.registrationPolicy && registrationPolicy === null) {
      void refreshRegistrationPolicy();
    }
  });
  unsubscribeLocalSession = localSessionPort?.subscribe((snapshot) => {
    localSessionSnapshot = validateLocalSessionSnapshot(snapshot);
    if (!destroyed && STEPS[stepIndex] === "security") render();
  });

  render();
  // A resumed First Run may mount directly on the Network step. Previously
  // only go() issued the initial status request, leaving "Lendo estado..."
  // indefinitely until the user clicked Scan.
  if (STEPS[stepIndex] === "network" && networkPort && networkSnapshot === null) {
    void refreshNetwork(false);
  }
  if (STEPS[stepIndex] === "account" && sessionSnapshot.state === "unavailable") {
    void refreshIdentityAvailability();
  }
  if (keyboardLayoutPort) void refreshKeyboardLayout();
  if (sessionSnapshot.state === "signed-out" && capabilitySnapshot.registrationPolicy) {
    void refreshRegistrationPolicy();
  }
  queueMicrotask(() => {
    if (!destroyed) overlay.querySelector("button, select, input")?.focus?.();
  });

  return Object.freeze({
    shown: true,
    destroy() {
      close();
    },
  });
}
