import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import {
  AURA_MAX_CONTEXT_TURNS,
  AURA_MAX_VISIBLE_TURNS,
  createAuraConversationStore,
} from "../system/surface/workspace/lib/intelligence/conversation.mjs";
import { createIntelligenceClient } from "../system/surface/workspace/lib/intelligence/client.mjs";
import { INTELLIGENCE_MAX_PROMPT_CHARS } from "../system/contracts/intelligence.mjs";
import { translateSurfaceMessage } from "../system/services/i18n/surface.mjs";

const t = (id, values) => translateSurfaceMessage("pt-BR", id, values);

const response = (text) => ({ text, engineId: "engine-test", modelId: "model-test" });
const loneSurrogate = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;

test("Aura conversation store refuses late answers from another scope", () => {
  const store = createAuraConversationStore();
  assert.equal(store.record("antes do vínculo", response("x"), "A"), null,
    "unbound store records nothing");
  store.bindScope("A");
  assert.ok(store.record("segredo A", response("resposta A"), "A"));
  store.bindScope("B");
  assert.deepEqual(store.getSnapshot(), [], "scope change clears the transcript");
  assert.equal(store.record("segredo A tardio", response("tarde"), "A"), null,
    "late answer from the previous account/Space must not land in the current one");
  assert.deepEqual(store.getSnapshot(), []);
  assert.deepEqual(store.context(t), [], "nothing from the old scope enters the next context");
  assert.ok(store.record("pergunta B", response("resposta B"), "B"));
  assert.equal(store.getSnapshot()[0].prompt, "pergunta B");
});

test("Aura context excerpts are code-point safe and mark the cut", () => {
  const store = createAuraConversationStore();
  store.bindScope("A");
  store.record("a".repeat(1599) + "\u{1F680}" + "b".repeat(100),
    response("c".repeat(2399) + "\u{1F680}" + "d".repeat(100)), "A");
  const context = store.context(t);
  assert.equal(context.length, 2);
  for (const item of context) {
    assert.equal(loneSurrogate.test(item.text), false, "no lone surrogate reaches the provider");
    assert.ok(item.text.endsWith("…"), "a cut excerpt says it was cut");
  }
  store.record("curta", response("inteira"), "A");
  const whole = store.context(t).slice(-2);
  assert.ok(whole.every(item => !item.text.endsWith("…")), "whole turns carry no cut marker");
});

test("Aura transcript bounds are exported for disclosure and enforced", () => {
  const store = createAuraConversationStore();
  store.bindScope("A");
  for (let i = 1; i <= AURA_MAX_VISIBLE_TURNS + 2; i++)
    store.record("p" + i, response("r" + i), "A");
  assert.equal(store.getSnapshot().length, AURA_MAX_VISIBLE_TURNS);
  assert.equal(store.context(t).filter(item => item.scope === "user").length,
    AURA_MAX_CONTEXT_TURNS);
});

test("Aura client cancellation drops a non-cooperative provider result", async () => {
  let finish;
  const port = {
    schema: "ordax.intelligence/1",
    getSnapshot: () => ({
      schema: "ordax.intelligence/1", state: "ready", inferenceAvailable: true,
      engineId: "e", modelId: "m", authority: "none", toolExecution: false,
    }),
    subscribe: () => () => {},
    respond: () => new Promise(resolve => { finish = resolve; }),
  };
  const client = createIntelligenceClient(port);
  const controller = new AbortController();
  const pending = client.ask("oi", { signal: controller.signal });
  controller.abort();
  finish({ schema: "ordax.intelligence-response/1", text: "tarde",
    engineId: "e", modelId: "m", authority: "none" });
  await assert.rejects(pending, { name: "AbortError" });
  // The prompt bound is the contract's, named for the presentation to check
  // before sending instead of failing with a generic retry-forever error.
  assert.equal(INTELLIGENCE_MAX_PROMPT_CHARS, 32000);
  await assert.rejects(client.ask("x".repeat(INTELLIGENCE_MAX_PROMPT_CHARS + 1)),
    /outside its allowed bounds/);
});

test("Aura presentation keeps unconfirmed partials and names the prompt limit", async () => {
  const source = await readFile(
    new URL("../system/surface/workspace/components/intelligence/aura-content.tsx", import.meta.url),
    "utf8");
  assert.match(source, /state: 'stopped'; prompt: string; partial: string/);
  assert.match(source, /state: 'too-long'/);
  assert.match(source, /normalized\.length > INTELLIGENCE_MAX_PROMPT_CHARS/);
  assert.match(source, /web\.aura\.chat\.speaker\.unconfirmed/); // unconfirmed answer label
  assert.match(source, /conversation\.record\(normalized, response, scopeKey\)/);
  assert.match(source, /AURA_MAX_VISIBLE_TURNS/);
  assert.match(source, /AURA_MAX_CONTEXT_TURNS/);
});
