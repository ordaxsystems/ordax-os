import assert from "node:assert/strict";
import test from "node:test";
import { AUDIO_OUTPUTS_SCHEMA } from "../system/contracts/audio-outputs.mjs";
import { mountAudioQuickPanel, volumeLevel } from "../system/surface/ui/audio-quick-panel.mjs";

const element = () => Object.assign(new EventTarget(), {
  dataset: {}, hidden: true, disabled: false, value: "0", textContent: "", title: "", setAttribute() {},
});

function fixture({ available = true } = {}) {
  const parts = Object.fromEntries(["trigger", "icon", "percent", "name", "slider", "mute"].map((key) => [key, element()]));
  const slots = { "[data-quick-audio-percent]": parts.percent, "[data-quick-audio-output]": parts.name,
    "[data-quick-audio-slider]": parts.slider, "[data-quick-audio-mute]": parts.mute };
  parts.panel = Object.assign(element(), { querySelector: (selector) => slots[selector] });
  const root = { querySelector: (selector) => ({
    '[data-quick-panel-toggle="audio"]': parts.trigger, '[data-quick-panel="audio"]': parts.panel, "[data-audio-icon]": parts.icon,
  })[selector] };
  const state = { volumePercent: 80, muted: false };
  const calls = [];
  const snapshot = async () => ({
    schema: AUDIO_OUTPUTS_SCHEMA, available, reason: available ? null : "provider-missing",
    outputs: available ? [{ id: "48", name: "Alto-falante", ...state }] : [], defaultOutputId: available ? "48" : null,
  });
  const none = async () => snapshot();
  const port = { schema: AUDIO_OUTPUTS_SCHEMA, read: snapshot, setDefaultOutput: none, setDefaultInput: none,
    setInputVolume: none, setInputMuted: none,
    setVolume: async (_id, value) => { calls.push(value); state.volumePercent = value; state.muted = false; return snapshot(); },
    setMuted: async (_id, value) => { calls.push(value); state.muted = value; return snapshot(); } };
  mountAudioQuickPanel(root, port, { translate: (id) => id, formatPercent: (value) => `${value}%` });
  return { parts, calls };
}
const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

test("the icon tells silence, low and high apart", () => {
  assert.equal(volumeLevel({ muted: true, volumePercent: 90 }), "muted");
  assert.equal(volumeLevel({ muted: false, volumePercent: 0 }), "muted");
  assert.equal(volumeLevel({ muted: false, volumePercent: 30 }), "low");
  assert.equal(volumeLevel({ muted: false, volumePercent: 80 }), "high");
});

test("dragging sends the latest level and mute toggles", async () => {
  const { parts, calls } = fixture();
  await settle();
  assert.equal(parts.trigger.hidden, false);
  assert.equal(parts.percent.textContent, "80%");
  for (const value of ["70", "50", "20"]) {
    parts.slider.value = value;
    parts.slider.dispatchEvent(new Event("input"));
  }
  await settle();
  assert.equal(calls.at(-1), 20);
  assert.ok(calls.length <= 2, "intermediate positions are skipped");
  assert.equal(parts.icon.dataset.volumeLevel, "low");
  parts.mute.dispatchEvent(new Event("click"));
  await settle();
  assert.equal(calls.at(-1), true);
  assert.equal(parts.icon.dataset.volumeLevel, "muted");
});

test("without a sound output there is no dead icon", async () => {
  const { parts } = fixture({ available: false });
  await settle();
  assert.equal(parts.trigger.hidden, true);
});
