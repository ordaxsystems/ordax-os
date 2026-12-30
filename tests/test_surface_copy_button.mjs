import assert from "node:assert/strict";
import { SYSTEM_SOURCE_MESSAGES } from "../system/services/i18n/catalog/system.mjs";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";

import { DIAGNOSTIC_COPY_SCHEMA } from "../system/contracts/diagnostic-copy.mjs";
import { DIAGNOSTIC_EXPORT_SCHEMA } from "../system/contracts/diagnostic-export.mjs";
import { LOCALIZATION_SCHEMA } from "../system/contracts/localization.mjs";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";
import { SURFACE_HOST_SCHEMA } from "../system/contracts/surface-host.mjs";
import { SURFACE_RENDER_LIFECYCLE_SCHEMA } from "../system/contracts/surface-render-lifecycle.mjs";
import { SYSTEM_METRICS_SCHEMA } from "../system/contracts/system-metrics.mjs";
import { UPDATE_STATUS_SCHEMA } from "../system/contracts/update-status.mjs";
import { createDiagnosticReviewController } from "../system/services/diagnostics/controller.mjs";
import { SYSTEM_DIAGNOSTICS_SOURCE_MESSAGES } from "../system/services/i18n/catalog/system-diagnostics.mjs";
import { mountSystemDiagnosticsReview } from "../system/surface/ui/system-diagnostics-review.mjs";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

// Minimal DOM double: enough for the real diagnostics owner to mount, repaint
// and move focus, without a browser. Focus drops to <body> when the focused
// node is removed, exactly like a real document.
class FakeElement {
  constructor(tag, ownerDocument) {
    this.tagName = tag.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.parent = null;
    this.dataset = {};
    this.attributes = {};
    this.listeners = {};
    this.className = "";
    this.type = "";
    this.disabled = false;
    this.ownText = "";
  }
  get textContent() {
    return this.ownText + this.children.map((child) => child.textContent).join("");
  }
  set textContent(value) {
    this.ownText = String(value ?? "");
    for (const child of this.children) child.parent = null;
    this.children = [];
  }
  get classList() {
    return { add: (name) => { this.className = `${this.className ?? ""} ${name}`.trim(); } };
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  addEventListener(name, fn) { (this.listeners[name] ??= []).push(fn); }
  removeEventListener(name, fn) {
    this.listeners[name] = (this.listeners[name] ?? []).filter((item) => item !== fn);
  }
  append(...nodes) {
    for (const node of nodes) {
      node.parent?.replaceChildren(...node.parent.children.filter((item) => item !== node));
      node.parent = this;
      this.children.push(node);
    }
  }
  replaceChildren(...nodes) {
    for (const child of this.children) {
      child.parent = null;
      if (this.ownerDocument.activeElement === child
        || child.contains(this.ownerDocument.activeElement)) {
        this.ownerDocument.activeElement = this.ownerDocument.body;
      }
    }
    this.children = [];
    this.append(...nodes);
  }
  contains(node) {
    return node === this || this.children.some((child) => child.contains(node));
  }
  closest(selector) {
    let node = this;
    while (node) {
      if (selector === "button" && node.tagName === "BUTTON") return node;
      node = node.parent;
    }
    return null;
  }
  querySelector(selector) {
    const match = /^\[data-([a-z-]+)\]$/.exec(selector);
    assert.ok(match, `unsupported selector ${selector}`);
    const key = match[1].replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
    const walk = (node) => {
      if (node.dataset[key] !== undefined) return node;
      for (const child of node.children) {
        const found = walk(child);
        if (found) return found;
      }
      return null;
    };
    return walk(this);
  }
  focus() {
    this.ownerDocument.activeElement = this;
    this.ownerDocument.dispatch("focusin", { target: this });
  }
}

function fakeDocument() {
  const listeners = {};
  const document = {
    listeners,
    activeElement: null,
    body: null,
    createElement(tag) { return new FakeElement(tag, document); },
    createElementNS(_space, tag) { return new FakeElement(tag, document); },
    addEventListener(name, fn) { (listeners[name] ??= []).push(fn); },
    removeEventListener(name, fn) {
      listeners[name] = (listeners[name] ?? []).filter((item) => item !== fn);
    },
    dispatch(name, event) { for (const fn of listeners[name] ?? []) fn(event); },
  };
  document.body = new FakeElement("body", document);
  document.activeElement = document.body;
  return document;
}

function localization() {
  return Object.freeze({
    schema: LOCALIZATION_SCHEMA,
    getLocale: () => "pt-BR",
    getProfile: () => createLocaleProfile("pt-BR"),
    translate(id, values = {}) {
      const message = SYSTEM_DIAGNOSTICS_SOURCE_MESSAGES[id] ?? SYSTEM_SOURCE_MESSAGES[id];
      if (typeof message !== "string") throw new TypeError(`unknown ${id}`);
      return message.replace(/\{(\w+)\}/g, (match, key) => values[key] ?? match);
    },
    subscribe: () => () => {},
  });
}

async function mountedCopy() {
  const document = fakeDocument();
  const container = document.createElement("div");
  document.body.append(container);
  let resolveCopy;
  const controller = createDiagnosticReviewController({
    host: Object.freeze({
      schema: SURFACE_HOST_SCHEMA,
      getSnapshot: () => ({ connectivity: "online", capabilityIds: [] }),
      subscribe: () => () => {},
    }),
    updateStatus: Object.freeze({
      schema: UPDATE_STATUS_SCHEMA,
      getSnapshot: () => ({
        sourceSha: "0".repeat(40), status: "running", phase: "idle",
        applyMode: "none", checkedAt: "2026-09-18T22:44:30Z",
      }),
      subscribe: () => () => {},
    }),
    systemMetrics: Object.freeze({
      schema: SYSTEM_METRICS_SCHEMA,
      read: async () => ({
        uptimeSeconds: 1, memoryTotalBytes: 2, memoryAvailableBytes: 1,
        userStorageTotalBytes: 2, userStorageFreeBytes: 1,
      }),
    }),
    diagnosticCopy: Object.freeze({
      schema: DIAGNOSTIC_COPY_SCHEMA,
      copy: () => new Promise((resolve) => { resolveCopy = resolve; }),
    }),
    diagnosticExport: Object.freeze({
      schema: DIAGNOSTIC_EXPORT_SCHEMA,
      save: async () => ({ status: "saved" }),
    }),
    clock: () => "2026-09-18T22:45:00Z",
  });
  const lifecycle = {
    schema: SURFACE_RENDER_LIFECYCLE_SCHEMA,
    localization: localization(),
    subscribeRender: () => () => {},
    getAppTarget: () => null,
    setAppTarget: () => {},
  };
  const view = mountSystemDiagnosticsReview(container, controller, lifecycle);
  await controller.prepare();
  const copyButton = () => container.querySelector("[data-system-diagnostics-copy]");
  const status = () => {
    const walk = (node) => {
      if (node.getAttribute("role") === "status" || node.getAttribute("role") === "alert") return node;
      for (const child of node.children) {
        const found = walk(child);
        if (found) return found;
      }
      return null;
    };
    return walk(container);
  };
  const clickCopy = () => {
    for (const fn of container.listeners.click ?? []) fn({ target: copyButton() });
  };
  return {
    document, container, controller, view, copyButton, status, clickCopy,
    resolveCopy: (value) => resolveCopy(value),
  };
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

test("diagnostic copy returns focus to the copy button and announces in a persistent live region", async () => {
  const env = await mountedCopy();
  const statusBefore = env.status();
  assert.ok(statusBefore, "live region exists before any copy outcome");
  assert.equal(statusBefore.textContent, "");
  env.copyButton().focus();
  env.clickCopy();
  await tick();
  assert.equal(env.controller.getSnapshot().phase, "copying");
  assert.equal(env.copyButton().disabled, true);
  assert.equal(env.copyButton().getAttribute("aria-busy"), "true");
  assert.equal(env.status(), statusBefore, "same live node while copying");
  assert.match(env.status().textContent, /Copiando/);
  env.resolveCopy({ status: "copied" });
  await tick();
  assert.equal(env.copyButton().disabled, false);
  assert.equal(env.document.activeElement, env.copyButton(),
    "focus returns to the copy button after it re-enables");
  assert.equal(env.status(), statusBefore, "same live node after success");
  assert.match(env.status().textContent, /copiado/);
  env.view.dispose();
});

test("deliberately moving focus during copy cancels the focus return", async () => {
  const env = await mountedCopy();
  const other = env.document.createElement("button");
  env.document.body.append(other);
  env.copyButton().focus();
  env.clickCopy();
  await tick();
  other.focus();
  env.resolveCopy({ status: "copied" });
  await tick();
  assert.equal(env.document.activeElement, other);
  env.view.dispose();
});

test("diagnostic copy failure uses the attention tone in the same live region", async () => {
  const env = await mountedCopy();
  const statusBefore = env.status();
  env.copyButton().focus();
  env.clickCopy();
  await tick();
  env.resolveCopy({ status: "failed", code: "copy-failed" });
  await tick();
  assert.equal(env.status(), statusBefore);
  assert.equal(env.status().dataset.surfaceFeedbackTone, "attention");
  assert.match(env.status().textContent, /Não foi possível|falha|Falha/);
  assert.equal(env.document.activeElement, env.copyButton());
  env.view.dispose();
});

test("intelligence copy confirms on the button, guards double activation and drops stale results", () => {
  const source = read("system/surface/workspace/components/intelligence/surface.tsx");
  assert.match(source, /copyPhase === 'copying'\) return;/, "double activation is guarded");
  assert.match(source, /aria-disabled=\{copyPhase === 'copying'/,
    "copying never disables the focused button");
  assert.doesNotMatch(source, /(?<!aria-)disabled=\{copyPhase/);
  assert.match(source, /copyPhase === 'copied' \? <Check/, "success stays visible on the button");
  assert.match(source, /activeId\.current !== entry\.id\) return;/,
    "a result landing after moving on is not announced");
  assert.match(source, /toast\.success\(t\('web\.aura\.surface\.toast\.copied'\), \{ id: 'intelligence-copy-result' \}\)/,
    "toast is deduplicated by id");
});

test("copy owners inventory: only intelligence, diagnostic copy and the clipboard owner mount a copy action", () => {
  const owners = [];
  const walk = (dir) => {
    for (const name of readdirSync(join(root, dir))) {
      const rel = join(dir, name);
      if (statSync(join(root, rel)).isDirectory()) walk(rel);
      else if (/\.(mjs|js|tsx|ts)$/.test(name)) {
        const text = read(rel);
        if (/navigator\.clipboard|copyText\(|copyPreparedSummary|data-system-diagnostics-copy/.test(text)) {
          owners.push(rel);
        }
      }
    }
  };
  walk("system/surface");
  assert.deepEqual(owners.sort(), [
    "system/surface/ui/system-diagnostics-review.mjs",
    "system/surface/workspace/components/intelligence/surface.tsx",
    "system/surface/workspace/lib/clipboard.mjs",
  ]);
});
