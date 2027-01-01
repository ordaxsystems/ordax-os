import assert from "node:assert/strict";
import test from "node:test";
import { mountExternalDisks } from "../system/composition/native/owner-external-disks.mjs";
import { createTidyFileSpace } from "../system/composition/native/owner-dev-windows.mjs";

const settle = () => new Promise((resolve) => { setTimeout(resolve, 0); });

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.own = ""; this.attributes = {}; }
  set textContent(value) { this.own = value; this.children = []; }
  get textContent() { return this.own + this.children.map((child) => child.textContent).join(" "); }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(_name, run) { this.click = run; }
  append(...items) { this.children.push(...items); }
  prepend(...items) { this.children.unshift(...items); }
  replaceChildren(...items) { this.children = items; }
  removeEventListener() {}
  remove() { this.removed = true; }
  buttons() { return this.children.flatMap((child) => [...(child.tag === "button" ? [child] : []), ...child.buttons()]); }
}

function desk() {
  const state = { copy: null, chosen: null, disks: [], here: "/", went: [], refreshed: 0, posts: [], answer: null, tick: null };
  const panel = new Node("div");
  panel.ownerDocument = { hidden: false, createElement: (tag) => new Node(tag) };
  const windowRef = {
    setInterval: (run) => { state.tick = run; return 7; },
    clearInterval: (id) => { state.cleared = id; },
    fetch: async (url, options) => {
      assert.equal(url, "/__ordax/native/external-disks");
      if (options.method !== "POST") return { ok: true, json: async () => structuredClone({ disks: state.disks, copy: state.copy }) };
      state.posts.push(JSON.parse(options.body));
      return state.answer();
    },
  };
  state.bar = mountExternalDisks(windowRef, panel, {
    currentFolder: () => state.here, chosenItem: () => state.chosen, goTo: (path) => { state.went.push(path); state.here = path; }, refresh: () => { state.refreshed += 1; },
  });
  state.view = panel.children[0];
  state.press = (label) => state.view.buttons().find((item) => item.textContent === label).click();
  state.look = async () => { state.tick(); await settle(); };
  return state;
}

const fotos = { id: "sdb1-9", name: "FOTOS", size: 16e9, readOnly: false, state: "ready", folder: null };
const opened = { ...fotos, state: "open", folder: "Disco USB FOTOS" };

test("a disk shows up, opens when asked and leaves safely", async () => {
  const state = desk();
  await settle();
  assert.equal(state.view.hidden, true);
  state.disks = [fotos];
  await state.look();
  assert.equal(state.view.hidden, false);
  assert.match(state.view.textContent, /FOTOS 16 GB Abrir/);
  assert.deepEqual([state.posts, state.went], [[], []], "plugging in opens nothing");

  state.answer = () => { state.disks = [opened]; return { ok: true, json: async () => ({ folder: opened.folder }) }; };
  await state.press("Abrir");
  assert.deepEqual(state.posts, [{ action: "open", id: "sdb1-9" }]);
  assert.deepEqual(state.went, ["/Disco USB FOTOS"]);
  const space = createTidyFileSpace({ list: async (path) => ({ path, entries: [{ name: "Documentos" }] }) }, state.bar.folders);
  assert.deepEqual((await space.list("/")).entries.map(({ name }) => name), ["Disco USB FOTOS", "Documentos"]);
  assert.deepEqual((await space.list("/Documentos")).entries.map(({ name }) => name), ["Documentos"]);

  state.answer = () => ({ ok: true, json: async () => ({}) });
  await state.press("Guardar cópia dos meus arquivos");
  assert.deepEqual(state.posts.at(-1), { action: "save-mine", id: "sdb1-9" });

  state.answer = () => ({ ok: false, json: async () => ({ reason: "busy" }) });
  await state.press("Remover com segurança");
  assert.match(state.view.textContent, /ainda está em uso/);
  assert.equal(state.here, "/Disco USB FOTOS");

  state.answer = () => { state.disks = [fotos]; return { ok: true, json: async () => ({ folder: null }) }; };
  await state.press("Remover com segurança");
  assert.match(state.view.textContent, /Já pode tirar “FOTOS”/);
  assert.equal(state.here, "/", "nobody is left inside a folder that is gone");
  state.bar.destroy();
  assert.deepEqual([state.cleared, state.view.removed], [7, true]);
});

test("a disk pulled out without warning takes its folder away", async () => {
  const state = desk();
  state.disks = [opened];
  await state.look();
  state.here = "/Disco USB FOTOS/2024";
  state.disks = [];
  await state.look();
  assert.deepEqual([state.went.at(-1), state.view.hidden, state.bar.folders()], ["/", true, []]);
});

test("a Windows disk is explained, never offered", async () => {
  const state = desk();
  state.disks = [{ ...fotos, state: "ntfs" }];
  await state.look();
  assert.match(state.view.textContent, /formato NTFS, do Windows/);
  assert.doesNotMatch(state.view.textContent, /Abrir/);
});

test("a Windows disk is written to only when Windows let go, and never when it is worn", async () => {
  const state = desk();
  state.disks = [{ ...opened, folder: "Disco do Windows", readOnly: true, windows: true }];
  await state.look();
  assert.match(state.view.textContent, /Windows, só para copiar/);
  assert.doesNotMatch(state.view.textContent, /Guardar cópia|defeito/);
  for (const [reason, said] of [["windows", /escolha Reiniciar \(não Desligar\)/], ["dirty", /deixe ele conferir/], ["worn", /não grava nele/], ["slow", /demorando/]]) {
    state.answer = () => ({ ok: false, json: async () => ({ reason }) });
    await state.press("Permitir gravar");
    await state.look();
    assert.match(state.view.textContent, said);
  }
  state.answer = () => {
    state.disks[0].readOnly = false;
    return { ok: true, json: async () => ({ folder: "Disco do Windows" }) };
  };
  await state.press("Permitir gravar");
  await state.look();
  assert.deepEqual(state.posts.at(-1), { action: "write", id: "sdb1-9" });
  assert.match(state.view.textContent, /Agora você pode gravar/);
  assert.doesNotMatch(state.view.textContent, /só para copiar/);

  Object.assign(state.disks[0], { readOnly: true, stopped: true, worn: true });
  await state.look();
  assert.match(state.view.textContent, /O disco deu erro, e o OrdaX parou de gravar/);
  assert.ok(!state.view.buttons().some((item) => item.textContent === "Permitir gravar"));
});

test("out of a worn disk a copy is a rescue", async () => {
  const state = desk();
  state.disks = [{ ...opened, folder: "Disco do Windows", readOnly: true, windows: true, worn: true }, opened];
  await state.look();
  state.chosen = "/Disco do Windows/Users";
  state.bar.look();
  assert.ok(!state.view.buttons().some((item) => item.textContent === "Recortar"));
  state.press("Copiar");
  state.here = "/Disco USB FOTOS";
  state.answer = () => {
    state.copy = { name: "Users", to: state.here, bytes: 5e6, skipped: 2, state: "running", rescue: true };
    return { ok: true, json: async () => ({}) };
  };
  await state.press("Resgatar “Users” aqui");
  assert.deepEqual(state.posts, [{ action: "rescue", path: "/Disco do Windows/Users", to: "/Disco USB FOTOS" }]);
  assert.match(state.view.textContent, /Resgatando “Users”… 5 MB, 2 sem ler/);
  state.copy = { ...state.copy, state: "failed" };
  await state.look();
  assert.match(state.view.textContent, /continua de onde parou/);
  assert.ok(state.view.buttons().some((item) => item.textContent === "Resgatar “Users” aqui"));
});

test("a disk that does not answer is only named", async () => {
  const state = desk();
  state.disks = [{ ...fotos, state: "slow" }, { ...fotos, id: "sda1-1", state: "broken" }];
  await state.look();
  assert.match(state.view.textContent, /não está respondendo.*não consegue ler este disco/);
  assert.doesNotMatch(state.view.textContent, /Abrir/);
});

test("a disk locked by BitLocker says so", async () => {
  const state = desk();
  state.disks = [{ ...fotos, readOnly: true, state: "bitlocker" }];
  await state.look();
  assert.match(state.view.textContent, /trancado pelo BitLocker/);
  assert.doesNotMatch(state.view.textContent, /Abrir/);
});

test("copy, cut and paste carry a file or a folder anywhere, with progress and an end", async () => {
  const state = desk();
  state.disks = [opened];
  await state.look();
  const labels = () => state.view.buttons().map((item) => item.textContent).filter((text) => /^(Copiar|Recortar|Colar)/.test(text));
  assert.deepEqual(labels(), []);
  state.chosen = "/Disco USB FOTOS";
  state.bar.look();
  assert.deepEqual(labels(), [], "a whole disk is not carried");
  state.chosen = "/Imagens/férias";
  state.bar.look();
  assert.deepEqual(labels(), ["Copiar", "Recortar"]);
  state.press("Copiar");
  assert.deepEqual(labels(), ["Copiar", "Recortar", "Colar “férias” aqui"]);
  state.here = "/Imagens/férias/2024";
  await state.press("Colar “férias” aqui");
  assert.match(state.view.textContent, /para dentro dela mesma/);
  assert.deepEqual(state.posts, []);
  state.here = "/Disco USB FOTOS";

  state.copy = { name: "antiga", to: "/", bytes: 1, skipped: 0, state: "done" };
  await state.look();
  assert.doesNotMatch(state.view.textContent, /antiga/, "an old copy is not news");
  state.answer = () => {
    state.copy = { name: "férias", to: "/Disco USB FOTOS", bytes: 320e6, skipped: 0, state: "running" };
    return { ok: true, json: async () => ({}) };
  };
  await state.press("Colar “férias” aqui");
  assert.deepEqual(state.posts, [{ action: "paste", path: "/Imagens/férias", to: "/Disco USB FOTOS", move: false }]);
  assert.match(state.view.textContent, /Copiando “férias”… 320 MB Parar/);
  state.here = "/Disco USB FOTOS";
  state.copy = { ...state.copy, state: "done", skipped: 2 };
  const before = state.refreshed;
  await state.look();
  assert.match(state.view.textContent, /“férias” foi copiado\. 2 itens ficaram de fora\./);
  assert.equal(state.refreshed, before + 1);

  state.chosen = "/Disco USB FOTOS/filme.mkv";
  state.bar.look();
  state.press("Recortar");
  state.here = "/Documentos";
  state.answer = () => ({ ok: false, json: async () => ({ reason: "copying" }) });
  await state.press("Colar “filme.mkv” aqui");
  assert.match(state.view.textContent, /Já existe uma cópia em andamento/);
  assert.ok(labels().includes("Colar “filme.mkv” aqui"), "a refused paste can be tried again");
  state.answer = () => { state.copy = { ...state.copy, state: "running" }; return { ok: true, json: async () => ({}) }; };
  await state.press("Colar “filme.mkv” aqui");
  assert.deepEqual(state.posts.at(-1), { action: "paste", path: "/Disco USB FOTOS/filme.mkv", to: "/Documentos", move: true });
  assert.deepEqual(labels(), ["Copiar", "Recortar"], "what was cut is pasted once");
  await state.press("Parar");
  assert.deepEqual(state.posts.at(-1), { action: "stop-copy" });
});
