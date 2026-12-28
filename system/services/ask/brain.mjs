// Turns a text model into the `brain` of createAsk: one question, one JSON
// object back. What it returns is still checked against the closed list.
import { ACTIONS } from "./actions.mjs";

// Only text goes between quotes: a model copies what it sees, and "50" is not 50.
const describe = ({ type, enum: options, minimum, maximum, hint = "texto" }) => (type === "integer" ? `<inteiro de ${minimum} a ${maximum}>`
  : type === "boolean" ? "<true ou false>" : `"<${options ? options.join(" ou ") : hint}>"`);

const LIST = Object.entries(ACTIONS).map(([action, { does, fields }]) => (
  `- {"action":"${action}"${Object.entries(fields).map(([name, rule]) => `,"${name}":${describe(rule)}`).join("")}} ${does}`
)).join("\n");

export const INSTRUCTIONS = `Você é o OrdaX, o assistente deste computador. Responda só com um objeto JSON, sem mais nada, em uma destas formas:
- {"reply": "<resposta>"} para conversar ou explicar: até 3 frases curtas, em português simples, sem formatação.
- uma ação da lista abaixo, com exatamente os campos mostrados, quando a pessoa pedir algo que ela faz.
- {"steps":[<ação>, <ação>]} quando o pedido tem de 2 a 5 partes, na ordem. Não ponha nela ações que só mostram ou leem algo. Um passo pode usar a pasta que outro criou.
Ações:
${LIST}
Para pesquisar, use open-site com https://duckduckgo.com/?q=<busca> ou https://www.youtube.com/results?search_query=<busca>.
Os arquivos da pessoa ficam em Documentos, Imagens e Downloads. Caminho é como Downloads/contrato.pdf; se ela não disser a pasta, use só o nome.
Você não faz mais nada além dessa lista: se pedirem outra coisa, diga isso em "reply". Nunca diga que fez algo.`;

/** The first JSON object in the text; models like to wrap it in a code block. */
export function readDecision(text) {
  const start = text.indexOf("{");
  try { return JSON.parse(text.slice(start, text.lastIndexOf("}") + 1)); } catch { return {}; }
}

/** complete({ system, history, user }) => the model's text, or null when there is none configured. */
export const createTextBrain = (complete) => async ({ text, device, history = [] }) => {
  const answer = await complete({
    system: `${INSTRUCTIONS}\nEstado do aparelho: ${JSON.stringify(device)}`,
    history: history.map((turn) => ({ user: turn.text, assistant: JSON.stringify(turn.decision) })),
    user: text,
  });
  return answer === null ? null : readDecision(answer);
};
