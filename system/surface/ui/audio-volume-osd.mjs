// On-screen display for level keys (volume, brightness). The keys
// changed the level with no visual feedback anywhere: the owner pressed
// Fn+volume and had to guess the level (or open Settings) to know
// whether anything happened, and a muted sink looked exactly like a
// quiet one. This owner shows the readback-confirmed level after each
// key intent and hides itself; it never invents a level of its own.
// One shared OSD: volume and brightness feedback replace each other
// instead of stacking two pills in the same spot.
const HIDE_AFTER_MS = 1600;

export function mountAudioVolumeOsd(documentObject, {
  hideAfterMs = HIDE_AFTER_MS,
  setTimeoutFn = globalThis.setTimeout,
  clearTimeoutFn = globalThis.clearTimeout,
} = {}) {
  if (!documentObject || typeof documentObject.createElement !== "function"
    || !documentObject.body || typeof documentObject.body.append !== "function") {
    throw new TypeError("Audio volume OSD requires a document with a body");
  }
  const root = documentObject.createElement("div");
  root.className = "ordax-volume-osd";
  root.dataset.audioVolumeOsd = "true";
  root.hidden = true;
  // Polite live region: screen readers announce the confirmed level
  // without stealing focus from whatever the owner is doing.
  root.setAttribute("role", "status");
  root.setAttribute("aria-live", "polite");
  const label = documentObject.createElement("span");
  label.className = "ordax-volume-osd-label";
  const track = documentObject.createElement("span");
  track.className = "ordax-volume-osd-track";
  const fill = documentObject.createElement("span");
  fill.className = "ordax-volume-osd-fill";
  track.append(fill);
  root.append(label, track);
  documentObject.body.append(root);

  let timer = null;
  let destroyed = false;
  const hide = () => {
    timer = null;
    root.hidden = true;
  };

  const render = (icon, percent, fillPercent) => {
    label.textContent = `${icon} ${percent}%`;
    fill.style.width = `${fillPercent}%`;
    root.hidden = false;
    // Rapid key repeats extend the same OSD instead of flickering:
    // each show re-arms the single hide timer.
    if (timer !== null) clearTimeoutFn(timer);
    timer = setTimeoutFn(hide, hideAfterMs);
  };

  return Object.freeze({
    // Generic confirmed level (brightness keys): percent must be an
    // integer read back from the host; anything else hides instead of
    // showing a guess.
    showLevel({ icon = "☀", percent } = {}) {
      if (destroyed) return;
      if (!Number.isInteger(percent)) {
        if (timer !== null) clearTimeoutFn(timer);
        hide();
        return;
      }
      const clamped = Math.max(0, Math.min(100, percent));
      root.dataset.muted = "false";
      render(icon, clamped, clamped);
    },
    // snapshot is the validated audio-outputs snapshot after a key
    // intent; anything unusable hides instead of showing a guess.
    show(snapshot) {
      if (destroyed) return;
      const outputs = Array.isArray(snapshot?.outputs) ? snapshot.outputs : [];
      const output = outputs.find((entry) => entry?.id === snapshot?.defaultOutputId)
        ?? outputs[0];
      if (!snapshot?.available || !output
        || !Number.isInteger(output.volumePercent)) {
        if (timer !== null) clearTimeoutFn(timer);
        hide();
        return;
      }
      const percent = Math.max(0, Math.min(100, output.volumePercent));
      const muted = output.muted === true;
      root.dataset.muted = muted ? "true" : "false";
      render(muted ? "🔇" : "🔊", percent, muted ? 0 : percent);
    },
    destroy() {
      destroyed = true;
      if (timer !== null) clearTimeoutFn(timer);
      timer = null;
      root.remove();
    },
  });
}
