import assert from "node:assert/strict";
import test from "node:test";
import { mountAskControls } from "../system/surface/ui/ask-controls.mjs";

const COPY = { label: "l", placeholder: "p", shortcut: "s", working: "w", done: "d", failed: "f" };

function desktop() {
  const steps = [];
  const made = [];
  const node = (tag) => Object.assign(new EventTarget(), {
    tag, append() {}, before() {}, remove() {}, setAttribute() {}, replaceChildren() {},
    focus() { steps.push(`focus ${tag}`); }, select() { steps.push(`select ${tag}`); }, click() { steps.push(`click ${tag}`); },
  });
  const documentObject = Object.assign(new EventTarget(), {
    defaultView: new EventTarget(),
    createElement: (tag) => { made.push(node(tag)); return made.at(-1); },
  });
  const root = {
    ownerDocument: documentObject, inert: false,
    closest() { return this.inert ? this : null; },
    querySelector: (selector) => node(selector.includes("show-desktop") ? "home" : "launcher"),
  };
  const press = (action) => documentObject.defaultView.dispatchEvent(
    new CustomEvent("ordax-browser-host", { detail: { type: "shortcut", action } }));
  return { root, steps, press };
}

test("the shortcut goes home and leaves the field ready to type", () => {
  const { root, steps, press } = desktop();
  const controls = mountAskControls(root, async () => null, { copy: COPY });
  press("focus-address");
  assert.deepEqual(steps, []);
  press("focus-ask");
  assert.deepEqual(steps, ["click home", "focus input", "select input"]);
  controls.destroy();
  press("focus-ask");
  assert.equal(steps.length, 3);
});

test("a locked or unfinished desktop ignores it", () => {
  const { root, steps, press } = desktop();
  mountAskControls(root, async () => null, { copy: COPY });
  root.inert = true;
  press("focus-ask");
  assert.deepEqual(steps, []);
});
