import { notifyCallbackListeners } from "../../../ui/callback-listeners.mjs";

// Bounded Surface-only transcript: no persistence, authorization or inference provider.
export const AURA_MAX_VISIBLE_TURNS = 8;
export const AURA_MAX_CONTEXT_TURNS = 4;
const MAX_VISIBLE_TURNS = AURA_MAX_VISIBLE_TURNS;
const MAX_CONTEXT_TURNS = AURA_MAX_CONTEXT_TURNS;
// Context excerpts must never split a code point or pretend a cut is whole.
function contextExcerpt(text, max) {
  const points = Array.from(text);
  return points.length <= max ? text : points.slice(0, max - 1).join("") + "…";
}
function requireText(value, name) {
  if (typeof value !== "string" || !value.trim() || value.includes("\0"))
    throw new TypeError(name + " must be nonempty text");
  return value.trim();
}
export function createAuraConversationStore() {
  let turns = Object.freeze([]);
  let nextId = 0;
  let scopeKey = null;
  const listeners = new Set();
  const publish = () => notifyCallbackListeners(listeners, (error) => {
    console.error("OrdaX Aura conversation listener failed after state commit", error);
  });
  return Object.freeze({
    getSnapshot() { return turns; },
    getScope() { return scopeKey; },
    bindScope(nextScope) {
      if (typeof nextScope !== 'string' || !nextScope) throw new TypeError('Aura conversation scope is required');
      if (scopeKey === nextScope) return;
      scopeKey = nextScope;
      turns = Object.freeze([]);
      publish();
    },
    subscribe(listener) {
      if (typeof listener !== "function") throw new TypeError("Aura conversation listener must be a function");
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    record(prompt, response, forScope) {
      // The store owns scope isolation: a late answer from a previous
      // account/Space (or an unbound store) never lands in the current one.
      if (scopeKey === null || forScope !== scopeKey) return null;
      const text = requireText(prompt, "Aura prompt");
      const answer = requireText(response?.text, "Aura response");
      const engineId = requireText(response?.engineId, "Aura engine identity");
      const modelId = requireText(response?.modelId, "Aura model identity");
      const turn = Object.freeze({ id: ++nextId, prompt: text, answer, engineId, modelId });
      turns = Object.freeze([...turns.slice(-(MAX_VISIBLE_TURNS - 1)), turn]);
      publish();
      return turn;
    },
    context(translate) {
      // Never send unconfirmed streamed text, failures or timeouts as history.
      // Labels follow the active locale; the excerpt itself is user/model text.
      if (typeof translate !== "function")
        throw new TypeError("Aura conversation context requires a translator");
      return Object.freeze(turns.slice(-MAX_CONTEXT_TURNS).flatMap(turn => [
        Object.freeze({
          scope: "user", id: "aura-turn-" + turn.id + "-user",
          provenance: "surface.aura.session.user",
          text: translate("web.aura.chat.context.userPrefix") + contextExcerpt(turn.prompt, 1600),
        }),
        Object.freeze({
          scope: "document", id: "aura-turn-" + turn.id + "-reply",
          provenance: "surface.aura.session.inference",
          text: translate("web.aura.chat.context.replyPrefix") + contextExcerpt(turn.answer, 2400),
        }),
      ]));
    },
    clear() {
      if (!turns.length) return;
      turns = Object.freeze([]);
      publish();
    },
  });
}
