// "Peça ao OrdaX" answered by the main AI of the owner's Forge account. The
// request leaves as text and the answer comes back as text, minutes later:
// what it says is shown, never carried out here.
import { whereTo } from "./devices.mjs";
import { explainFailure } from "./requests.mjs";

export const ORDERS_COPY = Object.freeze({
  who: (name) => `Quem responde: ${name ?? "API"}`,
  list: "Meus pedidos",
});

export const DEVICES_COPY = Object.freeze({
  usual: "Aparelho padrão, quando eu não disser qual",
  anyone: "O que eu estiver usando",
  kind: "O que é",
  kinds: [["computador", "Computador"], ["notebook", "Notebook"], ["celular", "Celular"]],
  nicknames: "Também chamo de (separe com vírgula)",
  example: "escritório, da sala",
  here: "este",
  off: "desligado agora",
  save: "Salvar",
  saving: "Guardando…",
  cancel: "Cancelar",
});

const CLOSE = "Pode fechar ou usar outra coisa: eu aviso quando terminar.";
const quote = (text, limit = 80) => `“${text.length > limit ? `${text.slice(0, limit)}…` : text}”`;
const steps = ({ done, total }) => (total > 0 ? `${done} de ${total} ${total === 1 ? "etapa" : "etapas"}` : "");

/** Where a big request is, in plain words. */
export function tellJob(job) {
  const name = job.title ? ` ${quote(job.title)}` : "";
  const count = steps(job);
  const project = job.project ? ` Projeto: ${job.project}.` : "";
  if (job.state === "pronta") return `Trabalho${name} pronto${count ? `: ${count}` : ""}.${project}`;
  if (job.state === "parada") return `Trabalho${name} parado${count ? ` em ${count}` : ""}. Veja no Forge o que falta.${project}`;
  return `Suas IAs estão fazendo o trabalho${name}${count ? `: ${count}` : ""}.${project}`;
}

const inOneLine = ({ name, state, job, direct, reply, error }) => {
  if (direct) return reply ?? error ?? name;
  if (state === "falhou") return `${name} não conseguiu`;
  if (job) return { andando: "em andamento", pronta: "pronto", parada: "parado" }[job.state] + (steps(job) ? `, ${steps(job)}` : "");
  return { esperando: `esperando ${name}`, trabalhando: `${name} está trabalhando`, respondido: `${name} respondeu` }[state];
};

/**
 * send(message) => the host's answer: null in an image without this, or when the
 * API is the choice; it throws { reason, detail }. openForge(), optional, shows the Forge.
 */
export function createOrders({ send, openForge = null }) {
  let state = { paired: false, on: false, name: null, waiting: 0 };
  const listeners = new Set();
  const watchers = new Set();
  const told = new Map();
  let asking = null;
  let known = null; // the owner's devices, as the Forge last told
  const put = (next) => {
    const before = JSON.stringify(state);
    state = { ...state, ...next };
    if (JSON.stringify(state) !== before) for (const listener of listeners) listener(state);
  };

  /** The order as a reply to show; it is redrawn while it moves. */
  const reply = (order) => {
    const { id, name, state: at, error, job, finished, device } = order;
    // It ran on a device, without an AI: what that device said is the whole answer.
    if (order.direct) return { text: order.reply ?? error ?? `${name} não respondeu.`, order: id, busy: false };
    const text = [];
    if (job) text.push(tellJob(job));
    if (!finished && at === "respondido") text.push(CLOSE);
    if (at === "falhou") text.push(`${name} não conseguiu responder.${error ? ` ${error}` : ""}`);
    else if (at === "respondido") text.push(order.reply ? `${name} respondeu:` : `${name} terminou, sem escrever uma resposta.`);
    else if (at === "trabalhando") text.push(`${name} está trabalhando no seu pedido.`);
    else if (device && !error) text.push(`Pedido enviado para ${name}, para fazer em ${device}. A resposta pode levar alguns minutos.`);
    else text.push(error ? `Pedido guardado para ${name}. ${error}` : `Pedido enviado para ${name}. A resposta pode levar alguns minutos.`);
    if (!finished && at !== "respondido") text.push(CLOSE);
    return {
      text: text.join(" "), order: id, busy: !finished, fromAi: true,
      ...(order.reply ? { body: order.reply } : {}),
      ...(job && openForge ? { choices: [{ label: "Abrir no Forge", run: async () => { await openForge(); return { text: "Abrindo o Forge." }; } }] } : {}),
    };
  };
  const failure = (error) => ({ text: explainFailure(error), error });

  async function list() {
    let found;
    try { found = await send({ action: "orders" }); } catch (error) { return failure(error); }
    if (!found?.orders.length) return { text: "Você ainda não fez pedidos à sua IA do Forge." };
    return {
      text: "Seus últimos pedidos:",
      items: found.orders.map((order) => ({ text: `${quote(order.text)} — ${inOneLine(order)}`, label: "Ver", run: async () => reply(order) })),
    };
  }

  const useApi = async () => {
    try { put(await send({ action: "use-api" })); } catch (error) { return failure(error); }
    return { text: "Pronto. Os pedidos voltam a ir para a IA da API." };
  };

  async function pick() {
    let now;
    try { now = await send({ action: "status" }); } catch (error) { return failure(error); }
    if (!now?.paired) return failure({ reason: "forge-unpaired" });
    put({ on: now.on, name: now.name });
    const ready = now.accounts.filter((item) => item.on);
    if (!ready.length) return { text: "Nenhuma IA está ligada na sua conta do Forge. Abra o Forge, entre na sua IA e tente de novo." };
    return {
      text: "Qual IA responde? O pedido escrito vai para ela pelo Forge, sem abrir o chat, e a resposta aparece aqui. Só a API mexe em notas e arquivos.",
      choices: ready.map((item) => ({
        label: item.account === now.main ? `${item.name} (principal)` : item.name,
        run: async () => {
          try { put(await send({ action: "choose", account: item.account })); } catch (error) { return failure(error); }
          return { text: `Pronto. Agora quem responde é ${item.name}. Pode pedir.` };
        },
      })),
    };
  }

  const keep = (answer) => { known = answer?.devices?.length ? answer : null; return known; };
  /** The usual device and what the owner calls each one: chosen once, here. */
  async function devices() {
    let now;
    try { now = keep(await send({ action: "devices" })); } catch (error) { return failure(error); }
    if (!now) return { text: "Nenhum aparelho está ligado à sua conta do Forge." };
    return {
      text: "Para agir em outro aparelho, diga qual: “no notebook, abre o bloco de notas”.",
      devices: {
        ...now,
        copy: DEVICES_COPY,
        /** Resolves to the final reply, or to { problem } to try again. */
        async save(changes) {
          try { keep(await send({ action: "devices-save", ...changes })); } catch (error) { return { problem: explainFailure(error) }; }
          return { text: "Pronto, guardei os seus aparelhos." };
        },
      },
    };
  }

  return Object.freeze({
    get state() { return state; },
    get knowsDevices() { return known !== null; },
    devices,
    async learn() { keep(await send({ action: "devices" })); },
    /** Where an order goes; null while nobody was named or the devices are not known. */
    where: (text, isOrder) => whereTo(text, known, isOrder),
    subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); },
    pick,
    useApi,
    list,
    /**
     * The reply to show at once, or null while the choice is the API.
     * device: for another one, named in the text (true) or by its id; here: for
     * this one, by the owner's AI. Both go to the Forge whoever answers here.
     */
    async send(text, { device, here } = {}) {
      const order = await send({ action: "send", text, ...(device ? { device } : here ? { device: "este" } : {}) });
      if (order === null) {
        put({ on: false });
        return null;
      }
      if (!order.finished) put({ waiting: state.waiting + 1 });
      return reply(order);
    },
    /** watcher(order, reply) hears each new state of an order once, whoever looked. */
    watch(watcher) { watchers.add(watcher); return () => watchers.delete(watcher); },
    async look() {
      if (asking) return asking;
      asking = (async () => {
        const now = await send({ action: "news" });
        if (now === null) return;
        put({ paired: now.paired, on: now.on, name: now.name, waiting: now.waiting });
        for (const order of now.orders) {
          const seen = JSON.stringify(order);
          if (told.get(order.id) === seen) continue;
          if (order.finished) told.delete(order.id); else told.set(order.id, seen);
          for (const watcher of watchers) watcher(order, reply(order));
        }
      })().finally(() => { asking = null; });
      return asking;
    },
  });
}
