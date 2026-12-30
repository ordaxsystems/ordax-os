import assert from "node:assert/strict";
import test from "node:test";
import { addressOf, isRisky, whereTo } from "../system/services/ask/devices.mjs";
import { DEVICES_COPY, createOrders } from "../system/services/ask/orders.mjs";
import { createRemote } from "../system/services/ask/remote.mjs";
import { createAsk } from "../system/services/ask/requests.mjs";
import { createAskDevicesForm } from "../system/surface/ui/ask-devices.mjs";

const NOTE = { id: "n", name: "OrdaX Notebook Inspiron 15", kind: "notebook", nicknames: ["da sala"], on: true, here: true };
const PC = { id: "p", name: "OrdaX PC B450M", kind: "computador", nicknames: ["Escritório"], on: true, here: false };
const PHONE = { id: "c", name: "Celular samsung SM-A155M", kind: "celular", nicknames: [], on: false, here: false };
const ALL = [NOTE, PC, PHONE];

test("the device is read at the start or at the end, by kind, name or nickname", () => {
  for (const [text, id, order] of [
    ["no notebook, abre o bloco de notas", "n", "abre o bloco de notas"],
    ["No meu notebook abre o YouTube", "n", "abre o YouTube"],
    ["abre o bloco de notas no notebook.", "n", "abre o bloco de notas"],
    ["abre o youtube no celular por favor", "c", "abre o youtube"],
    ["volume 50 no pc", "p", "volume 50"],
    ["aumenta o som lá no computador", "p", "aumenta o som"],
    ["Notebook, abre o Drive", "n", "abre o Drive"],
    ["OrdaX, no notebook abre o drive", "n", "abre o drive"],
    ["no escritório, abre https://A.com/Bc", "p", "abre https://A.com/Bc"],
    ["abre o Gmail no OrdaX PC B450M", "p", "abre o Gmail"],
    ["Abra o navegador no computador na página do Google", "p", "Abra o navegador na página do Google"],
    ["Oi, quero que você abra no computador, na internet, a página do Google", "p", "Oi, quero que você abra na internet, a página do Google"],
    ["abre no notebook o bloco de notas", "n", "abre o bloco de notas"],
    ["quanta memória livre tem no notebook?", "n", "quanta memória livre tem"],
  ]) assert.deepEqual(addressOf(text, ALL), { ids: [id], text: order }, text);
});

test("a device that is only the subject is not an address", () => {
  for (const text of ["abre um texto no computador do João", "escreve no computador um poema", "abre um tutorial para instalar no notebook o windows", "um texto sobre o notebook", "escreve um texto sobre o notebook", "faz um vídeo sobre jogos no celular", "mostra um vídeo sobre jogos no celular",
    "quero um aplicativo de calculadora no celular", "como faço para tirar print no notebook?", "abre um tutorial para instalar windows no notebook",
    "No notebook é melhor usar Linux?", "o notebook está lento", "procura um notebook", "no celular", "abre o youtube", "", "cria uma imagem de um gato no computador"]) {
    assert.equal(addressOf(text, ALL), null, text);
  }
  assert.equal(addressOf("no notebook, abre x", []), null);
});

test("two that fit stay two; without a desktop computer, the computer is the notebook", () => {
  assert.deepEqual(addressOf("no pc abre o drive", [...ALL, { ...PC, id: "p2", name: "Outro", nicknames: [] }]).ids, ["p", "p2"]);
  assert.deepEqual(addressOf("no computador abre o drive", [NOTE, PHONE]).ids, ["n"]);
  assert.deepEqual(addressOf("no pc da sala abre o drive", [{ ...PC, nicknames: ["pc da sala"] }, { ...PC, id: "p2", name: "Outro", nicknames: [] }]).ids, ["p"]);
});

test("the usual device only gets what is an order", () => {
  const isOrder = (text) => text.startsWith("abre");
  const known = { devices: ALL, main: "p" };
  assert.deepEqual(whereTo("abre o drive", known, isOrder), { device: "p" });
  assert.equal(whereTo("quero um vídeo", known, isOrder), null);
  assert.equal(whereTo("abre o drive", { ...known, main: "n" }, isOrder), null);
  assert.deepEqual(whereTo("no notebook, abre o drive", known, isOrder), { here: true, text: "abre o drive" });
  assert.deepEqual(whereTo("no celular, abre o drive", known, isOrder), { device: true });
  assert.equal(whereTo("no celular, abre o drive", null, isOrder), null);
});

function screen({ main = null, on = true } = {}) {
  const sent = [];
  const opened = [];
  const orders = createOrders({ send: async (message) => {
    sent.push(message);
    if (message.action === "devices") return { devices: ALL, main };
    if (message.action === "news") return { paired: true, on, name: "ChatGPT", waiting: 0, orders: [] };
    if (message.device && message.device !== "este") return { id: "1", text: message.text, name: "Computador", state: "respondido", reply: "Abri youtube no Computador.", error: null, job: null, finished: true, device: "Computador", direct: true };
    return on || message.device ? { id: "2", text: message.text, name: "ChatGPT", state: "esperando", reply: null, error: null, job: null, finished: false, device: null, direct: false } : null;
  } });
  const ask = createAsk({ ports: {}, orders, actions: { openApp: (id) => { opened.push(id); return id !== "store"; }, openSite: (url) => { opened.push(url); } }, brain: async ({ text }) => ({ reply: `api: ${text}` }) });
  return { sent, opened, orders, ask };
}

test("an order for this device never leaves it when the rules know it", async () => {
  const { sent, opened, orders, ask } = screen({ main: "p" });
  await orders.learn();
  assert.equal((await ask("no notebook, abre o bloco de notas")).text, "Abrindo Bloco de notas.");
  assert.deepEqual([opened, sent.length], [["notes"], 1]);
  await ask("no notebook, escreve um poema");
  assert.deepEqual(sent.at(-1), { action: "send", text: "no notebook, escreve um poema" });
});

test("an order for another device goes to it, even when the API answers here", async () => {
  const { sent, opened, orders, ask } = screen({ main: "p", on: false });
  await orders.learn();
  const reply = await ask("no PC, abre o youtube");
  assert.deepEqual([reply.text, reply.busy, opened], ["Abri youtube no Computador.", false, []]);
  assert.deepEqual(sent.at(-1), { action: "send", text: "no PC, abre o youtube", device: true });
  await ask("abre o youtube");
  assert.deepEqual(sent.at(-1), { action: "send", text: "abre o youtube", device: "p" });
  assert.equal((await ask("me conta uma curiosidade")).text, "api: me conta uma curiosidade");
  assert.equal((await ask("no notebook, me conta uma curiosidade")).text, "api: me conta uma curiosidade");
});

test("what comes from another device: runs, waits for the click here, or is not understood", async () => {
  const { sent, opened, ask, orders } = screen();
  await orders.look();
  const at = "no Notebook";
  assert.deepEqual(await ask.fromDevice({ text: "abre o bloco de notas", at }), { understood: true, done: true, text: "Abri Bloco de notas no Notebook." });
  assert.deepEqual(await ask.fromDevice({ text: "abre a loja", at }), { understood: true, done: false, text: "Loja não está disponível agora." });
  assert.deepEqual(await ask.fromDevice({ text: "me conta uma curiosidade", at }), { understood: false });
  assert.equal(opened.length, 2);
  const before = sent.length;
  for (const text of ["apaga o arquivo contrato", "instala o chrome", "manda mensagem para a Ana", "paga a conta de luz", "abre o zap e manda oi"]) {
    const { understood, done, text: said, reply } = await ask.fromDevice({ text, at });
    assert.deepEqual([understood, done, said, reply.choices.length], [true, false, "Falta confirmar na tela (no Notebook).", 2], text);
  }
  assert.equal(sent.length, before, "nothing left before the click");
  const { reply } = await ask.fromDevice({ text: "instala o chrome", at });
  await reply.choices[0].run();
  assert.deepEqual(sent.at(-1), { action: "send", text: "instala o chrome", device: "este" });
  for (const text of ["desliga o computador", "reinicia", "apaga tudo"]) {
    const answer = await ask.fromDevice({ text, at });
    assert.deepEqual([answer.done, answer.reply], [false, undefined], text);
    assert.match(answer.text, /^Por segurança/);
  }
  const wifi = await ask.fromDevice({ text: "desliga o wifi", at });
  assert.deepEqual([wifi.done, wifi.reply.choices[0].label], [false, "Desligar o Wi-Fi"]);
});

test("the receiver answers each order once, says where it came from, and respects the screen", async () => {
  const said = [];
  const notices = [];
  let blocked = false;
  let free = true;
  const queue = [];
  const remote = createRemote({
    send: async (message) => (message.action === "take" ? queue.shift() ?? null : said.push(message)),
    run: async ({ text }) => (text === "quebra" ? Promise.reject(new Error("x")) : text === "?" ? { understood: false }
      : text === "apaga" ? { understood: true, done: false, text: "Falta confirmar.", reply: { text: "Quer?" } } : { understood: true, done: true, text: "Feito." }),
    show: () => free, notice: (notice) => notices.push(notice), isBlocked: () => blocked,
  });
  const give = async (text) => { queue.push({ paired: true, waited: true, request: { id: "a", text, from: "Celular", at: "no PC" } }); assert.equal(await remote.step(), 0); return said.at(-1); };
  assert.deepEqual(await give("abre"), { action: "answer", id: "a", understood: true, done: true, text: "Feito." });
  assert.deepEqual(notices, [{ title: "Pedido de Celular", message: "“abre”. Feito." }]);
  assert.equal((await give("?")).understood, false);
  assert.equal(notices.length, 1);
  assert.equal((await give("apaga")).text, "Falta confirmar.");
  assert.match(notices[1].message, /Confirme na tela inicial/);
  assert.equal((await give("quebra")).done, false);
  free = false;
  assert.match((await give("apaga")).text, /Nada foi feito/);
  blocked = true;
  assert.match((await give("abre")).text, /bloqueada \(no PC\)\. Nada foi feito/);
  assert.equal(await remote.step(), 5_000);
  queue.push({ paired: false });
  assert.equal(await remote.step(), 30_000);
});

test("risky orders, and the ones that only look alike", () => {
  for (const text of ["apaga o arquivo x", "manda mensagem para Ana", "instala o chrome", "desliga", "compra pão", "por favor paga a conta"]) assert.equal(isRisky(text), true, text);
  for (const text of ["abre o drive", "volume 50", "toca uma música", "compartilha a tela"]) assert.equal(isRisky(text), false, text);
});

test("the form keeps the usual device and the nicknames", async () => {
  const made = [];
  const documentObject = { createElement: (tag) => {
    const listeners = {};
    const element = { tag, children: [], append(...parts) { this.children.push(...parts); }, setAttribute() {}, addEventListener: (type, handler) => { listeners[type] = handler; }, fire: (type) => listeners[type]({ preventDefault() {} }) };
    made.push(element);
    return element;
  } };
  let saved;
  let ended;
  const { form } = createAskDevicesForm(documentObject, { devices: ALL, main: "p", copy: DEVICES_COPY, save: async (changes) => { saved = changes; return { text: "ok" }; } }, { finish: (reply) => { ended = reply; }, cancel() {} });
  const selects = made.filter((element) => element.tag === "select");
  assert.equal(selects[0].value, "p");
  selects[0].value = "";
  made.find((element) => element.tag === "input").value = " sala , trabalho,";
  await form.fire("submit");
  assert.equal(saved.main, null);
  assert.deepEqual(saved.names[0], { id: "n", kind: "notebook", nicknames: ["sala", "trabalho"] });
  assert.deepEqual(ended, { text: "ok" });
});
