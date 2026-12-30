import {
  assertNetworkManagementPort,
  validateNetworkManagementSnapshot,
} from "../../contracts/network-management.mjs";
import {
  assertNetworkStatusPort,
  validateNetworkStatusSnapshot,
} from "../../contracts/network-status.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { resolveRegionalTimeZone } from "../../services/preferences/regional.mjs";
import {
  isNetworkConnectTerminalFailure,
  isNetworkConnectTimedOut,
  networkManagementActionMessageId,
  networkManagementFailureMessageId,
  runNetworkManagementAction,
} from "../../services/network/management-runtime.mjs";
import { attachOnScreenKeyboard } from "./osk.mjs";
import { shouldSubmitTextInputOnEnter } from "./keyboard-submit.mjs";
import {
  formatNetworkReceivedAt,
  summarizeNetworkStatus,
} from "./network-tray-controls.mjs";
import { createVisibilityPoll } from "../../services/surface/visibility-poll.mjs";

function node(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function signalMessageId(signalDbm) {
  if (signalDbm >= -50) return "network.signal.strong";
  if (signalDbm >= -60) return "network.signal.good";
  if (signalDbm >= -70) return "network.signal.fair";
  return "network.signal.weak";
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

export function mountNetworkQuickPanel(
  root,
  networkStatus,
  networkManagement = null,
  surfaceLifecycle,
) {
  if (!(root instanceof Element)) {
    throw new TypeError("Network quick panel requires a Surface root Element");
  }
  const lifecycle = assertSurfaceRenderLifecycle(surfaceLifecycle);
  const preferences = lifecycle.preferences == null
    ? null : assertPreferenceRuntimePort(lifecycle.preferences);
  const localization = lifecycle.localization;
  const t = localization.translate;
  const statusPort = networkStatus === null ? null : assertNetworkStatusPort(networkStatus);
  const managementPort =
    networkManagement === null ? null : assertNetworkManagementPort(networkManagement);
  const panel = root.querySelector('[data-quick-panel="network"]');
  const content = root.querySelector("[data-quick-network-content]");
  if (!panel || !content) {
    throw new Error("Network quick panel requires shared shell slots");
  }

  const documentObject = root.ownerDocument;
  attachOnScreenKeyboard(documentObject, { translate: t });
  let statusSnapshot = null;
  let statusReadFailed = false;
  let statusLastSuccessAt = null;
  let managementSnapshot = null;
  let managementReadFailed = false;
  let managementLastSuccessAt = null;
  let selectedSsid = null;
  let pending = false;
  let connecting = null; // {action, ssid, since} async connect in flight
  let linkState = null;
  let messageId = null;
  let statusOrdinal = 0;
  let managementOrdinal = 0;
  let actionOrdinal = 0;
  let passwordDraft = "";
  let passwordDraftSsid = null;
  let focusPasswordRequested = false;
  let destroyed = false;

  let observedTimeZone = resolveRegionalTimeZone(preferences?.getSnapshot() ?? {});
  const receivedAt = (value) =>
    formatNetworkReceivedAt(value, localization.getLocale(), observedTimeZone)
    ?? t("network.time.unknown");

  const clearPasswordDraft = () => {
    passwordDraft = "";
    passwordDraftSsid = null;
    focusPasswordRequested = false;
  };

  const focusIdentity = (element) => {
    if (!element || !element.dataset) return null;
    if (element.dataset.quickWifiPasswordFor) {
      return Object.freeze({
        kind: "password",
        value: element.dataset.quickWifiPasswordFor,
      });
    }
    if (element.dataset.quickWifiSsid && !element.dataset.quickNetworkAction) {
      return Object.freeze({ kind: "network", value: element.dataset.quickWifiSsid });
    }
    if (element.dataset.quickNetworkAction) {
      return Object.freeze({
        kind: "action",
        value: element.dataset.quickNetworkAction,
        ssid: element.dataset.quickWifiSsid ?? null,
      });
    }
    if (element.dataset.appTarget === "network") {
      return Object.freeze({ kind: "settings", value: "network" });
    }
    return null;
  };

  const findFocusTarget = (identity) => {
    if (!identity) return null;
    return Array.from(content.querySelectorAll("button, input")).find((element) => {
      const candidate = focusIdentity(element);
      return candidate
        && candidate.kind === identity.kind
        && candidate.value === identity.value
        && (candidate.ssid ?? null) === (identity.ssid ?? null);
    }) ?? null;
  };

  const captureInteraction = () => {
    // A closed panel has no scroll or focus to keep, and asking for its scroll
    // position forces a layout of the whole page during startup.
    if (panel.hidden && !focusPasswordRequested) return null;
    const activeElement = documentObject.activeElement;
    const activeInside = activeElement && content.contains(activeElement);
    const passwordInput = content.querySelector("[data-quick-wifi-password]");
    const list = content.querySelector(".ordax-quick-network-list");
    return Object.freeze({
      panelScrollTop: panel.scrollTop,
      listScrollTop: list?.scrollTop ?? 0,
      focus: activeInside ? focusIdentity(activeElement) : null,
      passwordSelection:
        passwordInput instanceof HTMLInputElement && activeElement === passwordInput
          ? Object.freeze({
              start: passwordInput.selectionStart,
              end: passwordInput.selectionEnd,
            })
          : null,
    });
  };

  const restoreInteraction = (snapshot) => {
    if (!snapshot) return;
    const list = content.querySelector(".ordax-quick-network-list");
    if (list) list.scrollTop = snapshot.listScrollTop;

    let focusTarget = findFocusTarget(snapshot.focus);
    if (focusPasswordRequested) {
      focusTarget = content.querySelector("[data-quick-wifi-password]") ?? focusTarget;
      focusPasswordRequested = false;
    }
    focusTarget?.focus?.({ preventScroll: true });

    if (
      focusTarget instanceof HTMLInputElement
      && snapshot.passwordSelection
      && focusTarget.dataset.quickWifiPasswordFor === passwordDraftSsid
    ) {
      const length = focusTarget.value.length;
      const start = Math.min(snapshot.passwordSelection.start ?? length, length);
      const end = Math.min(snapshot.passwordSelection.end ?? start, length);
      focusTarget.setSelectionRange(start, end);
    }
    panel.scrollTop = snapshot.panelScrollTop;
  };

  const render = () => {
    const interaction = captureInteraction();
    content.replaceChildren();

    const summary = node(documentObject, "div", "ordax-quick-network-summary");
    if (statusSnapshot) {
      const state = localizeSummary(summarizeNetworkStatus(statusSnapshot), t);
      summary.dataset.observation = statusReadFailed ? "stale" : "current";
      summary.append(
        node(
          documentObject,
          "strong",
          "",
          statusReadFailed
            ? t("network.quick.summary.staleLabel", { label: state.label })
            : state.label,
        ),
        node(
          documentObject,
          "span",
          "",
          statusReadFailed
            ? t("network.quick.summary.staleTitle", {
                title: state.title,
                time: receivedAt(statusLastSuccessAt),
              })
            : state.title,
        ),
      );
    } else {
      summary.dataset.observation = statusReadFailed ? "unavailable" : "loading";
      summary.append(
        node(documentObject, "strong", "", t("network.quick.summary.label")),
        node(
          documentObject,
          "span",
          "",
          statusPort
            ? statusReadFailed
              ? t("network.quick.statusUnavailable")
              : t("network.quick.statusReading")
            : t("network.quick.statusUnsupported"),
        ),
      );
    }
    content.append(summary);

    if (!managementPort) {
      content.append(
        node(
          documentObject,
          "p",
          "ordax-quick-empty",
          t("network.quick.managementUnsupported"),
        ),
      );
      restoreInteraction(interaction);
      return;
    }

    const actions = node(documentObject, "div", "ordax-quick-actions");
    const addAction = (action, label, primary = false) => {
      const button = node(
        documentObject,
        "button",
        primary ? "ordax-quick-action ordax-quick-action-primary" : "ordax-quick-action",
        label,
      );
      button.type = "button";
      button.dataset.quickNetworkAction = action;
      // A failed read is a warning, never a barrier: the broker can
      // still execute connect/disconnect/reconnect.
      button.disabled = pending;
      actions.append(button);
    };
    addAction(
      "scan",
      pending ? t("network.quick.action.wait") : t("network.quick.action.scan"),
      true,
    );
    if (managementSnapshot?.currentSsid) {
      addAction("disconnect", t("network.quick.action.disconnect"));
    }
    if (managementSnapshot?.savedSsid && !managementSnapshot.currentSsid) {
      addAction("reconnect", t("network.quick.action.reconnect"));
    }
    if (linkState?.state === "authentication-failed" && !managementSnapshot?.currentSsid) {
      // Rejected saved password: visible reason + actions, no silence.
      if (managementSnapshot?.savedSsid) {
        addAction("forget", t("settings.network.action.forget"));
      }
    }
    if (managementReadFailed) {
      addAction("retry", t("network.quick.action.scan"));
    }
    content.append(actions);

    if (messageId && !(managementSnapshot === null
        && messageId === "network.quick.managementTemporaryUnavailable")) {
      const status = node(documentObject, "p", "ordax-quick-message", t(messageId));
      status.setAttribute("role", "status");
      status.setAttribute("aria-live", "polite");
      content.append(status);
    }

    if (linkState?.rfkillBlocked) {
      const rfkill = node(
        documentObject,
        "p",
        "ordax-quick-message",
        t("network.quick.rfkillBlocked"),
      );
      rfkill.dataset.observation = "rfkill-blocked";
      rfkill.setAttribute("role", "alert");
      content.append(rfkill);
    }
    if (linkState?.state === "authentication-failed" && !managementSnapshot?.currentSsid) {
      const auth = node(
        documentObject,
        "p",
        "ordax-quick-message",
        t("network.management.error.authentication"),
      );
      auth.dataset.observation = "authentication-failed";
      auth.setAttribute("role", "alert");
      content.append(auth);
    }
    if (connecting) {
      const busy = node(
        documentObject,
        "p",
        "ordax-quick-message",
        t(networkManagementActionMessageId(connecting.action, 0)),
      );
      busy.dataset.observation = "connecting";
      busy.setAttribute("role", "status");
      content.append(busy);
    }

    if (managementReadFailed && managementSnapshot !== null) {
      const stale = node(
        documentObject,
        "p",
        "ordax-quick-message",
        t("network.quick.networksStale", {
          time: receivedAt(managementLastSuccessAt),
        }),
      );
      stale.dataset.observation = "stale";
      content.append(stale);
    }

    if (managementSnapshot === null) {
      content.append(
        node(
          documentObject,
          "p",
          "ordax-quick-empty",
          managementReadFailed
            ? t("network.quick.managementUnavailable")
            : t("network.quick.managementReading"),
        ),
      );
      restoreInteraction(interaction);
      return;
    }

    if (managementSnapshot.currentSsid) {
      const current = node(documentObject, "div", "ordax-quick-current");
      current.append(
        node(documentObject, "span", "ordax-quick-kicker", t("network.quick.current")),
        node(documentObject, "strong", "", managementSnapshot.currentSsid),
      );
      content.append(current);
      // Direct access without hunting for the IP: the stick announces
      // ordax.local (mDNS) and serves MCP on the fixed LAN port. Show
      // the IP too when the host snapshot carries one.
      const ip = managementSnapshot.ipAddress ?? null;
      const ipv6 = managementSnapshot.ipv6Address ?? null;
      const parts = ["https://ordax.local:17641"];
      if (ip) parts.push(`IP ${ip}:17641`);
      if (ipv6) parts.push(`IPv6 [${ipv6}]:17641`);
      const access = node(
        documentObject,
        "p",
        "ordax-quick-message",
        parts.join(" · "),
      );
      access.dataset.observation = "lan-access";
      content.append(access);
    }

    const list = node(documentObject, "div", "ordax-quick-network-list");
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", "Wi-Fi");
    // Long list rule: the contract bounds networks at 32 and the list
    // scrolls, so render every network; a signal-ranked cap hid the
    // connected/saved network whenever stronger strangers filled it.
    const networks = [...managementSnapshot.networks]
      .sort((left, right) => right.signalDbm - left.signalDbm);
    if (networks.length === 0) {
      list.append(
        node(
          documentObject,
          "p",
          "ordax-quick-empty",
          // No adapter is a live, re-probable state (hotplug), not an
          // empty scan: say so, and Scan above re-checks on demand.
          managementSnapshot.wifiInterface === null
            ? t("network.management.error.noInterface")
            : t("network.quick.empty"),
        ),
      );
    } else {
      for (const entry of networks) {
        const button = node(documentObject, "button", "ordax-quick-network");
        button.type = "button";
        button.dataset.quickWifiSsid = entry.ssid;
        button.dataset.selected = String(selectedSsid === entry.ssid);
        button.dataset.connected = String(entry.connected);
        button.disabled = pending || entry.connected;
        button.setAttribute("aria-pressed", String(selectedSsid === entry.ssid));
        const copy = node(documentObject, "span", "ordax-quick-network-copy");
        const stateMessageId = entry.connected
          ? "network.quick.state.connected"
          : entry.saved
            ? "network.quick.state.saved"
            : "network.quick.state.available";
        copy.append(
          node(documentObject, "strong", "", entry.ssid),
          node(
            documentObject,
            "small",
            "",
            `${t(stateMessageId)} · ${t(signalMessageId(entry.signalDbm))}`,
          ),
        );
        button.append(
          node(documentObject, "span", "ordax-quick-network-dot"),
          copy,
        );
        list.append(button);
      }
    }
    content.append(list);

    const selected = managementSnapshot.networks.find(
      (entry) => entry.ssid === selectedSsid,
    );
    if (selected && !selected.connected) {
      const form = node(documentObject, "div", "ordax-quick-network-form");
      const label = node(documentObject, "label", "ordax-quick-network-password");
      label.append(
        node(
          documentObject,
          "span",
          "",
          t("network.quick.passwordLabel", { ssid: selected.ssid }),
        ),
      );
      const input = documentObject.createElement("input");
      input.type = "password";
      input.autocomplete = "off";
      input.dataset.quickWifiPassword = "";
      input.dataset.quickWifiPasswordFor = selected.ssid;
      input.value = passwordDraftSsid === selected.ssid ? passwordDraft : "";
      input.disabled = pending;
      label.append(input);
      const connect = node(
        documentObject,
        "button",
        "ordax-quick-action ordax-quick-action-primary",
        t("network.quick.action.connect"),
      );
      connect.type = "button";
      connect.dataset.quickNetworkAction = "connect";
      connect.dataset.quickWifiSsid = selected.ssid;
      connect.disabled = pending;
      form.append(label, connect);
      content.append(form);
    }

    const settings = node(
      documentObject,
      "button",
      "ordax-quick-settings-link",
      t("network.quick.settings"),
    );
    settings.type = "button";
    settings.dataset.launchApp = "settings";
    settings.dataset.appTarget = "network";
    settings.dataset.quickPanelClose = "";
    content.append(settings);
    restoreInteraction(interaction);
  };

  const refreshStatus = async () => {
    if (!statusPort || destroyed) return;
    const ordinal = ++statusOrdinal;
    try {
      const nextSnapshot = validateNetworkStatusSnapshot(await statusPort.read());
      if (destroyed || ordinal !== statusOrdinal) return;
      statusSnapshot = nextSnapshot;
      statusReadFailed = false;
      statusLastSuccessAt = Date.now();
    } catch {
      if (destroyed || ordinal !== statusOrdinal) return;
      statusReadFailed = true;
    }
  };

  const refreshManagement = async () => {
    if (!managementPort || destroyed) return;
    const ordinal = ++managementOrdinal;
    try {
      const rawSnapshot = await managementPort.status();
      const nextSnapshot = validateNetworkManagementSnapshot(rawSnapshot);
      if (destroyed || ordinal !== managementOrdinal) return;
      linkState = rawSnapshot?.linkState ?? linkState;
      managementSnapshot = nextSnapshot;
      if (connecting) {
        const done = connecting.action === "reconnect"
          ? Boolean(nextSnapshot.currentSsid)
          : nextSnapshot.currentSsid === connecting.ssid;
        if (done) {
          messageId = networkManagementActionMessageId(connecting.action, 1);
          connecting = null;
          selectedSsid = null;
          clearPasswordDraft();
          void refreshStatus();
        } else if (isNetworkConnectTerminalFailure(linkState?.state)) {
          messageId = networkManagementFailureMessageId(connecting.action, {
            status: 503, networkReason: linkState.state,
          });
          connecting = null;
        } else if (isNetworkConnectTimedOut(connecting)) {
          messageId = networkManagementFailureMessageId(connecting.action, {
            status: 503, networkReason: "network-broker-timeout",
          });
          connecting = null;
        }
      }
      managementReadFailed = false;
      managementLastSuccessAt = Date.now();
      if (messageId === "network.quick.managementTemporaryUnavailable") {
        messageId = null;
      }
      if (
        selectedSsid !== null
        && !nextSnapshot.networks.some((entry) => entry.ssid === selectedSsid)
      ) {
        selectedSsid = null;
        clearPasswordDraft();
      }
    } catch {
      if (destroyed || ordinal !== managementOrdinal) return;
      // Timeout clears pending even when every poll itself fails.
      if (isNetworkConnectTimedOut(connecting)) {
        messageId = networkManagementFailureMessageId(connecting.action, {
          status: 503, networkReason: "network-broker-timeout",
        });
        connecting = null;
      }
      // Warning + retry, not a barrier: keep selection/draft and keep
      // every action enabled; the broker may still execute them.
      managementReadFailed = true;
      if (managementSnapshot === null) {
        messageId = "network.quick.managementTemporaryUnavailable";
      }
    }
  };

  const refresh = async () => {
    await Promise.all([refreshStatus(), refreshManagement()]);
    if (!destroyed) render();
  };

  const runAction = async (action, credentials = null) => {
    if (!managementPort || pending || destroyed) return;
    if (action === "retry") { void refresh(); return; }
    const ordinal = ++actionOrdinal;
    managementOrdinal += 1;
    pending = true;
    messageId = networkManagementActionMessageId(action, 0);
    render();

    try {
      const nextSnapshot = validateNetworkManagementSnapshot(
        await runNetworkManagementAction(managementPort, action, credentials),
      );
      if (destroyed || ordinal !== actionOrdinal) return;
      managementSnapshot = nextSnapshot;
      managementReadFailed = false;
      managementLastSuccessAt = Date.now();
      if (action === "connect" || action === "reconnect") {
        // Host answered "connecting": completion arrives via the 5s
        // status poll, the panel is not pending-travada for 42s.
        const already = action === "reconnect"
          ? Boolean(nextSnapshot.currentSsid)
          : nextSnapshot.currentSsid === credentials?.ssid;
        if (already) {
          selectedSsid = null;
          clearPasswordDraft();
          messageId = networkManagementActionMessageId(action, 1);
        } else {
          connecting = { action, ssid: credentials?.ssid ?? null, since: Date.now() };
          messageId = null;
        }
      } else {
        selectedSsid = null;
        clearPasswordDraft();
        messageId = networkManagementActionMessageId(action, 1);
      }
      await refreshStatus();
    } catch (error) {
      if (destroyed || ordinal !== actionOrdinal) return;
      messageId = networkManagementFailureMessageId(action, error);
    } finally {
      if (!destroyed && ordinal === actionOrdinal) {
        pending = false;
        render();
      }
    }
  };

  // While the panel is open, network state is live: removing the Wi-Fi
  // adapter must flip the panel to disconnected within seconds, not
  // only on the next open. Same 5s cadence as tray/settings.
  let poll = null;
  const onOpen = () => {
    messageId = null;
    selectedSsid = null;
    clearPasswordDraft();
    panel.scrollTop = 0;
    // The visibility poll runs the opening refresh and pauses while the
    // document is hidden, refreshing once on return.
    if (poll === null) {
      poll = createVisibilityPoll({
        documentObject,
        intervalMs: 5000,
        task: () => { void refresh(); },
      });
    } else {
      void refresh();
    }
  };

  const onClose = () => {
    selectedSsid = null;
    clearPasswordDraft();
    messageId = null;
    poll?.destroy();
    poll = null;
  };

  const onClick = (event) => {
    // Connect also carries an SSID: only the network option may change selection.
    // Otherwise a Connect click is consumed here before reaching runAction.
    const network = event.target.closest(".ordax-quick-network[data-quick-wifi-ssid]");
    if (network && panel.contains(network)) {
      const nextSsid = network.dataset.quickWifiSsid ?? null;
      if (nextSsid !== selectedSsid) clearPasswordDraft();
      selectedSsid = nextSsid;
      passwordDraftSsid = selectedSsid;
      focusPasswordRequested = selectedSsid !== null;
      messageId = null;
      render();
      return;
    }

    const action = event.target.closest("[data-quick-network-action]");
    if (!action || !panel.contains(action)) return;
    const kind = action.dataset.quickNetworkAction;
    if (kind === "connect") {
      const ssid = action.dataset.quickWifiSsid;
      const input = panel.querySelector("[data-quick-wifi-password]");
      if (!(input instanceof HTMLInputElement) || input.dataset.quickWifiPasswordFor !== ssid) {
        return;
      }
      const password = input.value;
      input.value = "";
      clearPasswordDraft();
      // Empty password joins an open network; no barrier.
      void runAction("connect", { ssid, password });
      return;
    }
    void runAction(kind);
  };

  const onInput = (event) => {
    const input = event.target.closest("[data-quick-wifi-password]");
    if (!(input instanceof HTMLInputElement) || !panel.contains(input)) return;
    if (input.dataset.quickWifiPasswordFor !== selectedSsid) return;
    passwordDraftSsid = selectedSsid;
    passwordDraft = input.value;
  };

  const onKeyDown = (event) => {
    const input = event.target.closest("[data-quick-wifi-password]");
    if (!input || !panel.contains(input)) return;
    if (shouldSubmitTextInputOnEnter(event)) {
      event.preventDefault();
      panel.querySelector('[data-quick-network-action="connect"]')?.click();
    }
  };

  panel.addEventListener("ordax:quick-panel-open", onOpen);
  panel.addEventListener("ordax:quick-panel-close", onClose);
  panel.addEventListener("click", onClick);
  panel.addEventListener("input", onInput);
  panel.addEventListener("keydown", onKeyDown);

  const unsubscribeLocalization = localization.subscribe(() => {
    if (!destroyed) render();
  });
  const unsubscribePreferences = preferences?.subscribe((snapshot) => {
    const nextTimeZone = resolveRegionalTimeZone(snapshot);
    if (nextTimeZone === observedTimeZone) return;
    observedTimeZone = nextTimeZone;
    if (!destroyed) render();
  });

  return Object.freeze({
    refresh,
    destroy() {
      destroyed = true;
      poll?.destroy();
      poll = null;
      statusOrdinal += 1;
      managementOrdinal += 1;
      actionOrdinal += 1;
      unsubscribeLocalization();
      unsubscribePreferences?.();
      clearPasswordDraft();
      statusSnapshot = null;
      statusLastSuccessAt = null;
      managementSnapshot = null;
      managementLastSuccessAt = null;
      panel.removeEventListener("ordax:quick-panel-open", onOpen);
      panel.removeEventListener("ordax:quick-panel-close", onClose);
      panel.removeEventListener("click", onClick);
      panel.removeEventListener("input", onInput);
      panel.removeEventListener("keydown", onKeyDown);
    },
  });
}
