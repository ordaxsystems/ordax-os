import { assertAudioOutputsPort, validateAudioOutputsSnapshot } from "../../contracts/audio-outputs.mjs";
import { runSettingsActionWithDeadline } from "./settings-action-deadline.mjs";

const defaultOutput = (snapshot) =>
  snapshot.outputs.find((output) => output.id === snapshot.defaultOutputId) ?? snapshot.outputs[0] ?? null;

export function volumeLevel(output) {
  if (!output || output.muted || output.volumePercent === 0) return "muted";
  return output.volumePercent < 50 ? "low" : "high";
}

// The volume used to exist only on the keyboard and deep inside Ajustes. This
// owner keeps the taskbar icon and its slider on the level the host confirms.
export function mountAudioQuickPanel(root, port, { translate, formatPercent, actionTimeoutMs = undefined } = {}) {
  const audio = assertAudioOutputsPort(port);
  const trigger = root.querySelector('[data-quick-panel-toggle="audio"]');
  const panel = root.querySelector('[data-quick-panel="audio"]');
  const icon = root.querySelector("[data-audio-icon]");
  const percent = panel?.querySelector("[data-quick-audio-percent]");
  const name = panel?.querySelector("[data-quick-audio-output]");
  const slider = panel?.querySelector("[data-quick-audio-slider]");
  const mute = panel?.querySelector("[data-quick-audio-mute]");
  if (!trigger || !panel || !icon || !percent || !name || !slider || !mute) {
    throw new Error("Audio quick panel requires shared shell slots");
  }

  let destroyed = false;
  let output = null;
  let working = false;
  let wanted = null;

  const render = () => {
    trigger.hidden = output === null;
    slider.disabled = output === null;
    mute.disabled = output === null;
    if (output === null) return;
    const label = output.muted ? translate("shell.quick.audioMuted") : formatPercent(output.volumePercent);
    icon.dataset.volumeLevel = volumeLevel(output);
    percent.textContent = label;
    name.textContent = output.name;
    trigger.title = `${translate("shell.quick.audio")}: ${label}`;
    mute.textContent = translate(output.muted ? "shell.quick.audioUnmute" : "shell.quick.audioMute");
    mute.setAttribute("aria-pressed", String(output.muted));
    // Never pull the thumb from under the owner's finger.
    if (wanted === null) slider.value = String(output.volumePercent);
  };

  const accept = (snapshot) => {
    if (destroyed) return;
    output = snapshot.available ? defaultOutput(snapshot) : null;
    render();
  };

  const act = async (action) => {
    try {
      accept(validateAudioOutputsSnapshot(await runSettingsActionWithDeadline(action, actionTimeoutMs)));
      return true;
    } catch {
      // The icon keeps the last confirmed level instead of guessing one.
      return false;
    }
  };
  const refresh = () => act(() => audio.read());

  // Dragging produces dozens of values; the host only needs the latest.
  const drain = async () => {
    if (working) return;
    working = true;
    while (!destroyed && wanted !== null && output !== null) {
      const value = wanted;
      const { id } = output;
      const done = await act(() => audio.setVolume(id, value));
      if (wanted === value || !done) wanted = null;
    }
    working = false;
    render();
  };
  const onSlide = () => {
    const value = Number(slider.value);
    if (!Number.isInteger(value) || value < 0 || value > 100) return;
    wanted = value;
    percent.textContent = formatPercent(value);
    void drain();
  };
  const onMute = () => {
    if (output === null) return;
    const { id, muted } = output;
    void act(() => audio.setMuted(id, !muted));
  };

  panel.addEventListener("ordax:quick-panel-open", refresh);
  slider.addEventListener("input", onSlide);
  mute.addEventListener("click", onMute);
  void refresh();

  return Object.freeze({
    /** A level confirmed elsewhere (keyboard keys). */
    show(snapshot) { accept(snapshot); },
    refresh,
    destroy() {
      destroyed = true;
      panel.removeEventListener("ordax:quick-panel-open", refresh);
      slider.removeEventListener("input", onSlide);
      mute.removeEventListener("click", onMute);
    },
  });
}
