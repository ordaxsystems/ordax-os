import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const source = await readFile(
  resolve(ROOT, "system/surface/ui/memory-review-controls.mjs"),
  "utf8",
);

for (const marker of [
  'MEMORY_REVIEW_CONTROLS_SCHEMA = "ordax.memory-review-controls/1"',
  'dataset.memoryReviewSearch',
  'dataset.memoryReviewOwner',
  'dataset.memoryReviewNew',
  'dataset.memoryReviewCreate',
  'dataset.memoryReviewSave',
  'dataset.memoryReviewRemove',
  'dataset.memoryReviewPage',
  'dataset.memoryReviewExport',
  'dataset.memoryReviewClear',
  'dataset.memoryReviewClearConfirm',
  'dataset.memoryReviewClearCancel',
  'article.dataset.sensitivity = item.sensitivity',
  '${item.kind} · ${item.scope} · ${item.sensitivity} · ${item.provenance}',
  'viewModel.setQuery(target.value)',
  'viewModel.selectOwner({',
  'viewModel.create(textarea.value)',
  'viewModel.previousPage()',
  'viewModel.exportSnapshot()',
  'ordax-memory-export.json',
  'createObjectURL',
  'revokeObjectURL',
  'viewModel.nextPage()',
  'viewModel.update(id, { content: textarea.value })',
  'viewModel.remove(id)',
  'viewModel.clearAll()',
  'viewModel.subscribe(render)',
  'unsubscribe()',
]) {
  assert.equal(
    source.includes(marker),
    true,
    `missing memory-review control marker: ${marker}`,
  );
}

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

// G5 regression: the sole caller (account overview renderMemory) must pass
// every copy key requireCopy demands. Omitting removePrompt/removeConfirm/
// removeCancel made mountMemoryReviewControls throw before paint appended
// the view, leaving the Memory section blank whenever a review existed.
const callerSource = await readFile(
  resolve(ROOT, "system/surface/ui/account-overview-controls.mjs"),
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
const { mountMemoryReviewControls } = await import(
  "../system/surface/ui/memory-review-controls.mjs"
);

class FakeElement {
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
  createElement(tagName) { return new FakeElement(documentObject, tagName); },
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
