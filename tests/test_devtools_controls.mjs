import assert from "node:assert/strict";
import test from "node:test";
import {
  DEVTOOLS_TABS,
  mountDevtoolsControls,
} from "../system/surface/ui/devtools-controls.mjs";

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
    this.checked = false;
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
  const root = mounted.element;
  return {
    status: find(root, (el) => el.getAttribute("role") === "status"),
    tabs: findAll(root, (el) => el.dataset.devtoolsTab),
    panels: findAll(root, (el) => el.dataset.devtoolsPanel),
    outputs: Object.fromEntries(
      findAll(root, (el) => el.dataset.devtoolsOutput)
        .map((el) => [el.dataset.devtoolsOutput, el]),
    ),
    action: (action) => findAll(root, (el) => el.dataset.devtoolsAction === action),
    field: (key) => find(root, (el) => el.dataset[key] === "true"),
  };
}

function recordingPort(handlers = {}) {
  const calls = [];
  const port = {
    async devtools(action, payload) {
      calls.push([action, payload]);
      const handler = handlers[action];
      if (handler) return handler(payload);
      return { ok: true, output: `${action} ok` };
    },
  };
  return { port, calls };
}

test("monta 5 abas sem roubar foco; trocar aba mostra só o painel dela", async () => {
  const documentObject = createDocument();
  const container = documentObject.createElement("div");
  const { port } = recordingPort();
  const mounted = mountDevtoolsControls(container, { documentObject, port });
  assert.equal(container.children.length, 1);
  const { status, tabs, panels } = parts(mounted);
  assert.deepEqual(tabs.map((tab) => tab.dataset.devtoolsTab), [...DEVTOOLS_TABS]);
  assert.ok(tabs.every((tab) => tab.getAttribute("role") === "tab" && tab.textContent));
  assert.equal(status.getAttribute("aria-live"), "polite");
  assert.equal(mounted.activeTab(), "git");
  assert.deepEqual(
    panels.map((panel) => [panel.dataset.devtoolsPanel, panel.hidden]),
    [["git", false], ["editor", true], ["containers-vm", true], ["ssh", true], ["sync", true], ["packages", true]],
  );
  const fields = findAll(mounted.element, (el) => el.tagName === "INPUT" || el.tagName === "TEXTAREA");
  assert.ok(fields.every((field) => field.focusCalls === 0), "montar não rouba foco");

  tabs.find((tab) => tab.dataset.devtoolsTab === "ssh").dispatch("click");
  assert.equal(mounted.activeTab(), "ssh");
  assert.equal(panels.find((panel) => panel.dataset.devtoolsPanel === "ssh").hidden, false);
  assert.equal(panels.find((panel) => panel.dataset.devtoolsPanel === "git").hidden, true);
  assert.equal(
    tabs.find((tab) => tab.dataset.devtoolsTab === "ssh").getAttribute("aria-selected"),
    "true",
  );
  assert.equal(mounted.selectTab("nope"), false);
  mounted.destroy();
  assert.equal(container.children.length, 0);
});

test("git: status lista arquivos com checkbox, stage/commit/diff enviam payload certo", async () => {
  const documentObject = createDocument();
  const { port, calls } = recordingPort({
    "git.status": () => ({
      branch: "main",
      entries: [
        { path: "a.txt", status: "M " },
        { path: "b.txt", status: "??" },
      ],
    }),
    "git.diff": () => ({ diff: "-velho\n+novo" }),
  });
  const mounted = mountDevtoolsControls({ document: documentObject, port });
  const { status, outputs, action, field } = parts(mounted);

  action("git.status")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls, [], "sem repo, nenhuma ação git chama o backend");
  assert.equal(status.dataset.state, "error");
  field("devtoolsGitRepo").value = "/home/dono/projeto";

  const statusButton = action("git.status")[0];
  assert.equal(statusButton.dispatch("mousedown").defaultPrevented, true,
    "mousedown não rouba o foco do campo (OSK)");
  statusButton.dispatch("click");
  await settle();
  const boxes = findAll(mounted.element, (el) => el.dataset.devtoolsGitPath);
  assert.deepEqual(boxes.map((box) => [box.dataset.devtoolsGitPath, box.checked, box.type]),
    [["a.txt", true, "checkbox"], ["b.txt", false, "checkbox"]]);
  assert.match(outputs.git.textContent, /Branch: main/);
  assert.equal(outputs.git.getAttribute("aria-live"), "polite");

  boxes[1].checked = true;
  action("git.stage")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-2),
    ["git.stage", { repo: "/home/dono/projeto", paths: ["a.txt", "b.txt"] }]);
  assert.deepEqual(calls.at(-1), ["git.status", { repo: "/home/dono/projeto" }],
    "refresh depois do stage");

  findAll(mounted.element, (el) => el.dataset.devtoolsGitPath)
    .forEach((box) => { box.checked = true; });
  action("git.unstage")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-2),
    ["git.unstage", { repo: "/home/dono/projeto", paths: ["a.txt", "b.txt"] }]);

  // o refresh pós-stage recriou os checkboxes (b voltou desmarcado)
  findAll(mounted.element, (el) => el.dataset.devtoolsGitPath)
    .forEach((box) => { box.checked = true; });
  action("git.diff")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1),
    ["git.diff", { repo: "/home/dono/projeto", paths: ["a.txt", "b.txt"] }],
    "diff cobre todos os marcados, não só o primeiro");
  assert.equal(outputs.git.textContent, "-velho\n+novo");

  action("git.commit")[0].dispatch("click");
  await settle();
  assert.equal(calls.filter(([name]) => name === "git.commit").length, 0,
    "commit sem mensagem não chama o backend");
  assert.equal(status.dataset.state, "error");

  field("devtoolsCommitMessage").value = "  feat: x  ";
  action("git.commit")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.filter(([name]) => name === "git.commit"),
    [["git.commit", { repo: "/home/dono/projeto", message: "feat: x" }]]);
  assert.equal(field("devtoolsCommitMessage").value, "", "limpa a mensagem após commit");

  action("git.fetch")[0].dispatch("click");
  await settle();
  action("git.switch")[0].dispatch("click");
  await settle();
  assert.equal(calls.filter(([name]) => name === "git.switch").length, 0,
    "switch sem nome de branch não chama o backend");
  assert.equal(status.dataset.state, "error");
  action("git.log")[0].dispatch("click");
  await settle();
  action("git.pull")[0].dispatch("click");
  await settle();
  action("git.push")[0].dispatch("click");
  await settle();
  field("devtoolsBranchName").value = "feature/y";
  action("git.branch")[0].dispatch("click");
  await settle();
  action("git.switch")[0].dispatch("click");
  await settle();
  const repo = { repo: "/home/dono/projeto" };
  assert.deepEqual(calls.filter(([name]) => ["git.fetch", "git.log", "git.pull", "git.push", "git.branch", "git.switch"].includes(name)),
    [["git.fetch", repo], ["git.log", repo], ["git.pull", repo], ["git.push", repo],
     ["git.branch", { ...repo, name: "feature/y" }],
     ["git.switch", { ...repo, name: "feature/y" }]]);
  mounted.destroy();
});

test("git stage sem seleção é recusado sem chamar o backend", async () => {
  const documentObject = createDocument();
  const { port, calls } = recordingPort({
    "git.status": () => ({ entries: [{ path: "a.txt", status: " M" }] }),
  });
  const mounted = mountDevtoolsControls({ document: documentObject, port, repo: "/repo" });
  const { status, action } = parts(mounted);
  action("git.status")[0].dispatch("click");
  await settle();
  action("git.stage")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls, [["git.status", { repo: "/repo" }]]);
  assert.equal(status.dataset.state, "error");
  mounted.destroy();
});

test("editor: tree clicável abre arquivo no textarea monospace e salvar envia conteúdo", async () => {
  const documentObject = createDocument();
  const { port, calls } = recordingPort({
    "editor.tree": ({ path }) => path === "."
      ? { entries: [{ path: "src", type: "directory" }, { path: "README.md", type: "file" }] }
      : { entries: [{ path: "src/main.mjs", type: "file" }] },
    "editor.read": ({ path }) => ({ content: `conteúdo de ${path}\n`, encoding: "windows-1252" }),
  });
  const mounted = mountDevtoolsControls({ document: documentObject, port, initialTab: "editor" });
  const { action, field } = parts(mounted);
  const textarea = field("devtoolsEditorContent");
  assert.equal(textarea.tagName, "TEXTAREA");
  assert.equal(textarea.getAttribute("spellcheck"), "false");

  action("editor.tree")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1), ["editor.tree", { path: "." }]);
  let entries = findAll(mounted.element, (el) => el.dataset.devtoolsEditorEntry);
  assert.deepEqual(entries.map((entry) => entry.dataset.devtoolsEditorKind),
    ["directory", "file"]);

  entries[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1), ["editor.tree", { path: "src" }]);
  entries = findAll(mounted.element, (el) => el.dataset.devtoolsEditorEntry);
  entries[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1), ["editor.read", { path: "src/main.mjs" }]);
  assert.equal(field("devtoolsEditorPath").value, "src/main.mjs");
  assert.equal(textarea.value, "conteúdo de src/main.mjs\n");

  textarea.value = "editado\n";
  action("editor.write")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1),
    ["editor.write", { path: "src/main.mjs", content: "editado\n", encoding: "windows-1252" }]);
  mounted.destroy();
});

test("editor: criar arquivo/pasta, renomear e excluir em dois cliques no mesmo caminho", async () => {
  const documentObject = createDocument();
  const { port, calls } = recordingPort({
    "editor.create": ({ path, kind }) => ({ path, type: kind }),
    "editor.rename": ({ from, to }) => ({ from, to }),
    "editor.delete": ({ path }) => ({ path, deleted: true }),
  });
  const mounted = mountDevtoolsControls({ document: documentObject, port, initialTab: "editor" });
  const { action, field, status } = parts(mounted);
  const path = field("devtoolsEditorPath");
  const textarea = field("devtoolsEditorContent");

  path.value = "src/novo.mjs";
  textarea.value = "rascunho antigo";
  action("editor.create")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1),
    ["editor.create", { path: "src/novo.mjs", kind: "file", content: "" }]);
  assert.equal(textarea.value, "", "arquivo novo abre vazio, sem rascunho anterior");

  path.value = "src/pasta";
  action("editor.create")[1].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1),
    ["editor.create", { path: "src/pasta", kind: "directory" }]);

  // Renomear sem destino é recusado sem chamar o backend.
  const before = calls.length;
  action("editor.rename")[0].dispatch("click");
  await settle();
  assert.equal(calls.length, before);
  assert.equal(status.dataset.state, "error");

  path.value = "src/novo.mjs";
  field("devtoolsEditorRenameTo").value = "src/renomeado.mjs";
  action("editor.rename")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1),
    ["editor.rename", { from: "src/novo.mjs", to: "src/renomeado.mjs" }]);
  assert.equal(path.value, "src/renomeado.mjs");
  assert.equal(field("devtoolsEditorRenameTo").value, "");

  // Primeiro clique só arma; trocar o caminho rearma (não apaga outro).
  action("editor.delete")[0].dispatch("click");
  await settle();
  assert.equal(calls.filter(([name]) => name === "editor.delete").length, 0);
  path.value = "src/outro.mjs";
  action("editor.delete")[0].dispatch("click");
  await settle();
  assert.equal(calls.filter(([name]) => name === "editor.delete").length, 0,
    "caminho trocado exige nova confirmação");
  textarea.value = "conteúdo";
  action("editor.delete")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1), ["editor.delete", { path: "src/outro.mjs" }]);
  assert.equal(path.value, "", "caminho limpo: Salvar não recria o apagado");
  assert.equal(textarea.value, "");
  mounted.destroy();
});

test("containers/VM: listar gera botões por item; run/start/stop com payload certo", async () => {
  const documentObject = createDocument();
  const { port, calls } = recordingPort({
    "containers.list": () => ({ containers: [{ id: "abc", name: "web", image: "alpine", status: "running" }] }),
    "vm.list": () => ({ vms: [{ name: "dev-vm", status: "stopped" }] }),
  });
  const mounted = mountDevtoolsControls({ document: documentObject, port, initialTab: "containers-vm" });
  const { action, field } = parts(mounted);

  action("containers.list")[0].dispatch("click");
  await settle();
  assert.equal(action("containers.stop").length, 2, "botão do item + botão do formulário");
  const containerList = find(mounted.element, (el) => el.dataset.devtoolsContainerList);
  find(containerList, (el) => el.dataset.devtoolsAction === "containers.stop").dispatch("click");
  await settle();
  assert.deepEqual(calls.filter(([name]) => name === "containers.stop"),
    [["containers.stop", { container: "abc" }]]);

  action("containers.run")[0].dispatch("click");
  await settle();
  assert.equal(calls.filter(([name]) => name === "containers.run").length, 0,
    "run sem imagem não chama o backend");
  field("devtoolsContainerImage").value = "alpine";
  field("devtoolsContainerName").value = "teste";
  action("containers.run")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.filter(([name]) => name === "containers.run"),
    [["containers.run", { image: "alpine", name: "teste" }]]);

  action("vm.list")[0].dispatch("click");
  await settle();
  assert.equal(action("vm.start").length, 2, "botão do item + botão do formulário");
  const vmList = find(mounted.element, (el) => el.dataset.devtoolsVmList);
  find(vmList, (el) => el.dataset.devtoolsAction === "vm.start").dispatch("click");
  await settle();
  assert.deepEqual(calls.filter(([name]) => name === "vm.start"),
    [["vm.start", { name: "dev-vm" }]]);

  field("devtoolsVmName").value = "outra-vm";
  action("vm.stop").at(-1).dispatch("click"); // último = formulário, depois do item
  await settle();
  assert.deepEqual(calls.filter(([name]) => name === "vm.stop"),
    [["vm.stop", { name: "outra-vm" }]]);

  action("containers.status")[0].dispatch("click");
  await settle();
  action("vm.status")[0].dispatch("click");
  await settle();
  assert.ok(calls.some(([name]) => name === "containers.status"));
  assert.ok(calls.some(([name]) => name === "vm.status"));
  mounted.destroy();
});

test("ssh e sync: ações certas; sync.apply só no segundo clique", async () => {
  const documentObject = createDocument();
  const { port, calls } = recordingPort();
  const mounted = mountDevtoolsControls({ document: documentObject, port, initialTab: "ssh" });
  const { status, action, field } = parts(mounted);

  for (const name of ["ssh.status", "ssh.keygen", "ssh.server.start", "ssh.server.stop"]) {
    action(name)[0].dispatch("click");
    await settle();
  }
  field("devtoolsSshHost").value = "exemplo.local";
  action("ssh.test")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls, [
    ["ssh.status", {}],
    ["ssh.keygen", { name: "id_ed25519" }],
    ["ssh.server.start", {}],
    ["ssh.server.stop", {}],
    ["ssh.test", { host: "exemplo.local" }],
  ]);

  mounted.selectTab("sync");
  action("sync.plan")[0].dispatch("click");
  await settle();
  assert.equal(calls.filter(([name]) => name === "sync.plan").length, 0,
    "sync sem origem/destino não chama o backend");
  field("devtoolsSyncSource").value = "/home/dono/a";
  field("devtoolsSyncDestination").value = "/home/dono/b";
  action("sync.plan")[0].dispatch("click");
  await settle();
  action("sync.apply")[0].dispatch("click");
  await settle();
  assert.equal(calls.filter(([name]) => name === "sync.apply").length, 0,
    "primeiro clique só arma a confirmação");
  assert.match(status.textContent, /confirmar/);
  action("sync.apply")[0].dispatch("click");
  await settle();
  const syncPayload = { source: "/home/dono/a", destination: "/home/dono/b" };
  assert.deepEqual(calls.filter(([name]) => name.startsWith("sync.")),
    [["sync.plan", syncPayload], ["sync.apply", syncPayload]]);
  mounted.destroy();
});

test("sem port: indisponível honesto, abas navegam, nenhuma saída inventada", async () => {
  const documentObject = createDocument();
  const mounted = mountDevtoolsControls({ document: documentObject });
  const { status, outputs, action, field } = parts(mounted);
  assert.equal(status.dataset.state, "unavailable");
  assert.match(status.textContent, /indisponível/);
  assert.equal(field("devtoolsCommitMessage").readOnly, true);
  assert.equal(field("devtoolsEditorContent").readOnly, true);
  assert.ok(action("git.status").every((button) => button.getAttribute("aria-disabled") === "true"));
  assert.equal(action("git.status")[0].disabled, false,
    "aria-disabled em vez de disabled: foco não cai");

  action("git.status")[0].dispatch("click");
  await settle();
  assert.equal(outputs.git.textContent, "");
  assert.equal(status.dataset.state, "unavailable");
  assert.equal(await mounted.invoke("git.status"), false);
  assert.equal(mounted.selectTab("editor"), true, "abas continuam navegáveis");
  mounted.destroy();
  assert.throws(
    () => mountDevtoolsControls({ document: documentObject, port: {} }),
    /devtools\(action, payload\)/,
  );
});

test("erro do port, {ok:false} e resultado malformado aparecem como erro", async () => {
  const documentObject = createDocument();
  let mode = "throw";
  const port = {
    async devtools() {
      if (mode === "throw") throw new Error("host indisponível");
      if (mode === "not-ok") {
        return { ok: false, reason: "sync-conflict", detail: "sem permissão", conflicts: [{ path: "x" }] };
      }
      return undefined;
    },
  };
  const mounted = mountDevtoolsControls({ document: documentObject, port, repo: "/repo" });
  const { status, outputs, action } = parts(mounted);

  action("git.status")[0].dispatch("click");
  await settle();
  assert.equal(status.dataset.state, "error");
  assert.match(outputs.git.textContent, /host indisponível/);

  mode = "not-ok";
  action("git.log")[0].dispatch("click");
  await settle();
  assert.equal(status.dataset.state, "error");
  assert.match(outputs.git.textContent, /sem permissão/);
  assert.match(outputs.git.textContent, /sync-conflict/, "corpo do erro in-band continua visível");

  mode = "malformed";
  action("git.log")[0].dispatch("click");
  await settle();
  assert.equal(status.dataset.state, "error");
  assert.match(outputs.git.textContent, /inválido/);
  mounted.destroy();
});

test("enquanto roda, segunda ação é recusada e foco não cai", async () => {
  const documentObject = createDocument();
  let release;
  const port = { devtools: () => new Promise((resolve) => { release = resolve; }) };
  const mounted = mountDevtoolsControls({ document: documentObject, port });
  const { status, action, field } = parts(mounted);
  const first = mounted.invoke("git.pull");
  assert.equal(status.dataset.state, "running");
  assert.equal(action("git.status")[0].getAttribute("aria-disabled"), "true");
  assert.equal(action("git.status")[0].disabled, false);
  assert.equal(field("devtoolsCommitMessage").disabled, false, "campo nunca desabilitado (OSK)");
  assert.equal(await mounted.invoke("git.status"), false);
  assert.match(status.textContent, /Aguarde/);
  release({ ok: true });
  assert.equal(await first, true);
  assert.equal(action("git.status")[0].getAttribute("aria-disabled"), "false");
  mounted.destroy();
});

test("destroy desliga listeners e conclusão tardia não escreve nada", async () => {
  const documentObject = createDocument();
  const container = documentObject.createElement("div");
  let release;
  const calls = [];
  const port = {
    devtools: (action) => { calls.push(action); return new Promise((resolve) => { release = resolve; }); },
  };
  const mounted = mountDevtoolsControls(container, { documentObject, port });
  const { outputs, action } = parts(mounted);
  const pending = mounted.invoke("git.log");
  mounted.destroy();
  assert.equal(container.children.length, 0);
  release({ output: "tarde demais" });
  assert.equal(await pending, false);
  assert.doesNotMatch(outputs.git.textContent, /tarde demais/);
  action("git.status")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls, ["git.log"]);
});

test("editor: dirty guard, revision on save, CRLF restored, truncated tree named", async () => {
  const documentObject = createDocument();
  const revision = "a".repeat(64);
  const { port, calls } = recordingPort({
    "editor.tree": () => ({
      entries: [{ path: "a.txt", type: "file" }, { path: "b.txt", type: "file" },
        { path: "link", type: "symlink" }],
      truncated: true,
    }),
    "editor.read": ({ path }) => ({
      content: path === "a.txt" ? "um\r\ndois\r\n" : "bee\n", revision,
    }),
    "editor.write": () => ({ path: "a.txt", size: 9, revision: "b".repeat(64) }),
  });
  const mounted = mountDevtoolsControls({ document: documentObject, port, initialTab: "editor" });
  const { action, field } = parts(mounted);
  const textarea = field("devtoolsEditorContent");
  action("editor.tree")[0].dispatch("click");
  await settle();
  let entries = findAll(mounted.element, (el) => el.dataset.devtoolsEditorEntry);
  assert.deepEqual(entries.map((entry) => entry.dataset.devtoolsEditorKind),
    ["file", "file", "symlink"]);
  const output = find(mounted.element, (el) => el.dataset.devtoolsOutput === "editor");
  assert.match(output.textContent, /truncada|truncated/i);

  entries[0].dispatch("click");
  await settle();
  assert.equal(textarea.value, "um\r\ndois\r\n");
  // Textarea do navegador normaliza para LF; editar e salvar restaura CRLF
  // e manda a revisão aberta.
  textarea.value = "um\ndois\ntres\n";
  textarea.dispatch("input");
  assert.equal(textarea.dataset.dirty, "true");
  // Abrir outro arquivo com dirty: primeiro clique só avisa.
  entries = findAll(mounted.element, (el) => el.dataset.devtoolsEditorEntry);
  entries[1].dispatch("click");
  await settle();
  assert.notDeepEqual(calls.at(-1), ["editor.read", { path: "b.txt" }]);
  action("editor.write")[0].dispatch("click");
  await settle();
  assert.deepEqual(calls.at(-1), ["editor.write", {
    path: "a.txt", content: "um\r\ndois\r\ntres\r\n", expectedRevision: revision,
  }]);
  assert.equal(textarea.dataset.dirty, "false");
  mounted.destroy();
});
