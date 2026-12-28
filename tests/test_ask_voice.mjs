import assert from "node:assert/strict";
import test from "node:test";
import { ASK_COPY } from "../system/services/ask/requests.mjs";
import { createVoice } from "../system/services/ask/voice.mjs";
import { mountAskControls } from "../system/surface/ui/ask-controls.mjs";

const quiet = { onLive: () => true, onHeard() {} };
const failing = (answer) => async () => { throw Object.assign(new Error("x"), answer); };

test("one spoken request: start, wait, text", async () => {
  const sent = [];
  const voice = createVoice({ setup: () => null, send: async (action) => { sent.push(action); return action === "transcribe" ? { text: "abrir ajustes" } : {}; } });
  const marks = [];
  assert.deepEqual(await voice.listen({ onLive: () => { marks.push("live"); }, onHeard: () => { marks.push("heard"); } }), { said: "abrir ajustes" });
  assert.deepEqual([sent, marks], [["start", "wait", "transcribe"], ["live", "heard"]]);
  sent.length = 0;
  assert.equal(await voice.listen({ onLive: () => false, onHeard() {} }), null);
  assert.deepEqual(sent, ["start", "cancel"]);
});

test("without an AI it leads to connecting one", async () => {
  const voice = createVoice({ setup: async () => ({ text: "Escolha a IA" }), send: async () => null });
  assert.deepEqual(await voice.listen(quiet), { reply: { text: "Escolha a IA" } });
});

test("the first time it says where the voice goes, and records only after the yes", async () => {
  let allowed = false;
  const voice = createVoice({ setup: () => null, send: async (action) => {
    if (action === "allow") allowed = true;
    else if (!allowed) throw Object.assign(new Error("x"), { reason: "consent", provider: "https://api.groq.com/openai/v1/chat/completions" });
    return action === "transcribe" ? { text: "oi" } : {};
  } });
  const { reply } = await voice.listen(quiet);
  assert.match(reply.text, /gravada .* enviada à IA ligada \(Groq\)/);
  const byForge = await createVoice({ setup: () => null, send: failing({ reason: "consent", provider: "forge:Groq" }) }).listen(quiet);
  assert.match(byForge.reply.text, /\(Groq, passando pelo Forge\)/);
  assert.deepEqual(await reply.choices[0].run(), { listen: true });
  assert.deepEqual(await voice.listen(quiet), { said: "oi" });
});

test("each problem has its own plain sentence", async () => {
  const said = async (answer) => (await createVoice({ setup: () => null, send: failing(answer) }).listen(quiet))?.reply.text ?? null;
  assert.match(await said({ reason: "no-microphone" }), /Não encontrei um microfone/);
  assert.match(await said({ reason: "muted" }), /mudo/);
  assert.match(await said({ reason: "silent" }), /nenhuma fala/);
  assert.match(await said({ reason: "provider" }), /Groq ou o ChatGPT/);
  assert.match(await said({ reason: "limit", retryAfter: 60 }), /limite .* 60 segundos/);
  assert.equal(await said({ reason: "cancelled" }), null);
});

function home(voice, ask = async (text) => ({ text: `feito: ${text}` })) {
  const made = [];
  const documentObject = Object.assign(new EventTarget(), {
    defaultView: new EventTarget(),
    createElement(tag) {
      const node = Object.assign(new EventTarget(), {
        tag, attributes: {}, children: [], value: "", hidden: false,
        append(...nodes) { node.children.push(...nodes); }, replaceChildren(...nodes) { node.children = nodes; },
        before() {}, remove() {}, focus() {}, select() {},
        contains: (other) => other === node || node.children.some((child) => child.contains?.(other)),
        setAttribute(name, value) { node.attributes[name] = value; },
      });
      made.push(node);
      return node;
    },
  });
  const launcher = documentObject.createElement("launcher");
  const root = { ownerDocument: documentObject, closest: () => null, querySelector: () => launcher };
  const controls = mountAskControls(root, ask, { copy: ASK_COPY, voice });
  const find = (name) => made.find((node) => node.className === name);
  return {
    controls, documentObject, input: find("ordax-ask-input"), microphone: find("ordax-ask-microphone"),
    press: () => find("ordax-ask-microphone").dispatchEvent(new Event("click")),
    escape: () => find("ordax-ask").dispatchEvent(Object.assign(new Event("keydown"), { key: "Escape" })),
    words: () => made.find((node) => node.tag === "p").textContent,
    live: () => find("ordax-ask-microphone").attributes["aria-pressed"],
  };
}
const settle = () => new Promise((resolve) => { setImmediate(resolve); });

function recorder() {
  const log = [];
  let hooks;
  let end;
  return {
    log, live: () => hooks.onLive(), heard: () => hooks.onHeard(), end: (value) => end(value),
    voice: {
      listen: (given) => { log.push("listen"); hooks = given; return new Promise((resolve) => { end = resolve; }); },
      finish: async () => { log.push("finish"); }, cancel: async () => { log.push("cancel"); },
    },
  };
}

test("the button shows the recording, ends it, and the words follow the usual path", async () => {
  const mic = recorder();
  const page = home(mic.voice);
  page.press();
  assert.deepEqual([page.live(), page.words()], ["false", ASK_COPY.working]);
  mic.live();
  assert.deepEqual([page.live(), page.words()], ["true", ASK_COPY.listening]);
  page.press();
  assert.deepEqual(mic.log, ["listen", "finish"]);
  mic.heard();
  assert.deepEqual([page.live(), page.words()], ["false", ASK_COPY.understanding]);
  mic.end({ said: "abrir ajustes" });
  await settle();
  assert.deepEqual([page.input.value, page.words()], ["abrir ajustes", "feito: abrir ajustes"]);
});

test("Esc, leaving the field and closing the page drop the recording", async () => {
  const leaving = (page) => page.documentObject.dispatchEvent(new Event("pointerdown"));
  for (const drop of [(page) => page.escape(), leaving, (page) => page.controls.destroy()]) {
    const mic = recorder();
    const page = home(mic.voice);
    page.press();
    mic.live();
    drop(page);
    assert.deepEqual([mic.log, page.live()], [["listen", "cancel"], "false"]);
    assert.equal(mic.live(), false);
    mic.end({ said: "apaga tudo" });
    await settle();
    assert.equal(page.input.value, "");
  }
});

test("without a voice there is no microphone", () => {
  assert.equal(home(null).microphone.hidden, true);
});
