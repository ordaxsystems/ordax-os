// The owner's files in "Peça ao OrdaX". The host finds every item, says what a
// change would do and keeps that plan; the button only sends its ticket back.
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
  organized: "Não há nada para organizar em Downloads. O que acabou de chegar espera um minuto.",
  private: "Isso fica fora do meu alcance: itens ocultos, atalhos e arquivos de senha ou chave.",
  "private-inside": "Essa pasta tem itens ocultos, atalhos ou arquivos de senha, então não mexo nela. Use o app Arquivos.",
  "secret-text": "Esse arquivo parece ter uma senha ou chave, então não envio para a IA.",
  "too-big": "Esse arquivo é grande demais para eu ler (até 256 KB).",
  "too-many": "Essa pasta tem itens demais para eu conferir. Use o app Arquivos.",
  where: "Diga em qual pasta: Documentos, Imagens ou Downloads.",
});

const MAX_ANSWER = 1500;
const place = (path) => path.slice(1);
const folderOf = (path) => place(path.slice(0, path.lastIndexOf("/")));
const nameOf = (path) => path.slice(path.lastIndexOf("/") + 1);
const inside = ({ inside: count }) => (count === null ? "" : count === 0 ? " (pasta vazia)" : ` (pasta com ${count} ${count === 1 ? "item" : "itens"})`);

const DESCRIBE = Object.freeze({
  create: ({ to }) => `Criar a pasta ${place(to)}`,
  move: (step) => `Mover ${nameOf(step.from)}${inside(step)}: de ${folderOf(step.from)} para ${folderOf(step.to)}`,
  rename: (step) => `Renomear ${place(step.from)}${inside(step)} para ${nameOf(step.to)}`,
  trash: (step) => `Mandar para a Lixeira: ${place(step.from)}${inside(step)}`,
});

/**
 * send(message) => the host's answer, or null when no AI is connected; it
 * throws { reason }. Returns one handler for each file action of the list.
 */
export function createFileActions({ send, openFolder, setup }) {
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

  const change = (action) => ({ kind: _kind, label: _label, ...fields }) => attempt(async () => {
    const { ticket, steps } = await send({ action, ...fields });
    const last = steps.at(-1);
    return {
      text: action === "organize-downloads" ? "Vou fazer só isto. O que não está na lista fica onde está:" : "Vou fazer só isto:",
      items: steps.map((step) => DESCRIBE[step.do](step)),
      choices: [{ label: steps.length === 1 ? "Fazer isto" : `Fazer os ${steps.length} passos`, run: () => attempt(async () => {
        const { done, stopped } = await send({ action: "run", ticket });
        if (stopped) return { text: `Parei no meio: ${done} de ${steps.length} feitos. O item seguinte mudou, já existe lá ou não pôde ser mexido.` };
        return last.do === "trash" ? { text: "Está na Lixeira. Dá para restaurar no app Arquivos." }
          : { text: "Pronto.", choices: [open(action === "organize-downloads" ? "/Downloads" : last.to.slice(0, last.to.lastIndexOf("/")))] };
      }) }, nothing],
    };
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
    "create-folder": change("create-folder"),
    "move-file": change("move-file"),
    "rename-file": change("rename-file"),
    "trash-file": change("trash-file"),
    "organize-downloads": change("organize-downloads"),
    "read-file": ({ path, question }) => attempt(async () => answer(await send({ action: "read-file", path, question }))),
  });
}
