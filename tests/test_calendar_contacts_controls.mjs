import assert from "node:assert/strict";
import test from "node:test";
import { mountCalendarContactsControls } from "../system/surface/ui/calendar-contacts-controls.mjs";

class FakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.listeners = new Map();
    this.attributes = new Map();
    this.className = "";
    this.value = "";
    this._text = "";
  }
  set textContent(value) { this._text = String(value); if (!value) this.children = []; }
  get textContent() {
    return this._text + this.children.map((child) => child.textContent).join("");
  }
  append(...elements) { this.children.push(...elements); }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  addEventListener(name, listener) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(listener);
  }
  async click() {
    for (const listener of this.listeners.get("click") ?? []) await listener({});
  }
}

function createDocument() {
  const documentObject = {
    createElement: (tag) => new FakeElement(documentObject, tag),
  };
  return documentObject;
}
const findAll = (root, predicate, found = []) => {
  if (predicate(root)) found.push(root);
  for (const child of root.children) findAll(child, predicate, found);
  return found;
};
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

test("sem port diz indisponível, sem fingir", () => {
  const documentObject = createDocument();
  const root = documentObject.createElement("div");
  mountCalendarContactsControls(root, { documentObject, port: null });
  assert.match(root.textContent, /indisponíveis neste host/);
});

test("lista, cria evento/contato e exporta ICS pelo port", async () => {
  const documentObject = createDocument();
  const root = documentObject.createElement("div");
  const calls = [];
  const port = {
    list: async () => ({
      events: [{ id: "evt-1", title: "Consulta", start: "2030-03-01T10:00:00-03:00" }],
      contacts: [{ id: "ct-1", name: "Ana", phones: ["9999"], emails: [] }],
    }),
    createEvent: async (event) => { calls.push(["event", event]); },
    createContact: async (contact) => { calls.push(["contact", contact]); },
    deleteEvent: async () => {}, deleteContact: async () => {},
    importIcs: async () => ({ imported: 1, updated: 0, skipped: 0 }),
    exportIcs: async () => ({ text: "BEGIN:VCALENDAR" }),
    importVcard: async () => ({ imported: 0, updated: 0, skipped: 0 }),
    exportVcard: async () => ({ text: "" }),
    reminders: async () => ({ delivered: true }),
  };
  const controls = mountCalendarContactsControls(root, {
    documentObject, port, setInterval: () => 1,
  });
  await settle();
  assert.match(root.textContent, /Consulta/);
  assert.match(root.textContent, /Ana — 9999/);
  const inputs = findAll(root, (el) => el.tagName === "INPUT");
  inputs[0].value = "Dentista";
  inputs[1].value = "2030-03-02T09:00";
  inputs[2].value = "Beto";
  inputs[3].value = "beto@example.com";
  const buttons = findAll(root, (el) => el.tagName === "BUTTON");
  await buttons.find((b) => b.textContent === "Adicionar evento").click();
  await buttons.find((b) => b.textContent === "Adicionar contato").click();
  assert.deepEqual(calls, [
    ["event", { title: "Dentista", start: "2030-03-02T09:00", reminderMinutes: 15 }],
    ["contact", { name: "Beto", emails: ["beto@example.com"] }],
  ]);
  await buttons.find((b) => b.textContent === "Exportar .ics").click();
  const transfer = findAll(root, (el) => el.tagName === "TEXTAREA")[0];
  assert.equal(transfer.value, "BEGIN:VCALENDAR");
  controls.dispose();
});

test("erro do host aparece nomeado", async () => {
  const documentObject = createDocument();
  const root = documentObject.createElement("div");
  const port = { list: async () => { throw new Error("calendar-contacts-store-corrupt"); } };
  mountCalendarContactsControls(root, { documentObject, port, setInterval: () => 1 });
  await settle();
  assert.match(root.textContent, /Erro: calendar-contacts-store-corrupt/);
});
