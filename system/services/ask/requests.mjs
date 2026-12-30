// "Peça ao OrdaX": plain Portuguese requests turned into real actions on this
// device. The rules need no account, network or model. What they do not
// understand goes to the AI the owner configured; without one it says so and
// offers the web instead of guessing.
import { ACTIONS, APPS, SITES, checkAction, checkPlan, searchUrl } from "./actions.mjs";
import { isRisky } from "./devices.mjs";

/** This first version speaks only Portuguese, like the requests it reads. */
export const ASK_COPY = Object.freeze({
  label: "Peça ao OrdaX",
  placeholder: "Peça ao OrdaX: abrir o YouTube, volume 50…",
  shortcut: "Ctrl+Espaço traz este campo de qualquer tela",
  working: "Um instante…",
  done: "Pronto.",
  failed: "Não consegui fazer isso agora.",
  fromAi: "Com ajuda da IA",
  adjust: "Trocar ou desligar",
  history: "O que já fiz",
  speak: "Falar o pedido",
  stopSpeaking: "Terminar de falar",
  listening: "Gravando. Pode falar; toque no microfone para terminar ou Esc para cancelar.",
  understanding: "Entendendo o que você disse…",
});

const span = (seconds) => {
  const [amount, one, many] = seconds < 90 ? [seconds, "segundo", "segundos"]
    : seconds < 5400 ? [Math.ceil(seconds / 60), "minuto", "minutos"] : [Math.ceil(seconds / 3600), "hora", "horas"];
  return `${amount} ${amount === 1 ? one : many}`;
};

/** Why the AI did not help, in the owner's words. */
export function explainFailure({ reason, retryAfter, detail } = {}) {
  if (reason === "limit") return retryAfter ? `A IA chegou ao limite do seu plano. Tente de novo em ${span(retryAfter)}.` : "A IA chegou ao limite de uso ou está sem crédito.";
  if (reason === "refused") return "A IA recusou a chave.";
  if (reason === "credit") return "A conta dessa IA está sem crédito.";
  if (reason === "misconfigured") return "A IA não aceitou a configuração. Confira a chave, o endereço e o modelo.";
  if (reason === "forge-refused") return "O Forge não reconheceu este notebook. Conecte de novo em Acesso remoto.";
  if (reason === "forge-unpaired") return "Este notebook ainda não está ligado ao Forge. Abra Acesso remoto e digite o código.";
  if (reason === "forge-old") return "O Forge ainda não oferece IA para o notebook: falta a atualização dele.";
  if (reason === "forge-off") return "Nenhuma IA está ligada no Forge: ligue no PC, em Segurança > Conexões do Forge > Groq.";
  if (reason === "forge-old-orders") return "O Forge ainda não recebe pedidos da OrdaX: falta a atualização dele.";
  if (reason === "forge-silent") return "O Forge não respondeu agora.";
  if (reason === "forge-says") return detail ?? "O Forge não aceitou o pedido agora.";
  if (reason === "storage") return "Não consegui gravar no pendrive.";
  return "A IA não respondeu agora.";
}
const MAX_REPLY = 700;
// What the rules did, and the AI may need to follow "e agora mais baixo". File
// names, networks and the state of the device stay here.
const SHARED = new Set(["open-app", "open-site", "volume", "volume-step", "mute"]);
// An order that comes from another device of the owner. These run at once; the
// next ones have their answer, or the button they wait for, on this screen.
const FROM_AFAR = new Set([...SHARED, "volume-status", "status", "wifi-status", "wifi-list", "wifi-on"]);
const ON_THIS_SCREEN = new Set(["wifi-off", "organize-downloads", "undo-last", "find-file", "list-folder", "history", "ai-setup"]);
const HERE_ONLY = new Set(["volume", "volume-step", "mute"]);
const MAX_HISTORY = 3;
const MAX_REMEMBERED = 1500;

const fold = (text) => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
  .replace(/[?!…"“”]/g, " ").replace(/[.,;:]+(?=\s|$)/g, " ").replace(/\s+/g, " ").trim();

const OPEN = /^(?:(?:quero|pode|poderia|preciso|vamos)\s+)?(?:abre|abrir|abra|abri|inicia|iniciar|inicie|entra|entrar|entre|vai|ir|acessa|acessar|acesse|mostra|mostrar|mostre|ver)\s+(?:(?:em|no|na|nos|nas|para|pro|pra|ao|o|a|os|as|meu|minha|meus|minhas|site|app|aplicativo|programa|do|da|de)\s+)*(.+)$/;
const DOMAIN = /^(?:https?:\/\/)?((?:[a-z0-9-]+\.)+[a-z]{2,24})(\/\S*)?$/;
const VOLUME = /\b(?:volume|som|audio|mudo|muta|mutar|silencia|silenciar|silencio)\b/;
const FIND = /^(?:(?:quero|pode|poderia|preciso)\s+)?(?:acha|achar|ache|encontra|encontrar|encontre|procura|procurar|procure|busca|buscar|busque|pesquisa|pesquisar|pesquise|cade|onde esta|onde ta|onde estao)\s+(.+)$/;
const STATUS = /\b(?:como (?:esta|ta|anda)|status|saude|temperatura|quente|esquentando|lento|lenta|lentidao|travando|devagar|memoria|armazenamento|espaco livre|espaco em disco)\b/;
const WIFI = /\b(?:wi ?-?fi|rede|redes|internet|conexao)\b/;

// "som", "rede", "memória" and "apagar" also belong to ordinary conversation.
// A device request is made only of these words; a stranger among them ("poema
// sobre o som do mar") means the owner is talking about something else.
const COMMON = new Set(("a o as os um uma uns umas de do da dos das no na nos nas em ao e que com sem pra pro para por favor me mim eu voce "
  + "meu minha meus minhas este esta esse essa isso aqui ai ja ta to tao estao anda muito pouco bem mais menos agora hoje tudo "
  + "quero pode poderia preciso vamos tem ha ver mostra mostrar mostre diz diga qual quais quanto quanta como porque se nao "
  + "abre abrir liga ligar ligue ligado ligada desliga desligar desligue desligado desligada volta voltar volte ativa ativar "
  + "coloca colocar coloque bota botar poe por deixa deixar muda mudar "
  + "notebook pc computador sistema maquina aparelho ordax pendrive tela "
  + "volume som audio mudo muta mutar silencia silenciar silencio alto baixo maximo minimo metade cento porcento nivel tira tirar tire corta cortar sai sair "
  + "aumenta aumentar aumente sobe subir suba abaixa abaixar abaixe baixa baixar baixe diminui diminuir diminua reduz reduzir caixa fone video musica "
  + "status saude temperatura quente esquentando lento lenta lentidao travando devagar memoria ram armazenamento espaco livre disco processador "
  + "wi fi wifi wi-fi rede redes internet conexao sinal conectado conectada desconecta desconectar desconecte reconecta reconectar reconecte "
  + "conecta conectar conecte religa lista listar liste disponivel disponiveis procura procurar perto salva funcionando caiu "
  + "reinicia reiniciar reinicie formata formatar apaga apagar exclui excluir deleta deletar "
  + "arquivo arquivos pasta pastas foto fotos documento documentos").split(" "));
const DEVICE = /\b(?:notebook|pc|computador|sistema|maquina|aparelho|ordax)\b/;
const DELETABLE = /\b(?:arquivos?|pastas?|fotos?|videos?|musicas?|documentos?|pendrive|disco|tudo)\b/;
const TALK = /\b(?:o que (?:e|sao|foi|significa|quer dizer)|explica|explicar|explique|sobre)\b/;
const HOW_TO = /^como (?:eu |se |que |posso |faco |fazer )*(?:para |pra )?[a-z]+[aei]r\b/;
const ORDER = /^(?:(?:por favor|quero|pode|poderia|preciso|vamos|voce)\s+)*(?:toca|toqu|lig|relig|deslig|volt|ativ|coloc|coloqu|bot|poe|deix|tir|cort|aument|sob|sub|abaix|baix|diminu|reduz|mut|silenci|conect|desconect|reconect)[a-z]*\b/;
const NO_SOUND = /\b(?:esta|ta|estou|to|ficou|continua) (?:sem (?:som|audio)|mudo)\b|\bnao (?:sai|tem) (?:som|audio)\b/;
const strangers = (said) => said.split(" ").filter((word) => !COMMON.has(word) && !/^\d+%?$/.test(word)).length;
// An order may carry its reason or one odd word: "abaixa o som que o bebê dormiu".
const isOrder = (said) => ORDER.test(said) && strangers(said.replace(/ (?:que|porque|pois|senao) .+$/, "")) <= 1;

const FILES = "(?:(?:o|a|os|as|de|da|do|em|no|na|meus|minha|minhas|pasta|arquivos|itens) )*";
const ORGANIZE = new RegExp(`^(?:organiza|organizar|organize|arruma|arrumar|arrume) ${FILES}downloads$`);
const LIST = new RegExp(`^(?:lista|listar|liste|o que tem|o que ha|quais arquivos tem) ${FILES}(documentos|imagens|downloads)$`);
const HISTORY = /^(?:(?:mostra|mostrar|mostre|ver) )?(?:o que (?:voce|a ia|o ordax) (?:ja )?fez|(?:o )?(?:historico|registro)(?: da ia| do ordax)?)$/;
const UNDO = /^(?:desfaz|desfazer|desfaca)(?: (?:isso|o ultimo|a ultima|o que (?:voce )?fez))?$/;
const TRASH = /\b(?:apaga|apagar|exclui|excluir|deleta|deletar)\b/;

const clamp = (value) => Math.max(0, Math.min(100, value));

// "o navegador na página do Google", "no site da Netflix": the place is what comes last.
const ON_THE_WAY = /^(?:(?:(?:o|no) )?(?:navegador|browser|internet),? (?:e )?)?(?:(?:em|no|na|com) )?(?:(?:o|a) )?(?:(?:p[áa]gina|site)(?: inicial)? (?:(?:do|da|de) )?)?(?=\S)/i;

function destination(raw) {
  const place = raw.replace(ON_THE_WAY, "");
  return place === raw ? named(raw) : named(raw) ?? named(place);
}

function named(raw) {
  const name = fold(raw).replace(/^(?:o|a|os|as|no|na)\s+/, "");
  const app = APPS.find(([, , names]) => names.includes(name));
  if (app) return { kind: "open-app", appId: app[0], label: app[1] };
  if (Object.hasOwn(SITES, name)) return { kind: "open-site", url: SITES[name], label: name };
  const address = raw.trim().replace(/[?!.,]+$/, "");
  const domain = address.toLowerCase().match(DOMAIN);
  if (domain) return { kind: "open-site", url: `https://${domain[1]}${address.slice(address.toLowerCase().indexOf(domain[1]) + domain[1].length)}`, label: domain[1] };
  return null;
}

function volumeRequest(said) {
  // A complaint is not an order to mute.
  if (NO_SOUND.test(said)) return { kind: "volume-status" };
  const exact = strangers(said) === 0 && !TALK.test(said);
  if (!VOLUME.test(said) || !(exact || (isOrder(said) && !TALK.test(said)))) return null;
  const number = said.match(/\b(\d{1,3})\b/);
  if (/\b(?:sem som|mudo|muta|mutar|silencia|silenciar|silencio)\b|\b(?:tira|tirar|tire|desliga|desligar|desligue|corta)\b.*\b(?:som|audio|volume)\b/.test(said)
      && !/\b(?:tira|tirar|tire|sai|sair)\b.*\bdo mudo\b/.test(said)) return { kind: "mute", muted: true };
  if (/\bdo mudo\b|\b(?:liga|ligar|ligue|volta|voltar|volte|ativa|ativar)\b.*\b(?:som|audio)\b/.test(said)) return { kind: "mute", muted: false };
  if (number) return { kind: "volume", percent: clamp(Number(number[1])) };
  if (/\b(?:maximo|tudo)\b/.test(said)) return { kind: "volume", percent: 100 };
  if (/\bmetade\b/.test(said)) return { kind: "volume", percent: 50 };
  if (/\b(?:aumenta|aumentar|aumente|sobe|subir|suba|mais alto|mais som|mais volume)\b/.test(said)) return { kind: "volume-step", step: 15 };
  if (/\b(?:abaixa|abaixar|abaixe|baixa|baixar|baixe|diminui|diminuir|diminua|reduz|mais baixo|menos)\b/.test(said)) return { kind: "volume-step", step: -15 };
  return exact ? { kind: "volume-status" } : null;
}

const AI_SETUP = /^(?:(?:quero|pode|como|vamos)\s+)*(?:lig|conect|configur|troc|mud|ajust|deslig|remov|tir|qual)[a-z]*\s+(?:(?:a|uma|outra|minha|de|e|esta|usando)\s+)*(?:ia|inteligencia artificial)(?:\s+(?:esta|ligada|usando|do ordax|do notebook|em uso))*$/;

/** What the owner asked for. Pure: nothing happens here. */
export function understand(text) {
  const whole = String(text ?? "").trim().replace(/^(?:ei |oi |ok )?ordax[, ]+/i, "")
    .replace(/[\s,]+(?:(?:pra|para|por) (?:mim|favor)|aí|agora)[.!?]*$/i, "").trim();
  const original = whole
    .replace(/^(?:(?:oi|ol[áa]|ei|ok|e|ent[ãa]o|agora|bom dia|boa tarde|boa noite|por favor|eu)[,!.\s]+)+/i, "")
    .replace(/^(?:quero|queria|gostaria(?: de)?|preciso|preciso de|ser[áa])\s+que\s+(?:(?:voc[êe]|tu)\s+)?/i, "").replace(/^(?:voc[êe] )?(?:pode|poderia|consegue) (?=[a-z]+[aei]r\b)/i, "")
    .replace(/[\s,]+(?:(?:pra|para|por) (?:mim|favor)|aí|agora)[.!?]*$/i, "").trim();
  const said = fold(original);
  if (!said) return { kind: "empty" };
  if (AI_SETUP.test(said)) return { kind: "ai-setup", query: original };
  if (ORGANIZE.test(said)) return { kind: "organize-downloads" };
  if (HISTORY.test(said)) return { kind: "history" };
  if (UNDO.test(said)) return { kind: "undo-last" };
  const list = said.match(LIST);
  if (list) return { kind: "list-folder", path: list[1] };

  const youtube = said.match(/^(?:toca|tocar|toque|coloca|colocar|coloque|bota|poe|assistir|procura|procurar|busca|buscar|pesquisa|pesquisar)\s+(?:(?:o|a|um|uma|video|videos|musica|musicas|de|do|da)\s+)*(.+?)\s+no youtube$/)
    ?? said.match(/^(?:toca|tocar|toque)\s+(?:(?:o|a|um|uma|video|videos|musica|musicas|de|do|da)\s+)*(.+)$/);
  if (youtube && !volumeRequest(youtube[1])) {
    return { kind: "open-site", url: searchUrl(youtube[1], "youtube"), label: `“${youtube[1]}” no YouTube` };
  }

  const open = said.match(OPEN);
  if (open) {
    // The address keeps its own capitals; only the verb was folded.
    const place = destination(original.split(/\s+/).slice(-open[1].split(" ").length).join(" "));
    if (place) return place;
  }

  const sound = volumeRequest(said);
  if (sound) return sound;

  const find = said.match(FIND);
  if (find) {
    const web = find[1].match(/^(.+?)\s+(?:na internet|na web|no google|no navegador)$/);
    if (web) return { kind: "open-site", url: searchUrl(web[1]), label: `busca por “${web[1]}”` };
    if (!/^(?:as |os )?redes?\b/.test(find[1])) {
      const query = find[1].replace(/^(?:(?:o|a|os|as|um|uma|meu|minha|meus|minhas|arquivo|arquivos|documento|documentos|foto|fotos|imagem|imagens|pasta|do|da|de|chamado|chamada|com|nome)\s+)+/, "");
      return { kind: "find-file", query };
    }
  }

  const talk = TALK.test(said);
  const exact = !talk && strangers(said) === 0;
  if (STATUS.test(said) && (DEVICE.test(said) ? !talk && strangers(said) <= 1 : exact && !WIFI.test(said)) && !HOW_TO.test(said)) return { kind: "status" };

  if (WIFI.test(said) && (exact || (!talk && isOrder(said)))) {
    if (/\b(?:desliga|desligar|desligue|desconecta|desconectar|desconecte)\b/.test(said)) return { kind: "wifi-off" };
    if (/\b(?:reconecta|reconectar|reconecte|conecta|conectar|conecte|liga|ligar|ligue|religa)\b/.test(said)) return { kind: "wifi-on" };
    if (/\b(?:lista|listar|liste|redes|disponiveis|procura|procurar|perto)\b/.test(said)) return { kind: "wifi-list" };
    if (/^(?:a |minha )?internet$/.test(said)) return destination("internet");
    if (exact) return { kind: "wifi-status" };
  }
  if (/\b(?:desliga|desligar|desligue|reinicia|reiniciar|reinicie|formata|formatar|apaga|apagar|exclui|excluir|deleta|deletar)\b/.test(said)
      && (exact || (!talk && (DEVICE.test(said) || DELETABLE.test(said))))) {
    // One named item can go to the trash, and the AI may say which. "Tudo" never.
    return { kind: "not-yet-safe", ...(TRASH.test(said) && !exact && !/\b(?:tudo|todos|todas|disco|pendrive)\b/.test(said) ? { query: original } : {}) };
  }
  return destination(original) ?? { kind: "unknown", query: whole };
}

const gigabytes = (bytes) => (bytes / 1024 ** 3).toLocaleString("pt-BR", { maximumFractionDigits: 1 });
const signalWord = (dbm) => (dbm === null ? "" : dbm >= -60 ? ", sinal forte" : dbm >= -72 ? ", sinal médio" : ", sinal fraco");

/**
 * ports: audio, networkStatus, networkManagement, metrics, readHealth, fileSearch;
 * any of them may be null. actions: openApp(id), openSite(url), openFolder(path).
 * brain, optional: ({ text, device, history }) => null when no AI is configured,
 * or { reply } or { action, ...fields }. Its word is never trusted, only checked.
 * files, optional: the handlers of the file actions (files.mjs).
 * did, optional: (kind) => keeps in the record that the AI did this here.
 * setup, optional: () => the reply that lets the owner choose, change or remove it.
 * orders, optional: the owner's AI of the Forge (orders.mjs). When it is the
 * choice, what the rules do not understand goes to it instead of to the brain.
 * The last exchanges live only in the returned function; its forget() drops them.
 */
export function createAsk({ ports, actions, brain = null, files = null, did = null, setup = null, orders = null }) {
  const web = (query) => ({ label: "Pesquisar na internet", run: () => actions.openSite(searchUrl(query)) });
  const adjust = (label) => (setup ? [{ label, run: setup }] : []);
  const output = async () => {
    const snapshot = await ports.audio?.read();
    const current = snapshot?.available ? snapshot.outputs.find((item) => item.id === snapshot.defaultOutputId) ?? snapshot.outputs[0] : null;
    if (!current) throw new Error("Não encontrei uma saída de som neste aparelho.");
    return current;
  };
  const setVolume = async (current, percent) => {
    if (current.muted && percent > 0) await ports.audio.setMuted(current.id, false);
    await ports.audio.setVolume(current.id, percent);
    return { text: `Volume em ${percent}%.` };
  };
  const connection = async () => {
    const { interfaces } = await ports.networkStatus.read();
    const wifi = interfaces.find((item) => item.kind === "wifi" && item.state === "connected");
    const cable = interfaces.find((item) => item.kind === "ethernet" && item.state === "connected");
    if (cable) return "conectado por cabo";
    if (!wifi) return null;
    const name = await ports.networkManagement?.status().then((state) => state.currentSsid).catch(() => null);
    return `Wi-Fi conectado${name ? ` em ${name}` : ""}${signalWord(wifi.signalDbm)}`;
  };

  const handlers = {
    empty: async () => ({ text: "" }),
    "open-app": async ({ appId, label }) => (actions.openApp(appId) === false
      ? { text: `${label} não está disponível agora.`, failed: true } : { text: `Abrindo ${label}.` }),
    "open-site": async ({ url, label }) => { await actions.openSite(url); return { text: `Abrindo ${label}.` }; },
    volume: async ({ percent }) => setVolume(await output(), percent),
    "volume-step": async ({ step }) => {
      const current = await output();
      return setVolume(current, clamp(current.volumePercent + step));
    },
    "volume-status": async () => {
      const current = await output();
      return { text: current.muted ? "O som está mudo." : `O volume está em ${current.volumePercent}%.` };
    },
    mute: async ({ muted }) => {
      const current = await output();
      await ports.audio.setMuted(current.id, muted);
      return { text: muted ? "Som desligado." : `Som ligado, em ${current.volumePercent}%.` };
    },
    "wifi-status": async () => {
      const state = await connection();
      return { text: state ? `${state[0].toUpperCase()}${state.slice(1)}.` : "Sem conexão com a rede agora." };
    },
    "wifi-list": async () => {
      const state = await ports.networkManagement.scan();
      const names = [...new Set((state.networks ?? []).map((item) => item.ssid).filter(Boolean))].slice(0, 6);
      return { text: names.length ? `Redes por perto: ${names.join(", ")}.` : "Não achei nenhuma rede por perto." };
    },
    "wifi-on": async () => {
      await ports.networkManagement.reconnect();
      return { text: "Conectando à rede salva." };
    },
    "wifi-off": async () => ({
      text: "Sem Wi-Fi, o acesso remoto também para. Quer desligar mesmo?",
      choices: [{ label: "Desligar o Wi-Fi", run: async () => {
        await ports.networkManagement.disconnect();
        return { text: "Wi-Fi desligado. Peça “ligar o Wi-Fi” para voltar." };
      } }],
    }),
    "find-file": async ({ query }) => {
      const found = ports.fileSearch ? await ports.fileSearch.search(query, { limit: 5 }) : [];
      if (found.length === 0) return { text: `Não achei “${query}” nos seus arquivos.`, choices: [web(query)] };
      return {
        text: found.length === 1 ? "Achei este arquivo:" : `Achei ${found.length} arquivos:`,
        choices: found.map((item) => ({
          label: item.name,
          run: () => { actions.openFolder(item.path.split("/").slice(0, -1).join("/")); return { text: `Abrindo a pasta de ${item.name}.` }; },
        })),
      };
    },
    status: async () => {
      const [metrics, health, network] = await Promise.all([
        ports.metrics?.read().catch(() => null), ports.readHealth?.().catch(() => null), connection().catch(() => null)]);
      const parts = [];
      let advice = "Está tudo normal.";
      if (health?.temperatureC != null) {
        parts.push(`temperatura ${health.temperatureC} °C`);
        if (health.slowedForHeat) advice = "Está quente, então reduzi a velocidade para ele não desligar. Deixe as saídas de ar livres.";
        else if (health.busy) advice = "O processador está bem ocupado agora; fechar abas de vídeo ajuda.";
      }
      if (metrics) {
        parts.push(`memória livre ${gigabytes(metrics.memoryAvailableBytes)} de ${gigabytes(metrics.memoryTotalBytes)} GB`);
        parts.push(`espaço livre ${gigabytes(metrics.userStorageFreeBytes)} GB`);
        if (metrics.memoryAvailableBytes < metrics.memoryTotalBytes * 0.12) advice = "A memória está quase cheia. Feche algumas abas ou aplicativos.";
        if (metrics.userStorageFreeBytes < 300 * 1024 ** 2) advice = "O espaço do pendrive está acabando.";
      }
      parts.push(network ?? "sem conexão com a rede");
      return { text: `${advice} ${parts.join(" · ")[0].toUpperCase()}${parts.join(" · ").slice(1)}.` };
    },
    "not-yet-safe": async () => ({ text: "Por segurança, ainda não desligo nem reinicio por aqui, e não apago nada de vez. Use o menu Desligar ou o app Arquivos." }),
    unknown: async ({ query }) => ({
      text: "Ainda não sei fazer isso. Posso pesquisar para você:", choices: [web(query), ...adjust("Ligar uma IA")],
    }),
    "ai-setup": async () => setup(),
    ...files,
  };

  const perform = async (request) => {
    try {
      return await handlers[request.kind](request);
    } catch (error) {
      const known = error instanceof Error && error.message.startsWith("Não encontrei");
      return { text: known ? error.message : "Não consegui fazer isso agora. Tente de novo em instantes.", error };
    }
  };

  /** What the AI chose: the host records its own part, this side tells the rest. */
  const performForAi = async (request) => {
    const reply = await perform(request);
    const { confirm, afterReading } = ACTIONS[request.kind];
    if (!reply.error && (confirm || afterReading)) did?.(request.kind);
    return reply;
  };

  let history = [];
  let readFile = false; // since then, whatever the AI wants to change waits for a click
  const remember = (list, text, decision) => {
    if (JSON.stringify(decision).length > MAX_REMEMBERED) return; // a long note would fill the next questions
    list.push({ text, decision });
    if (list.length > MAX_HISTORY) list.shift();
  };

  // All the AI learns about this device: no names, files or networks.
  const device = async () => {
    const current = await output().catch(() => null);
    return {
      now: ports.now?.() ?? null,
      volume: current ? { percent: current.volumePercent, muted: current.muted } : null,
    };
  };

  const consult = async (query) => {
    const current = history; // an answer that comes after forget() is not remembered
    let decision;
    try {
      decision = await brain({ text: query, device: await device(), history: [...current] });
    } catch (error) {
      const fixable = ["refused", "misconfigured", "credit", "forge-off"].includes(error?.reason);
      return { text: `${explainFailure(error)} Posso pesquisar para você:`, choices: [web(query), ...(fixable ? adjust("Ajustar a IA") : [])], error };
    }
    if (decision === null) return null;
    if (typeof decision?.reply === "string" && decision.reply.trim() && Object.keys(decision).length === 1) {
      const full = decision.reply.trim();
      const reply = full.length > MAX_REPLY ? `${full.slice(0, MAX_REPLY)}…` : full;
      remember(current, query, { reply });
      return { text: reply, choices: [web(query)], fromAi: true };
    }
    const plan = decision?.steps ? checkPlan(decision) : null;
    if (plan) {
      remember(current, query, decision);
      return { ...await perform({ ...plan, here: plan.here.map(({ request, label }) => ({ label, run: () => performForAi(request) })) }), fromAi: true };
    }
    const checked = checkAction(decision);
    if (!checked) return { text: "A IA respondeu algo que não sei usar. Posso pesquisar para você:", choices: [web(query)] };
    remember(current, query, decision);
    if (checked.request.kind === "read-file") {
      readFile = true;
      checked.request.question = query;
    }
    const button = checked.confirm ?? (readFile ? checked.afterReading : null);
    if (!button) return { ...await performForAi(checked.request), fromAi: true };
    return {
      text: `Entendi que você quer isto. Posso fazer?${checked.detail ? ` ${checked.detail}` : ""}`,
      choices: [{ label: button, run: () => performForAi(checked.request) }],
      fromAi: true,
    };
  };

  /** The owner's AI of the Forge; null while the choice is the API. */
  const order = async (query, options) => {
    try {
      return await orders.send(query, options);
    } catch (error) {
      if (options) return { text: explainFailure(error), error };
      const api = brain ? [{ label: "Pedir à IA da API", run: async () => await consult(query) ?? perform({ kind: "unknown", query }) }] : [];
      return { text: explainFailure(error), choices: [...api, ...adjust("Trocar quem responde")], error };
    }
  };

  const isOrder = (text) => { const { kind } = understand(text); return FROM_AFAR.has(kind) || ["wifi-off", "not-yet-safe"].includes(kind); };

  /**
   * The same rules, for an order the owner gave on another device: never an AI
   * of this side, never more than the click asks here. at: "no Notebook".
   * { understood, done, text }, plus the reply to show on this screen, if any.
   */
  const fromDevice = async ({ text, at = "" }) => {
    const request = understand(text);
    const { kind } = request;
    if (kind === "ai-setup" && !setup) return { understood: false };
    if (FROM_AFAR.has(kind)) {
      const { text: said, error, failed } = await perform(request);
      const words = said.replace(/^Abrindo (.+)\.$/, `Abri $1${at && ` ${at}`}.`);
      return { understood: true, done: !error && !failed, text: HERE_ONLY.has(kind) && at ? words.replace(/\.$/, ` ${at}.`) : words };
    }
    const confirm = `Falta confirmar na tela${at ? ` (${at})` : ""}.`;
    if (ON_THIS_SCREEN.has(kind) && handlers[kind]) {
      const reply = await perform(request);
      if (reply.error) return { understood: true, done: false, text: reply.text };
      const shown = kind === "find-file" || kind === "list-folder" || kind === "history";
      if (shown) return { understood: true, done: true, text: `${reply.text} A resposta está na tela${at ? ` (${at})` : ""}.`, reply };
      return reply.choices?.length || reply.form ? { understood: true, done: false, text: confirm, reply } : { understood: true, done: false, text: reply.text };
    }
    if (kind === "not-yet-safe" || isRisky(text)) {
      const query = request.query ?? null;
      if (!orders || !query) return { understood: true, done: false, text: (await perform({ kind: "not-yet-safe" })).text };
      return { understood: true, done: false, text: confirm, reply: {
        text: `Pediram de outro aparelho seu: “${query}”. Quer mesmo que a sua IA faça isso aqui?`,
        choices: [{ label: "Sim, pode fazer", run: () => order(query, { here: true }) }, { label: "Não", run: async () => ({ text: "Certo, não fiz nada." }) }],
      } };
    }
    return { understood: false };
  };

  const ask = async (written) => {
    const place = orders?.where?.(written, isOrder) ?? null;
    if (place?.device) return order(String(written).trim(), { device: place.device });
    const text = place?.text ?? written;
    let request = understand(text);
    if (request.kind === "ai-setup" && !setup) request = { kind: "unknown", query: request.query };
    if (orders && request.kind === "unknown") {
      const sent = await order(place ? String(written).trim() : request.query);
      if (sent) return sent;
    }
    // That AI may reach this computer by its own tools: erasing waits for a click.
    if (orders?.state.on && request.kind === "not-yet-safe" && request.query) {
      const { text: safe } = await perform(request);
      return { text: safe, choices: [{ label: `Pedir para ${orders.state.name}`, run: async () => await order(request.query, place ? { here: true } : undefined) ?? { text: safe } }] };
    }
    const answer = brain && (request.kind === "unknown" || (request.kind === "not-yet-safe" && request.query)) ? await consult(request.query) : null;
    if (answer) return answer;
    const current = history;
    const done = await perform(request);
    if (SHARED.has(request.kind) && !done.error) {
      const { kind, label, ...fields } = request;
      remember(current, String(text).trim(), { action: kind, ...fields });
    }
    return done;
  };
  return Object.assign(ask, { fromDevice, setup, orders, history: files?.history, forget() { history = []; readFile = false; } });
}
