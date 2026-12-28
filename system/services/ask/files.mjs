// The owner's files, notes and reminders in "Peça ao OrdaX". The host finds
// every item, says what a change would do and keeps that plan; the button only
// sends its ticket back.
import { ACTIONS } from "./actions.mjs";
import { explainFailure } from "./requests.mjs";
import { receiver } from "./voice.mjs";

const PROBLEMS = Object.freeze({
  ambiguous: "Achei mais de um item com esse nome. Diga a pasta e o nome completo.",
  changed: "Algum item mudou depois que mostrei a lista, então não mexi em nada. Peça de novo.",
  empty: "Esse arquivo está vazio.",
  failed: "O pendrive não deixou fazer isso agora.",
  exists: "Já existe um item com esse nome lá, e eu não substituo nada.",
  expired: "Esse botão não vale mais. Peça de novo.",
  "inside-itself": "Não dá para mover uma pasta para dentro dela mesma.",
  invalid: "Não entendi qual arquivo ou pasta é.",
  "main-folder": "Não mexo nas pastas principais, só no que está dentro delas.",
  missing: "Não achei esse item. Procuro em Documentos, Imagens e Downloads.",
  name: "Esse nome não pode ser usado.",
  "not-folder": "O destino não é uma pasta.",
  "not-text": "Só consigo ler arquivos de texto simples.",
  "note-ambiguous": "Há mais de uma nota com esse título. Mude o título de uma delas no app Notas.",
  "note-full": "Essa nota não cabe mais nada. Crie outra.",
  "note-missing": "Não achei uma nota com esse título.",
  "notes-busy": "O app Notas ainda está gravando. Abra as Notas uma vez e peça de novo.",
  organized: "Não há nada para organizar em Downloads. O que acabou de chegar espera um minuto.",
  overlap: "Dois passos mexem no mesmo item. Peça um de cada vez.",
  private: "Isso fica fora do meu alcance: itens ocultos, atalhos e arquivos de senha ou chave.",
  "private-inside": "Essa pasta tem itens ocultos, atalhos ou arquivos de senha, então não mexo nela. Use o app Arquivos.",
  "secret-text": "Esse arquivo parece ter uma senha ou chave, então não envio para a IA.",
  text: "Esse texto está vazio, longo demais ou tem símbolos que não sei guardar.",
  "too-big": "Esse arquivo é grande demais para eu ler (até 256 KB).",
  "too-many": "Essa pasta tem itens demais para eu conferir. Use o app Arquivos.",
  when: "Diga um dia e uma hora que ainda não passaram, em até um ano.",
  "undo-gone": "Não dá mais para desfazer: o item mudou de lugar ou foi alterado depois.",
  where: "Diga em qual pasta: Documentos, Imagens ou Downloads.",
});

const MAX_ANSWER = 1500;
const place = (path) => path.slice(1);
const folderOf = (path) => place(path.slice(0, path.lastIndexOf("/")));
const nameOf = (path) => path.slice(path.lastIndexOf("/") + 1);
const inside = ({ inside: count }) => (count === null ? "" : count === 0 ? " (pasta vazia)" : ` (pasta com ${count} ${count === 1 ? "item" : "itens"})`);

const spoken = (when) => new Date(`${when}Z`).toLocaleString("pt-BR", { dateStyle: "full", timeStyle: "short", timeZone: "UTC" });

const DESCRIBE = Object.freeze({
  create: ({ to }) => `Criar a pasta ${place(to)}`,
  move: (step) => `Mover ${nameOf(step.from)}${inside(step)}: de ${folderOf(step.from)} para ${folderOf(step.to)}`,
  rename: (step) => `Renomear ${place(step.from)}${inside(step)} para ${nameOf(step.to)}`,
  note: ({ to, text }) => `Criar a nota “${to}”:\n${text}`,
  append: ({ to, text }) => `Acrescentar ao fim da nota “${to}”:\n${text}`,
  remind: ({ to, text }) => `Lembrar em ${spoken(to)}: ${text}`,
  restore: ({ to }) => `Tirar da Lixeira e devolver para ${place(to)}`,
  "trash-empty": ({ from }) => `Mandar a pasta ${place(from)} para a Lixeira, se estiver vazia`,
  "trash-note": ({ to }) => `Mandar a nota “${to}” para a lixeira das Notas`,
  "take-back": ({ to }) => `Tirar o último trecho da nota “${to}”`,
  silence: ({ to }) => `Desligar o lembrete de ${spoken(to)}. Ele continua no calendário, sem avisar`,
  trash: (step) => `Mandar para a Lixeira: ${place(step.from)}${inside(step)}`,
});

// The record says what happened, with fewer details than the plan had.
const DID = Object.freeze({
  create: ({ to }) => `Criei a pasta ${place(to)}`,
  move: ({ from, to }) => `Movi ${nameOf(from)} de ${folderOf(from)} para ${folderOf(to)}`,
  rename: ({ from, to }) => `Renomeei ${place(from)} para ${nameOf(to)}`,
  trash: ({ from }) => `Mandei para a Lixeira: ${place(from)}`,
  note: ({ to }) => `Criei a nota “${to}”`,
  append: ({ to }) => `Acrescentei texto na nota “${to}”`,
  remind: ({ to }) => `Criei um lembrete para ${spoken(to)}`,
  read: ({ from, to }) => `Enviei o texto de ${place(from)} para a IA (${receiver(to)})`,
  "open-app": () => "Abri um app",
  "open-site": () => "Abri uma página",
  volume: () => "Mudei o volume",
  "volume-step": () => "Mudei o volume",
  mute: () => "Liguei ou desliguei o som",
  "wifi-on": () => "Conectei o Wi-Fi",
});
const NOTE_STEPS = ["note", "append", "trash-note", "take-back"];

const AFTER = Object.freeze({
  trash: "Está na Lixeira. Dá para restaurar no app Arquivos.",
  note: "Pronto. A nota está no app Notas.",
  append: "Pronto. O texto está no fim da nota.",
  remind: "Pronto. Na hora, o aviso aparece no sino. Se o computador estiver desligado, aparece quando ligar, em até 7 dias.",
});

/**
 * send(message) => the host's answer, or null when no AI is connected; it
 * throws { reason }. Returns one handler for each action of the list that lives here.
 * notesOpen() => true while the Notes window holds its own copy of the notes,
 * which would replace what is written meanwhile. timeZone() is the owner's.
 */
export function createFileActions({ send, openFolder, setup, notesOpen = () => false, timeZone = () => "UTC" }) {
  const attempt = async (work) => {
    try {
      return await work();
    } catch (error) {
      const known = PROBLEMS[error?.reason];
      return known ? { text: known } : { text: error?.reason ? explainFailure(error) : "Não consegui fazer isso agora.", error };
    }
  };
  const nothing = { label: "Cancelar", run: () => ({ text: "Certo, não mexi em nada." }) };
  const open = (path) => ({ label: `Abrir ${nameOf(path)}`, run: () => { openFolder(path); return { text: `Abrindo ${nameOf(path)}.` }; } });

  /** One list and one button for what the host planned, then what is done `here`. */
  const show = ({ ticket, steps }, { here = [], intro = "Vou fazer só isto:", after }) => {
    const total = steps.length + here.length;
    const run = () => attempt(async () => {
      if (steps.some((step) => NOTE_STEPS.includes(step.do)) && notesOpen()) {
        return { text: "Feche a janela das Notas primeiro, para uma cópia não apagar a outra.", choices: [{ label: "Já fechei, fazer", run }, nothing] };
      }
      const { done, stopped, undo: entry = null } = ticket ? await send({ action: "run", ticket }) : { done: 0 };
      const back = entry ? [{ label: "Desfazer", run: () => undo(entry) }] : [];
      if (stopped) return { text: `Parei no meio: ${done} de ${total} feitos. O item seguinte mudou, já existe lá ou não pôde ser mexido.`, choices: back };
      const said = [];
      for (const step of here) {
        const { text, error } = await step.run();
        if (error) return { text: `Parei no meio: ${done + said.length} de ${total} feitos. ${text}`, choices: back, error };
        said.push(text);
      }
      const reply = after(said);
      return { ...reply, choices: [...(reply.choices ?? []), ...back] };
    });
    return {
      text: intro, items: [...steps.map((step) => DESCRIBE[step.do](step)), ...here.map((step) => step.label)],
      choices: [{ label: total === 1 ? "Fazer isto" : `Fazer os ${total} passos`, run }, nothing],
    };
  };

  const plan = ({ host, here }) => attempt(async () => {
    const planned = host.length === 0 ? { steps: [] } : await send({
      action: "plan",
      steps: host.map(({ kind, label: _label, ...fields }) => ({ action: kind, ...fields, ...(kind === "create-reminder" ? { timeZone: timeZone() } : {}) })),
    });
    const [first] = planned.steps;
    if (host.some(({ kind }) => kind === "organize-downloads")) {
      return show(planned, { here, intro: "Vou fazer só isto. O que não está na lista fica onde está:", after: () => ({ text: "Pronto.", choices: [open("/Downloads")] }) });
    }
    return show(planned, { here, after(said) {
      if (planned.steps.length + here.length > 1) return { text: ["Pronto, fiz tudo.", ...said].join(" ") };
      const text = AFTER[first?.do] ?? said[0];
      return text ? { text } : { text: "Pronto.", choices: [open(first.to.slice(0, first.to.lastIndexOf("/")))] };
    } });
  });

  const undo = (id) => attempt(async () => {
    const planned = await send({ action: "undo", id });
    return show(planned, {
      intro: `Para desfazer, vou fazer só isto:${planned.left > 0 ? ` (${planned.left} ${planned.left === 1 ? "item mudou depois e fica como está" : "itens mudaram depois e ficam como estão"})` : ""}`,
      after: () => ({ text: "Pronto, desfeito." }),
    });
  });

  const when = (at) => new Date(at).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: timeZone() });
  const history = () => attempt(async () => {
    const { entries } = await send({ action: "history" });
    if (entries.length === 0) return { text: "Ainda não fiz nada por aqui." };
    return { text: "O que já fiz, do mais novo para o mais antigo:", items: entries.map((entry) => ({
      text: `${when(entry.at)} · ${entry.steps.map((step) => DID[step.do](step)).join("; ")}${entry.total > entry.steps.length ? `; e mais ${entry.total - entry.steps.length}` : ""}${entry.undone ? " · desfeito" : ""}`,
      ...(entry.canUndo ? { label: "Desfazer", run: () => undo(entry.id) } : {}),
    })) };
  });

  const answer = (result) => {
    if (result === null) return setup();
    if (!result.ticket) return { text: `${place(result.path)}${result.part ? " (só o começo)" : ""}: ${result.text.trim().slice(0, MAX_ANSWER)}`, fromAi: true };
    return {
      text: `Para ler ${place(result.path)}, ${result.part ? "o começo do texto" : "o texto dele"} vai para a IA (${receiver(result.provider)}). Pode enviar?`,
      choices: [{ label: "Enviar este arquivo", run: () => attempt(async () => answer(await send({ action: "run", ticket: result.ticket }))) },
        { label: "Não enviar", run: () => ({ text: "Certo, não enviei nada." }) }],
    };
  };

  return Object.freeze({
    "list-folder": ({ path }) => attempt(async () => {
      const found = await send({ action: "list-folder", path });
      const more = found.total - found.entries.length;
      return {
        text: found.total === 0 ? `${place(found.path)} está vazia.` : `Em ${place(found.path)}:`,
        items: [...found.entries.map(({ name, folder }) => (folder ? `${name} (pasta)` : name)), ...(more > 0 ? [`… e mais ${more}`] : [])],
        choices: [open(found.path)],
      };
    }),
    plan,
    history,
    "undo-last": () => attempt(async () => {
      const last = (await send({ action: "history" })).entries.find((entry) => entry.canUndo);
      return last ? undo(last.id) : { text: "Não há nada que eu possa desfazer." };
    }),
    ...Object.fromEntries(Object.keys(ACTIONS).filter((action) => ACTIONS[action].onHost)
      .map((action) => [action, (request) => plan({ host: [request], here: [] })])),
    "read-file": ({ path, question }) => attempt(async () => answer(await send({ action: "read-file", path, question }))),
  });
}
