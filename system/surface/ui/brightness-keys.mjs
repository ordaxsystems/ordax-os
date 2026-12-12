import { runSettingsActionWithDeadline } from "./settings-action-deadline.mjs";

// Notebook brightness keys were dead: cage delivers every key to the
// Surface document, but nothing listened for the brightness keys, so
// Fn+brightness did nothing anywhere (the only brightness control was
// the Settings slider). This owner translates the keys into the same
// readback-confirmed owner-devices brightness port Settings uses, and
// reports each confirmed level so the shared level OSD can show it.
//
// Chromium reports BrightnessUp/Down and KbdBrightnessUp/Down; some
// stacks still report the XF86 names. Both spellings mean the same
// physical key.
const DISPLAY_STEP = 5;
const KEYBOARD_STEP = 25;
const DISPLAY_FLOOR = 5; // host floor: 0 would be a black screen
const KEY_INTENTS = Object.freeze({
  BrightnessUp: { kind: "display", delta: DISPLAY_STEP },
  XF86MonBrightnessUp: { kind: "display", delta: DISPLAY_STEP },
  BrightnessDown: { kind: "display", delta: -DISPLAY_STEP },
  XF86MonBrightnessDown: { kind: "display", delta: -DISPLAY_STEP },
  KbdBrightnessUp: { kind: "keyboard", delta: KEYBOARD_STEP },
  XF86KbdBrightnessUp: { kind: "keyboard", delta: KEYBOARD_STEP },
  KbdBrightnessDown: { kind: "keyboard", delta: -KEYBOARD_STEP },
  XF86KbdBrightnessDown: { kind: "keyboard", delta: -KEYBOARD_STEP },
});
const KEYBOARD_TOGGLE_KEYS = new Set(["KbdLightOnOff", "XF86KbdLightOnOff"]);
const MAX_QUEUED_INTENTS = 16;

export function mountBrightnessKeys(target, {
  port = null,
  onResult = null,
  actionTimeoutMs = undefined,
} = {}) {
  if (!target || typeof target.addEventListener !== "function"
    || typeof target.removeEventListener !== "function") {
    throw new TypeError("Brightness keys require an event target");
  }
  const devicesPort = port !== null
    && typeof port.read === "function"
    && typeof port.setBrightness === "function" ? port : null;
  let destroyed = false;
  let draining = false;
  // Intents keep key order; consecutive steps for the same kind coalesce
  // so holding the key down queues one bounded delta instead of a write
  // per repeat event.
  const queue = [];

  const enqueue = (intent) => {
    const last = queue[queue.length - 1];
    if (intent.delta !== undefined && last?.kind === intent.kind
      && last.delta !== undefined) {
      last.delta = Math.max(-100, Math.min(100, last.delta + intent.delta));
      return;
    }
    if (queue.length >= MAX_QUEUED_INTENTS) return;
    queue.push(intent);
  };

  const clampPercent = (kind, percent) => Math.max(
    kind === "display" ? DISPLAY_FLOOR : 0,
    Math.min(100, percent),
  );

  const applyIntent = async (entries, intent) => {
    const entry = entries[intent.kind];
    if (!entry) return; // no such device: never invent a level
    const targetPercent = intent.toggle
      ? (entry.percent > 0 ? 0 : 100)
      : clampPercent(intent.kind, entry.percent + intent.delta);
    if (targetPercent === entry.percent) {
      // Already at the limit: still report the confirmed level so the
      // OSD answers the key press instead of looking dead.
      try {
        onResult?.({ ok: true, kind: intent.kind, name: entry.name, percent: entry.percent });
      } catch { /* feedback only */ }
      return;
    }
    const result = await runSettingsActionWithDeadline(
      () => devicesPort.setBrightness(intent.kind, targetPercent, entry.name),
      actionTimeoutMs,
    );
    if (result?.ok !== true || !Number.isInteger(result.percent)) return;
    entry.percent = result.percent;
    if (typeof result.name === "string") entry.name = result.name;
    // Visual feedback (OSD) shows the readback-confirmed level; a broken
    // observer must never wedge the keys themselves.
    try { onResult?.(result); } catch { /* feedback only */ }
  };

  const drain = async () => {
    if (draining || destroyed) return;
    draining = true;
    try {
      // Re-read on every drain: the Settings slider may have moved the
      // level since the last key press, and a stale percent would make
      // the key jump instead of step.
      const snapshot = await runSettingsActionWithDeadline(
        () => devicesPort.read(),
        actionTimeoutMs,
      );
      const brightness = snapshot?.brightness ?? {};
      const first = (list) => (Array.isArray(list) ? list : [])
        .find((entry) => entry && typeof entry.name === "string"
          && Number.isInteger(entry.percent)) ?? null;
      const entries = {
        display: first(brightness.displays),
        keyboard: first(brightness.keyboards),
      };
      while (!destroyed && queue.length > 0) {
        await applyIntent(entries, queue.shift());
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
    if (destroyed || devicesPort === null) return;
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const intent = KEY_INTENTS[event.key];
    if (intent === undefined && !KEYBOARD_TOGGLE_KEYS.has(event.key)) return;
    event.preventDefault();
    enqueue(intent === undefined
      ? { kind: "keyboard", toggle: true }
      : { ...intent });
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
