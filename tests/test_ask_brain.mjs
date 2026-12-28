import assert from "node:assert/strict";
import test from "node:test";
import { askBrain } from "../system/composition/native/owner-ask.mjs";
import { ACTIONS, checkAction } from "../system/services/ask/actions.mjs";
import { INSTRUCTIONS, createTextBrain, readDecision } from "../system/services/ask/brain.mjs";
import { createFileActions } from "../system/services/ask/files.mjs";
import { createAsk, explainFailure } from "../system/services/ask/requests.mjs";

function device(decision) {
  const log = [];
  const asked = [];
  const ports = {
    now: () => "domingo, 27 de dezembro de 2026 às 10:00",
    audio: {
      read: async () => ({ available: true, defaultOutputId: "speaker", outputs: [{ id: "speaker", name: "Alto-falante", muted: false, volumePercent: 40 }] }),
      setVolume: async (_id, value) => { log.push(["volume", value]); },
      setMuted: async (_id, value) => { log.push(["mute", value]); },
    },
    networkStatus: { read: async () => ({ interfaces: [{ name: "wlan0", kind: "wifi", state: "connected", signalDbm: -52 }] }) },
    networkManagement: {
      status: async () => ({ currentSsid: "Casa" }),
      scan: async () => ({ networks: [{ ssid: "Casa" }] }),
      reconnect: async () => { log.push(["wifi-on"]); },
      disconnect: async () => { log.push(["wifi-off"]); },
    },
    metrics: { read: async () => null },
    readHealth: async () => null,
    fileSearch: { search: async () => [{ name: "contrato.txt", path: "Documentos/contrato.txt" }] },
  };
  const actions = {
    openApp: (id) => { log.push(["app", id]); },
    openSite: (url) => { log.push(["site", url]); },
    openFolder: (path) => { log.push(["folder", path]); },
  };
  const brain = decision === undefined ? undefined : async (question) => {
    asked.push(question);
    if (decision instanceof Error) throw decision;
    return decision;
  };
  const files = createFileActions({ setup: () => null, openFolder: actions.openFolder, send: async (message) => (
    message.action === "list-folder" ? { path: "/Downloads", total: 0, entries: [] }
      : message.action === "read-file" ? { path: "/Downloads/a.txt", text: "Uma lista.", part: false }
        : { ticket: "t", steps: [{ do: "create", from: null, to: "/Documentos/a", inside: null }] }) });
  return { ask: createAsk({ ports, actions, brain, files }), log, asked };
}
const QUESTION = "me conta uma curiosidade";

test("without a configured AI the answer is exactly the old one", async () => {
  const plain = await device().ask(QUESTION);
  const unset = await device(null).ask(QUESTION);
  assert.equal(plain.text, "Ainda não sei fazer isso. Posso pesquisar para você:");
  assert.deepEqual(JSON.parse(JSON.stringify(unset)), JSON.parse(JSON.stringify(plain)));
});

test("what the rules understand never reaches the AI", async () => {
  const { ask, asked, log } = device({ reply: "x" });
  for (const said of ["volume 30", "abrir o youtube", "desligar o notebook", "apaga tudo", "desligar o wifi", ""]) await ask(said);
  assert.deepEqual(asked, []);
  assert.deepEqual(log, [["volume", 30], ["site", "https://www.youtube.com/"]]);
});

test("the AI gets the request, the hour and the volume, and nothing else", async () => {
  const { ask, asked } = device({ reply: " Polvos têm três corações. " });
  const answer = await ask(QUESTION);
  assert.equal(answer.text, "Polvos têm três corações.");
  assert.equal(answer.fromAi, true);
  assert.deepEqual(asked, [{ text: QUESTION, device: { now: "domingo, 27 de dezembro de 2026 às 10:00", volume: { percent: 40, muted: false } }, history: [] }]);
});

test("a safe action runs and is marked", async () => {
  const { ask, log } = device({ action: "volume", percent: 20 });
  assert.deepEqual(await ask("tá muito alto isso aqui"), { text: "Volume em 20%.", fromAi: true });
  assert.deepEqual(log, [["volume", 20]]);
});

test("the AI follows the last three exchanges, without private results", async () => {
  const { ask, asked } = device({ action: "volume-step", step: -10 });
  for (const said of ["acha o arquivo contrato", "como está o wi-fi", "como está o notebook", "abrir ajustes", "abrir a loja", "volume 60"]) await ask(said);
  await ask("e agora mais baixo");
  await ask("mais um tiquinho");
  assert.deepEqual(asked[0].history, [
    { text: "abrir ajustes", decision: { action: "open-app", appId: "settings" } },
    { text: "abrir a loja", decision: { action: "open-app", appId: "store" } },
    { text: "volume 60", decision: { action: "volume", percent: 60 } },
  ]);
  assert.deepEqual(asked[1].history.at(-1), { text: "e agora mais baixo", decision: { action: "volume-step", step: -10 } });
  assert.equal(asked[1].history.length, 3);
  const late = ask("continua assim");
  ask.forget();
  await late;
  await ask("continua assim");
  assert.deepEqual(asked[3].history, []);
});

const RISKY = [
  [{ action: "wifi-on" }, ["wifi-on"]],
  [{ action: "wifi-off" }, ["wifi-off"]],
  [{ action: "open-site", url: "https://exemplo.com/pagar?valor=10" }, ["site", "https://exemplo.com/pagar?valor=10"]],
  [{ action: "open-site", url: "https://www.google.com/accounts/Logout" }, ["site", "https://www.google.com/accounts/Logout"]],
];
for (const [decision, done] of RISKY) {
  test(`waits for a click: ${JSON.stringify(decision)}`, async () => {
    const { ask, log } = device(decision);
    const answer = await ask(QUESTION);
    assert.deepEqual(log, []);
    assert.equal(answer.fromAi, true);
    if (decision.url) assert.ok(answer.text.includes(decision.url));
    await answer.choices[0].run();
    assert.deepEqual(log, [done]);
  });
}

const REFUSED = [
  {}, [], "volume", 7, { action: "shell", command: "reboot" }, { action: "not-yet-safe" }, { action: "constructor" }, { action: "power-off" },
  { action: "volume" }, { action: "volume", percent: 101 }, { action: "volume", percent: "50" }, { action: "volume", percent: 50, run: "x" },
  { action: "mute", muted: 1 }, { action: "open-app", appId: "terminal" }, { action: "find-file", query: " " }, { reply: "" },
  { reply: "ok", action: "wifi-off" }, { action: "open-site", url: "http://exemplo.com/" }, { action: "open-site", url: "javascript:alert(1)" },
  { action: "open-site", url: "file:///etc/shadow" }, { action: "open-site", url: "https://127.0.0.1:8765/" }, { action: "open-site", url: "https://localhost/" },
  { action: "open-site", url: "https://google.com@exemplo.com/" }, { action: "open-site", url: "https://exemplo.com:8443/" },
];
test("anything outside the closed list does nothing", async () => {
  for (const decision of REFUSED) {
    const { ask, log } = device(decision);
    const answer = await ask(QUESTION);
    assert.match(answer.text, /não sei usar/, JSON.stringify(decision));
    assert.equal(answer.choices.length, 1);
    assert.deepEqual(log, []);
  }
});

test("every listed action has a handler and is taught to the model", async () => {
  const sample = { appId: "settings", url: "https://www.youtube.com/results?search_query=gatos", percent: 10, step: 5, muted: true, query: "contrato", path: "Downloads/a.txt", from: "Downloads/a.txt", to: "Documentos", name: "b.txt", title: "Compras", text: "café", when: "2030-01-01T10:00" };
  for (const [action, { fields }] of Object.entries(ACTIONS)) {
    const decision = { action, ...Object.fromEntries(Object.keys(fields).map((name) => [name, sample[name]])) };
    assert.ok(checkAction(decision), action);
    assert.ok(INSTRUCTIONS.includes(`{"action":"${action}"`), action);
    const answer = await device(decision).ask(QUESTION);
    assert.equal(answer.error, undefined, action);
  }
});

test("a silent or refused AI says so in plain words and offers the web", async () => {
  const words = async (reason) => (await device(Object.assign(new Error("x"), { reason })).ask(QUESTION)).text;
  assert.equal(await words("unavailable"), "A IA não respondeu agora. Posso pesquisar para você:");
  assert.match(await words("refused"), /recusou a chave/);
  assert.match(await words("limit"), /sem crédito/);
  const wait = (retryAfter) => explainFailure({ reason: "limit", retryAfter });
  assert.equal(wait(20), "A IA chegou ao limite do seu plano. Tente de novo em 20 segundos.");
  assert.match(wait(120), /em 2 minutos\.$/);
  assert.match(wait(3600 * 5), /em 5 horas\.$/);
  assert.match(await words("misconfigured"), /Confira a chave/);
});

test("reads the model's JSON, wrapped or not", async () => {
  assert.deepEqual(readDecision('```json\n{"action":"volume","percent":10}\n```'), { action: "volume", percent: 10 });
  assert.deepEqual(readDecision("Claro! Vou fazer isso."), {});
  let sent;
  const brain = createTextBrain(async (question) => { sent = question; return '{"reply":"oi"}'; });
  const history = [{ text: "volume 60", decision: { action: "volume", percent: 60 } }];
  assert.deepEqual(await brain({ text: "oi", device: { volume: null }, history }), { reply: "oi" });
  assert.equal(sent.user, "oi");
  assert.deepEqual(sent.history, [{ user: "volume 60", assistant: '{"action":"volume","percent":60}' }]);
  assert.equal(await createTextBrain(async () => null)({ text: "oi", device: {} }), null);
});

test("the bridge tells no AI from a failing one, and never waits forever", async () => {
  const windowRef = (fetch) => ({ AbortController, setTimeout, clearTimeout, fetch });
  const reply = (status, body) => windowRef(async () => new Response(body && JSON.stringify(body), { status }));
  assert.equal(await askBrain(reply(204), {}), null);
  assert.equal(await askBrain(reply(404), {}), null);
  assert.equal(await askBrain(reply(200, { text: "oi" }), {}), "oi");
  await assert.rejects(askBrain(reply(502, { reason: "limit", retryAfter: 60 }), {}), { reason: "limit", retryAfter: 60 });
  const hanging = windowRef((_url, { signal }) => new Promise((_resolve, reject) => { signal.addEventListener("abort", () => reject(signal.reason)); }));
  await assert.rejects(askBrain(hanging, {}, { waitMs: 10 }), { name: "AbortError" });
});
