// Speaking a request: the host records while the button is on, and the AI the
// owner connected turns the sound into text. Nothing here ever holds the sound.
import { explainFailure } from "./requests.mjs";
import { nameOf } from "./setup.mjs";

const PROBLEMS = Object.freeze({
  "no-microphone": "Não encontrei um microfone funcionando.",
  muted: "O microfone está mudo. Veja em Ajustes, Áudio.",
  silent: "Não entendi nenhuma fala. Tente de novo, mais perto do microfone.",
});

/** Who receives what is sent, in the owner's words. */
export const receiver = (provider) => (provider.startsWith("forge:") ? `${provider.slice(6)}, passando pelo Forge` : nameOf(provider));

/** send(action) => the host's answer, null while no AI is connected; it throws { reason, retryAfter, provider }. */
export function createVoice({ send, setup }) {
  const explain = (error) => {
    if (error?.reason === "cancelled") return null;
    if (error?.reason === "consent") {
      return {
        text: `Sua voz será gravada só enquanto o microfone estiver ligado e enviada à IA ligada (${receiver(error.provider)}), que a transforma em texto.`,
        choices: [{ label: "Concordar e falar", run: async () => { await send("allow"); return { listen: true }; } }],
      };
    }
    if (error?.reason === "provider") {
      return { text: "Por enquanto, para entender a sua voz, a IA ligada precisa ser a Groq ou o ChatGPT.", choices: [{ label: "Trocar a IA", run: setup }] };
    }
    return { text: PROBLEMS[error?.reason] ?? explainFailure(error), error: PROBLEMS[error?.reason] ? undefined : error };
  };
  return Object.freeze({
    /** Resolves to { said }, or { reply } to show, or null when cancelled. */
    async listen({ onLive, onHeard }) {
      try {
        if (await send("start") === null) return { reply: await setup() };
        if (onLive() === false) {
          await send("cancel");
          return null;
        }
        await send("wait");
        onHeard();
        const answer = await send("transcribe");
        return answer === null ? { reply: await setup() } : { said: answer.text };
      } catch (error) {
        const reply = explain(error);
        return reply && { reply };
      }
    },
    finish: () => send("finish"),
    cancel: () => send("cancel"),
  });
}
