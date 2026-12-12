import assert from "node:assert/strict";
import test from "node:test";

import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { POWER_ACTIONS_SCHEMA } from "../system/contracts/power-actions.mjs";
import { mountPowerControls } from "../system/surface/ui/power-controls.mjs";

// Minimal DOM with real capture/bubble order: the defects below live in
// listener phase and focus ownership, which source-text assertions cannot see.
class FakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.attributes = new Map();
    this.listeners = new Map();
    this.parentNode = null;
    this.className = "";
    this.textContent = "";
    this.hidden = false;
    this.disabled = false;
    this.type = "";
  }

  append(...elements) {
    for (const element of elements) {
      element.parentNode = this;
      this.children.push(element);
    }
  }

  replaceChildren(...elements) {
    for (const child of this.children) child.parentNode = null;
    this.children = [];
    this.append(...elements);
  }

  remove() {
    if (!this.parentNode) return;
    this.parentNode.children = this.parentNode.children.filter((child) => child !== this);
    this.parentNode = null;
  }

  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }

  matches(selector) {
    const data = selector.match(/^\[data-([a-z-]+)(?:="([^"]*)")?\]$/);
    if (data) {
      const key = data[1].replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      return key in this.dataset && (data[2] === undefined || this.dataset[key] === data[2]);
    }
    if (selector.startsWith(".")) return this.className.split(/\s+/).includes(selector.slice(1));
    return this.tagName === selector.toUpperCase();
  }

  closest(selector) {
    let node = this;
    while (node) {
      if (node.matches?.(selector)) return node;
      node = node.parentNode;
    }
    return null;
  }

  contains(node) {
    let current = node;
    while (current) {
      if (current === this) return true;
      current = current.parentNode;
    }
    return false;
  }

  querySelectorAll(selector) {
    const found = [];
    const walk = (node) => {
      for (const child of node.children) {
        if (child.matches(selector)) found.push(child);
        walk(child);
      }
    };
    walk(this);
    return found;
  }

  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }

  addEventListener(type, listener, capture = false) {
    const entries = this.listeners.get(type) ?? [];
    entries.push({ listener, capture: capture === true || capture?.capture === true });
    this.listeners.set(type, entries);
  }

  removeEventListener(type, listener, capture = false) {
    const wanted = capture === true || capture?.capture === true;
    const entries = (this.listeners.get(type) ?? [])
      .filter((entry) => entry.listener !== listener || entry.capture !== wanted);
    this.listeners.set(type, entries);
  }

  focus() {
    if (this.disabled || this.hidden) return;
    this.ownerDocument.activeElement = this;
  }

  dispatchEvent(event) {
    event.target ??= this;
    const path = [];
    let node = event.target;
    while (node) { path.push(node); node = node.parentNode; }
    const fire = (current, capture) => {
      for (const entry of current.listeners.get(event.type) ?? []) {
        if (entry.capture === capture) entry.listener(event);
        if (event.immediatePropagationStopped) return;
      }
    };
    for (const current of [...path].reverse().slice(0, -1)) {
      fire(current, true);
      if (event.propagationStopped) return true;
    }
    fire(event.target, false);
    if (event.propagationStopped) return true;
    for (const current of path.slice(1)) {
      fire(current, false);
      if (event.propagationStopped) return true;
    }
    return true;
  }
}

function makeEvent(type, init = {}) {
  return {
    type,
    ...init,
    defaultPrevented: false,
    propagationStopped: false,
    immediatePropagationStopped: false,
    preventDefault() { this.defaultPrevented = true; },
    stopPropagation() { this.propagationStopped = true; },
    stopImmediatePropagation() {
      this.propagationStopped = true;
      this.immediatePropagationStopped = true;
    },
  };
}

function mount() {
  const documentObject = {
    activeElement: null,
    createElement(tagName) { return new FakeElement(documentObject, tagName); },
  };
  const root = documentObject.createElement("div");
  const shell = documentObject.createElement("div");
  shell.dataset.ordaxShell = "";
  const slot = documentObject.createElement("div");
  slot.dataset.powerSlot = "";
  const outside = documentObject.createElement("button");
  outside.type = "button";
  root.append(shell, slot, outside);
  documentObject.activeElement = root;

  const executed = [];
  const powerActions = {
    schema: POWER_ACTIONS_SCHEMA,
    getSnapshot: () => ({ supportedActions: ["restart", "shutdown"] }),
    subscribe: () => () => {},
    execute: async (action) => { executed.push(action); },
  };
  const profile = createLocaleProfile("pt-BR");
  const lifecycle = {
    schema: "ordax.surface-render-lifecycle/5",
    subscribeRender: () => () => {},
    getAppTarget: () => null,
    setAppTarget: () => {},
    localization: {
      schema: "ordax.localization/2",
      getLocale: () => "pt-BR",
      getProfile: () => profile,
      translate: (id) => id,
      subscribe: () => () => {},
    },
  };
  const previousElement = globalThis.Element;
  globalThis.Element = FakeElement;
  let controls;
  try {
    controls = mountPowerControls(root, powerActions, lifecycle);
  } finally {
    globalThis.Element = previousElement;
  }
  const toggle = root.querySelector("[data-power-toggle]");
  const overlay = root.querySelector("[data-power-menu]");
  const click = (target) => target.dispatchEvent(makeEvent("click"));
  const openMenu = () => {
    click(toggle);
    assert.equal(overlay.hidden, false, "power menu opens");
  };
  const actionButton = (action) => root.querySelector(`[data-power-action="${action}"]`);
  return { documentObject, root, outside, toggle, overlay, controls, executed, click, openMenu, actionButton };
}

test("closing the power panel returns focus to its toggle instead of losing it", () => {
  const { documentObject, outside, toggle, overlay, controls, click, openMenu, actionButton } = mount();
  openMenu();
  actionButton("shutdown").focus();
  assert.equal(documentObject.activeElement.dataset.powerAction, "shutdown");
  // Toggle-close while focus sits inside the panel: hiding the overlay must
  // not strand keyboard focus on a hidden button / drop it to <body>.
  click(toggle);
  assert.equal(overlay.hidden, true);
  assert.equal(documentObject.activeElement, toggle);

  // Outside click on a non-focusable area likewise keeps focus usable.
  openMenu();
  actionButton("restart").focus();
  click(outside.parentNode);
  assert.equal(overlay.hidden, true);
  assert.equal(documentObject.activeElement, toggle);
  controls.destroy();
});

test("Escape closes only the top layer: power claims it, other layers keep theirs", () => {
  const { documentObject, root, outside, toggle, overlay, controls, openMenu, actionButton } = mount();
  // A bubble-phase layer beneath (launcher/navigation) listening on root,
  // registered before power in the real composition.
  let beneathClosed = 0;
  root.addEventListener("keydown", (event) => {
    if (event.key === "Escape") beneathClosed += 1;
  });

  openMenu();
  const button = actionButton("shutdown");
  button.focus();
  button.dispatchEvent(makeEvent("keydown", { key: "Escape" }));
  assert.equal(overlay.hidden, true, "power menu closed");
  assert.equal(beneathClosed, 0, "same Escape must not also close the layer beneath");
  assert.equal(documentObject.activeElement, toggle);

  // Focus in another (top) layer: Escape belongs to that layer, power stays.
  openMenu();
  outside.focus();
  outside.dispatchEvent(makeEvent("keydown", { key: "Escape" }));
  assert.equal(beneathClosed, 1, "top layer received its Escape");
  assert.equal(overlay.hidden, false, "power menu beneath must not close too");
  controls.destroy();
});

test("outside click does not dismiss an armed destructive power confirmation", () => {
  const { root, overlay, controls, executed, click, openMenu, actionButton } = mount();
  openMenu();
  click(actionButton("shutdown")); // first click arms confirmation
  assert.match(actionButton("shutdown").children[1].children[0].textContent, /confirm/);
  click(root); // outside click
  assert.equal(overlay.hidden, false, "armed confirmation stays visible");
  assert.match(
    actionButton("shutdown").children[1].children[0].textContent,
    /confirm/,
    "confirmation is not silently disarmed by an outside click",
  );
  assert.deepEqual(executed, [], "nothing executed");
  // Explicit dismissal still works: Escape closes and disarms.
  actionButton("shutdown").focus();
  actionButton("shutdown").dispatchEvent(makeEvent("keydown", { key: "Escape" }));
  assert.equal(overlay.hidden, true);
  controls.destroy();
});
