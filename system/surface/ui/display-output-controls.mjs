import { runSettingsActionWithDeadline } from "./settings-action-deadline.mjs";
import {
  assertDisplayOutputsPort,
  validateDisplayOutputActionResult,
  validateDisplayOutputsSnapshot,
  DISPLAY_SCALE_OPTIONS,
} from "../../contracts/display-outputs.mjs";
import { deviceOptionLabels } from "./device-option-labels.mjs";

function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function formatMode(mode, t, locale) {
  const hz = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(mode.refreshHz);
  const recommended = mode.preferred ? ` · ${t("settings.display.host.preferred")}` : "";
  const current = mode.current ? ` · ${t("settings.display.host.current")}` : "";
  return `${mode.width} × ${mode.height} · ${hz} Hz${current}${recommended}`;
}

export function mountDisplayOutputControls(container, {
  documentObject = container?.ownerDocument,
  translate = /** @type {((messageId: string, params?: Record<string, unknown>) => string) | undefined} */ (undefined),
  locale = "pt-BR",
  port = null,
  mode = "native",
  onExamples = /** @type {null | (() => void)} */ (null),
  now = () => Date.now(),
  setIntervalFn = globalThis.setInterval,
  clearIntervalFn = globalThis.clearInterval,
  actionTimeoutMs = undefined,
} = {}) {
  if (!container || !documentObject || typeof translate !== "function") {
    throw new TypeError("Display output controls require a container, document, and translator");
  }
  const outputPort = port === null ? null : assertDisplayOutputsPort(port);
  let snapshot = null;
  let pending = false;
  let destroyed = false;
  let statusMessageId = null;
  let previewCountdown = null;
  // Expiry is a host deadline, not a render loop: when it passes we ask the
  // host for the reverted state at most once per second per preview, even
  // if the host keeps reporting the expired preview (lag or clock skew).
  let expiryRefreshPreviewId = null;
  let expiryRefreshNotBefore = 0;
  // The preview window is time-boxed (15 s): disabling/hiding the focused
  // button must not drop keyboard focus to <body> while Keep/Revert are the
  // only recovery path, nor leave it on a hidden button afterwards.
  let focusIntent = null;
  let previewHadFocus = false;
  let wasPreview = false;

  const section = make(documentObject, "section", "ordax-settings-section ordax-settings-display-capability");
  section.append(
    make(documentObject, "span", "ordax-settings-section-kicker", translate("settings.display.host.kicker")),
    make(documentObject, "h4", "ordax-settings-section-title", translate("settings.display.host.title")),
    make(documentObject, "p", "ordax-settings-section-copy", translate("settings.display.host.description")),
  );
  const status = make(documentObject, "p", "ordax-settings-display-status");
  status.setAttribute("role", "status");
  const retryButton = make(documentObject, "button", "ordax-settings-action ordax-settings-display-retry", translate("settings.display.host.retry"));
  retryButton.type = "button";
  retryButton.dataset.settingsDisplayRetry = "true";
  const controls = make(documentObject, "div", "ordax-settings-display-controls");
  const outputLabel = make(documentObject, "label", "ordax-settings-display-field");
  const outputCaption = make(documentObject, "span", "ordax-settings-display-label", translate("settings.display.host.output"));
  const outputSelect = documentObject.createElement("select");
  outputSelect.dataset.displayOutput = "true";
  outputLabel.append(outputCaption, outputSelect);
  const modeLabel = make(documentObject, "label", "ordax-settings-display-field");
  const modeCaption = make(documentObject, "span", "ordax-settings-display-label", translate("settings.display.host.mode"));
  const modeSelect = documentObject.createElement("select");
  modeSelect.dataset.displayMode = "true";
  modeLabel.append(modeCaption, modeSelect);
  const scaleLabel = make(documentObject, "label", "ordax-settings-display-field");
  const scaleCaption = make(documentObject, "span", "ordax-settings-display-label", translate("settings.display.host.scale"));
  const scaleSelect = documentObject.createElement("select");
  scaleSelect.dataset.displayScale = "true";
  scaleLabel.append(scaleCaption, scaleSelect);
  const actionRow = make(documentObject, "div", "ordax-settings-display-actions");
  const previewButton = make(documentObject, "button", "ordax-settings-action", translate("settings.display.host.preview"));
  previewButton.type = "button";
  const scalePreviewButton = make(documentObject, "button", "ordax-settings-action", translate("settings.display.host.preview"));
  scalePreviewButton.type = "button";
  scalePreviewButton.dataset.displayScalePreview = "true";
  const keepButton = make(documentObject, "button", "ordax-settings-action ordax-settings-action-primary", translate("settings.display.host.keep"));
  keepButton.type = "button";
  const revertButton = make(documentObject, "button", "ordax-settings-action", translate("settings.display.host.revert"));
  revertButton.type = "button";
  actionRow.append(previewButton, scalePreviewButton, keepButton, revertButton);
  const previewNote = make(documentObject, "p", "ordax-settings-display-preview-note", translate("settings.display.host.confirmNote"));
  const examplesButton = make(documentObject, "button", "ordax-settings-display-examples", translate("settings.display.host.examples"));
  examplesButton.type = "button";
  examplesButton.dataset.settingsDisplayExamples = "true";
  controls.append(outputLabel, modeLabel, scaleLabel, actionRow, previewNote);
  section.append(status, retryButton, controls, examplesButton);
  container.replaceChildren(section);

  const selectedOutput = () => snapshot?.outputs.find((output) => output.id === outputSelect.value) ?? null;
  const selectedMode = (output) => output?.modes.find((item) => item.id === modeSelect.value) ?? null;

  const stopPreviewCountdown = () => {
    if (previewCountdown !== null) {
      clearIntervalFn(previewCountdown);
      previewCountdown = null;
    }
  };

  const previewExpired = () => !!snapshot?.preview && snapshot.preview.expiresAt <= now();

  const updatePreviewCountdown = () => {
    if (!snapshot?.preview || destroyed) return;
    if (expiryRefreshPreviewId !== snapshot.preview.id) {
      expiryRefreshPreviewId = snapshot.preview.id;
      expiryRefreshNotBefore = 0;
    }
    // The number derives from the absolute expiry, so a hidden document
    // skips the per-second wakeup and recomputes once on return.
    if (documentObject.visibilityState === "hidden") return;
    const seconds = Math.max(0, Math.ceil((snapshot.preview.expiresAt - now()) / 1000));
    previewNote.textContent = translate("settings.display.host.confirmCountdown", { seconds });
    if (seconds === 0 && !pending && now() >= expiryRefreshNotBefore) {
      expiryRefreshNotBefore = now() + 1000;
      void refresh();
    }
  };

  const render = () => {
    if (destroyed) return;
    const unavailableText = mode === "web"
      ? translate("settings.display.host.webUnavailable")
      : translate("settings.display.host.nativeUnavailable");
    const available = snapshot?.available === true;
    // A held first read is loading, not unavailable: only a resolved
    // snapshot (or no port at all) may claim the host cannot do this.
    const reading = outputPort !== null && snapshot === null && statusMessageId === null;
    status.textContent = statusMessageId
      ? translate(statusMessageId)
      : available ? translate("settings.display.host.available")
        : reading ? translate("settings.display.host.reading") : unavailableText;
    status.dataset.capabilityState = available ? "available" : reading ? "reading" : "unavailable";
    // An unavailable Host snapshot and an application failure with failed
    // readback both hide the display controls. Always leave a recovery path
    // when the Native port exists, including after display hotplug.
    retryButton.hidden = !outputPort || available || reading;
    retryButton.disabled = pending;
    controls.hidden = !available;
    outputLabel.hidden = !available;
    modeLabel.hidden = !available;
    actionRow.hidden = !available;
    previewNote.hidden = !snapshot?.preview;
    keepButton.hidden = !snapshot?.preview;
    revertButton.hidden = !snapshot?.preview;
    previewButton.hidden = !available || !!snapshot?.preview;
    const scaleSupported = typeof outputPort?.previewScale === "function";
    scaleLabel.hidden = !available || !scaleSupported;
    scalePreviewButton.hidden = !available || !scaleSupported || !!snapshot?.preview;
    if (available) {
      const enabledOutputs = snapshot.outputs.filter((output) => output.enabled);
      const previousOutput = outputSelect.value;
      const labels = deviceOptionLabels(enabledOutputs);
      outputSelect.replaceChildren(...enabledOutputs.map((output, index) => {
        const option = make(documentObject, "option", "", labels[index]);
        option.value = output.id;
        return option;
      }));
      outputSelect.value = enabledOutputs.some((output) => output.id === previousOutput)
        ? previousOutput
        : enabledOutputs[0]?.id ?? "";
      const output = selectedOutput();
      const previousMode = modeSelect.value;
      modeSelect.replaceChildren(...(output?.modes ?? []).map((item) => {
        const option = make(documentObject, "option", "", formatMode(item, translate, locale));
        option.value = item.id;
        return option;
      }));
      const currentMode = output?.currentModeId;
      modeSelect.value = output?.modes.some((item) => item.id === previousMode) ? previousMode : currentMode ?? "";
      const previousScale = scaleSelect.value;
      const scaleValues = [...new Set([...DISPLAY_SCALE_OPTIONS, output?.scale].filter((v) => typeof v === "number"))].sort((a, b) => a - b);
      scaleSelect.replaceChildren(...scaleValues.map((value) => {
        const option = make(documentObject, "option", "", `${Math.round(value * 100)}%`);
        option.value = String(value);
        return option;
      }));
      scaleSelect.value = scaleValues.some((v) => String(v) === previousScale) ? previousScale : String(output?.scale ?? 1);
    }
    if (snapshot?.preview) {
      status.textContent = translate("settings.display.host.previewActive");
      updatePreviewCountdown();
      // Keep ticking past expiry: a throttled/hidden tab or a host that
      // still reports the expired preview must converge on the reverted
      // state (bounded by the once-per-second expiry refresh above).
      if (previewCountdown === null) {
        previewCountdown = setIntervalFn(updatePreviewCountdown, 1000);
      }
      outputSelect.disabled = true;
      modeSelect.disabled = true;
      scaleSelect.disabled = true;
      // An expired preview can no longer be kept or reverted; offering
      // either action would send a stale confirmation to the host.
      keepButton.disabled = pending || previewExpired();
      revertButton.disabled = pending || previewExpired();
      wasPreview = true;
      if (!pending && !previewExpired() && focusIntent) {
        focusIntent = null;
        keepButton.focus?.({ preventScroll: true });
      }
      // Re-derive while the window is live: if focus moved elsewhere, the
      // exit transition must not yank it back. Once expired, disabling
      // Keep/Revert may already have dropped focus to <body>, so keep the
      // last live reading for the exit transition to restore from.
      if (!previewExpired()) {
        previewHadFocus = documentObject.activeElement === keepButton
          || documentObject.activeElement === revertButton;
      }
      return;
    }
    stopPreviewCountdown();
    expiryRefreshPreviewId = null;
    expiryRefreshNotBefore = 0;
    previewNote.textContent = translate("settings.display.host.confirmNote");
    outputSelect.disabled = pending;
    modeSelect.disabled = pending;
    scaleSelect.disabled = pending;
    previewButton.disabled = pending;
    scalePreviewButton.disabled = pending;
    if (!available) {
      if (!pending && (focusIntent || (wasPreview && previewHadFocus))) {
        focusIntent = null;
        previewHadFocus = false;
        if (!retryButton.hidden) retryButton.focus?.({ preventScroll: true });
      }
      wasPreview = false;
      return;
    }
    const output = selectedOutput();
    const currentMode = output?.currentModeId;
    previewButton.disabled = pending || !selectedMode(output) || selectedMode(output)?.id === currentMode;
    scalePreviewButton.disabled = pending || !output
      || !DISPLAY_SCALE_OPTIONS.includes(Number(scaleSelect.value))
      || Number(scaleSelect.value) === output.scale;
    if (!pending && (focusIntent || (wasPreview && previewHadFocus))) {
      focusIntent = null;
      previewHadFocus = false;
      (previewButton.disabled ? modeSelect : previewButton).focus?.({ preventScroll: true });
    }
    wasPreview = false;
  };

  const refresh = async () => {
    if (!outputPort || pending || destroyed) return;
    pending = true;
    render();
    try {
      const result = await runSettingsActionWithDeadline(
        () => outputPort.read(),
        actionTimeoutMs,
      );
      if (destroyed) return;
      snapshot = validateDisplayOutputsSnapshot(result);
      statusMessageId = null;
    } catch {
      if (destroyed) return;
      snapshot = null;
      statusMessageId = "settings.display.host.readFailed";
    } finally {
      if (!destroyed) {
        pending = false;
        render();
      }
    }
  };

  let previewPreviousModeId = null;
  const run = async (operation, request, ...args) => {
    if (!outputPort || pending || destroyed) return;
    pending = true;
    render();
    try {
      const result = await runSettingsActionWithDeadline(
        () => operation(...args),
        actionTimeoutMs,
      );
      if (destroyed) return;
      snapshot = validateDisplayOutputActionResult(result, request);
      statusMessageId = null;
    } catch {
      if (destroyed) return;
      statusMessageId = "settings.display.host.applyFailed";
      try {
        const result = await runSettingsActionWithDeadline(
          () => outputPort.read(),
          actionTimeoutMs,
        );
        if (destroyed) return;
        snapshot = validateDisplayOutputsSnapshot(result);
      } catch {
        if (destroyed) return;
        snapshot = null;
      }
    } finally {
      if (!destroyed) {
        pending = false;
        render();
      }
    }
  };

  const handleRetry = () => { void refresh(); };
  const handleOutputChange = () => render();
  const handleModeChange = () => render();
  const handlePreview = () => {
    const output = selectedOutput();
    const selected = selectedMode(output);
    if (output && selected) {
      previewPreviousModeId = output.currentModeId;
      focusIntent = true;
      void run(
        outputPort.preview.bind(outputPort),
        { kind: "preview", outputId: output.id, modeId: selected.id },
        output.id,
        selected.id,
      );
    }
  };
  const handleKeep = () => {
    if (!snapshot?.preview) return;
    // The countdown tick can be throttled while hidden; never confirm a
    // preview whose deadline already passed, refresh the reverted state.
    if (previewExpired()) { render(); return; }
    focusIntent = true;
    void run(
      outputPort.confirm.bind(outputPort),
      { kind: "confirm", outputId: snapshot.preview.outputId, modeId: snapshot.preview.modeId, scale: snapshot.preview.scale ?? null },
      snapshot.preview.id,
    );
  };
  const handleRevert = () => {
    if (!snapshot?.preview) return;
    if (previewExpired()) { render(); return; }
    focusIntent = true;
    void run(
      outputPort.revert.bind(outputPort),
      {
        kind: "revert",
        outputId: snapshot.preview.outputId,
        modeId: snapshot.preview.modeId,
        previousModeId: previewPreviousModeId,
        previousScale: snapshot.preview.previousScale ?? null,
      },
      snapshot.preview.id,
    );
  };
  const handleScalePreview = () => {
    const output = selectedOutput();
    const scale = Number(scaleSelect.value);
    if (output && DISPLAY_SCALE_OPTIONS.includes(scale) && scale !== output.scale) {
      focusIntent = true;
      void run(
        outputPort.previewScale.bind(outputPort),
        { kind: "preview-scale", outputId: output.id, scale },
        output.id,
        scale,
      );
    }
  };
  const handleExamples = () => onExamples?.();

  retryButton.addEventListener("click", handleRetry);
  outputSelect.addEventListener("change", handleOutputChange);
  modeSelect.addEventListener("change", handleModeChange);
  previewButton.addEventListener("click", handlePreview);
  scaleSelect.addEventListener("change", handleModeChange);
  scalePreviewButton.addEventListener("click", handleScalePreview);
  keepButton.addEventListener("click", handleKeep);
  revertButton.addEventListener("click", handleRevert);
  examplesButton.addEventListener("click", handleExamples);
  const handleVisibilityChange = () => updatePreviewCountdown();
  documentObject.addEventListener?.("visibilitychange", handleVisibilityChange, { passive: true });
  render();
  if (outputPort) void refresh();

  return Object.freeze({
    element: section,
    destroy() {
      destroyed = true;
      stopPreviewCountdown();
      retryButton.removeEventListener("click", handleRetry);
      outputSelect.removeEventListener("change", handleOutputChange);
      modeSelect.removeEventListener("change", handleModeChange);
      previewButton.removeEventListener("click", handlePreview);
    scaleSelect.removeEventListener("change", handleModeChange);
    scalePreviewButton.removeEventListener("click", handleScalePreview);
      keepButton.removeEventListener("click", handleKeep);
      revertButton.removeEventListener("click", handleRevert);
      examplesButton.removeEventListener("click", handleExamples);
      documentObject.removeEventListener?.("visibilitychange", handleVisibilityChange);
      if (container.contains(section)) container.replaceChildren();
    },
  });
}
