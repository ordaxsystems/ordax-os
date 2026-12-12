import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { mountAudioVolumeKeys } from "../system/surface/ui/audio-volume-keys.mjs";
import { AUDIO_OUTPUTS_SCHEMA } from "../system/contracts/audio-outputs.mjs";

function fakeTarget() {
  const listeners = new Map();
  return {
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type, fn) {
      if (listeners.get(type) === fn) listeners.delete(type);
    },
    key(key, modifiers = {}) {
      const event = {
        key,
        ctrlKey: false,
        altKey: false,
        metaKey: false,
        prevented: false,
        preventDefault() { this.prevented = true; },
        ...modifiers,
      };
      listeners.get("keydown")?.(event);
      return event;
    },
  };
}

function fakePort({ volume = 50, muted = false, defaultOutputId = "alsa.speaker" } = {}) {
  const state = { volume, muted, defaultOutputId };
  const calls = [];
  const snapshot = () => ({
    schema: AUDIO_OUTPUTS_SCHEMA,
    available: true,
    reason: null,
    defaultOutputId: state.defaultOutputId,
    outputs: [{
      id: "alsa.speaker", name: "Speaker",
      muted: state.muted, volumePercent: state.volume,
    }],
  });
  return {
    schema: AUDIO_OUTPUTS_SCHEMA,
    state,
    calls,
    async read() { calls.push(["read"]); return snapshot(); },
    async setDefaultOutput(id) {
      calls.push(["route", id]);
      state.defaultOutputId = id;
      return snapshot();
    },
    async setVolume(id, value) {
      calls.push(["volume", id, value]);
      state.volume = value;
      if (value > 0) state.muted = false;
      return snapshot();
    },
    async setMuted(id, value) {
      calls.push(["mute", id, value]);
      state.muted = value;
      return snapshot();
    },
  };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 10));

test("volume keys step the default output by five and clamp", async () => {
  const target = fakeTarget();
  const port = fakePort({ volume: 98 });
  const handle = mountAudioVolumeKeys(target, { port });
  const event = target.key("AudioVolumeUp");
  assert.equal(event.prevented, true);
  await settle();
  assert.equal(port.state.volume, 100);
  target.key("XF86AudioLowerVolume");
  await settle();
  assert.equal(port.state.volume, 95);
  handle.destroy();
  target.key("AudioVolumeDown");
  await settle();
  assert.equal(port.state.volume, 95);
});

test("held key repeats coalesce and mute toggles in order", async () => {
  const target = fakeTarget();
  const port = fakePort({ volume: 50 });
  mountAudioVolumeKeys(target, { port });
  target.key("AudioVolumeUp");
  target.key("AudioVolumeUp");
  target.key("AudioVolumeUp");
  await settle();
  assert.equal(port.state.volume, 65);
  assert.deepEqual(
    port.calls.filter(([kind]) => kind === "volume"),
    [["volume", "alsa.speaker", 65]],
  );
  target.key("AudioVolumeMute");
  await settle();
  assert.equal(port.state.muted, true);
  // Raising from mute asks for sound again, not a silent number.
  target.key("AudioVolumeUp");
  await settle();
  assert.equal(port.state.muted, false);
  assert.equal(port.state.volume, 70);
});

test("software default route is fixed before the volume changes", async () => {
  const target = fakeTarget();
  const port = fakePort({ volume: 40, defaultOutputId: "auto_null" });
  mountAudioVolumeKeys(target, { port });
  target.key("AudioVolumeDown");
  await settle();
  assert.deepEqual(port.calls.slice(0, 3), [
    ["read"],
    ["route", "alsa.speaker"],
    ["volume", "alsa.speaker", 35],
  ]);
});

test("modified and unrelated keys are ignored, failure does not wedge", async () => {
  const target = fakeTarget();
  const port = fakePort({ volume: 50 });
  let failRead = true;
  const realRead = port.read;
  port.read = async () => {
    if (failRead) { failRead = false; throw new Error("host down"); }
    return realRead();
  };
  mountAudioVolumeKeys(target, { port });
  assert.equal(target.key("AudioVolumeUp", { ctrlKey: true }).prevented, false);
  target.key("a");
  await settle();
  assert.equal(port.state.volume, 50);
  target.key("AudioVolumeUp");
  await settle();
  assert.equal(port.state.volume, 50);
  target.key("AudioVolumeUp");
  await settle();
  assert.equal(port.state.volume, 55);
});

test("composition mounts the volume keys on the document", () => {
  const main = readFileSync(
    new URL("../system/composition/native/main.mjs", import.meta.url),
    "utf8",
  );
  assert.match(main, /mountAudioVolumeKeys\(document, \{ port: audioOutputs, onResult:/);
});
