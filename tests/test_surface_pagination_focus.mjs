import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { createMemoryRuntime } from "../system/services/memory/runtime.mjs";
import { createMemoryReviewSession } from "../system/services/memory/review-session.mjs";
import { createMemoryReviewViewModel } from "../system/services/memory/review-view-model.mjs";
import { mountMemoryReviewControls } from "../system/surface/ui/memory-review-controls.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(resolve(root, path), "utf8");

class FakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName;
    this.children = [];
    this.dataset = {};
    this.style = {};
    this.listeners = new Map();
    this.attributes = new Map();
    this.parentNode = null;
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.textContent = "";
    this.className = "";
    this.selectionStart = null;
    this.selectionEnd = null;
  }

  append(...elements) {
    for (const element of elements) {
      element.parentNode = this;
      this.children.push(element);
    }
  }
  replaceChildren(...elements) {
    // Browsers drop focus to <body> when the focused node is removed.
    const active = this.ownerDocument.activeElement;
    if (active && active !== this && this.contains(active)) {
      this.ownerDocument.activeElement = this.ownerDocument.body;
    }
    for (const child of this.children) child.parentNode = null;
    this.children = [];
    this.append(...elements);
  }
  contains(element) {
    for (let node = element; node; node = node.parentNode) {
      if (node === this) return true;
    }
    return false;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }
  querySelectorAll(selector) {
    const tags = selector.split(",").map((part) => part.trim());
    const matches = [];
    const walk = (node) => {
      for (const child of node.children) {
        if (tags.includes(child.tagName)) matches.push(child);
        walk(child);
      }
    };
    walk(this);
    return matches;
  }
  setAttribute(name, value) { this.attributes.set(name, value); }
  addEventListener(name, listener) { this.listeners.set(name, listener); }
  removeEventListener(name, listener) {
    if (this.listeners.get(name) === listener) this.listeners.delete(name);
  }
  focus() { this.ownerDocument.activeElement = this; }
  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }
}

function mountMemory() {
  const documentObject = {
    activeElement: null,
    body: null,
    createElement(tagName) { return new FakeElement(documentObject, tagName); },
  };
  documentObject.body = documentObject.createElement("body");
  documentObject.activeElement = documentObject.body;
  const memory = createMemoryRuntime();
  for (let index = 0; index < 12; index += 1) {
    memory.remember({
      id: `mem-${String(index).padStart(2, "0")}`,
      ownerKind: "device",
      ownerId: null,
      scope: "device",
      kind: "fact",
      sensitivity: "private",
      content: `conteudo ${index}`,
      provenance: "test",
      sourceTimestamp: `2026-09-24T12:${String(index).padStart(2, "0")}:00Z`,
      spaceId: null,
      projectId: null,
    });
  }
  const session = createMemoryReviewSession({ memoryPort: memory });
  const view = createMemoryReviewViewModel(session, { pageSize: 5 });
  const copy = Object.fromEntries([
    "title", "description", "searchPlaceholder", "ownerGroup", "deviceOwner", "accountOwner",
    "empty", "addPlaceholder", "add", "save", "remove", "removePrompt",
    "removeConfirm", "removeCancel", "previous", "next", "saving", "saved",
    "saveError", "contentLabel", "export", "exported", "exportError",
    "clearAll", "clearAllPrompt", "clearAllConfirm", "clearAllCancel",
  ].map((key) => [key, key]));
  const container = documentObject.createElement("div");
  documentObject.body.append(container);
  const controls = mountMemoryReviewControls(container, view, copy);
  const pageButton = (which) => container.querySelectorAll("button")
    .find((entry) => entry.dataset.memoryReviewPage === which);
  return { documentObject, container, view, session, controls, pageButton };
}

test("memory pagination keeps keyboard focus on the page control used", () => {
  const { documentObject, view, session, controls, pageButton } = mountMemory();

  pageButton("next").focus();
  view.nextPage();
  assert.equal(view.getSnapshot().offset, 5);
  assert.equal(documentObject.activeElement.dataset.memoryReviewPage, "next");

  // Reaching the last page disables "next"; focus lands on "previous".
  pageButton("next").focus();
  view.nextPage();
  assert.equal(view.getSnapshot().offset, 10);
  assert.equal(pageButton("next").disabled, true);
  assert.equal(documentObject.activeElement.dataset.memoryReviewPage, "previous");

  view.previousPage();
  assert.equal(view.getSnapshot().offset, 5);
  assert.equal(documentObject.activeElement.dataset.memoryReviewPage, "previous");

  // Reaching the first page disables "previous"; focus lands on "next".
  view.previousPage();
  assert.equal(view.getSnapshot().offset, 0);
  assert.equal(pageButton("previous").disabled, true);
  assert.equal(documentObject.activeElement.dataset.memoryReviewPage, "next");

  controls.dispose();
  view.dispose();
  session.dispose();
});

test("memory search keeps focus and caret across the re-render it triggers", () => {
  const { documentObject, container, view, session, controls } = mountMemory();
  const search = container.querySelectorAll("input")
    .find((entry) => entry.dataset.memoryReviewSearch !== undefined);
  search.focus();
  search.value = "conteudo 1";
  search.setSelectionRange(3, 3);
  view.setQuery("conteudo 1");
  const active = documentObject.activeElement;
  assert.equal(active.dataset.memoryReviewSearch, "");
  assert.equal(active.selectionStart, 3);
  assert.equal(active.selectionEnd, 3);
  controls.dispose();
  view.dispose();
  session.dispose();
});

test("open Space switcher preserves list scroll and members load-more keeps focus", () => {
  const switcher = read("system/surface/ui/space-switcher-controls.mjs");
  assert.match(switcher, /previousListScroll/);
  assert.match(switcher, /list\.scrollTop = previousListScroll/);

  const members = read(
    "system/surface/workspace/components/central/space-members-panel.tsx",
  );
  // Disabling the focused load-more button would drop focus to <body>;
  // the in-flight dedupe in readPage is the repeat-click guard instead.
  assert.doesNotMatch(members, /disabled=\{loadingMore/);
  assert.match(members, /pending\.cursor === cursor && pending\.append === append/);
});
