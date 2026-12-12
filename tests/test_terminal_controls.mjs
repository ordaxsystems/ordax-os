import assert from "node:assert/strict";
import test from "node:test";
import {
  TERMINAL_COMMON_COMMANDS,
  TERMINAL_HISTORY_STORAGE_KEY,
  loadTerminalHistory,
  mountTerminalControls,
  normalizeTerminalHistory,
  saveTerminalHistory,
} from "../system/surface/ui/terminal-controls.mjs";

class FakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.listeners = new Map();
    this.attributes = new Map();
    this.parentNode = null;
    this.hidden = false;
    this.disabled = false;
    this.readOnly = false;
    this.value = "";
    this.textContent = "";
    this.focusCalls = 0;
  }

  append(...elements) {
    for (const element of elements) {
      element.parentNode = this;
      this.children.push(element);
    }
  }
  removeChild(element) {
    const index = this.children.indexOf(element);
    if (index < 0) throw new Error("child not found");
    this.children.splice(index, 1);
    element.parentNode = null;
    return element;
  }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  addEventListener(name, listener) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(listener);
  }
  removeEventListener(name, listener) {
    const list = this.listeners.get(name) ?? [];
    this.listeners.set(name, list.filter((entry) => entry !== listener));
  }
  dispatch(name, event = {}) {
    const full = { target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...event };
    for (const listener of this.listeners.get(name) ?? []) listener(full);
    return full;
  }
  focus() { this.focusCalls += 1; }
}

function createDocument() {
  const documentObject = {
    createElement(tagName) { return new FakeElement(documentObject, tagName); },
  };
  return documentObject;
}

function findAll(root, predicate, found = []) {
  if (predicate(root)) found.push(root);
  for (const child of root.children) findAll(child, predicate, found);
  return found;
}
const find = (root, predicate) => findAll(root, predicate)[0] ?? null;
const settle = async () => { await Promise.resolve(); await new Promise((resolve) => setTimeout(resolve, 0)); };

function parts(mounted) {
  return {
    status: find(mounted.element, (el) => el.getAttribute("role") === "status"),
    output: find(mounted.element, (el) => el.dataset.terminalOutput === "true"),
    input: find(mounted.element, (el) => el.dataset.terminalInput === "true"),
    runButton: find(mounted.element, (el) => el.dataset.terminalRun === "true"),
    copyButton: find(mounted.element, (el) => el.dataset.terminalCopy === "true"),
    clearButton: find(mounted.element, (el) => el.dataset.terminalClear === "true"),
    previous: find(mounted.element, (el) => el.dataset.terminalHistory === "previous"),
    next: find(mounted.element, (el) => el.dataset.terminalHistory === "next"),
    quick: findAll(mounted.element, (el) => el.dataset.terminalCommand),
  };
}

test("spec signature {document, port}: Enter runs, echoes, reports done, no autofocus", async () => {
  const documentObject = createDocument();
  const calls = [];
  const port = {
    async run(command) {
      calls.push(command);
      return { stdout: "/home/ordax\n", stderr: "", exitCode: 0 };
    },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  assert.equal(mounted.element.parentNode, null, "sem root, volta sem montar");
  const { status, output, input } = parts(mounted);
  assert.equal(input.focusCalls, 0, "montar não rouba foco");
  assert.equal(output.getAttribute("role"), "log");
  assert.equal(output.getAttribute("aria-live"), "polite");
  assert.equal(status.getAttribute("aria-live"), "polite");
  assert.equal(input.type, "text", "campo reconhecível pelo OSK");

  input.value = "pwd";
  input.dispatch("keydown", { key: "Enter" });
  await settle();
  assert.deepEqual(calls, ["pwd"]);
  assert.equal(input.value, "");
  assert.equal(output.textContent, "$ pwd\n/home/ordax\n");
  assert.equal(status.dataset.state, "ready");
  assert.equal(status.dataset.exitCode, "0");
  assert.deepEqual(mounted.history(), ["pwd"]);

  input.value = "   ";
  input.dispatch("keydown", { key: "Enter" });
  await settle();
  assert.deepEqual(calls, ["pwd"], "comando vazio não executa");
  mounted.destroy();
});

test("root signature: common-command and run buttons are clickable without stealing focus", async () => {
  const documentObject = createDocument();
  const container = documentObject.createElement("div");
  const calls = [];
  const port = { async run(command) { calls.push(command); return { stdout: "ok", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls(container, { documentObject, port });
  assert.equal(container.children.length, 1);
  const { input, runButton, quick } = parts(mounted);
  assert.deepEqual(quick.map((button) => button.dataset.terminalCommand), [...TERMINAL_COMMON_COMMANDS]);
  assert.ok(quick.every((button) => button.type === "button" && button.textContent));

  const ls = quick.find((button) => button.dataset.terminalCommand === "ls");
  assert.equal(ls.dispatch("mousedown").defaultPrevented, true, "mousedown não rouba o foco do campo");
  ls.dispatch("click");
  await settle();
  assert.deepEqual(calls, ["ls"]);

  input.value = "whoami";
  assert.equal(runButton.dispatch("mousedown").defaultPrevented, true);
  runButton.dispatch("click");
  await settle();
  assert.deepEqual(calls, ["ls", "whoami"]);
  mounted.destroy();
  assert.equal(container.children.length, 0);
});

test("stderr and non-zero exit are shown honestly, never as success", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "", stderr: "ls: sem acesso", exitCode: 2 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status, output } = parts(mounted);
  assert.equal(await mounted.run("ls /root"), false);
  assert.match(output.textContent, /\$ ls \/root\nls: sem acesso\n\[exit 2\]\n/);
  assert.equal(status.dataset.state, "error");
  assert.equal(status.dataset.exitCode, "2");
  mounted.destroy();
});

test("port failure and malformed result surface as errors", async () => {
  const documentObject = createDocument();
  let mode = "throw";
  const port = {
    async run() {
      if (mode === "throw") throw new Error("host indisponível");
      return { stdout: "x" };
    },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status, output } = parts(mounted);
  assert.equal(await mounted.run("pwd"), false);
  assert.match(output.textContent, /terminal\.failed: host indisponível/);
  assert.equal(status.dataset.state, "error");

  mode = "malformed";
  assert.equal(await mounted.run("pwd"), false);
  assert.match(output.textContent, /terminal\.invalidResult/);
  assert.equal(status.dataset.state, "error");
  mounted.destroy();
});

test("history navigates by ArrowUp/Down and by clickable buttons, restoring the draft", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { input, previous, next } = parts(mounted);
  await mounted.run("pwd");
  await mounted.run("pwd");
  await mounted.run("ls");
  assert.deepEqual(mounted.history(), ["pwd", "ls"], "consecutivos duplicados não repetem");

  input.value = "rascunho";
  input.dispatch("keydown", { key: "ArrowUp" });
  assert.equal(input.value, "ls");
  previous.dispatch("click");
  assert.equal(input.value, "pwd");
  previous.dispatch("click");
  assert.equal(input.value, "pwd", "não passa do início");
  input.dispatch("keydown", { key: "ArrowDown" });
  assert.equal(input.value, "ls");
  next.dispatch("click");
  assert.equal(input.value, "rascunho", "volta ao rascunho");
  mounted.destroy();
});

test("output is capped at the limit, dropping oldest whole lines only", async () => {
  const documentObject = createDocument();
  const line = "0123456789\n"; // 11 chars
  const port = { async run() { return { stdout: line.repeat(10), stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({
    document: documentObject,
    port,
    outputLimit: 55,
  });
  const { output, input } = parts(mounted);
  input.value = "big";
  input.dispatch("keydown", { key: "Enter" });
  await settle();
  assert.ok(output.textContent.length <= 55, `saída estourou o teto: ${output.textContent.length}`);
  assert.ok(output.textContent.endsWith(line.repeat(4)), "o fim é a saída mais recente, em linhas inteiras");
  // Segunda execução: o teto continua valendo, não é só no primeiro append.
  input.value = "big2";
  input.dispatch("keydown", { key: "Enter" });
  await settle();
  assert.ok(output.textContent.length <= 55, `saída estourou o teto de novo: ${output.textContent.length}`);
  mounted.destroy();
});

test("clear empties output but keeps history; copy reports only real success", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "saída", stderr: "", exitCode: 0 }; } };
  const copied = [];
  let copyResult = true;
  const mounted = mountTerminalControls({
    document: documentObject,
    port,
    copyText: async (text) => { copied.push(text); return copyResult; },
  });
  const { status, output, copyButton, clearButton } = parts(mounted);

  copyButton.dispatch("click");
  await settle();
  assert.deepEqual(copied, [], "nada para copiar não chama o clipboard");
  assert.equal(status.textContent, "terminal.nothingToCopy");

  await mounted.run("ls");
  copyButton.dispatch("click");
  await settle();
  assert.deepEqual(copied, ["$ ls\nsaída\n"]);
  assert.equal(status.textContent, "terminal.copied");

  copyResult = false;
  assert.equal(await mounted.copyOutput(), false);
  assert.equal(status.textContent, "terminal.copyFailed");
  assert.equal(status.dataset.state, "error");

  clearButton.dispatch("click");
  assert.equal(output.textContent, "");
  assert.equal(status.textContent, "terminal.cleared");
  assert.deepEqual(mounted.history(), ["ls"], "limpar não apaga o histórico");
  mounted.destroy();
});

test("without a port the terminal is honestly unavailable; invalid port throws", async () => {
  const documentObject = createDocument();
  const mounted = mountTerminalControls({ document: documentObject });
  const { status, output, input, quick } = parts(mounted);
  assert.equal(status.dataset.state, "unavailable");
  assert.equal(status.textContent, "terminal.unavailable");
  assert.equal(input.readOnly, true);
  assert.ok(quick.every((button) => button.getAttribute("aria-disabled") === "true"));
  assert.equal(await mounted.run("pwd"), false);
  assert.equal(output.textContent, "", "sem port, nenhuma saída inventada");
  mounted.destroy();
  assert.throws(
    () => mountTerminalControls({ document: documentObject, port: {} }),
    /run\(command\)/,
  );
});

test("while running, a second command is refused and focus is never dropped", async () => {
  const documentObject = createDocument();
  let release;
  const port = { run: () => new Promise((resolve) => { release = resolve; }) };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status, input, runButton } = parts(mounted);
  const first = mounted.run("sleep 1");
  assert.equal(status.dataset.state, "running");
  assert.equal(runButton.getAttribute("aria-disabled"), "true");
  assert.equal(runButton.disabled, false, "aria-disabled em vez de disabled: foco não cai");
  assert.equal(input.disabled, false, "campo nunca desabilitado (OSK aberto)");
  assert.equal(await mounted.run("pwd"), false);
  assert.equal(status.textContent, "terminal.busy");
  release({ stdout: "", stderr: "", exitCode: 0 });
  assert.equal(await first, true);
  assert.equal(runButton.getAttribute("aria-disabled"), "false");
  mounted.destroy();
});

test("submitting while a command runs keeps the typed text in the field", async () => {
  const documentObject = createDocument();
  let release;
  const calls = [];
  const port = {
    run(command) {
      calls.push(command);
      return new Promise((resolve) => { release = resolve; });
    },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status, input, runButton } = parts(mounted);
  const first = mounted.run("sleep 30");
  assert.equal(status.dataset.state, "running");

  // O dono digita o próximo comando pelo OSK enquanto o anterior roda
  // (o campo nunca é desabilitado) e envia com Enter: o run recusaria
  // como ocupado — o texto não pode sumir sem executar nem entrar no
  // histórico, senão ele redigita tudo pelo teclado virtual.
  input.value = "ls -la";
  input.dispatch("keydown", { key: "Enter" });
  await settle();
  assert.equal(input.value, "ls -la", "texto digitado sobrevive à recusa por ocupado");
  assert.deepEqual(calls, ["sleep 30"], "nada executou fora de ordem");
  assert.deepEqual(mounted.history(), ["sleep 30"], "recusado não entra no histórico");
  assert.equal(status.textContent, "terminal.busy");

  // Pelo botão Executar é o mesmo caminho: texto continua no campo.
  runButton.dispatch("click");
  await settle();
  assert.equal(input.value, "ls -la");
  assert.deepEqual(calls, ["sleep 30"]);

  // Quando o comando libera, o mesmo texto envia sem redigitar.
  release({ stdout: "", stderr: "", exitCode: 0 });
  assert.equal(await first, true);
  input.dispatch("keydown", { key: "Enter" });
  await settle();
  assert.deepEqual(calls, ["sleep 30", "ls -la"]);
  assert.equal(input.value, "");
  assert.deepEqual(mounted.history(), ["sleep 30", "ls -la"]);
  mounted.destroy();
});

test("destroy detaches listeners and a late completion writes nothing", async () => {
  const documentObject = createDocument();
  const container = documentObject.createElement("div");
  let release;
  const port = { run: () => new Promise((resolve) => { release = resolve; }) };
  const mounted = mountTerminalControls(container, { documentObject, port });
  const { output, input } = parts(mounted);
  const pending = mounted.run("sleep 1");
  mounted.destroy();
  assert.equal(container.children.length, 0);
  release({ stdout: "tarde demais", stderr: "", exitCode: 0 });
  assert.equal(await pending, false);
  assert.doesNotMatch(output.textContent, /tarde demais/);
  input.value = "pwd";
  input.dispatch("keydown", { key: "Enter" });
  await settle();
  assert.doesNotMatch(output.textContent, /\$ pwd/);
});

function memoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => { map.set(key, String(value)); },
    dump: () => Object.fromEntries(map),
  };
}

test("history persists across remounts through the injected storage", async () => {
  const documentObject = createDocument();
  const storage = memoryStorage();
  const port = { async run() { return { stdout: "", stderr: "", exitCode: 0 }; } };
  const first = mountTerminalControls({ document: documentObject, port, historyStorage: storage });
  await first.run("ls -la");
  await first.run("ordax-pull");
  assert.deepEqual(first.history(), ["ls -la", "ordax-pull"]);
  assert.deepEqual(JSON.parse(storage.dump()[TERMINAL_HISTORY_STORAGE_KEY]), ["ls -la", "ordax-pull"]);
  first.destroy();
  // Remount (reload da Surface/janela reaberta): o histórico volta do
  // storage e a navegação ↑ encontra o último comando sem redigitar.
  const second = mountTerminalControls({ document: documentObject, port, historyStorage: storage });
  assert.deepEqual(second.history(), ["ls -la", "ordax-pull"]);
  const { input, previous } = parts(second);
  previous.dispatch("click");
  assert.equal(input.value, "ordax-pull");
  second.destroy();
});

test("corrupt or hostile stored history degrades to a clean in-memory history", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "", stderr: "", exitCode: 0 }; } };
  const broken = memoryStorage({ [TERMINAL_HISTORY_STORAGE_KEY]: "{não é json" });
  const mounted = mountTerminalControls({ document: documentObject, port, historyStorage: broken });
  assert.deepEqual(mounted.history(), []);
  await mounted.run("pwd");
  assert.deepEqual(mounted.history(), ["pwd"], "terminal segue utilizável e regrava por cima do lixo");
  mounted.destroy();
  const throwing = {
    getItem() { throw new Error("denied"); },
    setItem() { throw new Error("denied"); },
  };
  const resilient = mountTerminalControls({ document: documentObject, port, historyStorage: throwing });
  assert.equal(await resilient.run("whoami"), true, "storage que lança nunca quebra a execução");
  assert.deepEqual(resilient.history(), ["whoami"]);
  resilient.destroy();
});

test("history helpers normalize, dedupe consecutive entries and cap by limit", () => {
  assert.deepEqual(normalizeTerminalHistory(null), []);
  assert.deepEqual(normalizeTerminalHistory("ls"), []);
  assert.deepEqual(normalizeTerminalHistory([" ls ", "", 42, "ls", "pwd", "pwd"]), ["ls", "pwd"]);
  assert.deepEqual(normalizeTerminalHistory(["a", "b", "c"], 2), ["b", "c"]);
  const storage = memoryStorage();
  saveTerminalHistory(["a", "b", "c"], storage, 2);
  assert.deepEqual(loadTerminalHistory(storage, 2), ["b", "c"]);
  assert.deepEqual(loadTerminalHistory(null), []);
  assert.deepEqual(saveTerminalHistory(["x"], null), ["x"], "sem storage, devolve o valor sem lançar");
});

test("interrupt button + cwd prompt + truncated marker; output capped", async () => {
  const documentObject = createDocument();
  let release;
  const cancelled = [];
  const port = {
    run: (command, commandId) => new Promise((resolve) => {
      release = () => resolve({
        stdout: "x".repeat(300000), stderr: "", exitCode: 130,
        cwd: "/state/ordax", truncated: true, interrupted: true,
      });
      port.commandId = commandId;
    }),
    async cancel(commandId) { cancelled.push(commandId); release(); return { interrupted: true }; },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status, output } = parts(mounted);
  const interrupt = find(mounted.element, (el) => el.dataset.terminalInterrupt === "true");
  assert.equal(interrupt.getAttribute("aria-disabled"), "true", "sem comando, não interrompe");
  const pending = mounted.run("sleep 10");
  assert.equal(interrupt.getAttribute("aria-disabled"), "false");
  interrupt.dispatch("click");
  assert.equal(await pending, false);
  assert.deepEqual(cancelled, [port.commandId]);
  assert.equal(status.textContent, "terminal.interrupted");
  assert.match(output.textContent, /terminal\.truncated/);
  assert.ok(output.textContent.length <= 262144 + 64, "saída na tela limitada");
  assert.equal(mounted.element.dataset.cwd, "/state/ordax");
  mounted.destroy();
});
