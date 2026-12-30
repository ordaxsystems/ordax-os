// Choosing the AI of "Peça ao OrdaX": the one turned on in the Forge app, or a
// key pasted here. A key goes from the form straight to the host, which keeps
// it only if that AI answers, and never gives it back.
import { explainFailure } from "./requests.mjs";

// Addresses, models and data policies from each provider's own documentation,
// read on 2026-12-27. The models are the cheap ones that answer fast.
export const PROVIDERS = Object.freeze([
  {
    id: "forge", name: "Pelo Forge, no PC", hint: "sugerida: liga lá, e este notebook recebe", forge: true,
    note: "No Forge do computador: Segurança > Conexões do Forge > Groq. Nenhuma chave é digitada aqui.",
  },
  {
    id: "groq", name: "Groq", hint: "tem plano grátis, com limite por dia",
    url: "https://api.groq.com/openai/v1/chat/completions", model: "openai/gpt-oss-120b", keys: "https://console.groq.com/keys",
    note: "A Groq não treina IAs com os seus pedidos, mas pode guardá-los por até 30 dias para investigar falhas ou abuso.",
  },
  {
    id: "claude", name: "Claude", hint: "pago por uso",
    url: "https://api.anthropic.com/v1/chat/completions", model: "claude-haiku-5-5", keys: "https://platform.claude.com/keys/api-keys",
    note: "O uso é cobrado pela Anthropic na sua conta. Ao criar a chave, escolha um workspace, não a organização inteira.",
  },
  {
    id: "chatgpt", name: "ChatGPT", hint: "pago por uso",
    url: "https://api.openai.com/v1/chat/completions", model: "gpt-6-luna", keys: "https://platform.openai.com/api-keys",
    note: "O uso é cobrado pela OpenAI na sua conta. A assinatura do ChatGPT não vale aqui.",
  },
  {
    id: "gemini", name: "Gemini", hint: "tem plano grátis",
    url: "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", model: "gemini-3.5-flash-lite", keys: "https://aistudio.google.com/apikey",
    note: "No plano grátis, o Google usa os seus pedidos para melhorar os produtos dele. No pago, o uso é cobrado na sua conta.",
  },
  { id: "other", name: "Outra", hint: "endereço e modelo", note: "O uso pode ser cobrado pelo provedor. Veja com ele o que é guardado." },
]);

export const SETUP_COPY = Object.freeze({
  providers: "Qual IA",
  url: "Endereço (https, chat completions)",
  model: "Modelo",
  key: "Chave da IA",
  createKey: "Criar a chave no site oficial",
  paste: "Colar a chave aqui",
  check: "Já liguei, testar",
  sentByForge: "Vão para a IA, passando pelo Forge: o pedido, a hora, o volume e as 3 últimas trocas. Texto de arquivo, só se você confirmar.",
  sent: "Vão para a IA: o pedido, a hora, o volume e as 3 últimas trocas. Texto de arquivo, só se você confirmar. A chave fica só neste pendrive.",
  save: "Testar e salvar",
  testing: "Perguntando à IA…",
  cancel: "Cancelar",
  incomplete: "Preencha todos os campos.",
  failed: "Não consegui abrir a página agora.",
});

const OFF_IN_FORGE = "Para desligar, use o Forge no PC: Segurança > Conexões do Forge.";

export const nameOf = (url) => PROVIDERS.find((item) => item.url === url)?.name ?? new URL(url).hostname;

/** orders, optional: the owner's AI of the Forge (orders.mjs), the other way to be answered. setup.api is only the API part. */
/** send(message) => the host's answer: { state } off, broken, on (url, model) or forge (name, model); it throws { reason, retryAfter }. */
export function createSetup({ send, openPage, orders = null }) {
  const failure = (error) => ({ text: explainFailure(error), error });
  const remove = { label: "Desligar a IA", run: async () => {
    let now;
    try { now = await send({ action: "forget" }); } catch (error) { return failure(error); }
    return { text: `Apaguei a chave deste pendrive. ${now.state === "forge" ? `Agora vale a IA ligada pelo Forge (${now.name}).` : "A IA está desligada."}` };
  } };
  const form = () => ({
    text: "Escolha como ligar a IA.",
    form: {
      providers: PROVIDERS,
      copy: SETUP_COPY,
      openPage,
      /** The one turned on in the PC: { problem } or the final reply. */
      async check() {
        try {
          const now = await send({ action: "check-forge" });
          return { text: now.pasted
            ? `O Forge está pronto (${now.name}), mas a chave colada aqui vale primeiro. Para usar a do Forge, peça “desligar a IA”.`
            : `Pronto. Ligada pelo Forge (${now.name}). Pode pedir.` };
        } catch (error) {
          return { problem: explainFailure(error) };
        }
      },
      /** Resolves to the final reply, or to { problem } to try again. */
      async save({ url, model, key }) {
        try {
          const now = await send({ action: "save", url, model, key });
          return { text: `Pronto, a IA está ligada: ${nameOf(now.url)}. Pode pedir.` };
        } catch (error) {
          return { problem: explainFailure(error) };
        }
      },
    },
  });
  async function api() {
    let now;
    try { now = await send({ action: "status" }); } catch (error) { return { text: "Não consegui ver a IA agora.", error }; }
    if (now.state === "on") return { text: `IA ligada: ${nameOf(now.url)}, modelo ${now.model}.`, choices: [{ label: "Trocar", run: form }, remove] };
    if (now.state === "forge") {
      return { text: `Ligada pelo Forge (${now.name}). ${OFF_IN_FORGE}`, choices: [{ label: "Colar outra chave aqui", run: form }] };
    }
    if (now.state === "broken") return { text: "A configuração da IA está com defeito.", choices: [{ label: "Fazer de novo", run: form }, remove] };
    return form();
  }
  const devices = { label: "Meus aparelhos", run: () => orders.devices() };
  async function setup() {
    if (!orders) return api();
    await orders.look().catch(() => {});
    const { paired, on, name } = orders.state;
    if (!paired) return api();
    if (on) {
      return {
        text: `Quem responde é ${name}, pela sua conta do Forge.`,
        choices: [{ label: "Trocar de IA", run: orders.pick }, { label: "Usar a API", run: orders.useApi }, { label: "Ver a IA da API", run: api }, devices],
      };
    }
    const now = await api();
    return { ...now, choices: [{ label: "Usar minha IA do Forge", run: orders.pick }, ...(now.choices ?? []), devices] };
  }
  return Object.assign(setup, { api });
}
