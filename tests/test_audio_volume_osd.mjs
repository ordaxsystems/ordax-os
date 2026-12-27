import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { mountAudioVolumeOsd } from "../system/surface/ui/audio-volume-osd.mjs";

function fakeElement() {
  return {
    className: "", dataset: {}, style: {}, hidden: false, textContent: "",
    children: [], attrs: {}, removed: false,
    append(...kids) { this.children.push(...kids); },
    setAttribute(name, value) { this.attrs[name] = value; },
    remove() { this.removed = true; },
  };
}
function fakeDocument() {
  const body = fakeElement();
  return { body, createElement: () => fakeElement() };
}
const snap = (volumePercent, muted = false) => ({
  available: true, defaultOutputId: "spk",
  outputs: [{ id: "spk", volumePercent, muted }],
});

test("shows confirmed level, muted state, re-arms hide, hides on unavailable", () => {
  const doc = fakeDocument();
  let timerFn = null; let cleared = 0;
  const osd = mountAudioVolumeOsd(doc, {
    setTimeoutFn: (fn) => { timerFn = fn; return 1; },
    clearTimeoutFn: () => { cleared += 1; },
  });
  const root = doc.body.children[0];
  assert.equal(root.hidden, true);
  osd.show(snap(65));
  assert.equal(root.hidden, false);
  assert.match(root.children[0].textContent, /65%/);
  assert.equal(root.children[1].children[0].style.width, "65%");
  osd.show(snap(65, true));
  assert.equal(root.dataset.muted, "true");
  assert.equal(root.children[1].children[0].style.width, "0%");
  assert.ok(cleared >= 1, "repeat show re-arms single timer");
  timerFn();
  assert.equal(root.hidden, true);
  osd.show(snap(40));
  osd.show({ available: false, outputs: [] });
  assert.equal(root.hidden, true, "unavailable never shows a guessed level");
  osd.destroy();
  assert.equal(root.removed, true);
});

test("wiring: keys report results and native composition mounts the OSD", () => {
  const keys = readFileSync(new URL("../system/surface/ui/audio-volume-keys.mjs", import.meta.url), "utf8");
  assert.match(keys, /onResult\?\.\(snapshot\)/);
  const main = readFileSync(new URL("../system/composition/native/main.mjs", import.meta.url), "utf8");
  assert.match(main, /mountAudioVolumeOsd\(document\)/);
  assert.match(main, /onResult: \(snapshot\) => \{\s*audioVolumeOsd\.show\(snapshot\);\s*audioQuickPanel\?\.show\(snapshot\);/);
  const css = readFileSync(new URL("../system/surface/ui/system.css", import.meta.url), "utf8");
  assert.match(css, /\.ordax-volume-osd\[hidden\] \{ display: none; \}/);
});
