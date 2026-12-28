import assert from "node:assert/strict";
import test from "node:test";
import { createAsk, understand } from "../system/services/ask/requests.mjs";
import { PROVIDERS, SETUP_COPY, createSetup } from "../system/services/ask/setup.mjs";
import { createAskSetupForm } from "../system/surface/ui/ask-setup.mjs";

const GROQ = PROVIDERS[0];
const host = (answers) => {
  const sent = [];
  return { sent, setup: createSetup({
    openPage: () => {},
    send: async (message) => {
      sent.push(message);
      const answer = answers[message.action];
      if (answer instanceof Error) throw answer;
      return answer;
    },
  }) };
};

test("the owner asks for it in plain words", () => {
  for (const said of ["ligar uma IA", "quero trocar a ia", "desligar a IA", "qual IA está ligada?", "configurar inteligência artificial"]) {
    assert.equal(understand(said).kind, "ai-setup", said);
  }
  for (const said of ["eu ia ligar pra ela", "o que é IA", "desligar o wi-fi", "qual a melhor IA para estudar"]) assert.notEqual(understand(said).kind, "ai-setup", said);
});

test("without an AI the unknown request offers to connect one", async () => {
  const { setup } = host({ status: { state: "off" } });
  const ask = createAsk({ ports: {}, actions: {}, brain: async () => null, setup });
  const answer = await ask("me conta uma curiosidade");
  assert.deepEqual(answer.choices.map((choice) => choice.label), ["Pesquisar na internet", "Ligar uma IA"]);
  assert.equal((await answer.choices[1].run()).form.providers, PROVIDERS);
  const plain = createAsk({ ports: {}, actions: {} });
  assert.equal((await plain("ligar uma ia")).choices.length, 1);
});

test("a refused key leads back to the form; a limit does not", async () => {
  const failing = (reason) => createAsk({ ports: {}, actions: {}, setup: () => null, brain: async () => { throw Object.assign(new Error("x"), { reason }); } });
  assert.equal((await failing("refused")("oi tudo bem")).choices.at(-1).label, "Ajustar a IA");
  assert.equal((await failing("limit")("oi tudo bem")).choices.length, 1);
});

test("the owner sees which AI is on, changes it and turns it off", async () => {
  const { setup, sent } = host({ status: { state: "on", url: GROQ.url, model: GROQ.model }, forget: { state: "off" } });
  const now = await setup();
  assert.equal(now.text, "IA ligada: Groq, modelo openai/gpt-oss-120b.");
  assert.deepEqual(now.choices.map((choice) => choice.label), ["Trocar", "Desligar a IA"]);
  assert.match((await now.choices[1].run()).text, /Apaguei a chave/);
  assert.deepEqual(sent.map((message) => message.action), ["status", "forget"]);
  assert.match((await host({ status: { state: "broken" } }).setup()).text, /defeito/);
});

test("the free one comes first and every address is plain https", () => {
  assert.deepEqual(PROVIDERS.map((item) => item.id), ["groq", "claude", "chatgpt", "gemini", "other"]);
  assert.match(GROQ.hint, /tem plano grátis, com limite por dia/);
  for (const item of PROVIDERS.slice(0, -1)) {
    assert.match(item.url, /^https:\/\/[a-z.]+\/[\w./]*chat\/completions$/);
    assert.match(item.keys, /^https:\/\//);
  }
});

function page(save) {
  const every = [];
  const documentObject = { createElement: (tag) => {
    const made = Object.assign(new EventTarget(), {
      tag, attributes: {}, children: [], value: "", isConnected: true,
      append(...children) { made.children.push(...children); },
      setAttribute(name, value) { made.attributes[name] = value; },
    });
    every.push(made);
    return made;
  } };
  const done = [];
  const { form, destroy } = createAskSetupForm(documentObject, { providers: PROVIDERS, copy: SETUP_COPY, openPage: () => {}, save },
    { finish: (reply) => done.push(reply), cancel: () => done.push("cancel") });
  const [url, model, key] = every.filter((item) => item.tag === "input");
  return {
    destroy, done, url, model, key,
    status: () => every.find((item) => item.attributes.role === "status").textContent,
    pick: (name) => every.find((item) => item.children[0]?.textContent === name && item.tag === "button").dispatchEvent(new Event("click")),
    submit: async () => { form.dispatchEvent(new Event("submit", { cancelable: true })); await new Promise((resolve) => { setImmediate(resolve); }); },
  };
}

test("the form keeps the key masked, sends it once and drops it", async () => {
  const saved = [];
  let result = { problem: "A IA recusou a chave." };
  const view = page(async (values) => { saved.push(values); return result; });
  assert.equal(view.key.type, "password");
  await view.submit();
  assert.deepEqual([saved, view.status()], [[], SETUP_COPY.incomplete]);
  view.key.value = " chave ";
  await view.submit();
  assert.deepEqual(saved, [{ url: GROQ.url, model: GROQ.model, key: "chave" }]);
  assert.equal(view.status(), "A IA recusou a chave.");
  result = { text: "Pronto" };
  await view.submit();
  assert.deepEqual(view.done, [result]);
  view.destroy();
  assert.equal(view.key.value, "");
  view.key.value = "outra";
  await view.submit();
  assert.equal(saved.length, 2);
});

test("changing the provider clears the key, and another one needs address and model", async () => {
  const saved = [];
  const view = page(async (values) => { saved.push(values); return { text: "Pronto" }; });
  view.key.value = "chave";
  view.pick("Outra");
  assert.equal(view.key.value, "");
  Object.assign(view.url, { value: "https://ia.example/v1/chat/completions" });
  Object.assign(view.model, { value: "m" });
  view.key.value = "k";
  await view.submit();
  assert.deepEqual(saved, [{ url: "https://ia.example/v1/chat/completions", model: "m", key: "k" }]);
});
