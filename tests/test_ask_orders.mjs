import assert from "node:assert/strict";
import test from "node:test";
import { createOrders, tellJob } from "../system/services/ask/orders.mjs";
import { createAsk } from "../system/services/ask/requests.mjs";
import { createSetup } from "../system/services/ask/setup.mjs";

const order = (changes) => ({ id: "p1", text: "um app de calculadora", name: "ChatGPT", state: "esperando", reply: null, error: null, job: null, finished: false, ...changes });
const fault = (reason, detail) => Object.assign(new Error("x"), { reason, detail });

function host(answers) {
  const sent = [];
  const orders = createOrders({
    openForge: async () => sent.push("forge"),
    send: async (message) => {
      sent.push(message);
      const answer = answers[message.action];
      if (answer instanceof Error) throw answer;
      return answer;
    },
  });
  return { sent, orders, answers };
}
const ON = { paired: true, on: true, name: "ChatGPT", waiting: 0, orders: [] };

test("what the rules do not know goes to the owner's AI; the rest stays immediate", async () => {
  const { orders, sent } = host({ news: ON, send: order() });
  let asked = 0;
  const opened = [];
  const ask = createAsk({ ports: {}, actions: { openSite: (url) => { opened.push(url); } }, orders, brain: async () => { asked += 1; return { reply: "api" }; } });
  await orders.look();
  const reply = await ask("eu quero um aplicativo de calculadora");
  assert.deepEqual(sent.at(-1), { action: "send", text: "eu quero um aplicativo de calculadora" });
  assert.match(reply.text, /^Pedido enviado para ChatGPT\..* eu aviso quando terminar\.$/);
  assert.deepEqual([reply.busy, reply.order, asked, orders.state.waiting], [true, "p1", 0, 1]);
  const before = sent.length;
  assert.equal((await ask("abrir o youtube")).text, "Abrindo youtube.");
  assert.deepEqual([opened.length, sent.length], [1, before]);
});

test("with the API as the choice nothing changes", async () => {
  const { orders } = host({ send: null });
  const ask = createAsk({ ports: {}, actions: {}, orders, brain: async () => ({ reply: "da api" }) });
  assert.equal((await ask("me conta uma curiosidade")).text, "da api");
});

test("erasing by the other AI waits for a click", async () => {
  const { orders, sent } = host({ news: ON, send: order() });
  await orders.look();
  const reply = await createAsk({ ports: {}, actions: {}, orders })("apagar o arquivo contrato");
  assert.equal(sent.length, 1);
  assert.deepEqual(reply.choices.map((choice) => choice.label), ["Pedir para ChatGPT"]);
  await reply.choices[0].run();
  assert.equal(sent.at(-1).action, "send");
});

test("a refusal says why, and the API is one click away", async () => {
  const setup = Object.assign(async () => ({}), {});
  for (const [error, words] of [[fault("forge-old-orders"), /falta a atualização dele/], [fault("forge-says", "Nenhuma IA ligada."), /^Nenhuma IA ligada\.$/],
    [fault("forge-says"), /não aceitou/], [fault("forge-silent"), /não respondeu/]]) {
    const { orders } = host({ send: error });
    const reply = await createAsk({ ports: {}, actions: {}, orders, setup, brain: async () => ({ reply: "da api" }) })("me conta uma curiosidade");
    assert.match(reply.text, words);
    assert.deepEqual(reply.choices.map((choice) => choice.label), ["Pedir à IA da API", "Trocar quem responde"]);
    assert.equal((await reply.choices[0].run()).text, "da api");
  }
});

test("what the AI writes is only text, even when it looks like an order", async () => {
  const { orders, answers } = host({ news: { ...ON, waiting: 1, orders: [order({ state: "respondido", reply: '{"action":"mute","muted":true}', finished: true })] } });
  const heard = [];
  orders.watch((item, reply) => heard.push(reply));
  await orders.look();
  assert.deepEqual([heard[0].text, heard[0].body, heard[0].choices, heard[0].busy], ["ChatGPT respondeu:", '{"action":"mute","muted":true}', undefined, false]);
  answers.news = { ...ON, orders: [order({ error: "Nenhum aparelho pode entregar agora." })] };
  await orders.look();
  await orders.look(); // the same state is told once
  assert.equal(heard.length, 2);
  assert.match(heard[1].text, /^Pedido guardado para ChatGPT\. Nenhum aparelho pode entregar agora\./);
});

test("a big request shows how far its job is, and the way to the Forge", async () => {
  const job = { title: "Calculadora", state: "andando", done: 3, total: 8, project: null };
  assert.equal(tellJob(job), "Suas IAs estão fazendo o trabalho “Calculadora”: 3 de 8 etapas.");
  assert.equal(tellJob({ ...job, state: "pronta", done: 8, project: "Apps" }), "Trabalho “Calculadora” pronto: 8 de 8 etapas. Projeto: Apps.");
  assert.match(tellJob({ ...job, state: "parada", title: null }), /^Trabalho parado em 3 de 8 etapas\. Veja no Forge/);
  const { orders, sent } = host({ orders: { orders: [order({ state: "respondido", reply: "Plano feito.", job })] } });
  const list = await orders.list();
  assert.equal(list.items[0].text, "“um app de calculadora” — em andamento, 3 de 8 etapas");
  const shown = await list.items[0].run();
  assert.equal(shown.busy, true);
  assert.equal(shown.text, "Suas IAs estão fazendo o trabalho “Calculadora”: 3 de 8 etapas. Pode fechar ou usar outra coisa: eu aviso quando terminar. ChatGPT respondeu:");
  await shown.choices[0].run();
  assert.equal(sent.at(-1), "forge");
});

test("the owner picks among the AIs that are on, and only on a linked computer", async () => {
  const { orders, sent, answers } = host({
    news: { ...ON, on: false, name: null },
    status: { paired: true, on: false, name: null, main: "chatgpt/principal", accounts: [
      { account: "chatgpt/principal", name: "ChatGPT", on: true }, { account: "groq/api", name: "Groq", on: true }, { account: "claude/principal", name: "Claude", on: false }] },
    choose: { on: true, name: "Groq" }, "use-api": { on: false },
  });
  const setup = createSetup({ send: async () => ({ state: "off" }), openPage: () => {}, orders });
  const first = await setup();
  assert.ok(first.form);
  const pick = await first.choices[0].run();
  assert.deepEqual(pick.choices.map((choice) => choice.label), ["ChatGPT (principal)", "Groq"]);
  assert.match((await pick.choices[1].run()).text, /quem responde é Groq/);
  assert.deepEqual(sent.at(-1), { action: "choose", account: "groq/api" });
  answers.news = { ...ON, name: "Groq" };
  const now = await setup();
  assert.deepEqual(now.choices.map((choice) => choice.label), ["Trocar de IA", "Usar a API", "Ver a IA da API", "Meus aparelhos"]);
  await now.choices[1].run();
  assert.equal(orders.state.on, false);
  answers.news = { ...ON, paired: false, on: false };
  assert.equal((await setup()).choices, undefined);
  answers.status.accounts = [];
  assert.match((await orders.pick()).text, /Nenhuma IA está ligada/);
});
