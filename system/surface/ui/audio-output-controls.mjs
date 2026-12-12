import { runSettingsActionWithDeadline } from "./settings-action-deadline.mjs";
import {
  AUDIO_OUTPUTS_SCHEMA,
  assertAudioOutputsPort,
  validateAudioOutputActionResult,
  validateAudioOutputsSnapshot,
} from "../../contracts/audio-outputs.mjs";
import { deviceOptionLabels } from "./device-option-labels.mjs";

function make(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

const UNAVAILABLE_MESSAGES = Object.freeze({
  "no-output-device": "settings.audio.host.noOutput",
  "provider-missing": "settings.audio.host.nativeUnavailable",
  "service-unavailable": "settings.audio.host.serviceUnavailable",
  "output-route-changing": "settings.audio.host.routeChanging",
  "host-unsupported": "settings.audio.host.readFailed",
});

export function mountAudioOutputControls(root, {
  documentObject = root?.ownerDocument ?? globalThis.document,
  translate = (id) => id,
  // Receives integer percent points (0-100) and returns the localized
  // percent text, e.g. "62%" (pt-BR) or "62 %" (fr-FR). Callers with a
  // localization port pass its formatter; the fallback keeps the raw form.
  formatPercent = /** @type {null | ((value: number) => string)} */ (null),
  port = null,
  mode = "native",
  onExamples = /** @type {null | (() => void)} */ (null),
  actionTimeoutMs = undefined,
} = {}) {
  const formatVolume = (value) => (typeof formatPercent === "function"
    ? formatPercent(value)
    : `${value}%`);
  // The slider domain is integer percent points. Normalize fractional or
  // out-of-range values instead of silently rejecting them and leaving the
  // slider/readout diverged from the host snapshot; blank or non-numeric
  // text is not a volume (Number("") === 0 must never mute by accident).
  const normalizeVolume = (raw) => {
    if (typeof raw !== "string" || raw.trim() === "") return null;
    const value = Number(raw);
    if (!Number.isFinite(value)) return null;
    return Math.min(100, Math.max(0, Math.round(value)));
  };
  if (!root || typeof root.append !== "function") {
    throw new TypeError("Audio output controls require a mount element");
  }
  if (mode !== "native" && mode !== "web") {
    throw new TypeError("Audio output controls require a supported product mode");
  }
  const audioPort = port === null ? null : assertAudioOutputsPort(port);
  const section = make(documentObject, "section", "ordax-settings-section ordax-settings-audio-capability");
  section.dataset.audioOutputCapability = "";
  section.append(
    make(documentObject, "span", "ordax-settings-section-kicker", translate("settings.audio.host.kicker")),
    make(documentObject, "h4", "ordax-settings-section-title", translate("settings.audio.host.title")),
    make(documentObject, "p", "ordax-settings-section-copy", translate("settings.audio.host.description")),
  );

  const status = make(documentObject, "p", "ordax-settings-audio-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  const refreshButton = make(
    documentObject,
    "button",
    "ordax-settings-audio-refresh",
    translate("settings.audio.host.refresh"),
  );
  refreshButton.type = "button";
  refreshButton.dataset.audioRefresh = "true";
  const controls = make(documentObject, "div", "ordax-settings-audio-controls");
  controls.hidden = true;
  const outputLabel = make(documentObject, "label", "ordax-settings-audio-field");
  outputLabel.append(make(documentObject, "span", "ordax-settings-audio-label", translate("settings.audio.host.output")));
  const outputSelect = make(documentObject, "select", "ordax-settings-audio-select");
  outputSelect.dataset.audioOutput = "true";
  outputLabel.append(outputSelect);

  const volumeLabel = make(documentObject, "label", "ordax-settings-audio-field");
  volumeLabel.append(make(documentObject, "span", "ordax-settings-audio-label", translate("settings.audio.host.volume")));
  const volumeRow = make(documentObject, "span", "ordax-settings-audio-volume-row");
  const volumeInput = make(documentObject, "input", "ordax-settings-audio-volume");
  volumeInput.type = "range";
  volumeInput.min = "0";
  volumeInput.max = "100";
  volumeInput.step = "1";
  volumeInput.dataset.audioVolume = "true";
  // The wrapping label also contains the live readout, so without an
  // explicit name the accessible name would change with every value
  // ("Volume 62%"). Pin the name and announce the value as a percent.
  volumeInput.setAttribute("aria-label", translate("settings.audio.host.volume"));
  volumeInput.setAttribute("aria-valuetext", formatVolume(0));
  const volumeReadout = make(documentObject, "output", "ordax-settings-audio-volume-value", formatVolume(0));
  volumeRow.append(volumeInput, volumeReadout);
  volumeLabel.append(volumeRow);

  const muteButton = make(documentObject, "button", "ordax-settings-audio-mute");
  muteButton.type = "button";
  muteButton.dataset.audioMute = "true";
  const actionRow = make(documentObject, "div", "ordax-settings-audio-actions");
  actionRow.append(muteButton);
  // Microphone (capture) controls: without them a server-muted mic or
  // a monitor default source was unfixable from the Surface.
  const inputLabel = make(documentObject, "label", "ordax-settings-audio-field");
  inputLabel.append(make(documentObject, "span", "ordax-settings-audio-label", translate("settings.audio.host.input")));
  const inputSelect = make(documentObject, "select", "ordax-settings-audio-select");
  inputSelect.dataset.audioInput = "true";
  inputLabel.append(inputSelect);
  const inputVolumeLabel = make(documentObject, "label", "ordax-settings-audio-field");
  inputVolumeLabel.append(make(documentObject, "span", "ordax-settings-audio-label", translate("settings.audio.host.inputVolume")));
  const inputVolumeRow = make(documentObject, "span", "ordax-settings-audio-volume-row");
  const inputVolumeInput = make(documentObject, "input", "ordax-settings-audio-volume");
  inputVolumeInput.type = "range";
  inputVolumeInput.min = "0";
  inputVolumeInput.max = "100";
  inputVolumeInput.step = "1";
  inputVolumeInput.dataset.audioInputVolume = "true";
  inputVolumeInput.setAttribute("aria-label", translate("settings.audio.host.inputVolume"));
  inputVolumeInput.setAttribute("aria-valuetext", formatVolume(0));
  const inputVolumeReadout = make(documentObject, "output", "ordax-settings-audio-volume-value", formatVolume(0));
  inputVolumeRow.append(inputVolumeInput, inputVolumeReadout);
  inputVolumeLabel.append(inputVolumeRow);
  const inputMuteButton = make(documentObject, "button", "ordax-settings-audio-mute");
  inputMuteButton.type = "button";
  inputMuteButton.dataset.audioInputMute = "true";
  const inputActionRow = make(documentObject, "div", "ordax-settings-audio-actions");
  inputActionRow.append(inputMuteButton);
  const noInput = make(documentObject, "p", "ordax-settings-audio-no-input",
    translate("settings.audio.host.noInput"));
  controls.append(outputLabel, volumeLabel, actionRow,
    inputLabel, inputVolumeLabel, inputActionRow, noInput);

  const examplesButton = make(
    documentObject,
    "button",
    "ordax-settings-audio-examples",
    translate("settings.audio.host.examples"),
  );
  examplesButton.type = "button";
  examplesButton.hidden = typeof onExamples !== "function";
  section.append(status, refreshButton, controls, examplesButton);
  root.append(section);

  let snapshot = null;
  let selectedOutputId = null;
  let selectedInputId = null;
  let destroyed = false;
  let pending = false;
  let volumeWritePending = false;
  let desiredVolume = null;
  let queuedVolume = null;
  let operation = 0;
  let statusMessageId = null;

  const selectedOutput = () => snapshot?.outputs.find((output) => output.id === selectedOutputId) ?? null;
  const selectedInput = () => snapshot?.inputs?.find((input) => input.id === selectedInputId) ?? null;
  const render = () => {
    if (destroyed) return;
    if (mode === "web") {
      status.textContent = translate("settings.audio.host.webUnavailable");
      status.dataset.capabilityState = "unavailable";
      refreshButton.hidden = true;
      controls.hidden = true;
      return;
    }
    if (audioPort === null) {
      status.textContent = translate("settings.audio.host.nativeUnavailable");
      status.dataset.capabilityState = "unavailable";
      refreshButton.hidden = true;
      controls.hidden = true;
      return;
    }
    refreshButton.hidden = false;
    refreshButton.disabled = pending;
    if (!snapshot) {
      status.textContent = translate(statusMessageId ?? "settings.audio.host.reading");
      status.dataset.capabilityState = statusMessageId ? "unavailable" : "reading";
      controls.hidden = true;
      return;
    }
    if (!snapshot.available) {
      status.textContent = translate(UNAVAILABLE_MESSAGES[snapshot.reason] ?? "settings.audio.host.readFailed");
      status.dataset.capabilityState = "unavailable";
      controls.hidden = true;
      return;
    }
    // A successful readback can restore usable controls without confirming
    // the action that just failed. Keep that error visible until a new
    // explicit refresh or a successful write.
    status.textContent = translate(statusMessageId ?? "settings.audio.host.available");
    status.dataset.capabilityState = statusMessageId ? "error" : "available";
    controls.hidden = false;
    const preferred = snapshot.outputs.find((output) => output.id === snapshot.defaultOutputId)
      ?? snapshot.outputs[0];
    selectedOutputId = snapshot.outputs.some((output) => output.id === selectedOutputId)
      ? selectedOutputId
      : preferred.id;
    outputSelect.replaceChildren();
    const labels = deviceOptionLabels(snapshot.outputs);
    snapshot.outputs.forEach((output, index) => {
      const option = make(documentObject, "option", "", labels[index]);
      option.value = output.id;
      outputSelect.append(option);
    });
    outputSelect.value = selectedOutputId;
    const current = selectedOutput();
    // While a volume write is in flight the slider shows the user's latest
    // target, not the stale readback, and stays enabled so rapid keyboard
    // or drag changes queue instead of being dropped (and focus is kept).
    const shownVolume = desiredVolume ?? current.volumePercent;
    volumeInput.value = String(shownVolume);
    volumeInput.setAttribute("aria-valuetext", formatVolume(shownVolume));
    volumeReadout.value = formatVolume(shownVolume);
    volumeReadout.textContent = formatVolume(shownVolume);
    volumeInput.disabled = pending && !volumeWritePending;
    outputSelect.disabled = pending || snapshot.outputs.length < 2;
    muteButton.disabled = pending;
    muteButton.textContent = translate(current.muted ? "settings.audio.host.unmute" : "settings.audio.host.mute");
    muteButton.setAttribute("aria-pressed", String(current.muted));
    const inputs = snapshot.inputs ?? [];
    const hasInputs = inputs.length > 0
      && typeof audioPort.setDefaultInput === "function";
    inputLabel.hidden = !hasInputs;
    inputVolumeLabel.hidden = !hasInputs;
    inputActionRow.hidden = !hasInputs;
    noInput.hidden = hasInputs;
    if (hasInputs) {
      selectedInputId = inputs.some((input) => input.id === selectedInputId)
        ? selectedInputId
        : (snapshot.defaultInputId ?? inputs[0].id);
      inputSelect.replaceChildren();
      const inputLabels = deviceOptionLabels(inputs);
      inputs.forEach((input, index) => {
        const option = make(documentObject, "option", "", inputLabels[index]);
        option.value = input.id;
        inputSelect.append(option);
      });
      inputSelect.value = selectedInputId;
      const currentInput = selectedInput();
      inputVolumeInput.value = String(currentInput.volumePercent);
      inputVolumeInput.setAttribute("aria-valuetext", formatVolume(currentInput.volumePercent));
      inputVolumeReadout.value = formatVolume(currentInput.volumePercent);
      inputVolumeReadout.textContent = formatVolume(currentInput.volumePercent);
      inputSelect.disabled = pending || inputs.length < 2;
      inputVolumeInput.disabled = pending;
      inputMuteButton.disabled = pending;
      inputMuteButton.textContent = translate(
        currentInput.muted ? "settings.audio.host.inputUnmute" : "settings.audio.host.inputMute");
      inputMuteButton.setAttribute("aria-pressed", String(currentInput.muted));
    }
  };

  const refresh = async ({ preserveActionFailure = false } = {}) => {
    // A public/manual refresh must not supersede an in-flight Native write.
    // Its completion would invalidate the write's generation and strand
    // pending=true, leaving all audio controls disabled indefinitely.
    if (destroyed || audioPort === null || pending) return;
    const currentOperation = ++operation;
    try {
      const next = validateAudioOutputsSnapshot(
        await runSettingsActionWithDeadline(() => audioPort.read(), actionTimeoutMs),
      );
      if (destroyed || currentOperation !== operation) return;
      snapshot = next;
      selectedOutputId = next.defaultOutputId;
      selectedInputId = next.defaultInputId;
      if (!preserveActionFailure) statusMessageId = null;
      render();
    } catch {
      if (destroyed || currentOperation !== operation) return;
      snapshot = null;
      statusMessageId = "settings.audio.host.readFailed";
      render();
    }
  };

  const apply = async (action, request) => {
    const volume = request?.kind === "volume";
    if (destroyed || pending || audioPort === null || !selectedOutputId) return;
    const currentOperation = ++operation;
    pending = true;
    volumeWritePending = volume;
    render();
    try {
      const result = await runSettingsActionWithDeadline(
        () => action(audioPort, selectedOutputId),
        actionTimeoutMs,
      );
      if (destroyed || currentOperation !== operation) return;
      // A stale/destroyed control must not accept even a transient readback.
      snapshot = validateAudioOutputActionResult(result, request);
      selectedOutputId = snapshot.defaultOutputId;
      statusMessageId = null;
    } catch {
      if (destroyed || currentOperation !== operation) return;
      snapshot = null;
      statusMessageId = "settings.audio.host.applyFailed";
      pending = false;
      volumeWritePending = false;
      if (queuedVolume === null) desiredVolume = null;
      render();
      await refresh({ preserveActionFailure: true });
      drainQueuedVolume();
      return;
    }
    pending = false;
    volumeWritePending = false;
    if (queuedVolume === null) desiredVolume = null;
    render();
    drainQueuedVolume();
  };

  const drainQueuedVolume = () => {
    if (destroyed || queuedVolume === null || !selectedOutputId) return;
    const value = queuedVolume;
    queuedVolume = null;
    if (selectedOutput()?.volumePercent === value) {
      desiredVolume = null;
      render();
      return;
    }
    desiredVolume = value;
    void apply(
      (activePort, outputId) => activePort.setVolume(outputId, value),
      { kind: "volume", outputId: selectedOutputId, volumePercent: value },
    );
  };

  const handleOutputChange = () => {
    const nextOutputId = outputSelect.value;
    if (!snapshot?.outputs.some((output) => output.id === nextOutputId)) return;
    selectedOutputId = nextOutputId;
    void apply(
      (activePort, outputId) => activePort.setDefaultOutput(outputId),
      { kind: "route", outputId: nextOutputId },
    );
  };
  const handleRefresh = () => { void refresh(); };
  const handleVolumeInput = () => {
    const value = normalizeVolume(volumeInput.value);
    if (value === null) return;
    volumeInput.setAttribute("aria-valuetext", formatVolume(value));
    volumeReadout.value = formatVolume(value);
    volumeReadout.textContent = formatVolume(value);
  };
  const handleVolumeChange = () => {
    const value = normalizeVolume(volumeInput.value);
    if (value === null) {
      // Not a volume: revert slider and readout to the host snapshot
      // instead of leaving them diverged or applying a silent 0.
      render();
      return;
    }
    volumeInput.value = String(value);
    desiredVolume = value;
    if (pending && volumeWritePending) {
      // Latest target wins; it is written once the in-flight write settles.
      queuedVolume = value;
      return;
    }
    void apply(
      (activePort, outputId) => activePort.setVolume(outputId, value),
      { kind: "volume", outputId: selectedOutputId, volumePercent: value },
    );
  };
  const handleMute = () => {
    const current = selectedOutput();
    if (current) {
      void apply(
        (activePort, outputId) => activePort.setMuted(outputId, !current.muted),
        { kind: "mute", outputId: current.id, muted: !current.muted },
      );
    }
  };
  const applyInput = async (action, request) => {
    if (destroyed || pending || audioPort === null || !selectedInputId) return;
    const currentOperation = ++operation;
    pending = true;
    render();
    try {
      const result = await runSettingsActionWithDeadline(
        () => action(audioPort, selectedInputId), actionTimeoutMs);
      if (destroyed || currentOperation !== operation) return;
      snapshot = validateAudioOutputActionResult(result, request);
      selectedInputId = snapshot.defaultInputId ?? selectedInputId;
      statusMessageId = null;
    } catch {
      if (destroyed || currentOperation !== operation) return;
      snapshot = null;
      statusMessageId = "settings.audio.host.applyFailed";
      pending = false;
      render();
      await refresh({ preserveActionFailure: true });
      return;
    }
    pending = false;
    render();
  };
  const handleInputChange = () => {
    const nextInputId = inputSelect.value;
    if (!snapshot?.inputs?.some((input) => input.id === nextInputId)) return;
    selectedInputId = nextInputId;
    void applyInput(
      (activePort, inputId) => activePort.setDefaultInput(inputId),
      { kind: "input-route", inputId: nextInputId });
  };
  const handleInputVolumeChange = () => {
    const value = normalizeVolume(inputVolumeInput.value);
    if (value === null) { render(); return; }
    void applyInput(
      (activePort, inputId) => activePort.setInputVolume(inputId, value),
      { kind: "input-volume", inputId: selectedInputId, volumePercent: value });
  };
  const handleInputMute = () => {
    const current = selectedInput();
    if (current) {
      void applyInput(
        (activePort, inputId) => activePort.setInputMuted(inputId, !current.muted),
        { kind: "input-mute", inputId: current.id, muted: !current.muted });
    }
  };
  const handleExamples = () => onExamples?.();

  outputSelect.addEventListener("change", handleOutputChange);
  refreshButton.addEventListener("click", handleRefresh);
  volumeInput.addEventListener("input", handleVolumeInput);
  volumeInput.addEventListener("change", handleVolumeChange);
  muteButton.addEventListener("click", handleMute);
  inputSelect.addEventListener("change", handleInputChange);
  inputVolumeInput.addEventListener("change", handleInputVolumeChange);
  inputMuteButton.addEventListener("click", handleInputMute);
  examplesButton.addEventListener("click", handleExamples);
  render();
  void refresh();

  return Object.freeze({
    element: section,
    refresh,
    destroy() {
      destroyed = true;
      queuedVolume = null;
      desiredVolume = null;
      operation += 1;
      outputSelect.removeEventListener("change", handleOutputChange);
      refreshButton.removeEventListener("click", handleRefresh);
      volumeInput.removeEventListener("input", handleVolumeInput);
      volumeInput.removeEventListener("change", handleVolumeChange);
      muteButton.removeEventListener("click", handleMute);
      inputSelect.removeEventListener("change", handleInputChange);
      inputVolumeInput.removeEventListener("change", handleInputVolumeChange);
      inputMuteButton.removeEventListener("click", handleInputMute);
      examplesButton.removeEventListener("click", handleExamples);
      if (section.parentNode === root) root.removeChild(section);
    },
  });
}
