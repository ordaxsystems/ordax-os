import test from "node:test";
import assert from "node:assert/strict";

// DOM mínimo e honesto: só a superfície que terminal-controls.mjs e
// terminal-tabs.mjs usam de verdade (createElement, append, dataset,
// atributos, eventos com bolha, foco). dataset vira Proxy que emite a
// mutação correspondente (data-*), como o DOM real faz para
// MutationObserver com attributeFilter.

const observers = new Set();

class FakeMutationObserver {
  constructor(callback) {
    this.callback = callback;
    this.targets = new Map();
  }

  observe(target, options) {
    this.targets.set(target, options ?? {});
    observers.add(this);
  }

  disconnect() {
    this.targets.clear();
    observers.delete(this);
  }
}

function kebab(name) {
  return String(name).replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`);
}

function notifyMutation(target, attributeName) {
  for (const observer of [...observers]) {
    const options = observer.targets.get(target);
    if (!options) continue;
    if (options.attributeFilter && !options.attributeFilter.includes(attributeName)) continue;
    observer.callback([{ type: "attributes", attributeName, target }], observer);
  }
}

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = String(tagName).toUpperCase();
    this.ownerDocument = ownerDocument ?? null;
    this.children = [];
    this.parentNode = null;
    this.className = "";
    this.hidden = false;
    this.tabIndex = -1;
    this.value = "";
    this.type = "";
    this.readOnly = false;
    this.selectionStart = 0;
    this.selectionEnd = 0;
    this.scrollTop = 0;
    this.title = "";
    this._text = "";
    this._attributes = new Map();
    this._listeners = new Map();
    this.style = {
      _props: {},
      setProperty(name, value) { this._props[name] = String(value); },
    };
    const element = this;
    this.dataset = new Proxy({}, {
      set(target, prop, value) {
        target[prop] = String(value);
        notifyMutation(element, `data-${kebab(prop)}`);
        return true;
      },
      deleteProperty(target, prop) {
        delete target[prop];
        notifyMutation(element, `data-${kebab(prop)}`);
        return true;
      },
    });
  }

  get scrollHeight() { return 1000; }

  get textContent() {
    return this._text + this.children.map((child) => child.textContent).join("");
  }

  set textContent(value) {
    this._text = String(value ?? "");
    for (const child of this.children) child.parentNode = null;
    this.children = [];
  }

  setAttribute(name, value) {
    this._attributes.set(name, String(value));
    notifyMutation(this, name);
  }

  getAttribute(name) {
    return this._attributes.has(name) ? this._attributes.get(name) : null;
  }

  removeAttribute(name) {
    this._attributes.delete(name);
    notifyMutation(this, name);
  }

  append(...nodes) {
    for (const node of nodes) {
      if (node.parentNode) node.parentNode.removeChild(node);
      node.parentNode = this;
      this.children.push(node);
    }
  }

  appendChild(node) {
    this.append(node);
    return node;
  }

  removeChild(node) {
    const index = this.children.indexOf(node);
    if (index >= 0) this.children.splice(index, 1);
    if (node.parentNode === this) node.parentNode = null;
    return node;
  }

  remove() {
    if (this.parentNode) this.parentNode.removeChild(this);
  }

  addEventListener(name, handler) {
    const list = this._listeners.get(name) ?? [];
    list.push(handler);
    this._listeners.set(name, list);
  }

  removeEventListener(name, handler) {
    const list = this._listeners.get(name) ?? [];
    this._listeners.set(name, list.filter((item) => item !== handler));
  }

  dispatch(name, event = {}) {
    const evt = {
      target: this,
      preventDefault() {},
      stopPropagation() {},
      ...event,
    };
    let current = this;
    while (current) {
      for (const handler of [...(current._listeners.get(name) ?? [])]) {
        handler(evt);
      }
      current = current.parentNode;
    }
    return evt;
  }

  click() {
    this.dispatch("click");
  }

  focus() {
    if (this.ownerDocument) this.ownerDocument.activeElement = this;
  }

  select() {}

  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }
}

function makeDocument() {
  const documentObject = {
    activeElement: null,
    createElement(tag) {
      return new FakeElement(tag, documentObject);
    },
  };
  documentObject.body = new FakeElement("body", documentObject);
  documentObject.documentElement = new FakeElement("html", documentObject);
  return documentObject;
}

function makeStorage() {
  const map = new Map();
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => { map.set(key, String(value)); },
    removeItem: (key) => { map.delete(key); },
  };
}

const translate = (id, params) => {
  let text = id;
  for (const [key, value] of Object.entries(params ?? {})) {
    text = text.replace(`{${key}}`, String(value));
  }
  return text;
};

const tick = async (rounds = 6) => {
  for (let index = 0; index < rounds; index += 1) {
    await new Promise((resolve) => { setTimeout(resolve, 0); });
  }
};

function findAll(element, predicate, found = []) {
  if (predicate(element)) found.push(element);
  for (const child of element.children) findAll(child, predicate, found);
  return found;
}

const panelOf = (tabs, index) => tabs.element.children
  .find((child) => child.className === "ordax-terminal-panels").children[index];
const inputOf = (panel) => findAll(panel, (el) => el.dataset.terminalInput === "true")[0];
const outputOf = (panel) => findAll(panel, (el) => el.dataset.terminalOutput === "true")[0];
const tabButtonOf = (tabs, id) => findAll(
  tabs.element, (el) => el.dataset.terminalTab === id)[0];

async function runInPanel(panel, command) {
  const input = inputOf(panel);
  input.value = command;
  input.dispatch("keydown", { key: "Enter" });
  await tick();
}

globalThis.MutationObserver = FakeMutationObserver;
const { mountTerminalTabs } = await import("./terminal-tabs.mjs");

function makeFactory({ deferred = new Set() } = {}) {
  const calls = [];
  const factory = (sessionId) => {
    const port = {
      sessionId,
      async run(command, commandId) {
        calls.push({ sessionId, kind: "run", command, commandId });
        if (deferred.has(sessionId)) {
          await new Promise((resolve) => { port.release = resolve; });
        }
        return {
          stdout: `${sessionId} executou ${command}`,
          stderr: "",
          exitCode: 0,
          cwd: `/srv/${sessionId}`,
        };
      },
      async cancel(commandId) {
        calls.push({ sessionId, kind: "cancel", commandId });
        return { interrupted: true };
      },
      async cwd() { return { cwd: `/srv/${sessionId}` }; },
      async list() { return { entries: [] }; },
      async close() {
        calls.push({ sessionId, kind: "close" });
        return { ok: true };
      },
    };
    factory.ports.set(sessionId, port);
    return port;
  };
  factory.calls = calls;
  factory.ports = new Map();
  return factory;
}

function mount(options = {}) {
  const documentObject = makeDocument();
  const root = new FakeElement("div", documentObject);
  const tabs = mountTerminalTabs(root, {
    documentObject,
    translate,
    historyStorage: makeStorage(),
    fontStorage: makeStorage(),
    copyText: async () => true,
    saveText: async () => true,
    ...options,
  });
  return { tabs, root, documentObject };
}

test("monta com uma aba ativa e a fábrica chamada uma vez", async () => {
  const factory = makeFactory();
  const { tabs } = mount({ portFactory: factory });
  assert.equal(tabs.tabs().length, 1);
  assert.equal(tabs.activeTab(), "tab-1");
  assert.deepEqual([...factory.ports.keys()], ["tab-1"]);
  await tick();
  assert.equal(tabs.tabs()[0].cwd, "/srv/tab-1");
});

test("abrir aba cria sessão separada, mostra só ela e foca o campo dela", async () => {
  const factory = makeFactory();
  const { tabs, documentObject } = mount({ portFactory: factory });
  const second = tabs.openTab();
  assert.equal(second, "tab-2");
  assert.equal(tabs.tabs().length, 2);
  assert.equal(panelOf(tabs, 0).hidden, true);
  assert.equal(panelOf(tabs, 1).hidden, false);
  assert.equal(documentObject.activeElement, inputOf(panelOf(tabs, 1)));
  await tick();
});

test("saídas de abas diferentes não se misturam", async () => {
  const factory = makeFactory();
  const { tabs } = mount({ portFactory: factory });
  tabs.openTab();
  await runInPanel(panelOf(tabs, 1), "ls");
  assert.match(outputOf(panelOf(tabs, 1)).textContent, /tab-2 executou ls/);
  assert.equal(outputOf(panelOf(tabs, 0)).textContent, "");
  tabs.activateTab("tab-1");
  await runInPanel(panelOf(tabs, 0), "pwd");
  assert.match(outputOf(panelOf(tabs, 0)).textContent, /tab-1 executou pwd/);
  assert.doesNotMatch(outputOf(panelOf(tabs, 0)).textContent, /tab-2/);
  assert.doesNotMatch(outputOf(panelOf(tabs, 1)).textContent, /tab-1/);
  const runs = factory.calls.filter((call) => call.kind === "run");
  assert.deepEqual(runs.map((call) => call.sessionId), ["tab-2", "tab-1"]);
});

test("comando rodando numa aba não bloqueia a outra", async () => {
  const factory = makeFactory({ deferred: new Set(["tab-1"]) });
  const { tabs } = mount({ portFactory: factory });
  tabs.openTab();
  tabs.activateTab("tab-1");
  const input = inputOf(panelOf(tabs, 0));
  input.value = "sleep 30";
  input.dispatch("keydown", { key: "Enter" });
  await tick(2);
  // A aba 1 está rodando: o ponto dela acende (data-running via mutação).
  assert.equal(tabButtonOf(tabs, "tab-1").dataset.running, "true");
  tabs.activateTab("tab-2");
  await runInPanel(panelOf(tabs, 1), "ls");
  assert.match(outputOf(panelOf(tabs, 1)).textContent, /tab-2 executou ls/);
  factory.ports.get("tab-1").release();
  await tick();
  assert.match(outputOf(panelOf(tabs, 0)).textContent, /tab-1 executou sleep 30/);
  assert.equal(tabButtonOf(tabs, "tab-1").dataset.running, "false");
});

test("fechar aba avisa o host, destrói o painel e a última renasce", async () => {
  const factory = makeFactory();
  const { tabs } = mount({ portFactory: factory });
  tabs.openTab();
  assert.equal(tabs.closeTab("tab-2"), true);
  await tick();
  assert.deepEqual(
    factory.calls.filter((call) => call.kind === "close").map((call) => call.sessionId),
    ["tab-2"]);
  assert.equal(tabs.tabs().length, 1);
  assert.equal(tabs.closeTab("tab-1"), true);
  await tick();
  // Fechar a última cria uma sessão nova, vazia, com id novo.
  assert.equal(tabs.tabs().length, 1);
  assert.equal(tabs.activeTab(), "tab-3");
});

test("teto de abas é respeitado", async () => {
  const factory = makeFactory();
  const { tabs } = mount({ portFactory: factory, maxTabs: 2 });
  assert.equal(tabs.openTab(), "tab-2");
  assert.equal(tabs.openTab(), null);
  assert.equal(tabs.tabs().length, 2);
  await tick();
});

test("sem portFactory, as abas dividem a mesma porta", async () => {
  const calls = [];
  const port = {
    async run(command) {
      calls.push(command);
      return { stdout: `compartilhado ${command}`, stderr: "", exitCode: 0, cwd: "/srv" };
    },
    async cwd() { return { cwd: "/srv" }; },
    async list() { return { entries: [] }; },
  };
  const { tabs } = mount({ port });
  tabs.openTab();
  await runInPanel(panelOf(tabs, 1), "ls");
  await runInPanel(panelOf(tabs, 0), "pwd");
  assert.deepEqual(calls, ["ls", "pwd"]);
  assert.match(outputOf(panelOf(tabs, 1)).textContent, /compartilhado ls/);
  assert.match(outputOf(panelOf(tabs, 0)).textContent, /compartilhado pwd/);
});
