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
    documentObject, port, setInterval: () => 1, getTimeZone: () => "America/Sao_Paulo",
  });
  await settle();
  // The Surface runs in UTC: the hour on screen is the person's.
  assert.match(root.textContent, /10:00/);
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

test("lembrete devido vira cartão e Adiar chama o snooze do port", async () => {
  const documentObject = createDocument();
  const root = documentObject.createElement("div");
  const snoozed = [];
  const due = { eventId: "evt-1", title: "Ligar para Ana",
    occurrenceStart: "2030-03-01T09:45:00-03:00",
    remindAt: "2030-03-01T09:30:00-03:00" };
  const port = {
    list: async () => ({ events: [], contacts: [] }),
    reminders: async () => ({ delivered: true, reminders: [due], pending: [] }),
    snoozeReminder: async (id, minutes, occurrence) => {
      snoozed.push([id, minutes, occurrence]);
      return { eventId: id, occurrenceStart: occurrence,
        snoozedUntil: "2030-03-01T09:55:00-03:00" };
    },
  };
  const controls = mountCalendarContactsControls(root, {
    documentObject, port, setInterval: () => 1, clearInterval: () => {},
  });
  await settle();
  assert.match(root.textContent, /Ligar para Ana/);
  const snoozeButtons = findAll(root,
    (el) => el.tagName === "BUTTON" && el.textContent === "Adiar 10 min");
  assert.equal(snoozeButtons.length, 1);
  await snoozeButtons[0].click();
  await settle();
  assert.deepEqual(snoozed, [["evt-1", 10, "2030-03-01T09:45:00-03:00"]]);
  assert.match(root.textContent, /Lembrete adiado até 2030-03-01T09:55:00-03:00\./);
  assert.doesNotMatch(root.textContent, /Ligar para Ana/);
  controls.dispose();
});

test("lembrete pendente repetido no poll não empilha cartão duplicado", async () => {
  const documentObject = createDocument();
  const root = documentObject.createElement("div");
  const due = { eventId: "evt-2", title: "Tomar remédio",
    occurrenceStart: "2030-03-01T10:00:00-03:00",
    remindAt: "2030-03-01T09:45:00-03:00" };
  let intervalTask = null;
  const port = {
    list: async () => ({ events: [], contacts: [] }),
    reminders: async () => ({ delivered: false,
      reason: "reminder-notifier-unavailable", reminders: [], pending: [due] }),
    snoozeReminder: async () => ({}),
  };
  const controls = mountCalendarContactsControls(root, {
    documentObject, port,
    setInterval: (fn) => { intervalTask = fn; return 1; },
    clearInterval: () => {},
  });
  await settle();
  intervalTask();
  await settle();
  intervalTask();
  await settle();
  const cards = findAll(root,
    (el) => el.className === "calendar-contacts-reminder");
  assert.equal(cards.length, 1);
  assert.match(root.textContent, /Tomar remédio/);
  controls.dispose();
});

test("sem snoozeReminder no port, cartão aparece sem botão de adiar", async () => {
  const documentObject = createDocument();
  const root = documentObject.createElement("div");
  const due = { eventId: "evt-3", title: "Reunião",
    occurrenceStart: "2030-03-01T11:00:00-03:00",
    remindAt: "2030-03-01T10:45:00-03:00" };
  const port = {
    list: async () => ({ events: [], contacts: [] }),
    reminders: async () => ({ delivered: true, reminders: [due], pending: [] }),
  };
  const controls = mountCalendarContactsControls(root, {
    documentObject, port, setInterval: () => 1, clearInterval: () => {},
  });
  await settle();
  assert.match(root.textContent, /Reunião/);
  assert.equal(findAll(root,
    (el) => el.tagName === "BUTTON" && /Adiar/.test(el.textContent)).length, 0);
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
