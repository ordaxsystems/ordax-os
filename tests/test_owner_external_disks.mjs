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
  remove() { this.removed = true; }
  buttons() { return this.children.flatMap((child) => [...(child.tag === "button" ? [child] : []), ...child.buttons()]); }
}

function desk() {
  const state = { disks: [], here: "/", went: [], refreshed: 0, posts: [], answer: null, tick: null };
  const panel = new Node("div");
  panel.ownerDocument = { hidden: false, createElement: (tag) => new Node(tag) };
  const windowRef = {
    setInterval: (run) => { state.tick = run; return 7; },
    clearInterval: (id) => { state.cleared = id; },
    fetch: async (url, options) => {
      assert.equal(url, "/__ordax/native/external-disks");
      if (options.method !== "POST") return { ok: true, json: async () => structuredClone({ disks: state.disks }) };
      state.posts.push(JSON.parse(options.body));
      return state.answer();
    },
  };
  state.bar = mountExternalDisks(windowRef, panel, {
    currentFolder: () => state.here, goTo: (path) => { state.went.push(path); state.here = path; }, refresh: () => { state.refreshed += 1; },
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
  assert.equal(state.view.buttons().length, 0);
});
