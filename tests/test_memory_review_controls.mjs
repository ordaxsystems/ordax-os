import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

import {
  MEMORY_REVIEW_CONTROLS_SCHEMA,
  mountMemoryReviewControls,
} from "../system/surface/ui/memory-review-controls.mjs";
import { MEMORY_REVIEW_VIEW_SCHEMA } from "../system/services/memory/review-view-model.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");

// The controls must not grow a second persistence/network authority. This is
// a source-boundary check by nature; behavior is proven by mounting below
// (marker-only pinning let a dead runMutation pass — test-quality sweep).
test("memory review controls keep no private persistence or network authority", async () => {
  const source = await readFile(
    resolve(ROOT, "system/surface/ui/memory-review-controls.mjs"),
    "utf8",
  );
  for (const forbidden of [
    "localStorage",
    "fetch(",
    "OpenAI",
    "llama",
    "window.confirm",
    "CSS.escape",
  ]) {
    assert.equal(source.includes(forbidden), false, `unexpected authority marker: ${forbidden}`);
  }
});

class FakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName;
    this.children = [];
    this.dataset = {};
    this.listeners = new Map();
    this.attributes = new Map();
    this.parentNode = null;
    this.disabled = false;
    this.value = "";
    this.textContent = "";
    this.className = "";
    this.style = {};
    this.scrollHeight = 0;
    this.clientHeight = 0;
    this.offsetHeight = 0;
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
    this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
    this.parentNode = null;
  }
  setAttribute(name, value) { this.attributes.set(name, value); }
  addEventListener(name, listener) { this.listeners.set(name, listener); }
  removeEventListener(name, listener) {
    if (this.listeners.get(name) === listener) this.listeners.delete(name);
  }
  contains(element) {
    if (element === this) return true;
    return this.children.some((child) => child.contains(element));
  }
  closest(selector) {
    let node = this;
    while (node) {
      if (node.tagName === selector) return node;
      node = node.parentNode;
    }
    return null;
  }
  focus() { this.focused = true; }
  querySelectorAll(selector) {
    const match = selector.match(/^([a-z]+)(?:\[data-([a-z-]+)\])?$/);
    assert.ok(match, `unsupported selector in fake: ${selector}`);
    const [, tag, dataAttr] = match;
    const datasetKey = dataAttr
      ? dataAttr.replace(/-([a-z])/g, (_, c) => c.toUpperCase())
      : null;
    const found = [];
    const walk = (node) => {
      for (const child of node.children) {
        if (child.tagName === tag
          && (datasetKey === null || child.dataset[datasetKey] !== undefined)) {
          found.push(child);
        }
        walk(child);
      }
    };
    walk(this);
    return found;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

function createHarness() {
  const documentObject = {
    createElement(tagName) { return new FakeElement(documentObject, tagName); },
    defaultView: null,
  };
  const container = new FakeElement(documentObject, "section");
  const calls = [];
  const snapshot = {
    schema: MEMORY_REVIEW_VIEW_SCHEMA,
    query: "",
    owners: [{ key: "device", ownerKind: "device", ownerId: null }],
    selectedOwner: { key: "device", ownerKind: "device", ownerId: null },
    items: [{
      id: "mem-1",
      kind: "note",
      scope: "device",
      sensitivity: "normal",
      provenance: "manual",
      content: "lembrar disto",
    }],
    canPrevious: false,
    canNext: false,
    persistenceState: "idle",
  };
  const viewModel = {
    getSnapshot: () => snapshot,
    subscribe: () => () => {},
    setQuery: (value) => calls.push(["setQuery", value]),
    selectOwner: (owner) => calls.push(["selectOwner", owner]),
    create: async (content) => { calls.push(["create", content]); },
    nextPage: () => calls.push(["nextPage"]),
    previousPage: () => calls.push(["previousPage"]),
    exportSnapshot: () => ({}),
    update: async (id, patch) => { calls.push(["update", id, patch]); },
    remove: async (id) => { calls.push(["remove", id]); },
    clearAll: async () => { calls.push(["clearAll"]); },
  };
  const copy = Object.fromEntries([
    "title", "description", "searchPlaceholder", "ownerGroup", "deviceOwner", "accountOwner",
    "empty", "addPlaceholder", "add", "save", "remove", "removePrompt",
    "removeConfirm", "removeCancel", "previous", "next", "saving", "saved",
    "saveError", "contentLabel", "export", "exported", "exportError",
    "clearAll", "clearAllPrompt", "clearAllConfirm", "clearAllCancel",
  ].map((key) => [key, key]));
  const controls = mountMemoryReviewControls(container, viewModel, copy);
  const click = (button) => container.listeners.get("click")({ target: button });
  const buttonByDataset = (key, value) => container.querySelectorAll("button")
    .find((entry) => entry.dataset[key] === value);
  return { container, calls, controls, click, buttonByDataset };
}

// G5 regression: the sole caller (account overview renderMemory) must pass
// every copy key requireCopy demands. Omitting removePrompt/removeConfirm/
// removeCancel made mountMemoryReviewControls throw before paint appended
// the view, leaving the Memory section blank whenever a review existed.
const callerSource = await readFile(
  resolve(ROOT, "system/surface/ui/account-overview-controls.mjs"),
  "utf8",
);
const source = await readFile(
  resolve(ROOT, "system/surface/ui/memory-review-controls.mjs"),
  "utf8",
);
const requiredBlock = source.match(/function requireCopy\(copy\) \{\s*const required = \[([\s\S]*?)\];/);
assert.ok(requiredBlock, "requireCopy required list not found");
const requiredCopyKeys = [...requiredBlock[1].matchAll(/"([A-Za-z]+)"/g)].map((m) => m[1]);
assert.ok(requiredCopyKeys.includes("removePrompt"));
assert.ok(requiredCopyKeys.includes("removeConfirm"));
assert.ok(requiredCopyKeys.includes("removeCancel"));
const mountCall = callerSource.match(
  /mountMemoryReviewControls\(host, memoryReview, \{([\s\S]*?)\}\);/,
);
assert.ok(mountCall, "mountMemoryReviewControls call in account overview not found");
for (const key of requiredCopyKeys) {
  assert.equal(
    mountCall[1].includes(`${key}: t("account.memory.review.${key}")`),
    true,
    `account overview must pass memory review copy.${key} from the catalog`,
  );
}

// Behavioral check with a minimal DOM: mounting with the full required copy
// renders the item and the remove confirmation uses prompt/confirm/cancel.
class CallerFakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName;
    this.children = [];
    this.dataset = {};
    this.listeners = new Map();
    this.attributes = new Map();
    this.parentNode = null;
    this.className = "";
    this.disabled = false;
    this.value = "";
    this.textContent = "";
    this.style = {};
    this.scrollHeight = 0;
    this.offsetHeight = 0;
    this.clientHeight = 0;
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
  setAttribute(name, value) { this.attributes.set(name, value); }
  addEventListener(name, listener) { this.listeners.set(name, listener); }
  removeEventListener(name, listener) {
    if (this.listeners.get(name) === listener) this.listeners.delete(name);
  }
  focus() {}
  closest(selector) {
    let current = this;
    while (current) {
      if (matches(current, selector)) return current;
      current = current.parentNode;
    }
    return null;
  }
  contains(element) {
    let current = element;
    while (current) {
      if (current === this) return true;
      current = current.parentNode;
    }
    return false;
  }
  querySelectorAll(selector) {
    const found = [];
    const walk = (element) => {
      for (const child of element.children) {
        if (matches(child, selector)) found.push(child);
        walk(child);
      }
    };
    walk(this);
    return found;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

function matches(element, selector) {
  const attr = selector.match(/^([a-z]+)?\[data-([a-z-]+)\]$/);
  if (attr) {
    if (attr[1] && element.tagName !== attr[1]) return false;
    const key = attr[2].replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
    return element.dataset[key] !== undefined;
  }
  if (selector.startsWith(".")) {
    return element.className.split(" ").includes(selector.slice(1));
  }
  return element.tagName === selector;
}

const documentObject = {
  defaultView: null,
  createElement(tagName) { return new CallerFakeElement(documentObject, tagName); },
};
const container = documentObject.createElement("div");
const copy = Object.fromEntries(requiredCopyKeys.map((key) => [key, `copy:${key}`]));
const snapshot = {
  schema: "ordax.memory-review-view/1",
  owners: [{ key: "device", ownerKind: "device", ownerId: null }],
  selectedOwner: { key: "device", ownerKind: "device", ownerId: null },
  query: "",
  offset: 0,
  pageSize: 10,
  items: [{
    id: "mem-1",
    kind: "fact",
    scope: "device",
    sensitivity: "normal",
    provenance: "user",
    content: "Prefere café sem açúcar.",
  }],
  canPrevious: false,
  canNext: false,
  persistenceState: "idle",
  persistenceError: null,
};
const removed = [];
const controls = mountMemoryReviewControls(container, {
  getSnapshot: () => snapshot,
  subscribe: () => () => {},
  setQuery() {},
  selectOwner() {},
  create() {},
  nextPage() {},
  previousPage() {},
  exportSnapshot: () => ({}),
  update() {},
  remove(id) { removed.push(id); },
  clearAll() {},
}, copy);
const removeButton = container.querySelector("button[data-memory-review-remove]");
assert.ok(removeButton, "remove button must render for a review item");
container.listeners.get("click")({ target: removeButton });
assert.equal(
  container.querySelector(".ordax-memory-review-remove-prompt")?.textContent,
  "copy:removePrompt",
);
assert.equal(
  container.querySelector("button[data-memory-review-remove-confirm]")?.textContent,
  "copy:removeConfirm",
);
assert.equal(
  container.querySelector("button[data-memory-review-remove-cancel]")?.textContent,
  "copy:removeCancel",
);
controls.dispose();
assert.equal(container.children.length, 0);

console.log("MEMORY_REVIEW_CONTROLS=PASS");

const settle = () => new Promise((resolvePromise) => setImmediate(resolvePromise));

test("mounted controls invoke the view model for create, update, remove and clear", async () => {
  const { container, calls, controls, click, buttonByDataset } = createHarness();
  assert.equal(controls.schema, MEMORY_REVIEW_CONTROLS_SCHEMA);

  container.querySelector("textarea[data-memory-review-new]").value = "nova memória";
  click(buttonByDataset("memoryReviewCreate", ""));
  await settle();
  assert.deepEqual(calls, [["create", "nova memória"]]);

  container.querySelector("textarea[data-memory-review-content]").value = "editado";
  click(buttonByDataset("memoryReviewSave", "mem-1"));
  await settle();
  assert.deepEqual(calls[1], ["update", "mem-1", { content: "editado" }]);

  click(buttonByDataset("memoryReviewRemove", "mem-1"));
  click(buttonByDataset("memoryReviewRemoveConfirm", "mem-1"));
  await settle();
  assert.deepEqual(calls[2], ["remove", "mem-1"]);

  click(buttonByDataset("memoryReviewClear", ""));
  click(buttonByDataset("memoryReviewClearConfirm", ""));
  await settle();
  assert.deepEqual(calls[3], ["clearAll"]);

  controls.dispose();
  assert.equal(container.children.length, 0);
  assert.equal(container.listeners.size, 0);
});
