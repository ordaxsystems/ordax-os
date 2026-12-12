import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { mountBrightnessKeys } from "../system/surface/ui/brightness-keys.mjs";
import { mountAudioVolumeOsd } from "../system/surface/ui/audio-volume-osd.mjs";

const flush = async () => {
  for (let i = 0; i < 10; i += 1) {
    await new Promise((resolve) => { setTimeout(resolve, 0); });
  }
};

function fakeTarget() {
  const listeners = new Map();
  return {
    addEventListener: (name, fn) => listeners.set(name, fn),
    removeEventListener: (name) => listeners.delete(name),
    press(key, extra = {}) {
      let prevented = false;
      listeners.get("keydown")?.({
        key, preventDefault: () => { prevented = true; }, ...extra,
      });
      return prevented;
    },
  };
}

function fakePort({ display = 50, keyboard = 25 } = {}) {
  const state = { display, keyboard, writes: [], reads: 0, failNext: false };
  return {
    state,
    async read() {
      state.reads += 1;
      if (state.failNext) { state.failNext = false; throw new Error("host down"); }
      return {
        brightness: {
          displays: state.display === null ? []
            : [{ name: "intel_backlight", kind: "display", percent: state.display }],
          keyboards: state.keyboard === null ? []
            : [{ name: "asus::kbd_backlight", kind: "keyboard", percent: state.keyboard }],
        },
      };
    },
    async setBrightness(kind, percent, name) {
      state.writes.push([kind, percent, name]);
      state[kind] = percent;
      return { ok: true, kind, name, percent };
    },
  };
}

test("display keys step through the devices port and report confirmed level", async () => {
  const target = fakeTarget();
  const port = fakePort();
  const results = [];
  const keys = mountBrightnessKeys(target, { port, onResult: (r) => results.push(r) });
  assert.equal(target.press("BrightnessUp"), true);
  await flush();
  assert.deepEqual(port.state.writes, [["display", 55, "intel_backlight"]]);
  assert.equal(results.at(-1).percent, 55);
  target.press("XF86MonBrightnessDown");
  await flush();
  assert.equal(port.state.display, 50);
  // Modifier chords are not brightness keys.
  assert.equal(target.press("BrightnessUp", { ctrlKey: true }), false);
  await flush();
  assert.equal(port.state.display, 50);
  keys.destroy();
});

test("display floor is 5, limit still reports, keyboard steps and toggles", async () => {
  const target = fakeTarget();
  const port = fakePort({ display: 8, keyboard: 25 });
  const results = [];
  const keys = mountBrightnessKeys(target, { port, onResult: (r) => results.push(r) });
  target.press("BrightnessDown");
  await flush();
  assert.equal(port.state.display, 5, "never below the readable floor");
  const writesAtFloor = port.state.writes.length;
  target.press("BrightnessDown");
  await flush();
  assert.equal(port.state.writes.length, writesAtFloor, "no write at the limit");
  assert.equal(results.at(-1).percent, 5, "OSD still answers at the limit");
  target.press("KbdBrightnessUp");
  await flush();
  assert.equal(port.state.keyboard, 50);
  target.press("XF86KbdLightOnOff");
  await flush();
  assert.equal(port.state.keyboard, 0);
  target.press("KbdLightOnOff");
  await flush();
  assert.equal(port.state.keyboard, 100);
  keys.destroy();
});

test("held key coalesces, missing device and failure never invent or wedge", async () => {
  const target = fakeTarget();
  const port = fakePort({ display: 50, keyboard: null });
  const results = [];
  const keys = mountBrightnessKeys(target, { port, onResult: (r) => results.push(r) });
  target.press("BrightnessUp");
  target.press("BrightnessUp");
  target.press("BrightnessUp");
  await flush();
  assert.deepEqual(port.state.writes, [["display", 65, "intel_backlight"]],
    "repeats coalesce into one bounded write");
  target.press("KbdBrightnessUp");
  await flush();
  assert.equal(port.state.writes.length, 1, "no keyboard device, no write");
  assert.equal(results.length, 1, "no OSD guess for a missing device");
  port.state.failNext = true;
  target.press("BrightnessDown");
  await flush();
  target.press("BrightnessDown");
  await flush();
  assert.equal(port.state.display, 60, "next press re-reads after failure");
  keys.destroy();
});

test("shared OSD showLevel renders brightness and hides on unusable percent", () => {
  const fakeElement = () => ({
    className: "", dataset: {}, style: {}, hidden: false, textContent: "",
    children: [], attrs: {}, removed: false,
    append(...kids) { this.children.push(...kids); },
    setAttribute(name, value) { this.attrs[name] = value; },
    remove() { this.removed = true; },
  });
  const body = fakeElement();
  const doc = { body, createElement: () => fakeElement() };
  const osd = mountAudioVolumeOsd(doc, {
    setTimeoutFn: () => 1, clearTimeoutFn: () => {},
  });
  const root = body.children[0];
  osd.showLevel({ icon: "☀", percent: 55 });
  assert.equal(root.hidden, false);
  assert.match(root.children[0].textContent, /☀ 55%/);
  assert.equal(root.children[1].children[0].style.width, "55%");
  osd.showLevel({ icon: "☀", percent: undefined });
  assert.equal(root.hidden, true, "unconfirmed level never shows");
  osd.destroy();
});

test("wiring: native composition mounts brightness keys on the devices port", () => {
  const main = readFileSync(
    new URL("../system/composition/native/main.mjs", import.meta.url), "utf8",
  );
  assert.match(main, /mountBrightnessKeys\(document, \{/);
  assert.match(main, /port: ownerSystemPorts\?\.devices \?\? null/);
  assert.match(main, /audioVolumeOsd\.showLevel\(/);
});
