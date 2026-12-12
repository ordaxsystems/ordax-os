import {
  assertAudioOutputsPort,
  validateAudioOutputActionResult,
  validateAudioOutputsSnapshot,
} from "../../contracts/audio-outputs.mjs";
import { runSettingsActionWithDeadline } from "./settings-action-deadline.mjs";

// Notebook volume keys were dead: cage delivers every key to the Surface
// document, but nothing in the Surface listened for the audio keys, so
// Fn+volume did nothing anywhere (the only volume control was the
// Settings slider). This owner translates the keys into the same
// readback-confirmed audio-outputs port Settings uses.
//
// Chromium reports AudioVolumeUp/Down/Mute; some stacks still report the
// XF86 names. Both spellings mean the same physical key.
const VOLUME_KEY_DELTAS = Object.freeze({
  AudioVolumeUp: 5,
  XF86AudioRaiseVolume: 5,
  AudioVolumeDown: -5,
  XF86AudioLowerVolume: -5,
});
const MUTE_KEYS = new Set(["AudioVolumeMute", "XF86AudioMute"]);
const MAX_QUEUED_INTENTS = 16;

export function mountAudioVolumeKeys(target, {
  port = null,
  onResult = null,
  actionTimeoutMs = undefined,
} = {}) {
  if (!target || typeof target.addEventListener !== "function"
    || typeof target.removeEventListener !== "function") {
    throw new TypeError("Audio volume keys require an event target");
  }
  const audioPort = port === null ? null : assertAudioOutputsPort(port);
  let destroyed = false;
  let draining = false;
  // Intents keep key order (raise, mute, lower is not lower, mute, raise);
  // consecutive volume steps coalesce so holding the key down queues one
  // bounded delta instead of a write per repeat event.
  const queue = [];

  const enqueue = (intent) => {
    const last = queue[queue.length - 1];
    if (intent.kind === "volume" && last?.kind === "volume") {
      last.delta = Math.max(-100, Math.min(100, last.delta + intent.delta));
      return;
    }
    if (queue.length >= MAX_QUEUED_INTENTS) return;
    queue.push(intent);
  };

  const applyIntent = async (snapshot, intent) => {
    if (!snapshot.available) return snapshot;
    // The audible output is the default route. When the server default is
    // not a listed physical output (software sink, stale route), route to
    // the first physical output first: changing its volume while sound
    // still goes elsewhere would be a silent no-op for the owner.
    let output = snapshot.outputs.find((entry) => entry.id === snapshot.defaultOutputId)
      ?? snapshot.outputs[0];
    if (snapshot.defaultOutputId !== output.id) {
      snapshot = validateAudioOutputActionResult(
        await runSettingsActionWithDeadline(
          () => audioPort.setDefaultOutput(output.id),
          actionTimeoutMs,
        ),
        { kind: "route", outputId: output.id },
      );
      output = snapshot.outputs.find((entry) => entry.id === output.id) ?? output;
    }
    if (intent.kind === "mute") {
      return validateAudioOutputActionResult(
        await runSettingsActionWithDeadline(
          () => audioPort.setMuted(output.id, !output.muted),
          actionTimeoutMs,
        ),
        { kind: "mute", outputId: output.id, muted: !output.muted },
      );
    }
    const targetVolume = Math.max(0, Math.min(100, output.volumePercent + intent.delta));
    if (targetVolume === output.volumePercent && !output.muted) return snapshot;
    // The provider unmutes when a positive volume is set, so raising (or
    // lowering to a still-audible level) from mute produces sound again
    // instead of moving a silent slider.
    return validateAudioOutputActionResult(
      await runSettingsActionWithDeadline(
        () => audioPort.setVolume(output.id, targetVolume),
        actionTimeoutMs,
      ),
      { kind: "volume", outputId: output.id, volumePercent: targetVolume },
    );
  };

  const drain = async () => {
    if (draining || destroyed) return;
    draining = true;
    try {
      const raw = await runSettingsActionWithDeadline(() => audioPort.read(), actionTimeoutMs);
      // A default route pointing at an unlisted software sink is "no
      // physical default", not a malformed snapshot: normalize it so the
      // key press can fix the route instead of dying on validation.
      const listed = Array.isArray(raw?.outputs)
        && raw.outputs.some((entry) => entry?.id === raw.defaultOutputId);
      let snapshot = validateAudioOutputsSnapshot(
        listed || raw?.defaultOutputId === null ? raw : { ...raw, defaultOutputId: null },
      );
      while (!destroyed && queue.length > 0) {
        snapshot = await applyIntent(snapshot, queue.shift());
        // Visual feedback (OSD) shows the readback-confirmed level;
        // a broken observer must never wedge the keys themselves.
        try { onResult?.(snapshot); } catch { /* feedback only */ }
      }
    } catch {
      // A failed key press must not wedge later ones: drop the queued
      // steps (they were relative to a state we no longer trust) and let
      // the next press re-read the host.
      queue.length = 0;
    } finally {
      draining = false;
      if (!destroyed && queue.length > 0) void drain();
    }
  };

  const onKeyDown = (event) => {
    if (destroyed || audioPort === null) return;
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const delta = VOLUME_KEY_DELTAS[event.key];
    if (delta === undefined && !MUTE_KEYS.has(event.key)) return;
    event.preventDefault();
    enqueue(delta === undefined ? { kind: "mute" } : { kind: "volume", delta });
    void drain();
  };

  target.addEventListener("keydown", onKeyDown);
  return Object.freeze({
    destroy() {
      destroyed = true;
      queue.length = 0;
      target.removeEventListener("keydown", onKeyDown);
    },
  });
}
