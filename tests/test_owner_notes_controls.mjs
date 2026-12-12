import assert from "node:assert/strict";
import test from "node:test";
import { mountOwnerNotesControls } from "../system/surface/ui/owner-notes-controls.mjs";
import { createOwnerSystemPorts } from "../system/composition/native/owner-direct.mjs";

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
    this.value = "";
    this.textContent = "";
    this.checked = false;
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
    this.listeners.set(name, (this.listeners.get(name) ?? []).filter((e) => e !== listener));
  }
  dispatch(name, event = {}) {
    const full = { target: this, preventDefault() {}, ...event };
    for (const listener of this.listeners.get(name) ?? []) listener(full);
    return full;
  }
}

const createDocument = () => {
  const documentObject = {
    createElement: (tag) => new FakeElement(documentObject, tag),
  };
  return documentObject;
};
function findAll(root, predicate, found = []) {
  if (predicate(root)) found.push(root);
  for (const child of root.children) findAll(child, predicate, found);
  return found;
}
const find = (root, predicate) => findAll(root, predicate)[0] ?? null;
const settle = async () => { await Promise.resolve(); await new Promise((r) => setTimeout(r, 0)); };

function fakePort() {
  const state = { notes: [], tasks: [] };
  let next = 0;
  const calls = [];
  return {
    calls,
    state,
    async list(query) {
      calls.push(["list", query]);
      const match = (item) => !query || item.title.includes(query);
      return { notes: state.notes.filter(match), tasks: state.tasks.filter(match) };
    },
    async createNote(title, body) {
      const note = { id: `n${++next}`, title, body };
      state.notes.push(note);
      return { note };
    },
    async updateNote(id, fields) {
      Object.assign(state.notes.find((n) => n.id === id), fields);
      return {};
    },
    async deleteNote(id) {
      state.notes = state.notes.filter((n) => n.id !== id);
      return {};
    },
    async createTask(title, due) {
      const task = { id: `t${++next}`, title, due, done: false };
      state.tasks.push(task);
      return { task };
    },
    async updateTask(id, fields) {
      Object.assign(state.tasks.find((t) => t.id === id), fields);
      return {};
    },
    async deleteTask(id) {
      state.tasks = state.tasks.filter((t) => t.id !== id);
      return {};
    },
    async exportMarkdown() {
      return { path: "/state/ordax/exports/notas-tarefas-x.md", markdown: "# Notas e tarefas\n" };
    },
  };
}

test("owner notes UI: create note/task, toggle done, search, export", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const port = fakePort();
  const mounted = mountOwnerNotesControls(root, { documentObject, port });
  await settle();
  const el = mounted.element;
  const byDataset = (key) => find(el, (node) => node.dataset[key] === "true");

  byDataset("notesNoteTitle").value = "Ideia";
  byDataset("notesNoteBody").value = "corpo";
  byDataset("notesSaveNote").dispatch("click");
  await settle();
  assert.equal(port.state.notes.length, 1);
  assert.ok(find(el, (node) => node.dataset.noteId === "n1"));

  // Editar carrega no formulário e salva por cima.
  find(el, (node) => node.dataset.notesEditNote === "n1").dispatch("click");
  assert.equal(byDataset("notesNoteTitle").value, "Ideia");
  byDataset("notesNoteTitle").value = "Ideia 2";
  byDataset("notesSaveNote").dispatch("click");
  await settle();
  assert.equal(port.state.notes[0].title, "Ideia 2");
  assert.equal(port.state.notes.length, 1);

  byDataset("notesTaskTitle").value = "boot";
  byDataset("notesTaskDue").value = "2026-12-14";
  byDataset("notesAddTask").dispatch("click");
  await settle();
  assert.equal(port.state.tasks[0].due, "2026-12-14");
  const checkbox = find(el, (node) => node.dataset.notesTaskDone);
  checkbox.checked = true;
  checkbox.dispatch("change");
  await settle();
  assert.equal(port.state.tasks[0].done, true);

  byDataset("notesSearch").value = "boot";
  byDataset("notesSearchButton").dispatch("click");
  await settle();
  assert.deepEqual(port.calls.at(-1), ["list", "boot"]);
  assert.equal(find(el, (node) => node.dataset.noteId), null);

  byDataset("notesExport").dispatch("click");
  await settle();
  assert.equal(byDataset("notesExportOutput").hidden, false);
  assert.match(byDataset("notesExportOutput").value, /Notas e tarefas/);
  const status = find(el, (node) => node.getAttribute("role") === "status");
  assert.match(status.textContent, /notas-tarefas-x\.md/);

  find(el, (node) => node.dataset.notesDeleteTask).dispatch("click");
  await settle();
  assert.equal(port.state.tasks.length, 0);
  mounted.destroy();
  assert.equal(root.children.length, 0);
});

test("owner notes UI: overdue task is flagged, current and done are not", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const port = fakePort();
  port.state.tasks.push(
    { id: "t-old", title: "vencida", due: "2020-01-01", done: false, overdue: true },
    { id: "t-next", title: "futura", due: "2999-01-01", done: false, overdue: false },
    { id: "t-done", title: "feita", due: "2020-01-01", done: true, overdue: false },
  );
  const mounted = mountOwnerNotesControls(root, { documentObject, port });
  await settle();
  const el = mounted.element;
  const labelOf = (item) => find(item, (node) => node.className === "ordax-owner-notes-item-title");
  const oldItem = find(el, (node) => node.dataset.taskId === "t-old");
  assert.equal(oldItem.dataset.overdue, "true");
  assert.match(labelOf(oldItem).textContent, /atrasada/);
  for (const id of ["t-next", "t-done"]) {
    const item = find(el, (node) => node.dataset.taskId === id);
    assert.equal(item.dataset.overdue, undefined);
    assert.doesNotMatch(labelOf(item).textContent, /atrasada/);
  }
  mounted.destroy();
});

test("owner notes UI without port is honestly unavailable", async () => {
  const documentObject = createDocument();
  const mounted = mountOwnerNotesControls({ documentObject, port: null });
  await settle();
  const status = find(mounted.element, (node) => node.getAttribute("role") === "status");
  assert.equal(status.dataset.state, "unavailable");
  assert.match(status.textContent, /indisponíveis/);
});

test("owner system ports expose notesTasks against the loopback endpoint", async () => {
  const requests = [];
  const windowRef = {
    fetch: async (path, init) => {
      requests.push([path, init?.body ? JSON.parse(init.body) : null]);
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
  };
  const ports = createOwnerSystemPorts(windowRef);
  await ports.notesTasks.list("reunião", "tasks");
  await ports.notesTasks.createTask("boot", "2026-12-14");
  await ports.notesTasks.exportMarkdown();
  assert.equal(requests[0][0],
    `/__ordax/native/owner-notes?q=${encodeURIComponent("reunião")}&kind=tasks`);
  assert.deepEqual(requests[1], ["/__ordax/native/owner-notes",
    { action: "create-task", title: "boot", due: "2026-12-14", body: "" }]);
  assert.deepEqual(requests[2][1], { action: "export" });
});

test("owner notes UI: editing a task updates title/due in place, new-task cancels", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const port = fakePort();
  const mounted = mountOwnerNotesControls(root, { documentObject, port });
  await settle();
  const el = mounted.element;
  const byDataset = (key) => find(el, (node) => node.dataset[key] === "true");

  byDataset("notesTaskTitle").value = "boot";
  byDataset("notesTaskDue").value = "2026-12-14";
  byDataset("notesAddTask").dispatch("click");
  await settle();
  const checkbox = find(el, (node) => node.dataset.notesTaskDone);
  checkbox.checked = true;
  checkbox.dispatch("change");
  await settle();

  find(el, (node) => node.dataset.notesEditTask === "t1").dispatch("click");
  assert.equal(byDataset("notesTaskTitle").value, "boot");
  assert.equal(byDataset("notesTaskDue").value, "2026-12-14");
  assert.equal(byDataset("notesAddTask").textContent, "Salvar tarefa");
  byDataset("notesTaskTitle").value = "boot corrigido";
  byDataset("notesTaskDue").value = "";
  byDataset("notesAddTask").dispatch("click");
  await settle();
  assert.equal(port.state.tasks.length, 1);
  assert.equal(port.state.tasks[0].title, "boot corrigido");
  assert.equal(port.state.tasks[0].due, null);
  assert.equal(port.state.tasks[0].done, true);
  assert.equal(byDataset("notesAddTask").textContent, "Adicionar tarefa");

  // Nova tarefa cancela a edição: salvar cria outra em vez de sobrescrever.
  find(el, (node) => node.dataset.notesEditTask === "t1").dispatch("click");
  byDataset("notesNewTask").dispatch("click");
  assert.equal(byDataset("notesTaskTitle").value, "");
  byDataset("notesTaskTitle").value = "outra";
  byDataset("notesAddTask").dispatch("click");
  await settle();
  assert.equal(port.state.tasks.length, 2);
  assert.equal(port.state.tasks[0].title, "boot corrigido");
  mounted.destroy();
});

test("owner notes UI: a stale search response never overwrites the current search", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const pending = [];
  const port = {
    list(query) { return new Promise((resolve) => pending.push({ query, resolve })); },
  };
  const mounted = mountOwnerNotesControls(root, { documentObject, port });
  await settle();
  const el = mounted.element;
  const byDataset = (key) => find(el, (node) => node.dataset[key] === "true");
  pending.shift().resolve({ notes: [{ id: "a", title: "Alpha" }, { id: "b", title: "Beta" }], tasks: [] });
  await settle();

  byDataset("notesSearch").value = "Alpha";
  byDataset("notesSearchButton").dispatch("click");
  byDataset("notesSearch").value = "Beta";
  byDataset("notesSearchButton").dispatch("click");
  await settle();
  assert.deepEqual(pending.map((entry) => entry.query), ["Alpha", "Beta"]);
  // A busca nova resolve primeiro; a atrasada chega depois e é descartada.
  pending[1].resolve({ notes: [{ id: "b", title: "Beta" }], tasks: [] });
  await settle();
  pending[0].resolve({ notes: [{ id: "a", title: "Alpha" }], tasks: [] });
  await settle();
  assert.deepEqual(findAll(el, (node) => node.dataset.noteId).map((node) => node.dataset.noteId), ["b"]);
  mounted.destroy();
});

test("owner notes UI: a stale search failure never overwrites the current search", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const pending = [];
  const port = {
    list(query) { return new Promise((resolve, reject) => pending.push({ query, resolve, reject })); },
  };
  const mounted = mountOwnerNotesControls(root, { documentObject, port });
  await settle();
  const el = mounted.element;
  const byDataset = (key) => find(el, (node) => node.dataset[key] === "true");
  pending.shift().resolve({ notes: [{ id: "a", title: "Alpha" }], tasks: [] });
  await settle();

  byDataset("notesSearch").value = "Alpha";
  byDataset("notesSearchButton").dispatch("click");
  byDataset("notesSearch").value = "Beta";
  byDataset("notesSearchButton").dispatch("click");
  await settle();
  pending[1].resolve({ notes: [{ id: "b", title: "Beta" }], tasks: [] });
  await settle();
  pending[0].reject(new Error("notes-store-corrupt"));
  await settle();
  assert.deepEqual(findAll(el, (node) => node.dataset.noteId).map((node) => node.dataset.noteId), ["b"]);
  const status = find(el, (node) => node.getAttribute("role") === "status");
  assert.notEqual(status.dataset.state, "error");
  mounted.destroy();
});
