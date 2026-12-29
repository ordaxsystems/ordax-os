import { createPageKit } from "./page-kit.mjs";
import { createSectionPage, captureSectionNavigationScroll, restoreSectionNavigationScroll, restoreSectionFocusFallback } from "./section-navigation.mjs";
import { markSurfaceFeedback } from "./surface-feedback.mjs";
import { withIdentityActionTimeout } from "./identity-action-timeout.mjs";
import { assertAppActivationPort } from "../../contracts/app-activation.mjs";
import { deriveAuthorizedSpaces } from "../../services/spaces/authorized-view.mjs";
import { readRememberedLoginEmail } from "../../services/account/remembered-login-email.mjs";
import { normalizeDisplayName } from "../../services/surface/name-normalization.mjs";
import { HOSTED_ACCOUNT_SIGNUP_URL, isHostedSignupEnabled, requestNativeHostedSignup } from "../../services/account/hosted-signup.mjs";
import { describeSpacePresentation } from "../../services/spaces/presentation.mjs";
import { SPACE_TYPE_CATALOG, getSpaceType } from "../../services/spaces/type-catalog.mjs";
import { assertSpaceCreatePort } from "../../contracts/space-create-port.mjs";
import {
  assertProjectBindingReviewPort,
  validateProjectBindingReviewSnapshot,
} from "../../contracts/project-binding-review.mjs";
import {
  assertIdentityActionsPort,
  isIdentityActionSupported,
  validateIdentityActionsSnapshot,
} from "../../contracts/identity-actions.mjs";
import {
  assertIdentitySessionPort,
  validateIdentitySessionSnapshot,
} from "../../contracts/identity-session.mjs";
import { assertIdentityCredentialsPort } from "../../contracts/identity-credentials.mjs";
import {
  assertAccountLifecyclePort,
  isAccountLifecycleActionSupported,
  validateAccountLifecycleSnapshot,
} from "../../contracts/account-lifecycle.mjs";
import {
  assertSyncRuntimePort,
  validateSyncRuntimeSnapshot,
} from "../../contracts/sync-runtime.mjs";
import {
  assertWorkspaceMetadataSource,
  validateWorkspaceMetadata,
} from "../../contracts/workspace-metadata-source.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { assertSpacesPort, validateSpacesSnapshot } from "../../contracts/spaces.mjs";
import { assertSpaceExperienceSource } from "../../contracts/space-experience.mjs";
import {
  assertSpaceSelectionPort,
  validateSpaceSelectionSnapshot,
} from "../../contracts/space-selection.mjs";
import { assertProfileProvisioningPort } from "../../contracts/profile-provisioning.mjs";
import { assertProfilePackCatalogPort } from "../../contracts/profile-pack-catalog.mjs";
import { createProfileTaxonomyView } from "../../services/profile-packs/taxonomy.mjs";
import {
  assertMutableProfileActivationStatePort,
  currentProfileForSpace,
  validateProfileActivationState,
} from "../../contracts/profile-activation-state.mjs";
import { assertMvpZeroComponentProfileReview } from "./profile-activation-review.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import {
  MEMORY_AUTO_CAPTURE_PREFERENCE_ID,
  memoryAutoCaptureEnabled,
} from "../../services/preferences/memory.mjs";
import { mountMemoryReviewControls } from "./memory-review-controls.mjs";
import { createUnsavedExitGuard } from "../../services/surface/unsaved-exit-guard.mjs";
import { MEMORY_CONFLICT_REVIEW_SCHEMA } from "../../services/sync/memory-conflict-review.mjs";

const ACCOUNT_WINDOW_SELECTOR = '[data-window-id="account"]';
const ACCOUNT_EXTENSION_SELECTOR = '[data-app-extension="account-overview"]';
const CREATABLE_SPACE_TYPES = SPACE_TYPE_CATALOG.types.filter(type =>
  type.lifecycle === "mvp-foundation" && type.creationDefaultProfile !== null);

const ACCOUNT_SECTIONS = Object.freeze([
  Object.freeze({ id: "overview", messageId: "account.section.overview" }),
  Object.freeze({ id: "spaces", messageId: "account.section.spaces" }),
  Object.freeze({ id: "memory", messageId: "account.section.memory" }),
  Object.freeze({ id: "sync", messageId: "account.section.sync" }),
]);

function validAccountSection(value) {
  return ACCOUNT_SECTIONS.some((section) => section.id === value);
}

function node(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function sessionDescription(snapshot, t) {
  if (snapshot.state === "signed-in") {
    return t("account.identity.description.signedIn");
  }
  if (snapshot.state === "signed-out") {
    return t("account.identity.description.signedOut");
  }
  return t("account.identity.description.unavailable");
}

function desiredAction(session, actions) {
  if (session.state === "signed-out" && isIdentityActionSupported(actions, "sign-in")) {
    return "sign-in";
  }
  if (session.state === "signed-in" && isIdentityActionSupported(actions, "sign-out")) {
    return "sign-out";
  }
  return null;
}

export function mountAccountOverviewControls(
  root,
  identitySession,
  identityActions,
  surfaceLifecycle = null,
  syncRuntime = null,
  workspaceMetadataSource = null,
  appActivation = null,
  identityCredentials = null,
  spaces = null,
  profileProvisioning = null,
  memoryReview = null,
  spaceSelection = null,
  preferenceRuntime = null,
  profileActivationState = null,
  memoryConflictReview = null,
  accountLifecycle = null,
  profileTaxonomy = null,
  spaceExperience = null,
  hostedSignupBridge = null,
  spaceCreate = null,
  projectBindingReview = null,
) {
  if (!(root instanceof Element)) {
    throw new TypeError("Account overview controls require a Surface root Element");
  }

  const sessionPort = assertIdentitySessionPort(identitySession);
  // The OS composition is the only platform adapter owner. The Surface only
  // consumes an injected contract; absent authority is explicitly read-only.
  const desktopWindow = root.ownerDocument.defaultView;
  const spaceCreatePort = spaceCreate === null ? null : assertSpaceCreatePort(spaceCreate);
  const projectBindingPort = projectBindingReview === null
    ? null
    : assertProjectBindingReviewPort(projectBindingReview);
  const actionsPort = assertIdentityActionsPort(identityActions);
  const credentialsPort = identityCredentials === null
    ? null
    : assertIdentityCredentialsPort(identityCredentials);
  const syncPort = syncRuntime === null ? null : assertSyncRuntimePort(syncRuntime);
  const workspaceMetadataPort = workspaceMetadataSource === null
    ? null
    : assertWorkspaceMetadataSource(workspaceMetadataSource);
  const activationPort = appActivation === null ? null : assertAppActivationPort(appActivation);
  const spacesPort = spaces === null ? null : assertSpacesPort(spaces);
  const spaceExperiencePort = spaceExperience === null
    ? null
    : assertSpaceExperienceSource(spaceExperience);
  const profileProvisioningPort = profileProvisioning === null
    ? null
    : assertProfileProvisioningPort(profileProvisioning);
  const profileCategoryCatalog = profileTaxonomy === null
    ? null
    : assertProfilePackCatalogPort(profileTaxonomy.catalogPort);
  const spaceSelectionPort = spaceSelection === null
    ? null
    : assertSpaceSelectionPort(spaceSelection);
  const preferencePort = preferenceRuntime === null
    ? null
    : assertPreferenceRuntimePort(preferenceRuntime);
  const profileActivationPort = profileActivationState === null
    ? null
    : assertMutableProfileActivationStatePort(profileActivationState);
  const accountLifecyclePort = accountLifecycle === null
    ? null
    : assertAccountLifecyclePort(accountLifecycle);
  const memoryConflictPort = memoryConflictReview === null
    ? null
    : (() => {
        if (
          typeof memoryConflictReview !== "object"
          || memoryConflictReview.schema !== MEMORY_CONFLICT_REVIEW_SCHEMA
          || typeof memoryConflictReview.getSnapshot !== "function"
          || typeof memoryConflictReview.resolve !== "function"
        ) {
          throw new TypeError("Account overview requires a compatible Memory conflict review runtime");
        }
        return memoryConflictReview;
      })();
  const lifecycle = assertSurfaceRenderLifecycle(surfaceLifecycle);
  const localization = lifecycle.localization;
  const t = localization.translate;
  const documentObject = root.ownerDocument;

  let sessionSnapshot = validateIdentitySessionSnapshot(sessionPort.getSnapshot());
  let actionsSnapshot = validateIdentityActionsSnapshot(actionsPort.getSnapshot());
  let syncSnapshot = syncPort ? validateSyncRuntimeSnapshot(syncPort.getSnapshot()) : null;
  let workspaceMetadataSnapshot = workspaceMetadataPort
    ? validateWorkspaceMetadata(workspaceMetadataPort.getSnapshot())
    : null;
  let spacesSnapshot = spacesPort
    ? validateSpacesSnapshot(spacesPort.getSnapshot())
    : null;
  let spaceSelectionSnapshot = spaceSelectionPort
    ? validateSpaceSelectionSnapshot(spaceSelectionPort.getSnapshot())
    : null;
  let profilePlans = profileProvisioningPort ? profileProvisioningPort.list() : null;
  let selectedProfileCategory = null;
  let profileActivationSnapshot = profileActivationPort
    ? validateProfileActivationState(profileActivationPort.getSnapshot())
    : null;
  let preferenceSnapshot = preferencePort?.getSnapshot() ?? null;
  let accountLifecycleSnapshot = accountLifecyclePort
    ? validateAccountLifecycleSnapshot(accountLifecyclePort.getSnapshot())
    : null;
  let projectBindingSnapshot = projectBindingPort
    ? validateProjectBindingReviewSnapshot(projectBindingPort.getSnapshot())
    : null;
  let projectBindingMessage = "";
  let projectBindingMessageTone = "information";
  let pendingProjectBinding = null;
  let projectBindingOrdinal = 0;
  let pendingAction = null;
  let pendingProfileAction = null;
  let pendingProfileSpaceId = null;
  let profileOrdinal = 0;
  let actionMessage = "";
  let spaceMessage = "";
  let profileMessage = "";
  let profileMessageTone = "attention";
  let createNameDraft = "";
  let createTypeDraft = CREATABLE_SPACE_TYPES[0]?.key ?? "";
  let createIdempotencyKey = null;
  // A confirmed mutation receipt belongs only to this subject and intent.
  // If catalog verification fails, retry the read, never the already accepted write.
  let createReceipt = null;
  let createMessage = "";
  let createMessageTone = "attention";
  let createPending = false;
  // An ambiguous create must retry its original idempotent intent, never a new one.
  let createUnconfirmed = false;
  let createOrdinal = 0;
  let memoryConflictMessage = "";
  let memoryConflictMessageTone = "information";
  let pendingMemoryConflict = null;
  let memoryConflictOrdinal = 0;
  let credentialEmailDraft = readRememberedLoginEmail(documentObject.defaultView);
  let credentialPasswordDraft = "";
  let registrationPolicy = null;
  let hostedSignupAllowed = false;
  let registrationLegalAccepted = false;
  let registrationPolicyPending = false;
  let registrationPolicyOrdinal = 0;
  let closePasswordDraft = "";
  let closeConfirmationChecked = false;
  let pendingClose = false;
  let closeMessage = "";
  let closeMessageTone = "attention";
  let actionOrdinal = 0;
  let closeOrdinal = 0;
  // Historic destinations to Profiles become the existing Spaces destination.
  const initialTarget = lifecycle.getAppTarget("account");
  let activeSection = initialTarget === "profiles" ? "spaces"
    : validAccountSection(initialTarget) ? initialTarget : "overview";
  let destroyed = false;
  let mountedSlot = null;
  let memoryReviewControls = null;
  // The typed Space name survives section switches in this owner; closing
  // or reloading with it unsaved asks first. Secrets never register here.
  const unsavedExitGuard = createUnsavedExitGuard(
    documentObject.defaultView,
    () => createNameDraft.trim().length > 0 && !createReceipt,
  );

  const findSlot = () =>
    root.querySelector(`${ACCOUNT_WINDOW_SELECTOR} ${ACCOUNT_EXTENSION_SELECTOR}`);

  const focusIdentity = (element) => {
    if (!element || !element.dataset) return null;
    if (element.dataset.accountSection) {
      return Object.freeze({ kind: "section", value: element.dataset.accountSection });
    }
    if (element.dataset.accountIdentityAction) {
      return Object.freeze({ kind: "identity-action", value: element.dataset.accountIdentityAction });
    }
    // Restores only a control identity. Passwords remain in the already
    // bounded account drafts and are never copied into focus snapshots.
    for (const [attribute, kind] of [
      ["data-account-credential-email", "credential-email"],
      ["data-account-credential-password", "credential-password"],
      ["data-account-registration-legal-acceptance", "registration-legal"],
      ["data-account-close-password", "close-password"],
      ["data-account-close-confirmation", "close-confirmation"],
    ]) {
      if (element.hasAttribute(attribute)) return Object.freeze({ kind, value: "" });
    }
    if (element.dataset.accountSpaceSelect) {
      return Object.freeze({ kind: "space-select", value: element.dataset.accountSpaceSelect });
    }
    if (element.dataset.accountProfileAction) {
      return Object.freeze({ kind: "profile-action", value: element.dataset.accountProfileAction });
    }
    if (element.hasAttribute("data-account-space-create-name")) {
      return Object.freeze({ kind: "space-create-name", value: "" });
    }
    if (element.hasAttribute("data-account-space-create-type")) {
      return Object.freeze({ kind: "space-create-type", value: "" });
    }
    return null;
  };

  const findFocusTarget = (slot, identity) => {
    if (!identity) return null;
    for (const element of slot.querySelectorAll("button, input, select")) {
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
    const focusedText = activeInside && activeElement?.matches?.(
      "[data-account-space-create-name], [data-account-credential-password], [data-account-close-password]",
    ) ? activeElement : null;
    const caret = focusedText && Number.isInteger(focusedText.selectionStart)
      && Number.isInteger(focusedText.selectionEnd)
      ? Object.freeze({
          start: focusedText.selectionStart,
          end: focusedText.selectionEnd,
          direction: focusedText.selectionDirection,
        })
      : null;
    return Object.freeze({
      section: slot.dataset.accountActiveSection ?? "",
      navigationScrollLeft: captureSectionNavigationScroll(slot),
      windowScrollTop: windowBody?.scrollTop ?? 0,
      windowScrollLeft: windowBody?.scrollLeft ?? 0,
      focus: activeInside ? focusIdentity(activeElement) : null,
      caret,
      advancedOpen: slot.querySelector("[data-space-profile-details]")?.open === true,
    });
  };

  const restoreInteractionState = (slot, snapshot) => {
    const sameSection = Boolean(snapshot) && snapshot.section === activeSection;
    restoreSectionNavigationScroll(slot, snapshot?.navigationScrollLeft ?? null, sameSection);
    if (!sameSection) return;

    const windowBody = slot.closest(".ordax-window-body");
    if (windowBody) {
      windowBody.scrollTop = snapshot.windowScrollTop;
      windowBody.scrollLeft = snapshot.windowScrollLeft;
    }

    const advanced = slot.querySelector("[data-space-profile-details]");
    if (advanced) advanced.open = snapshot.advancedOpen;
    const target = findFocusTarget(slot, snapshot.focus);
    if (!target || target.disabled || target.hidden || target.closest?.("[hidden]")) {
      restoreSectionFocusFallback(slot, snapshot.focus, target);
      return;
    }
    target.focus({ preventScroll: true });
    if (
      snapshot.caret
      && ["space-create-name", "credential-password", "close-password"].includes(snapshot.focus?.kind)
      && typeof target.setSelectionRange === "function"
    ) {
      target.setSelectionRange(snapshot.caret.start, snapshot.caret.end, snapshot.caret.direction);
    }
  };

  const kit = createPageKit(documentObject);
  const note = (text, tone = "information") => markSurfaceFeedback(node(documentObject, "p", "ordax-page-note", text), tone);
  const actionRow = (...items) => {
    const row = node(documentObject, "div", "ordax-page-actions");
    row.append(...items);
    return row;
  };
  const field = (labelText, input) => {
    const label = node(documentObject, "label", "ordax-page-field");
    input.classList.add("ordax-page-input");
    label.append(node(documentObject, "span", "", labelText), input);
    return label;
  };
  const link = (text, href, data = {}) => {
    const element = node(documentObject, "a", "ordax-page-action", text);
    element.href = href;
    Object.assign(element.dataset, data);
    return element;
  };
  const check = (text, { checked, disabled, data }) => {
    const label = node(documentObject, "label", "ordax-page-check");
    const input = documentObject.createElement("input");
    input.type = "checkbox";
    input.checked = checked;
    input.disabled = disabled;
    Object.assign(input.dataset, data);
    label.append(input, node(documentObject, "span", "", text));
    return label;
  };

  /** E-mail and password, and the documents of whoever is creating an account. */
  const renderCredentials = () => {
    const emailInput = documentObject.createElement("input");
    emailInput.type = "email";
    emailInput.autocomplete = "email";
    emailInput.maxLength = 320;
    emailInput.value = credentialEmailDraft;
    emailInput.dataset.accountCredentialEmail = "";
    emailInput.disabled = pendingAction !== null;
    const passwordInput = documentObject.createElement("input");
    passwordInput.type = "password";
    passwordInput.autocomplete = "current-password";
    passwordInput.maxLength = 1024;
    passwordInput.value = credentialPasswordDraft;
    passwordInput.dataset.accountCredentialPassword = "";
    passwordInput.disabled = pendingAction !== null;
    const form = node(documentObject, "div", "ordax-page-form");
    form.append(field(t("account.credentials.email"), emailInput), field(t("account.credentials.password"), passwordInput));

    const canRegister = isIdentityActionSupported(actionsSnapshot, "register");
    if (registrationPolicy && canRegister) {
      const legal = node(documentObject, "div", "ordax-page-legal");
      const legalLink = (document, labelId) => {
        const element = documentObject.createElement("a");
        element.href = document.url;
        element.target = "_blank";
        element.rel = "noopener noreferrer";
        element.textContent = `${t(labelId)} · v${document.version} · ${document.effectiveDate}`;
        return element;
      };
      legal.append(
        node(documentObject, "small", "", t("account.registration.legal.detail")),
        legalLink(registrationPolicy.privacy, "account.registration.legal.privacy"),
        legalLink(registrationPolicy.terms, "account.registration.legal.terms"),
        check(t("account.registration.legal.accept"), {
          checked: registrationLegalAccepted, disabled: pendingAction !== null, data: { accountRegistrationLegalAcceptance: "" },
        }),
      );
      form.append(legal);
    }

    const actions = actionRow(kit.button(t(pendingAction === "sign-in" ? "account.action.signingIn" : "account.action.signIn"), {
      primary: true, data: { accountIdentityAction: "sign-in" },
      disabled: pendingAction !== null || !isIdentityActionSupported(actionsSnapshot, "sign-in"),
    }));
    if (canRegister) {
      actions.append(kit.button(t(pendingAction === "register" ? "account.action.registering" : "account.action.register"), {
        data: { accountIdentityAction: "register" },
        disabled: (
          pendingAction !== null
          || registrationPolicyPending
          || !registrationPolicy
          || !registrationLegalAccepted
        ),
      }));
    } else if (hostedSignupAllowed) {
      const hostedRegistration = link(t("account.action.hostedRegister"), HOSTED_ACCOUNT_SIGNUP_URL, { accountHostedSignup: "" });
      hostedRegistration.target = "_blank";
      hostedRegistration.rel = "noopener noreferrer";
      actions.append(hostedRegistration);
    } else {
      actions.append(node(documentObject, "small", "ordax-page-note", t("account.registration.unavailable")));
    }
    form.append(actions);
    return kit.group(t("account.action.signIn"), [form]);
  };

  /** Closing the account: apart from everything else, and never one click away. */
  const renderCloseAccount = () => {
    const passwordInput = documentObject.createElement("input");
    passwordInput.type = "password";
    passwordInput.autocomplete = "current-password";
    passwordInput.maxLength = 1024;
    passwordInput.value = closePasswordDraft;
    passwordInput.dataset.accountClosePassword = "";
    passwordInput.disabled = pendingClose;
    const form = node(documentObject, "div", "ordax-page-form");
    form.append(
      note(t("account.lifecycle.close.detail")),
      field(t("account.lifecycle.close.password"), passwordInput),
      check(t("account.lifecycle.close.confirm"), {
        checked: closeConfirmationChecked, disabled: pendingClose, data: { accountCloseConfirmation: "" },
      }),
      kit.button(t(pendingClose ? "account.lifecycle.close.closing" : "account.lifecycle.close.action"), {
        data: { accountCloseAction: "" },
        disabled: (
          pendingClose
          || !closeConfirmationChecked
          || closePasswordDraft.length < 1
        ),
      }),
    );
    const details = kit.details(t("account.lifecycle.close.title"), [form]);
    details.open = pendingClose || closeConfirmationChecked || closePasswordDraft.length > 0;
    return details;
  };

  const renderIdentity = (view) => {
    const signedIn = sessionSnapshot.state === "signed-in";
    const action = desiredAction(sessionSnapshot, actionsSnapshot);
    const notes = [];
    // The close confirmation must outlive the sign-out it causes: rendering
    // it only inside the signed-in lifecycle section made success invisible.
    if (closeMessage) notes.push(note(closeMessage, closeMessageTone));
    if (actionMessage) notes.push(note(actionMessage, "attention"));
    const status = kit.status({
      // Without an account everything here still works: that is not a problem.
      state: "ok",
      title: signedIn ? sessionSnapshot.displayName.trim() || t("account.identity.title") : t("account.page.local"),
      detail: sessionDescription(sessionSnapshot, t),
      notes,
      action: signedIn && action ? kit.button(t(pendingAction === action ? "account.action.signingOut" : "account.action.signOut"), {
        data: { accountIdentityAction: action }, disabled: pendingAction !== null,
      }) : null,
    });
    status.dataset.accountSession = sessionSnapshot.state;
    if (signedIn) status.title = t("account.identity.subject", { subjectId: sessionSnapshot.subjectId });
    view.append(status);

    if (sessionSnapshot.state === "signed-out" && credentialsPort) view.append(renderCredentials());
    else if (action === "sign-in") {
      view.append(actionRow(kit.button(t(pendingAction === action ? "account.action.signingIn" : "account.action.signIn"), {
        primary: true, data: { accountIdentityAction: action }, disabled: pendingAction !== null,
      })));
    }

    if (!signedIn) {
      view.append(kit.group(t("account.page.gives"), ["sync", "memory"].map((id) => kit.row({
        label: t(`account.page.gives.${id}`), detail: t(`account.page.gives.${id}.detail`),
      }))));
      return;
    }
    const exportLink = link(t("account.action.exportData"), "/account/export", { accountExport: "" });
    exportLink.download = "ordax-account-export.json";
    exportLink.setAttribute("aria-label", t("account.action.exportDataAria"));
    view.append(kit.group("", [kit.row({ label: t("account.page.yourData"), detail: t("account.page.yourData.detail"), control: exportLink })]));
    if (accountLifecycleSnapshot && isAccountLifecycleActionSupported(accountLifecycleSnapshot, "close-account")) {
      view.append(renderCloseAccount());
    }
  };

  // Spaces are local first: an account only synchronizes them. Without a
  // signed-in session the local catalog is fully usable (create/select).
  const authorizedSpaces = () => {
    if (sessionSnapshot.state === "signed-in") {
      return deriveAuthorizedSpaces(sessionSnapshot, spacesSnapshot, spaceSelectionSnapshot);
    }
    const ready = spacesSnapshot?.state === "ready";
    const visibleSpaces = ready ? spacesSnapshot.spaces : [];
    const activeSpace = ready && spaceSelectionSnapshot?.state === "selected"
      ? visibleSpaces.find((space) =>
        space.id === spaceSelectionSnapshot.selectedSpace?.id
        && space.kind === spaceSelectionSnapshot.selectedSpace?.kind
        && space.state === "active") ?? null
      : null;
    return Object.freeze({ ready, visibleSpaces, activeSpace });
  };

  const refreshSpaces = () => {
    if (!spacesPort) return;
    void spacesPort.refresh().catch(() => {});
  };

  const renderSpaces = (view) => {
    if (!spacesPort || !spacesSnapshot) {
      view.append(kit.status({ state: "attention", title: t("account.spaces.unavailable"), detail: t("account.spaces.unavailable.detail") }));
      return;
    }
    const loading = spacesSnapshot.state === "loading" || spacesSnapshot.state === "idle";
    const spaceContext = authorizedSpaces();
    const active = spaceContext.activeSpace;
    const notes = [];
    if (createMessage) notes.push(note(createMessage, createMessageTone));
    if (spacesSnapshot.state === "error") notes.push(note(t("account.spaces.error"), "attention"));
    if (spaceMessage) notes.push(note(spaceMessage, "attention"));
    const status = kit.status({
      state: loading ? "working" : spacesSnapshot.state === "ready" ? "ok" : "attention",
      title: loading ? t("account.spaces.loading") : active ? active.name
        : t(spaceContext.ready ? "account.spaces.switcher.noSelection" : "account.spaces.unavailable"),
      detail: active ? t("account.page.space.here") : t("account.spaces.subtitle"),
      notes,
      action: kit.button(t(spacesSnapshot.state === "loading" ? "account.spaces.refreshing" : "account.spaces.refresh"), {
        data: { accountSpacesRefresh: "" }, disabled: spacesSnapshot.state === "loading",
      }),
    });
    if (loading) status.setAttribute("aria-busy", "true");
    view.append(status);

    if (spaceContext.ready) {
      view.append(kit.group(t("account.spaces.title"), spaceContext.visibleSpaces.length === 0
        ? [kit.row({ label: t("account.spaces.empty") })]
        : spaceContext.visibleSpaces.map((space) => renderSpace(space, active?.id === space.id))));
    }

    // An unresolved creation must remain recoverable even if its catalog
    // refresh failed. Never offer a fresh creation while catalog is unavailable.
    if (spaceCreatePort && CREATABLE_SPACE_TYPES.length > 0
        && (spacesSnapshot.state === "ready" || createUnconfirmed)) {
      view.append(renderSpaceCreate());
    } else if (!spaceCreatePort) {
      view.append(node(documentObject, "p", "ordax-page-note", t("account.spaces.create.unavailable")));
    }
    // A Profile Pack is a technical composition of the selected Space, not a
    // separately navigable product or a second account section.
    if (active && profileProvisioningPort) {
      const place = node(documentObject, "div", "ordax-page-stack");
      renderProfiles(place);
      const advanced = kit.details(t("account.spaces.create.advanced"), [place]);
      advanced.dataset.spaceProfileDetails = "";
      view.append(advanced);
    }
  };

  const renderSpace = (space, isSelected) => {
    const access = sessionSnapshot.state !== "signed-in"
      || space.ownerId === sessionSnapshot.subjectId
      ? t("account.spaces.access.owner")
      : t("account.spaces.access.member");
    const kind = t(`account.spaces.kind.${space.kind}`);
    const state = t(`account.spaces.state.${space.state}`);
    const presentation = describeSpacePresentation(space);
    const semanticType = presentation.typeLabelId === null
      ? null
      : t(presentation.typeLabelId);
    const experience = spaceExperiencePort?.get(space) ?? null;
    const metrics = experience?.state === "ready" ? experience.spaceCardMetrics : [];
    let select = null;
    if (spaceSelectionPort && space.state === "active") {
      select = kit.button(t(isSelected ? "account.spaces.selection.selected" : "account.spaces.selection.use"), {
        primary: isSelected, data: { accountSpaceSelect: space.id },
        disabled: isSelected || spaceSelectionSnapshot?.state === "unavailable" || pendingProfileAction !== null,
      });
      if (isSelected) select.setAttribute("aria-current", "true");
    }
    const row = kit.row({
      label: space.name,
      detail: semanticType === null
        ? t("account.spaces.card.detail", { kind, state, access })
        : t("account.spaces.card.detailType", { type: semanticType, kind, state, access }),
      control: select,
      data: {
        spaceKind: space.kind, selected: String(isSelected), spaceState: space.state,
        spaceType: presentation.typeKey ?? "", spaceSemanticSource: presentation.semanticSource,
      },
    });
    if (metrics.length > 0) {
      const facts = node(documentObject, "span", "ordax-page-row-value", metrics.map((metric) => `${metric.label}: ${metric.value}`).join(" · "));
      facts.dataset.spaceDomainMetrics = "";
      row.insertBefore(facts, select);
    }
    return row;
  };

  const renderSpaceCreate = () => {
    const form = node(documentObject, "form", "ordax-page-form ordax-account-space-create-form");
    // Custom localized feedback owns validation; the host bubble
    // (host locale, no live region) must never be the message.
    form.noValidate = true;
    form.dataset.accountSpaceCreate = "";
    form.dataset.accountSpaceRecovery = String(createUnconfirmed);
    const nameInput = documentObject.createElement("input");
    nameInput.type = "text";
    nameInput.required = true;
    nameInput.maxLength = 120;
    nameInput.value = createNameDraft;
    nameInput.autocomplete = "off";
    nameInput.setAttribute("spellcheck", "false");
    nameInput.dataset.accountSpaceCreateName = "";
    const typeInput = documentObject.createElement("select");
    typeInput.dataset.accountSpaceCreateType = "";
    typeInput.required = true;
    typeInput.disabled = createPending || createUnconfirmed;
    for (const type of CREATABLE_SPACE_TYPES) {
      const option = node(documentObject, "option", "", t(type.labelId));
      option.value = type.key;
      typeInput.append(option);
    }
    typeInput.value = createTypeDraft;
    const submit = kit.button(createPending ? t("account.spaces.create.pending")
      : createReceipt ? t("account.spaces.refresh") : t("account.spaces.create.title"), { primary: true });
    submit.type = "submit";
    // Pending catalog reads cannot be raced by a second recovery attempt.
    submit.disabled = createPending || spacesSnapshot.state === "loading"
      || normalizeDisplayName(createNameDraft).length === 0;
    if (createUnconfirmed) {
      submit.setAttribute("aria-label", t("account.spaces.create.retryUnconfirmed"));
    }
    nameInput.disabled = createPending || createUnconfirmed;
    form.append(field(t("account.spaces.create.name"), nameInput), field(t("account.spaces.create.type"), typeInput), submit);
    return kit.group(t("account.spaces.create.title"), [form]);
  };

  const renderProjectBindings = (view) => {
    if (!projectBindingPort || !projectBindingSnapshot) return;
    const busy = projectBindingSnapshot.state === "loading" || pendingProjectBinding !== null;
    const content = [];
    if (projectBindingMessage) content.push(note(projectBindingMessage, projectBindingMessageTone));
    if (projectBindingSnapshot.state !== "ready") {
      const key = projectBindingSnapshot.state === "loading"
        ? "account.projects.mcp.loading"
        : projectBindingSnapshot.state === "error"
          ? "account.projects.mcp.error"
          : "account.projects.mcp.unavailable";
      content.push(note(t(key), projectBindingSnapshot.state === "error" ? "attention" : "information"));
    } else {
      const candidates = projectBindingSnapshot.cloudProjects.filter((project) =>
        project.nextState === "needs_device_binding" || project.linkedLocalProjectId !== null);
      content.push(kit.group("", candidates.length === 0
        ? [kit.row({ label: t("account.projects.mcp.empty") })]
        : candidates.map(renderProjectBinding)));
    }
    content.push(kit.button(t("account.projects.mcp.refresh"), { data: { accountProjectBindingRefresh: "" }, disabled: busy }));
    const details = kit.details(t("account.projects.mcp.title"), content);
    details.dataset.accountProjectBindings = "";
    details.open = Boolean(projectBindingMessage) || projectBindingSnapshot.state === "error";
    view.append(details);
  };

  const renderProjectBinding = (project) => {
    const repository = project.repositoryFullName ?? t("account.projects.mcp.repositoryPending");
    if (project.linkedLocalProjectId !== null) {
      const local = projectBindingSnapshot.localProjects.find((entry) => entry.id === project.linkedLocalProjectId);
      return kit.row({
        label: project.name, detail: repository, data: { state: "here" },
        value: t("account.projects.mcp.linked", { project: local?.name ?? project.linkedLocalProjectId }),
      });
    }
    const blocked = pendingProjectBinding !== null || projectBindingSnapshot.localProjects.length === 0;
    const select = node(documentObject, "select", "ordax-page-input");
    select.setAttribute("aria-label", t("account.projects.mcp.localProject"));
    select.dataset.accountProjectBindingLocal = project.cloudProjectId;
    select.disabled = blocked;
    for (const local of projectBindingSnapshot.localProjects) {
      const option = node(documentObject, "option", "", local.name);
      option.value = local.id;
      select.append(option);
    }
    return kit.row({
      label: project.name, detail: repository,
      control: actionRow(select, kit.button(t("account.projects.mcp.bind"), {
        data: { accountProjectBindingCloud: project.cloudProjectId }, disabled: blocked,
      })),
    });
  };

  const renderProfiles = (view) => {
    if (!profileProvisioningPort || profilePlans === null) {
      view.append(note(t("account.profiles.unavailable.detail")));
      return;
    }

    const selectedSpace = authorizedSpaces().activeSpace;
    const activeProfile = currentProfileForSpace(profileActivationSnapshot, selectedSpace);
    const selectedType = selectedSpace?.domain && selectedSpace?.subtype
      ? getSpaceType(selectedSpace.domain, selectedSpace.subtype) : null;

    if (selectedSpace === null) {
      view.append(note(t("account.profiles.selectSpace")));
    } else if (activeProfile) {
      view.append(note(t("account.profiles.active", {
        profile: t(`account.profiles.name.${activeProfile.slug}`),
        space: selectedSpace.name,
      })));
    }

    // The category hierarchy only organizes already validated active manifests.
    // Neither the taxonomy nor this UI may grant apps, activation or entitlements.
    const categoryView = profileCategoryCatalog === null ? null
      : createProfileTaxonomyView({
          catalogPort: profileCategoryCatalog,
          taxonomy: profileTaxonomy.taxonomy,
          language: localization.getLocale().startsWith("pt") ? "ptBR" : "en",
        });
    // Never offer a Profile from another Space type as an activation choice.
    let visiblePlans = profilePlans.filter(plan => selectedType?.profileBindings.includes(
      `${plan.profile.slug}@${plan.profile.version}`) === true);
    let chooser = null;
    if (categoryView !== null) {
      chooser = node(documentObject, "select", "ordax-page-input");
      chooser.dataset.accountProfileCategory = "";
      chooser.setAttribute("aria-label", t("account.profiles.categories.label"));
      const all = node(documentObject, "option", "", t("account.profiles.categories.all"));
      all.value = "";
      chooser.append(all);
      const appendCategories = (categories, depth) => {
        for (const category of categories) {
          if (category.profileCount === 0) continue;
          const label = `${"— ".repeat(depth)}${category.label} (${category.profileCount})`;
          const option = node(documentObject, "option", "", label);
          option.value = category.id;
          chooser.append(option);
          appendCategories(category.children, depth + 1);
        }
      };
      appendCategories(categoryView.roots, 0);
      chooser.value = selectedProfileCategory ?? "";
      visiblePlans = visiblePlans.filter((plan) => {
        const published = profileCategoryCatalog.get(plan.profile.slug, plan.profile.version);
        if (published === null) return false; // never promote a draft by listing it
        if (selectedProfileCategory === null) return true;
        const category = categoryView.getCategory(published.category);
        return category !== null && (
          category.id === selectedProfileCategory
          || category.ancestorIds.includes(selectedProfileCategory)
        );
      });
    }

    const rows = visiblePlans.map((plan) => {
      const isActive = Boolean(
        activeProfile
        && activeProfile.slug === plan.profile.slug
        && activeProfile.version === plan.profile.version,
      );
      let action = null;
      if (profileActivationPort && selectedSpace && isActive) {
        action = kit.button(t(pendingProfileAction === `deactivate:${selectedSpace.id}`
          ? "account.profiles.deactivating" : "account.profiles.deactivate"), {
          data: { accountProfileAction: "deactivate", accountProfileSpaceId: selectedSpace.id },
          disabled: pendingProfileAction !== null,
        });
      } else if (profileActivationPort && selectedSpace && plan.mayActivate === true) {
        action = kit.button(t(pendingProfileAction === `activate:${plan.profile.slug}`
          ? "account.profiles.activating" : "account.profiles.activate"), {
          data: {
            accountProfileAction: "activate", accountProfileSlug: plan.profile.slug,
            accountProfileVersion: String(plan.profile.version),
            accountProfileSpaceId: selectedSpace.id, accountProfileSpaceKind: selectedSpace.kind,
          },
          disabled: pendingProfileAction !== null,
        });
      }
      return kit.row({
        label: t(`account.profiles.name.${plan.profile.slug}`),
        detail: t(plan.offlineAfterInstall ? "account.profiles.detail.offline" : "account.profiles.detail.online", {
          version: plan.profile.version,
          delivery: t(`account.profiles.delivery.${plan.deliveryMode}`),
        }),
        value: isActive ? t("account.profiles.state.active") : t(`account.profiles.state.${plan.state}`),
        control: action,
        data: { profileSlug: plan.profile.slug, selected: String(isActive), availability: plan.state, ...(isActive ? { state: "here" } : {}) },
      });
    });
    if (rows.length === 0 && categoryView !== null) rows.push(kit.row({ label: t("account.profiles.categories.empty") }));
    if (rows.length > 0) view.append(kit.group(t("account.profiles.title"), rows, { action: chooser }));
    if (profileMessage) view.append(note(profileMessage, profileMessageTone));
  };

  const renderMemory = (view) => {
    if (memoryReview === null) {
      view.append(kit.status({ state: "attention", title: t("account.memory.unavailable"), detail: t("account.memory.unavailable.detail") }));
      return;
    }

    if (preferencePort && preferenceSnapshot) {
      const enabled = memoryAutoCaptureEnabled(preferenceSnapshot);
      view.append(kit.group("", [kit.row({
        label: t("account.memory.autoCapture.label"),
        detail: t("account.memory.autoCapture.detail"),
        control: kit.toggle({
          on: enabled, name: t("account.memory.autoCapture.label"),
          label: enabled ? t("account.memory.autoCapture.disable") : t("account.memory.autoCapture.enable"),
          data: { accountMemoryAutoCapture: enabled ? "off" : "on" },
        }),
      })]));
    }

    const conflictSnapshot = memoryConflictPort?.getSnapshot() ?? null;
    // Resolving the last conflict empties the list; the confirmation must
    // not be gated on conflicts remaining.
    if (memoryConflictMessage) view.append(note(memoryConflictMessage, memoryConflictMessageTone));
    if (conflictSnapshot?.conflictCount > 0) {
      const conflicts = kit.group(t("account.memory.conflicts.title"), conflictSnapshot.conflicts.map((conflict) => {
        const buttons = conflict.allowedDecisions.map((decision) => {
          const label = decision === "preserve-local-intent"
            ? t("account.memory.conflicts.preserveLocal")
            : decision === "accept-authoritative-remote"
              ? t("account.memory.conflicts.acceptRemote")
              : null;
          if (label === null) throw new Error("Memory conflict review exposed an unsupported decision");
          return kit.button(label, {
            data: { accountMemoryConflictId: conflict.objectId, accountMemoryConflictDecision: decision },
            disabled: pendingMemoryConflict === conflict.objectId,
          });
        });
        return kit.row({
          label: conflict.state === "manual-resolution-required"
            ? t("account.memory.conflicts.manual")
            : t("account.memory.conflicts.awaitingRemote"),
          detail: t("account.memory.conflicts.detail", { reason: conflict.reason, revision: conflict.serverRevision }),
          control: buttons.length > 0 ? actionRow(...buttons) : null,
        });
      }));
      conflicts.dataset.accountMemoryConflicts = "";
      view.append(conflicts);
    }

    const host = node(documentObject, "div", "ordax-memory-review-host ordax-page-fill");
    view.append(host);
    memoryReviewControls = mountMemoryReviewControls(host, memoryReview, {
      title: t("account.memory.review.title"),
      description: t("account.memory.review.description"),
      searchPlaceholder: t("account.memory.review.searchPlaceholder"),
      ownerGroup: t("account.memory.review.ownerGroup"),
      deviceOwner: t("account.memory.review.deviceOwner"),
      accountOwner: t("account.memory.review.accountOwner"),
      empty: t("account.memory.review.empty"),
      addPlaceholder: t("account.memory.review.addPlaceholder"),
      add: t("account.memory.review.add"),
      save: t("account.memory.review.save"),
      remove: t("account.memory.review.remove"),
      removePrompt: t("account.memory.review.removePrompt"),
      removeConfirm: t("account.memory.review.removeConfirm"),
      removeCancel: t("account.memory.review.removeCancel"),
      previous: t("account.memory.review.previous"),
      next: t("account.memory.review.next"),
      saving: t("account.memory.review.saving"),
      saved: t("account.memory.review.saved"),
      saveError: t("account.memory.review.saveError"),
      contentLabel: t("account.memory.review.contentLabel"),
      export: t("account.memory.review.export"),
      exported: t("account.memory.review.exported"),
      exportError: t("account.memory.review.exportError"),
      clearAll: t("account.memory.review.clearAll"),
      clearAllPrompt: t("account.memory.review.clearAllPrompt"),
      clearAllConfirm: t("account.memory.review.clearAllConfirm"),
      clearAllCancel: t("account.memory.review.clearAllCancel"),
    });
  };

  const renderContinuity = (view) => {
    const pending = syncSnapshot?.pendingMutationCount ?? 0;
    const active = syncSnapshot?.accountContinuity === "active" && syncSnapshot?.transport === "available";
    const hostRequired = syncSnapshot?.transport === "host-required";
    const key = !syncSnapshot ? "Unavailable" : active ? "Active" : hostRequired ? "HostRequired" : "Inactive";
    view.append(kit.status({
      // Working on one computer alone is a normal state, not a fault.
      state: syncSnapshot ? "ok" : "attention",
      title: t(!syncSnapshot ? "account.card.unavailable" : active ? "account.page.sync.on" : "account.page.sync.off"),
      detail: t(`account.card.continuity${key}.detail`),
    }));
    const areas = workspaceMetadataSnapshot?.areas ?? [];
    const apps = areas.reduce((total, area) => total + area.appIds.length, 0);
    const counted = (one, many, count) => t(count === 1 ? one : many, { count });
    const appearanceTracked = syncSnapshot?.trackedDataClasses.includes("appearance") ?? false;
    const durable = syncSnapshot?.queuePersistence === "device";
    view.append(kit.group(t("account.page.sync.what"), [
      kit.row({
        label: t("account.card.appearance"),
        value: t(appearanceTracked ? "account.card.appearanceTracked" : "account.card.appearanceUntracked"),
      }),
      kit.row({
        label: t("account.card.workspace"),
        detail: t(workspaceMetadataSnapshot ? "account.card.workspace.detail" : "account.card.workspaceUnavailable.detail"),
        value: workspaceMetadataSnapshot
          ? t("account.card.workspaceCounts", {
            areas: counted("account.card.area.one", "account.card.area.many", areas.length),
            apps: counted("account.card.app.one", "account.card.app.many", apps),
          })
          : t("account.card.metadataUnavailable"),
      }),
      kit.row({
        label: t("account.card.localChanges"),
        detail: !syncSnapshot ? t("account.card.syncUnavailable.detail")
          : [t(pending > 0 ? "account.card.pending.detail" : "account.card.noPending.detail"),
            t(durable ? "account.card.queueDurable.detail" : "account.card.queueSession.detail")].join(" "),
        value: !syncSnapshot ? t("account.card.stateUnavailable")
          : pending > 0 ? counted("account.card.pending.one", "account.card.pending.many", pending) : t("account.card.noPending"),
      }),
    ]));
  };

  const paint = (slot, interaction = null) => {
    memoryReviewControls?.dispose();
    memoryReviewControls = null;
    slot.replaceChildren();
    slot.dataset.ordaxAccountOverviewView = "";
    slot.dataset.accountActiveSection = activeSection;
    const { page, content: view } = createSectionPage(documentObject, {
      name: "account",
      navigationLabel: t("account.navigation.aria"),
      dataKey: "accountSection",
      items: ACCOUNT_SECTIONS.map(({ id, messageId }) => ({ id, label: t(messageId), active: activeSection === id })),
      title: t(`account.section.${activeSection}.title`),
    });
    if (activeSection === "overview") {
      renderIdentity(view);
    } else if (activeSection === "spaces") {
      renderSpaces(view);
      renderProjectBindings(view);
    } else if (activeSection === "memory") {
      renderMemory(view);
    } else if (activeSection === "sync") {
      renderContinuity(view);
    }
    slot.append(page);
    restoreInteractionState(slot, interaction);
  };

  const renderView = (force = false) => {
    if (destroyed) return;
    const slot = findSlot();
    if (!slot) {
      memoryReviewControls?.dispose();
      memoryReviewControls = null;
      mountedSlot = null;
      return;
    }
    if (!force && slot === mountedSlot) return;
    const interaction =
      force && slot === mountedSlot ? captureInteractionState(slot) : null;
    mountedSlot = slot;
    paint(slot, interaction);
  };

  const replaceView = () => renderView(true);

  const refreshRegistrationPolicy = async () => {
    if (
      destroyed
      || registrationPolicyPending
      || sessionSnapshot.state !== "signed-out"
      || credentialsPort === null
      || typeof credentialsPort.registrationPolicy !== "function"
    ) {
      if (!isIdentityActionSupported(actionsSnapshot, "register")) {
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
          || sessionSnapshot.state !== "signed-out") return;
      hostedSignupAllowed = isHostedSignupEnabled(policy);
      registrationPolicy = policy.registrationEnabled === true && isIdentityActionSupported(actionsSnapshot, "register") ? policy : null;
      if (registrationPolicy === null) registrationLegalAccepted = false;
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
        replaceView();
      }
    }
  };

  const invoke = async (action) => {
    if (
      pendingAction !== null ||
      !isIdentityActionSupported(actionsSnapshot, action)
    ) {
      return;
    }
    const credentialInput = (
      credentialsPort
      && sessionSnapshot.state === "signed-out"
      && (action === "sign-in" || action === "register")
    )
      ? {
          email: credentialEmailDraft,
          password: credentialPasswordDraft,
          ...(action === "register" ? { legalAccepted: registrationLegalAccepted } : {}),
        }
      : null;
    credentialPasswordDraft = "";
    const ordinal = ++actionOrdinal;
    pendingAction = action;
    actionMessage = "";
    spaceMessage = "";
    replaceView();
    try {
      let credentialResult = null;
      if (credentialInput) {
        credentialResult = action === "sign-in"
          ? await withIdentityActionTimeout(credentialsPort.signIn(credentialInput))
          : await withIdentityActionTimeout(credentialsPort.register(credentialInput));
        // The adapter can complete after the user has changed or revoked the
        // session. Do not refresh the new account for the old operation.
        if (destroyed || ordinal !== actionOrdinal) return;
        if (typeof sessionPort.refresh === "function") {
          await withIdentityActionTimeout(sessionPort.refresh());
        }
        if (credentialResult?.confirmationRequired) {
          actionMessage = t("account.credentials.confirmationRequired");
        }
      } else {
        await withIdentityActionTimeout(actionsPort.execute(action));
      }
      if (destroyed || ordinal !== actionOrdinal) return;
    } catch (error) {
      if (destroyed || ordinal !== actionOrdinal) return;
      actionMessage = t(error?.code === "identity-action-timeout"
        ? "account.action.timeout" : "account.action.failed");
    } finally {
      if (!destroyed && ordinal === actionOrdinal) {
        pendingAction = null;
        replaceView();
      }
    }
  };

  const closeAccount = async () => {
    if (
      destroyed
      || pendingClose
      || sessionSnapshot.state !== "signed-in"
      || accountLifecyclePort === null
      || accountLifecycleSnapshot === null
      || !isAccountLifecycleActionSupported(accountLifecycleSnapshot, "close-account")
      || closeConfirmationChecked !== true
      || closePasswordDraft.length < 1
    ) {
      return;
    }

    let operationPassword = closePasswordDraft;
    closePasswordDraft = "";
    closeConfirmationChecked = false;
    pendingClose = true;
    closeMessage = "";
    const ordinal = ++closeOrdinal;
    const actingSubjectId = sessionSnapshot.subjectId ?? null;
    const isCurrentCloseContext = () => !destroyed
      && ordinal === closeOrdinal
      && sessionSnapshot.state === "signed-in"
      && sessionSnapshot.subjectId === actingSubjectId;
    replaceView();

    let closed = false;
    try {
      const result = await accountLifecyclePort.closeAccount({
        password: operationPassword,
        confirmation: "close-account",
      });
      operationPassword = "";
      if (result?.closed !== true) throw new Error("invalid close result");
      closed = true;
      // The host may already have signed this account out while closing.
      // Only a different signed-in subject makes the confirmation foreign.
      if (destroyed
        || (sessionSnapshot.state === "signed-in"
          && sessionSnapshot.subjectId !== actingSubjectId)) return;
      closeMessage = t("account.lifecycle.close.closed");
      closeMessageTone = "information";
      if (typeof sessionPort.refresh === "function") {
        // Readback failure cannot un-close the account or turn the
        // confirmed success into a failure message.
        try { await sessionPort.refresh(); } catch { /* confirmation stands */ }
      }
    } catch {
      operationPassword = "";
      if (closed || !isCurrentCloseContext()) return;
      closeMessage = t("account.lifecycle.close.failed");
      closeMessageTone = "attention";
    } finally {
      operationPassword = "";
      // A confirmed close paints its confirmation even when the sign-out
      // it caused already fenced this operation's ordinal.
      if (!destroyed && (ordinal === closeOrdinal || closed)) {
        pendingClose = false;
        replaceView();
      }
    }
  };

  const onChange = (event) => {
    const control = event.target;
    if (control instanceof HTMLSelectElement && root.contains(control)
        && control.matches("[data-account-space-create-type]") && !createPending && !createUnconfirmed) {
      if (CREATABLE_SPACE_TYPES.some(type => type.key === control.value)) {
        createTypeDraft = control.value;
        createIdempotencyKey = null;
        createReceipt = null;
        createMessage = "";
      }
      return;
    }
    if (!(control instanceof HTMLSelectElement)
        || !root.contains(control)
        || !control.matches("[data-account-profile-category]")
        || profileCategoryCatalog === null) return;
    const next = control.value;
    const view = createProfileTaxonomyView({
      catalogPort: profileCategoryCatalog,
      taxonomy: profileTaxonomy.taxonomy,
      language: localization.getLocale().startsWith("pt") ? "ptBR" : "en",
    });
    if (next !== "" && view.getCategory(next) === null) return;
    selectedProfileCategory = next === "" ? null : next;
    replaceView();
  };

  const onInput = (event) => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !root.contains(input)) return;
    if (input.matches("[data-account-space-create-name]") && !createPending && !createUnconfirmed) {
      createNameDraft = input.value;
      createIdempotencyKey = null;
      createReceipt = null;
      createMessage = "";
      const submit = root.querySelector("[data-account-space-create] button[type=submit]");
      if (submit) submit.disabled = normalizeDisplayName(createNameDraft).length === 0;
    } else if (input.matches("[data-account-credential-email]")) {
      credentialEmailDraft = input.value;
    } else if (input.matches("[data-account-credential-password]")) {
      credentialPasswordDraft = input.value;
    } else if (input.matches("[data-account-registration-legal-acceptance]")) {
      registrationLegalAccepted = input.checked;
      replaceView();
    } else if (input.matches("[data-account-close-password]")) {
      closePasswordDraft = input.value;
      const closeButton = root.querySelector("[data-account-close-action]");
      if (closeButton instanceof HTMLButtonElement) {
        closeButton.disabled = (
          pendingClose
          || !closeConfirmationChecked
          || closePasswordDraft.length < 1
        );
      }
    } else if (input.matches("[data-account-close-confirmation]")) {
      closeConfirmationChecked = input.checked === true;
      const closeButton = root.querySelector("[data-account-close-action]");
      if (closeButton instanceof HTMLButtonElement) {
        closeButton.disabled = (
          pendingClose
          || !closeConfirmationChecked
          || closePasswordDraft.length < 1
        );
      }
    }
  };

  const onSubmit = (event) => {
    const form = event.target;
    if (!form?.matches?.("[data-account-space-create]") || !root.contains(form)) return;
    event.preventDefault();
    if (!spaceCreatePort || createPending || destroyed
        || spacesSnapshot?.state === "loading"
        || (spacesSnapshot?.state !== "ready" && !createUnconfirmed)) return;
    const selectedType = CREATABLE_SPACE_TYPES.find(type => type.key === createTypeDraft);
    const name = normalizeDisplayName(createNameDraft);
    if (!selectedType || name.length === 0 || name.length > 120) return;
    const crypto = desktopWindow?.crypto;
    if (!createIdempotencyKey) {
      if (typeof crypto?.randomUUID !== "function") {
        createMessage = t("account.spaces.create.secureIdUnavailable");
        createMessageTone = "attention";
        replaceView();
        return;
      }
      createIdempotencyKey = crypto.randomUUID();
    }
    const subjectId = sessionSnapshot.subjectId ?? null;
    const intent = {
      name,
      domain: selectedType.domain,
      subtype: selectedType.subtype,
      idempotencyKey: createIdempotencyKey,
    };
    const ordinal = ++createOrdinal;
    createPending = true;
    createMessage = "";
    spaceMessage = "";
    replaceView();
    void (async () => {
      try {
        const receipt = createReceipt ?? await spaceCreatePort.create(intent);
        if (destroyed || ordinal !== createOrdinal || sessionSnapshot.subjectId !== subjectId) return;
        if (typeof receipt?.space?.id !== "string" || receipt.space.id.length === 0) {
          throw new Error("Space creation receipt lacks an identifiable Space");
        }
        // A valid receipt confirms only the write, not the authorization to use it.
        // Persist it for this logical intent so a failed catalog refresh retries
        // only the read instead of repeating a mutation already accepted by Host.
        createReceipt = receipt;
        await spacesPort.refresh();
        if (destroyed || ordinal !== createOrdinal || sessionSnapshot.subjectId !== subjectId) return;
        const fresh = validateSpacesSnapshot(spacesPort.getSnapshot());
        const match = fresh.state === "ready" && fresh.spaces.find(space =>
          space.id === receipt.space.id
          && (subjectId === null || space.ownerId === subjectId)
          && space.state === "active");
        if (!match) throw new Error("Space not visible in refreshed authorized catalog");
        // Confirmation and authorized catalog visibility complete creation.
        // Selecting that Space is a separate optional navigation operation:
        // its failure must never ask the user to retry an already-created Space.
        createMessage = t("account.spaces.create.createdPending");
        createMessageTone = "information";
        createUnconfirmed = false;
        createNameDraft = "";
        createIdempotencyKey = null;
        createReceipt = null;
        if (spaceSelectionPort) {
          try {
            spaceSelectionPort.select(match.id);
          } catch {
            spaceMessage = t("account.spaces.selection.failed");
          }
        }
      } catch {
        if (destroyed || ordinal !== createOrdinal || sessionSnapshot.subjectId !== subjectId) return;
        // Keep the original fields and UUID fixed until a canonical confirmation.
        createUnconfirmed = true;
        createMessage = t("account.spaces.create.retryUnconfirmed");
        createMessageTone = "attention";
      } finally {
        if (!destroyed && ordinal === createOrdinal) {
          createPending = false;
          replaceView();
        }
      }
    })();
  };

  const onClick = (event) => {
    const hostedSignup = event.target.closest("[data-account-hosted-signup]");
    if (hostedSignup && root.contains(hostedSignup)) {
      requestNativeHostedSignup(event, root.ownerDocument.defaultView, hostedSignupBridge);
      return;
    }
    const sectionButton = event.target.closest("[data-account-section]");
    if (
      sectionButton
      && root.contains(sectionButton)
      && validAccountSection(sectionButton.dataset.accountSection)
    ) {
      const nextSection = sectionButton.dataset.accountSection;
      actionMessage = "";
      spaceMessage = "";
      profileMessage = "";
      if (activationPort) {
        activationPort.publish({ appId: "account", target: nextSection });
      } else {
        activeSection = nextSection;
        replaceView();
        if (nextSection === "spaces") {
          refreshSpaces();
          void projectBindingPort?.refresh();
        }
      }
      return;
    }

    const projectBindingRefresh = event.target.closest("[data-account-project-binding-refresh]");
    if (projectBindingRefresh && root.contains(projectBindingRefresh) && projectBindingPort) {
      projectBindingMessage = "";
      void projectBindingPort.refresh();
      return;
    }

    const projectBindingButton = event.target.closest("[data-account-project-binding-cloud]");
    if (projectBindingButton && root.contains(projectBindingButton) && projectBindingPort) {
      if (pendingProjectBinding !== null) return;
      const cloudProjectId = projectBindingButton.dataset.accountProjectBindingCloud;
      const select = [...root.querySelectorAll("[data-account-project-binding-local]")]
        .find((entry) => entry.dataset.accountProjectBindingLocal === cloudProjectId);
      const localProjectId = select?.value ?? "";
      if (!localProjectId) return;
      pendingProjectBinding = cloudProjectId;
      projectBindingMessage = "";
      const ordinal = ++projectBindingOrdinal;
      const actingSubjectId = sessionSnapshot.subjectId;
      const isCurrentBinding = () => !destroyed
        && ordinal === projectBindingOrdinal
        && sessionSnapshot.subjectId === actingSubjectId;
      replaceView();
      void projectBindingPort.link(localProjectId, cloudProjectId)
        .then(() => {
          if (isCurrentBinding()) {
            projectBindingMessage = t("account.projects.mcp.linkedPending"); projectBindingMessageTone = "information";
          }
        })
        .catch(() => {
          if (isCurrentBinding()) {
            projectBindingMessage = t("account.projects.mcp.failed"); projectBindingMessageTone = "attention";
          }
        })
        .finally(() => {
          if (ordinal === projectBindingOrdinal) {
            pendingProjectBinding = null;
            if (!destroyed) replaceView();
          }
        });
      return;
    }

    const refreshButton = event.target.closest("[data-account-spaces-refresh]");
    if (refreshButton && root.contains(refreshButton)) {
      spaceMessage = "";
      profileMessage = "";
      refreshSpaces();
      return;
    }

    const memoryConflictButton = event.target.closest("[data-account-memory-conflict-id]");
    if (memoryConflictButton && root.contains(memoryConflictButton) && memoryConflictPort) {
      const objectId = memoryConflictButton.dataset.accountMemoryConflictId;
      const decision = memoryConflictButton.dataset.accountMemoryConflictDecision;
      pendingMemoryConflict = objectId;
      memoryConflictMessage = "";
      const ordinal = ++memoryConflictOrdinal;
      const actingSubjectId = sessionSnapshot.subjectId;
      const isCurrentConflict = () => !destroyed
        && ordinal === memoryConflictOrdinal
        && sessionSnapshot.subjectId === actingSubjectId;
      replaceView();
      void memoryConflictPort.resolve(objectId, decision)
        .then(() => {
          if (!isCurrentConflict()) return;
          memoryConflictMessage = decision === "preserve-local-intent"
            ? t("account.memory.conflicts.preserved")
            : t("account.memory.conflicts.remoteAccepted");
          memoryConflictMessageTone = "information";
        })
        .catch(() => {
          if (isCurrentConflict()) {
            memoryConflictMessage = t("account.memory.conflicts.failed"); memoryConflictMessageTone = "attention";
          }
        })
        .finally(() => {
          if (ordinal === memoryConflictOrdinal) {
            pendingMemoryConflict = null;
            if (!destroyed) replaceView();
          }
        });
      return;
    }

    const memoryPolicyButton = event.target.closest("[data-account-memory-auto-capture]");
    if (memoryPolicyButton && root.contains(memoryPolicyButton) && preferencePort) {
      preferencePort.set(
        MEMORY_AUTO_CAPTURE_PREFERENCE_ID,
        memoryPolicyButton.dataset.accountMemoryAutoCapture,
      );
      return;
    }

    const spaceButton = event.target.closest("[data-account-space-select]");
    if (spaceButton && root.contains(spaceButton) && spaceSelectionPort) {
      if (pendingProfileAction !== null) return;
      try {
        if (!authorizedSpaces().visibleSpaces.some((space) =>
          space.id === spaceButton.dataset.accountSpaceSelect && space.state === "active"
        )) {
          throw new Error("Space selection is not authorized by the current catalog");
        }
        spaceSelectionPort.select(spaceButton.dataset.accountSpaceSelect);
        spaceMessage = "";
        profileMessage = "";
      } catch {
        spaceMessage = t("account.spaces.selection.failed");
      }
      replaceView();
      return;
    }

    const profileButton = event.target.closest("[data-account-profile-action]");
    if (profileButton && root.contains(profileButton) && profileActivationPort) {
      if (pendingProfileAction !== null) return;
      const actingSubjectId = sessionSnapshot.subjectId ?? null;
      const selectedSpace = authorizedSpaces().activeSpace;
      if (!selectedSpace || selectedSpace.id !== profileButton.dataset.accountProfileSpaceId) {
        profileMessage = t("account.profiles.failed");
        replaceView();
        return;
      }
      const action = profileButton.dataset.accountProfileAction;
      const operationKey = action === "activate"
        ? `activate:${profileButton.dataset.accountProfileSlug ?? ""}`
        : `deactivate:${selectedSpace.id}`;
      const ordinal = ++profileOrdinal;
      pendingProfileAction = operationKey;
      pendingProfileSpaceId = selectedSpace.id;
      const isCurrentProfileContext = () => (
        !destroyed
        && ordinal === profileOrdinal
        && (sessionSnapshot.subjectId ?? null) === actingSubjectId
        && authorizedSpaces().activeSpace?.id === selectedSpace.id
        && authorizedSpaces().activeSpace?.kind === selectedSpace.kind
      );
      profileMessage = "";
      replaceView();
      void (async () => {
        try {
          if (action === "activate") {
            const version = Number(profileButton.dataset.accountProfileVersion);
            if (!Number.isSafeInteger(version) || version < 1) throw new TypeError("invalid Profile version");
            const intent = {
              spaceId: selectedSpace.id,
              spaceKind: selectedSpace.kind,
              profile: {
                slug: profileButton.dataset.accountProfileSlug,
                version,
              },
              components: [],
            };
            const preview = await profileActivationPort.previewActivation(intent);
            const acceptedDigest = assertMvpZeroComponentProfileReview(preview);
            // A stale preview cannot be authorized for a different Space or account.
            if (!isCurrentProfileContext()) return;
            const next = await profileActivationPort.activate({
              ...intent,
              expectedRevision: preview.expectedRevision,
              acceptedPermissionDiffSha256: acceptedDigest,
            });
            if (!isCurrentProfileContext()) return;
            profileActivationSnapshot = validateProfileActivationState(next);
            profileMessage = t("account.profiles.activated");
            profileMessageTone = "information";
          } else if (action === "deactivate") {
            const next = await profileActivationPort.deactivate(selectedSpace.id);
            if (!isCurrentProfileContext()) return;
            profileActivationSnapshot = validateProfileActivationState(next);
            profileMessage = t("account.profiles.deactivated");
            profileMessageTone = "information";
          } else {
            throw new TypeError("unsupported Profile action");
          }
        } catch {
          if (isCurrentProfileContext()) {
            profileMessage = t("account.profiles.failed");
            profileMessageTone = "attention";
          }
        } finally {
          if (ordinal === profileOrdinal) {
            pendingProfileAction = null;
            pendingProfileSpaceId = null;
            if (!destroyed) replaceView();
          }
        }
      })();
      return;
    }

    const closeButton = event.target.closest("[data-account-close-action]");
    if (closeButton && root.contains(closeButton)) {
      void closeAccount();
      return;
    }

    const button = event.target.closest("[data-account-identity-action]");
    if (button && root.contains(button)) {
      void invoke(button.dataset.accountIdentityAction);
    }
  };

  root.addEventListener("submit", onSubmit);
  root.addEventListener("click", onClick);
  root.addEventListener("input", onInput);
  root.addEventListener("change", onChange);
  const unsubscribeRender = lifecycle.subscribeRender(() => {
    const persistedTarget = lifecycle.getAppTarget("account");
    const nextSection = persistedTarget === "profiles" ? "spaces"
      : validAccountSection(persistedTarget) ? persistedTarget : "overview";
    if (nextSection !== activeSection) {
      actionMessage = "";
      spaceMessage = "";
      profileMessage = "";
    }
    activeSection = nextSection;
    renderView(false);
  });
  const unsubscribeActivation = activationPort?.subscribe((activation) => {
    if (
      activation.appId === "account"
      && activation.target !== null
      && validAccountSection(activation.target)
    ) {
      activeSection = activation.target;
      actionMessage = "";
      spaceMessage = "";
      profileMessage = "";
      replaceView();
      if (activeSection === "spaces") {
        refreshSpaces();
        void projectBindingPort?.refresh();
      }
    }
  });
  const unsubscribeSession = sessionPort.subscribe((snapshot) => {
    const previousSession = sessionSnapshot;
    const priorState = previousSession.state;
    const priorSubject = priorState === "signed-in"
      ? previousSession.subjectId : null;
    sessionSnapshot = validateIdentitySessionSnapshot(snapshot);
    const currentSubject = sessionSnapshot.state === "signed-in"
      ? sessionSnapshot.subjectId : null;
    // A repeated observation is not a new login/logout. Keep pending writes,
    // drafts and legal consent intact; only repaint if the same user's
    // presentation (name/email) actually changed.
    if (priorState === sessionSnapshot.state && priorSubject === currentSubject) {
      if (
        previousSession.displayName !== sessionSnapshot.displayName
        || previousSession.email !== sessionSnapshot.email
      ) replaceView();
      return;
    }
    if (priorState !== sessionSnapshot.state || priorSubject !== currentSubject) {
      // Fence every account-scoped completion before painting the new user.
      // Closing an account and credentials requests are never transferable.
      actionOrdinal += 1;
      pendingAction = null;
      closeOrdinal += 1;
      pendingClose = false;
      closePasswordDraft = "";
      closeConfirmationChecked = false;
      // A confirmed close survives the sign-out it causes; it is foreign
      // only to a different signed-in account.
      if (currentSubject !== null) closeMessage = "";
      credentialPasswordDraft = "";
      registrationPolicyOrdinal += 1;
      registrationPolicyPending = false;
      registrationPolicy = null;
      hostedSignupAllowed = false;
      registrationLegalAccepted = false;
    }
    if (priorSubject !== currentSubject && currentSubject !== null) {
      // Switching accounts invalidates in-flight reads; signing out keeps
      // local Spaces usable, so the local catalog is not reset.
      spacesPort?.reset();
      projectBindingPort?.reset();
      projectBindingMessage = "";
      pendingProjectBinding = null;
      createOrdinal += 1;
      createPending = false;
      createIdempotencyKey = null;
      createUnconfirmed = false;
      createNameDraft = "";
      createReceipt = null;
      createMessage = "";
      // Old Profile Pack completions must not write into the next account.
      profileOrdinal += 1;
      pendingProfileAction = null;
      pendingProfileSpaceId = null;
      spaceMessage = "";
      profileMessage = "";
      // Memory conflict feedback and its pending lock belong to the old
      // account; the next account must not inherit either.
      memoryConflictMessage = "";
      pendingMemoryConflict = null;
    }
    if (sessionSnapshot.state !== "signed-in") {
      closePasswordDraft = "";
      closeConfirmationChecked = false;
      if (closeMessageTone !== "information") closeMessage = "";
    } else {
      registrationPolicy = null;
      registrationLegalAccepted = false;
      hostedSignupAllowed = false;
    }
    if (sessionSnapshot.state === "signed-out") void refreshRegistrationPolicy();
    actionMessage = "";
    replaceView();
    if (activeSection === "spaces") {
      refreshSpaces();
      void projectBindingPort?.refresh();
    }
  });
  const unsubscribeAccountLifecycle = accountLifecyclePort?.subscribe((snapshot) => {
    accountLifecycleSnapshot = validateAccountLifecycleSnapshot(snapshot);
    if (!isAccountLifecycleActionSupported(accountLifecycleSnapshot, "close-account")) {
      closePasswordDraft = "";
      closeConfirmationChecked = false;
      // Losing the close capability after a confirmed close must not erase
      // the confirmation the user has not necessarily read yet.
      if (closeMessageTone !== "information") closeMessage = "";
      pendingClose = false;
      closeOrdinal += 1;
    }
    replaceView();
  });
  const unsubscribeActions = actionsPort.subscribe((snapshot) => {
    const previousActions = actionsSnapshot;
    actionsSnapshot = validateIdentityActionsSnapshot(snapshot);
    // Supported actions are the complete public presentation contract.
    // Equivalent snapshots must not erase feedback or refetch registration.
    if (
      previousActions.supportedActions.length === actionsSnapshot.supportedActions.length
      && previousActions.supportedActions.every(
        (action, index) => action === actionsSnapshot.supportedActions[index]
      )
    ) return;
    actionMessage = "";
    if (!isIdentityActionSupported(actionsSnapshot, "register")) {
      registrationPolicy = null;
      registrationLegalAccepted = false;
    }
    replaceView();
    if (sessionSnapshot.state === "signed-out" && registrationPolicy === null) {
      void refreshRegistrationPolicy();
    }
  });
  const unsubscribeSync = syncPort?.subscribe((snapshot) => {
    syncSnapshot = validateSyncRuntimeSnapshot(snapshot);
    replaceView();
  });
  const unsubscribeWorkspaceMetadata = workspaceMetadataPort?.subscribe((snapshot) => {
    workspaceMetadataSnapshot = validateWorkspaceMetadata(snapshot);
    replaceView();
  });
  const unsubscribeSpaces = spacesPort?.subscribe((snapshot) => {
    spacesSnapshot = validateSpacesSnapshot(snapshot);
    replaceView();
  });
  const unsubscribeProjectBinding = projectBindingPort?.subscribe((snapshot) => {
    projectBindingSnapshot = validateProjectBindingReviewSnapshot(snapshot);
    if (activeSection === "spaces") replaceView();
  });
  const unsubscribeSpaceSelection = spaceSelectionPort?.subscribe((snapshot) => {
    spaceSelectionSnapshot = validateSpaceSelectionSnapshot(snapshot);
    if (pendingProfileSpaceId !== null
        && authorizedSpaces().activeSpace?.id !== pendingProfileSpaceId) {
      // Global Space switching must not retain a mutation lock for another Space.
      profileOrdinal += 1;
      pendingProfileAction = null;
      pendingProfileSpaceId = null;
      profileMessage = "";
    }
    replaceView();
  });
  const unsubscribeSpaceExperience = spaceExperiencePort?.subscribe(() => {
    if (activeSection === "spaces") replaceView();
  });
  const unsubscribeProfileActivation = profileActivationPort?.subscribe?.((snapshot) => {
    profileActivationSnapshot = validateProfileActivationState(snapshot);
    if (activeSection === "spaces") replaceView();
  });
  const unsubscribePreferences = preferencePort?.subscribe((snapshot) => {
    preferenceSnapshot = snapshot;
    if (activeSection === "memory") replaceView();
  });
  if (activeSection === "spaces") {
    refreshSpaces();
    void projectBindingPort?.refresh();
  }
  if (sessionSnapshot.state === "signed-out" && credentialsPort) {
    void refreshRegistrationPolicy();
  }

  return Object.freeze({
    destroy() {
      destroyed = true;
      unsavedExitGuard.dispose();
      actionOrdinal += 1;
      profileOrdinal += 1;
      projectBindingOrdinal += 1;
      memoryConflictOrdinal += 1;
      pendingProfileAction = null;
      pendingProfileSpaceId = null;
      memoryReviewControls?.dispose();
      memoryReviewControls = null;
      unsubscribeProfileActivation?.();
      unsubscribePreferences?.();
      unsubscribeProjectBinding?.();
      unsubscribeSpaceExperience?.();
      unsubscribeSpaceSelection?.();
      unsubscribeSpaces?.();
      unsubscribeWorkspaceMetadata?.();
      unsubscribeSync?.();
      unsubscribeAccountLifecycle?.();
      unsubscribeActions?.();
      unsubscribeSession?.();
      unsubscribeActivation?.();
      unsubscribeRender();
      credentialPasswordDraft = "";
      closePasswordDraft = "";
      closeConfirmationChecked = false;
      closeOrdinal += 1;
      registrationPolicyOrdinal += 1;
      registrationPolicy = null;
      registrationLegalAccepted = false;
      root.removeEventListener("input", onInput);
      root.removeEventListener("change", onChange);
      root.removeEventListener("click", onClick);
      root.removeEventListener("submit", onSubmit);
      spaceCreatePort?.dispose();
      createOrdinal += 1;
      createReceipt = null;
      const slot = findSlot();
      if (slot?.dataset.ordaxAccountOverviewView !== undefined) {
        slot.replaceChildren();
        delete slot.dataset.ordaxAccountOverviewView;
      }
      mountedSlot = null;
    },
  });
}
