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
    saveButton: find(mounted.element, (el) => el.dataset.terminalSave === "true"),
    clearButton: find(mounted.element, (el) => el.dataset.terminalClear === "true"),
    previous: find(mounted.element, (el) => el.dataset.terminalHistory === "previous"),
    next: find(mounted.element, (el) => el.dataset.terminalHistory === "next"),
    searchInput: find(mounted.element, (el) => el.dataset.terminalSearchInput === "true"),
    searchButton: find(mounted.element, (el) => el.dataset.terminalSearchButton === "true"),
    searchPrevious: find(mounted.element, (el) => el.dataset.terminalSearchNav === "previous"),
    searchNext: find(mounted.element, (el) => el.dataset.terminalSearchNav === "next"),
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

test("a command killed by a signal is announced by signal name, not a bare code", async () => {
  const documentObject = createDocument();
  const seen = [];
  const translate = (id, params) => { seen.push([id, params]); return id; };
  const port = {
    async run() { return { stdout: "", stderr: "", exitCode: 139, signal: "SIGSEGV" }; },
  };
  const mounted = mountTerminalControls({ document: documentObject, port, translate });
  const { status, output } = parts(mounted);
  assert.equal(await mounted.run("crashme"), false);
  assert.match(output.textContent, /\$ crashme\n\[exit 139\]\n/);
  assert.equal(status.dataset.state, "error");
  assert.equal(status.dataset.exitCode, "139");
  assert.deepEqual(seen.filter(([id]) => id === "terminal.signaled"),
    [["terminal.signaled", { command: "crashme", signal: "SIGSEGV", exitCode: 139 }]]);
  assert.equal(seen.some(([id]) => id === "terminal.exited"), false,
    "morte por sinal não é anunciada como saída comum");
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

test("Tab completes command names and history words and never moves focus away", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { input } = parts(mounted);

  // Posição de comando: completa do primeiro token dos comandos comuns.
  input.value = "pw";
  const tab = input.dispatch("keydown", { key: "Tab" });
  assert.equal(tab.defaultPrevented, true, "Tab nunca tira o foco do campo");
  assert.equal(input.value, "pwd");

  input.value = "un";
  input.dispatch("keydown", { key: "Tab" });
  assert.equal(input.value, "uname", "só o nome do comando, sem o argumento do botão");

  // Prefixo ambíguo (date/df): avança só até o prefixo comum — aqui, nada.
  input.value = "d";
  input.dispatch("keydown", { key: "Tab" });
  assert.equal(input.value, "d");

  // Palavra única já inteira: Tab fecha com espaço para o argumento.
  input.value = "pwd";
  input.dispatch("keydown", { key: "Tab" });
  assert.equal(input.value, "pwd ");

  // Sem candidato: valor intacto, mas o foco continua no campo.
  input.value = "zzz";
  const noMatch = input.dispatch("keydown", { key: "Tab" });
  assert.equal(noMatch.defaultPrevented, true);
  assert.equal(input.value, "zzz");
  mounted.destroy();
});

test("Tab completes argument words from the session history only", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { input } = parts(mounted);
  await mounted.run("ls /srv/projetos");
  await mounted.run("ls /srv/publico");

  // Ambíguo entre os dois caminhos do histórico: fica no prefixo comum.
  input.value = "ls /srv/p";
  input.dispatch("keydown", { key: "Tab" });
  assert.equal(input.value, "ls /srv/p");

  // Único candidato: completa a palavra inteira do histórico.
  input.value = "ls /srv/pr";
  input.dispatch("keydown", { key: "Tab" });
  assert.equal(input.value, "ls /srv/projetos");

  // Caminho nunca digitado não é inventado.
  input.value = "ls /etc/ng";
  input.dispatch("keydown", { key: "Tab" });
  assert.equal(input.value, "ls /etc/ng");
  mounted.destroy();
});

test("Tab completes real file names from the port directory listing", async () => {
  const documentObject = createDocument();
  const calls = [];
  const port = {
    async run() { return { stdout: "", stderr: "", exitCode: 0 }; },
    async list(path) {
      calls.push(path);
      if (path === "projetos/") {
        return { entries: [
          { name: "fotos", directory: true },
          { name: "notas.txt", directory: false },
        ] };
      }
      return { entries: [
        { name: "projetos", directory: true },
        { name: "protocolos.txt", directory: false },
        { name: ".oculto", directory: false },
      ] };
    },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { input } = parts(mounted);

  // Nome real que nunca foi digitado: completa da listagem do cwd.
  input.value = "ls proj";
  input.dispatch("keydown", { key: "Tab" });
  await settle();
  assert.equal(input.value, "ls projetos");
  assert.equal(calls[0], undefined, "sem trecho de diretório, lista o cwd da sessão");

  // Diretório já inteiro: Tab desce com "/" em vez de fechar com espaço.
  input.dispatch("keydown", { key: "Tab" });
  await settle();
  assert.equal(input.value, "ls projetos/");

  // Dentro do diretório, o trecho vai ao host e o nome volta da listagem.
  input.value = "ls projetos/fo";
  input.dispatch("keydown", { key: "Tab" });
  await settle();
  assert.equal(input.value, "ls projetos/fotos");
  assert.ok(calls.includes("projetos/"));

  // Arquivo único já inteiro fecha com espaço, como num shell.
  input.value = "cat protocolos.txt";
  input.dispatch("keydown", { key: "Tab" });
  await settle();
  assert.equal(input.value, "cat protocolos.txt ");

  // Oculto só aparece quando o trecho já começa com ".".
  input.value = "ls pro";
  input.dispatch("keydown", { key: "Tab" });
  await settle();
  assert.equal(input.value, "ls pro", "prefixo comum de projetos/protocolos não avança");
  input.value = "ls .o";
  input.dispatch("keydown", { key: "Tab" });
  await settle();
  assert.equal(input.value, "ls .oculto");
  mounted.destroy();
});

test("Tab falls back to history words when the listing fails or misses", async () => {
  const documentObject = createDocument();
  let mode = "fail";
  const port = {
    async run() { return { stdout: "", stderr: "", exitCode: 0 }; },
    async list() {
      if (mode === "fail") throw new Error("terminal-list-not-found");
      return { entries: [] };
    },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { input } = parts(mounted);
  await mounted.run("ls /srv/projetos");

  input.value = "ls /srv/pr";
  input.dispatch("keydown", { key: "Tab" });
  await settle();
  assert.equal(input.value, "ls /srv/projetos", "list falhou: histórico assume");

  mode = "empty";
  input.value = "ls /srv/pro";
  input.dispatch("keydown", { key: "Tab" });
  await settle();
  assert.equal(input.value, "ls /srv/projetos", "list sem o nome: histórico assume");
  mounted.destroy();
});

test("a late listing for an older word never overwrites newer typing", async () => {
  const documentObject = createDocument();
  let release;
  const port = {
    async run() { return { stdout: "", stderr: "", exitCode: 0 }; },
    list: () => new Promise((resolve) => { release = resolve; }),
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { input } = parts(mounted);
  input.value = "ls proj";
  input.dispatch("keydown", { key: "Tab" });
  input.value = "ls outra-coisa";
  release({ entries: [{ name: "projetos", directory: true }] });
  await settle();
  assert.equal(input.value, "ls outra-coisa", "resposta velha não escreve por cima");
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

test("copy copies the selection inside the output instead of the whole transcript", async () => {
  const documentObject = createDocument();
  const port = {
    async run() { return { stdout: "linha um\nlinha de erro fatal\nlinha tres\n", stderr: "", exitCode: 0 }; },
  };
  const copied = [];
  const mounted = mountTerminalControls({
    document: documentObject,
    port,
    copyText: async (text) => { copied.push(text); return true; },
  });
  const { status, output } = parts(mounted);
  await mounted.run("dmesg");

  // Seleção com os dois extremos dentro da saída: copia só a seleção.
  const inside = { parentNode: output };
  documentObject.getSelection = () => ({
    isCollapsed: false,
    anchorNode: inside,
    focusNode: inside,
    toString: () => "linha de erro fatal",
  });
  assert.equal(await mounted.copyOutput(), true);
  assert.deepEqual(copied, ["linha de erro fatal"]);
  assert.equal(status.textContent, "terminal.copiedSelection");

  // Seleção colapsada (clique sem arrastar): volta a copiar tudo.
  documentObject.getSelection = () => ({
    isCollapsed: true,
    anchorNode: inside,
    focusNode: inside,
    toString: () => "",
  });
  copied.length = 0;
  assert.equal(await mounted.copyOutput(), true);
  assert.deepEqual(copied, ["$ dmesg\nlinha um\nlinha de erro fatal\nlinha tres\n"]);
  assert.equal(status.textContent, "terminal.copied");

  // Seleção que termina fora da saída inclui texto de outra janela:
  // não é a linha isolada, então copia a saída inteira.
  const outside = { parentNode: null };
  documentObject.getSelection = () => ({
    isCollapsed: false,
    anchorNode: inside,
    focusNode: outside,
    toString: () => "linha de erro fatal + texto de outra janela",
  });
  copied.length = 0;
  assert.equal(await mounted.copyOutput(), true);
  assert.deepEqual(copied, ["$ dmesg\nlinha um\nlinha de erro fatal\nlinha tres\n"]);
  assert.equal(status.textContent, "terminal.copied");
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

function memoryFontStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => { map.set(key, String(value)); },
    dump: () => Object.fromEntries(map),
  };
}
const fontButton = (mounted, kind) => find(mounted.element, (el) => el.dataset.terminalFont === kind);

test("font buttons scale the panel font, announce and persist", async () => {
  const documentObject = createDocument();
  const storage = memoryFontStorage();
  const port = { run: async () => ({ stdout: "", stderr: "", exitCode: 0 }) };
  const mounted = mountTerminalControls({ documentObject, port, fontStorage: storage });
  const { status } = parts(mounted);
  assert.equal(mounted.fontScale(), 1);
  assert.equal(mounted.element.dataset.terminalFontScale, "1");
  assert.equal(fontButton(mounted, "reset").textContent, "100%");

  fontButton(mounted, "larger").dispatch("click");
  assert.equal(mounted.fontScale(), 1.1);
  assert.equal(mounted.element.dataset.terminalFontScale, "1.1");
  assert.equal(fontButton(mounted, "reset").textContent, "110%");
  assert.equal(status.textContent, "terminal.fontSize");
  assert.equal(JSON.parse(storage.dump()["ordax.terminal-font-scale/1"]), 1.1);

  fontButton(mounted, "smaller").dispatch("click");
  fontButton(mounted, "smaller").dispatch("click");
  assert.equal(mounted.fontScale(), 0.9);
  fontButton(mounted, "reset").dispatch("click");
  assert.equal(mounted.fontScale(), 1);
  mounted.destroy();

  // Remount restaura a escala persistida sem clique nenhum.
  const again = mountTerminalControls({ documentObject, port, fontStorage: memoryFontStorage({ "ordax.terminal-font-scale/1": "1.4" }) });
  assert.equal(again.fontScale(), 1.4);
  assert.equal(fontButton(again, "reset").textContent, "140%");
  again.destroy();
});

test("font scale clamps to the 0.8-1.6 range and Ctrl +/-/0 drive it from the input", () => {
  const documentObject = createDocument();
  const port = { run: async () => ({ stdout: "", stderr: "", exitCode: 0 }) };
  const mounted = mountTerminalControls({ documentObject, port, fontStorage: memoryFontStorage() });
  const { input } = parts(mounted);
  assert.equal(mounted.setFontScale(99), 1.6);
  assert.equal(fontButton(mounted, "larger").getAttribute("aria-disabled"), "true");
  assert.equal(mounted.setFontScale(0.01), 0.8);
  assert.equal(fontButton(mounted, "smaller").getAttribute("aria-disabled"), "true");
  assert.equal(mounted.setFontScale(1.25), 1.3, "passo discreto de 0.1");

  const plus = input.dispatch("keydown", { key: "+", ctrlKey: true });
  assert.equal(plus.defaultPrevented, true);
  assert.equal(mounted.fontScale(), 1.4);
  const minus = input.dispatch("keydown", { key: "-", ctrlKey: true });
  assert.equal(minus.defaultPrevented, true);
  assert.equal(mounted.fontScale(), 1.3);
  const zero = input.dispatch("keydown", { key: "0", ctrlKey: true });
  assert.equal(zero.defaultPrevented, true);
  assert.equal(mounted.fontScale(), 1);
  const plain = input.dispatch("keydown", { key: "+" });
  assert.equal(plain.defaultPrevented, false, "sem Ctrl, '+' segue digitando no comando");
  mounted.destroy();
});

test("corrupt or throwing font storage degrades to 100% and never breaks the terminal", async () => {
  const documentObject = createDocument();
  const port = { run: async () => ({ stdout: "ok", stderr: "", exitCode: 0 }) };
  const corrupt = mountTerminalControls({ documentObject, port, fontStorage: memoryFontStorage({ "ordax.terminal-font-scale/1": "{não é número" }) });
  assert.equal(corrupt.fontScale(), 1);
  corrupt.destroy();

  const throwing = {
    getItem() { throw new Error("opaque origin"); },
    setItem() { throw new Error("opaque origin"); },
  };
  const resilient = mountTerminalControls({ documentObject, port, fontStorage: throwing });
  assert.equal(resilient.fontScale(), 1);
  fontButton(resilient, "larger").dispatch("click");
  assert.equal(resilient.fontScale(), 1.1, "ajuste segue valendo na sessão");
  assert.equal(await resilient.run("whoami"), true, "storage que lança nunca quebra a execução");
  resilient.destroy();
});

test("search finds case-insensitive matches in the output and navigates with wrap-around", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "erro no disco\nok\nERRO de rede\nok\nerro final\n", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status, output, searchInput, searchButton, searchPrevious, searchNext } = parts(mounted);
  await mounted.run("dmesg");

  searchInput.value = "erro";
  searchButton.dispatch("click");
  assert.equal(output.dataset.searchMatches, "3");
  assert.equal(output.dataset.searchIndex, "0");
  assert.equal(status.textContent, "terminal.searchMatch");
  assert.deepEqual(mounted.searchState(), { query: "erro", total: 3, index: 0 });

  searchNext.dispatch("click");
  assert.equal(output.dataset.searchIndex, "1");
  searchNext.dispatch("click");
  assert.equal(output.dataset.searchIndex, "2");
  searchNext.dispatch("click");
  assert.equal(output.dataset.searchIndex, "0", "próxima após a última volta à primeira");
  searchPrevious.dispatch("click");
  assert.equal(output.dataset.searchIndex, "2", "anterior à primeira volta à última");

  // Enter no campo de busca avança; Shift+Enter volta.
  searchInput.dispatch("keydown", { key: "Enter" });
  assert.equal(output.dataset.searchIndex, "0");
  searchInput.dispatch("keydown", { key: "Enter", shiftKey: true });
  assert.equal(output.dataset.searchIndex, "2");
  mounted.destroy();
});

test("search with no match says so honestly and new output invalidates stale matches", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "tudo certo\n", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status, output, searchInput } = parts(mounted);
  await mounted.run("check");

  assert.equal(mounted.search("inexistente"), 0);
  assert.equal(output.dataset.searchMatches, "0");
  assert.equal(output.dataset.searchIndex, undefined);
  assert.equal(status.textContent, "terminal.searchNotFound");

  assert.equal(mounted.search("certo"), 1);
  assert.equal(output.dataset.searchMatches, "1");
  // Saída nova muda o texto: offsets antigos não podem continuar valendo.
  await mounted.run("check");
  assert.equal(output.dataset.searchMatches, undefined);
  assert.equal(output.dataset.searchIndex, undefined);
  assert.deepEqual(mounted.searchState(), { query: "certo", total: 0, index: -1 });
  // E ↑/↓ com a consulta ainda no campo busca de novo sobre o texto atual.
  searchInput.value = "certo";
  assert.equal(mounted.searchNext(), 0);
  assert.equal(output.dataset.searchMatches, "2", "o eco do comando + a saída nova contam de novo");

  mounted.clear();
  assert.equal(mounted.search("certo"), 0);
  assert.equal(output.dataset.searchMatches, "0");
  mounted.destroy();
});

test("Ctrl+F in the command field focuses the search field; Escape returns and clears", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "erro\n", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { input, output, searchInput } = parts(mounted);
  await mounted.run("dmesg");

  const event = input.dispatch("keydown", { key: "f", ctrlKey: true });
  assert.equal(event.defaultPrevented, true, "Ctrl+F é da busca na saída, não do navegador");
  assert.equal(searchInput.focusCalls, 1);

  searchInput.value = "erro";
  assert.equal(mounted.search(), 1);
  searchInput.dispatch("keydown", { key: "Escape" });
  assert.equal(searchInput.value, "");
  assert.equal(output.dataset.searchMatches, undefined);
  assert.equal(input.focusCalls, 1, "Escape devolve o foco ao campo de comando");
  mounted.destroy();
});

test("prompt shows the session cwd: mount query, result cwd and echo agree", async () => {
  const documentObject = createDocument();
  const port = {
    async cwd() { return { cwd: "/state/ordax" }; },
    async run(command) {
      if (command === "cd projetos") {
        return { stdout: "", stderr: "", exitCode: 0, cwd: "/state/ordax/projetos" };
      }
      if (command === "cd /nao-existe") {
        return { stdout: "", stderr: "cd: sem diretório\n", exitCode: 1, cwd: "/state/ordax/projetos" };
      }
      return { stdout: "ok\n", stderr: "", exitCode: 0, cwd: "/state/ordax/projetos" };
    },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { output } = parts(mounted);
  const prompt = find(mounted.element, (el) => el.dataset.terminalPrompt === "true");
  assert.equal(prompt.textContent, "$", "antes da consulta, prompt não inventa caminho");
  await settle();
  assert.equal(prompt.textContent, "/state/ordax $", "consulta inicial posiciona o prompt");
  assert.equal(mounted.cwd(), "/state/ordax");
  assert.equal(mounted.element.dataset.cwd, "/state/ordax");

  await mounted.run("cd projetos");
  assert.equal(prompt.textContent, "/state/ordax/projetos $", "resultado move o prompt");
  await mounted.run("ls");
  assert.match(
    output.textContent,
    /\/state\/ordax \$ cd projetos\n\/state\/ordax\/projetos \$ ls\nok\n/,
    "eco de cada comando usa o prompt vigente quando ele foi digitado",
  );

  await mounted.run("cd /nao-existe");
  assert.equal(prompt.textContent, "/state/ordax/projetos $",
    "cd que falha mantém o prompt onde a sessão ficou");
  mounted.destroy();
});

test("a late mount cwd query never overwrites a command result", async () => {
  const documentObject = createDocument();
  let releaseCwd;
  const port = {
    cwd: () => new Promise((resolve) => { releaseCwd = resolve; }),
    async run() { return { stdout: "", stderr: "", exitCode: 0, cwd: "/depois" }; },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const prompt = find(mounted.element, (el) => el.dataset.terminalPrompt === "true");
  await mounted.run("cd depois");
  assert.equal(prompt.textContent, "/depois $");
  releaseCwd({ cwd: "/antes" });
  await settle();
  assert.equal(prompt.textContent, "/depois $", "resultado de comando é mais novo que a consulta");
  mounted.destroy();
});

test("port without cwd query and results without cwd keep the plain prompt", async () => {
  const documentObject = createDocument();
  const port = {
    async run() { return { stdout: "x\n", stderr: "", exitCode: 0 }; },
  };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { output } = parts(mounted);
  const prompt = find(mounted.element, (el) => el.dataset.terminalPrompt === "true");
  await settle();
  await mounted.run("pwd");
  assert.equal(prompt.textContent, "$");
  assert.equal(mounted.cwd(), null);
  assert.equal(output.textContent, "$ pwd\nx\n");
  mounted.destroy();
});

test("save button downloads the transcript as a durable file, never via the clipboard", async () => {
  const documentObject = createDocument();
  const port = { async run() { return { stdout: "saída\n", stderr: "", exitCode: 0 }; } };
  const saved = [];
  let saveResult = true;
  const mounted = mountTerminalControls({
    document: documentObject,
    port,
    saveText: async (text) => { saved.push(text); return saveResult; },
  });
  const { status, saveButton } = parts(mounted);
  assert.ok(saveButton, "botão Salvar existe na linha de ações");

  assert.equal(await mounted.saveOutput(), false, "sem saída, nada é salvo");
  assert.deepEqual(saved, [], "nada para salvar não chama o salvamento");
  assert.equal(status.textContent, "terminal.nothingToSave");

  await mounted.run("ls");
  saveButton.dispatch("click");
  await settle();
  assert.deepEqual(saved, ["$ ls\nsaída\n"], "o transcript inteiro vai para o arquivo");
  assert.equal(status.textContent, "terminal.saved");
  assert.equal(status.dataset.state, "ready");

  saveResult = false;
  assert.equal(await mounted.saveOutput(), false);
  assert.equal(status.textContent, "terminal.saveFailed", "falha de entrega é nomeada, nunca sucesso fingido");
  assert.equal(status.dataset.state, "error");
  mounted.destroy();
});

test("default save path builds a text/plain Blob download named ordax-terminal-output.txt", async () => {
  const documentObject = createDocument();
  const blobs = [];
  class FakeBlob {
    constructor(parts, options) { this.parts = parts; this.options = options; blobs.push(this); }
  }
  const revoked = [];
  documentObject.defaultView = {
    Blob: FakeBlob,
    URL: {
      createObjectURL: (blob) => `blob:fake-${blobs.indexOf(blob)}`,
      revokeObjectURL: (href) => { revoked.push(href); },
    },
  };
  const baseCreate = documentObject.createElement;
  const anchors = [];
  documentObject.createElement = (tagName) => {
    const element = baseCreate(tagName);
    element.clicks = 0;
    element.click = () => { element.clicks += 1; };
    element.remove = () => { if (element.parentNode) element.parentNode.removeChild(element); };
    if (tagName === "a") anchors.push(element);
    return element;
  };
  documentObject.body = documentObject.createElement("body");
  const port = { async run() { return { stdout: "ok\n", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status } = parts(mounted);
  await mounted.run("pwd");
  assert.equal(await mounted.saveOutput(), true);
  assert.equal(blobs.length, 1);
  assert.deepEqual(blobs[0].parts, ["$ pwd\nok\n"]);
  assert.equal(blobs[0].options.type, "text/plain;charset=utf-8");
  assert.equal(anchors.length, 1);
  assert.equal(anchors[0].download, "ordax-terminal-output.txt");
  assert.equal(anchors[0].href, "blob:fake-0");
  assert.equal(anchors[0].clicks, 1, "o download é disparado por clique no link");
  assert.deepEqual(revoked, ["blob:fake-0"], "object URL é revogada após o clique");
  assert.equal(status.textContent, "terminal.saved");
  mounted.destroy();
});

test("default save path without Blob/URL APIs fails named instead of faking success", async () => {
  const documentObject = createDocument();
  documentObject.defaultView = {};
  const port = { async run() { return { stdout: "ok\n", stderr: "", exitCode: 0 }; } };
  const mounted = mountTerminalControls({ document: documentObject, port });
  const { status } = parts(mounted);
  await mounted.run("pwd");
  assert.equal(await mounted.saveOutput(), false);
  assert.equal(status.textContent, "terminal.saveFailed");
  assert.equal(status.dataset.state, "error");
  mounted.destroy();
});
