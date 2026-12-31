// Everything "Peça ao OrdaX" can do, in one closed list. The rules and the AI
// both end here: an action or a field that is not in this file does not run.

/** id, name on screen, and how people call it. */
export const APPS = Object.freeze([
  ["settings", "Ajustes", ["ajuste", "ajustes", "configuracao", "configuracoes"]],
  ["system", "Sistema", ["sistema"]],
  ["store", "Loja", ["loja", "loja de aplicativos"]],
  ["account", "Conta", ["conta", "minha conta"]],
  ["files", "Arquivos", ["arquivo", "arquivos", "meus arquivos", "pastas"]],
  ["internet", "Internet", ["internet", "navegador", "browser"]],
  ["notes", "Bloco de notas", ["bloco de notas", "bloco de nota", "notas", "minhas notas", "app notas"]],
  ["remote-access", "Acesso remoto", ["acesso remoto"]],
]);

export const SITES = Object.freeze({
  youtube: "https://www.youtube.com/",
  google: "https://www.google.com/",
  gmail: "https://mail.google.com/",
  "google drive": "https://drive.google.com/",
  drive: "https://drive.google.com/",
  "google maps": "https://www.google.com/maps",
  maps: "https://www.google.com/maps",
  whatsapp: "https://web.whatsapp.com/",
  "whatsapp web": "https://web.whatsapp.com/",
  zap: "https://web.whatsapp.com/",
  telegram: "https://web.telegram.org/",
  instagram: "https://www.instagram.com/",
  facebook: "https://www.facebook.com/",
  netflix: "https://www.netflix.com/",
  spotify: "https://open.spotify.com/",
  github: "https://github.com/",
  wikipedia: "https://pt.wikipedia.org/",
  chatgpt: "https://chatgpt.com/",
  claude: "https://claude.ai/",
  gemini: "https://gemini.google.com/",
});

export function searchUrl(query, site = "web") {
  const text = encodeURIComponent(query);
  return site === "youtube" ? `https://www.youtube.com/results?search_query=${text}` : `https://duckduckgo.com/?q=${text}`;
}

const none = Object.freeze({});
const text = (maxLength) => Object.freeze({ type: "string", maxLength });
const integer = (minimum, maximum) => Object.freeze({ type: "integer", minimum, maximum });

/**
 * What the AI may choose. `confirm` is the button the owner must press first:
 * anything that touches the network, the power or data needs one. Turning the
 * Wi-Fi off and changing files have none here because their handlers already
 * ask everyone. `afterReading` is the button for the rest of what changes
 * something: from the moment a file was read, those wait for the owner too.
 * `onHost` changes are planned, shown and done by the host (files.mjs).
 */
export const ACTIONS = Object.freeze({
  "open-app": { does: "abre um app do sistema", fields: { appId: { type: "string", enum: APPS.map(([id]) => id) } }, afterReading: ({ label }) => `Abrir ${label}` },
  "open-site": { does: "abre uma página", fields: { url: text(500) }, afterReading: ({ label }) => `Abrir ${label}` },
  volume: { does: "põe o volume em um valor", fields: { percent: integer(0, 100) }, afterReading: ({ percent }) => `Pôr o volume em ${percent}%` },
  "volume-step": { does: "sobe ou desce o volume", fields: { step: integer(-50, 50) }, afterReading: ({ step }) => `Mudar o volume em ${step}` },
  "volume-status": { does: "diz o volume atual", fields: none },
  mute: { does: "liga ou desliga o mudo", fields: { muted: { type: "boolean" } }, afterReading: ({ muted }) => (muted ? "Desligar o som" : "Ligar o som") },
  "wifi-status": { does: "diz como está a conexão", fields: none },
  "wifi-list": { does: "lista as redes Wi-Fi por perto", fields: none },
  "wifi-on": { does: "conecta à rede Wi-Fi salva", fields: none, confirm: "Conectar o Wi-Fi" },
  "wifi-off": { does: "desconecta o Wi-Fi", fields: none },
  "find-file": { does: "procura um arquivo da pessoa pelo nome", fields: { query: text(100) } },
  "list-folder": { does: "mostra o que há em uma pasta", fields: { path: text(300) } },
  "create-folder": { onHost: true, does: "cria a pasta desse caminho", fields: { path: text(300) } },
  "move-file": { onHost: true, does: "move um arquivo ou pasta para outra pasta", fields: { from: text(300), to: text(300) } },
  "rename-file": { onHost: true, does: "troca o nome de um arquivo ou pasta", fields: { path: text(300), name: text(200) } },
  "trash-file": { onHost: true, does: "manda um arquivo ou pasta para a Lixeira", fields: { path: text(300) } },
  "organize-downloads": { onHost: true, does: "separa Downloads em pastas por tipo", fields: none },
  "read-file": { does: "lê um arquivo de texto para resumir ou responder sobre ele", fields: { path: text(300) } },
  "create-note": { onHost: true, does: "cria uma nota", fields: { title: text(120), text: text(4000) } },
  "append-note": { onHost: true, does: "acrescenta texto ao fim de uma nota que já existe", fields: { title: text(120), text: text(4000) } },
  "create-reminder": { onHost: true, does: "avisa a pessoa em um dia e hora", fields: { text: text(200), when: { ...text(16), hint: "AAAA-MM-DDTHH:MM" } } },
  status: { does: "diz temperatura, memória, espaço e rede do computador", fields: none },
});

const fits = (rule, value) => {
  if (rule.type === "integer") return Number.isInteger(value) && value >= rule.minimum && value <= rule.maximum;
  if (rule.type === "boolean") return typeof value === "boolean";
  return typeof value === "string" && value.trim() !== "" && (rule.enum ? rule.enum.includes(value) : value.length <= rule.maxLength);
};

function site(address) {
  let url;
  try { url = new URL(address); } catch { return null; }
  if (url.protocol !== "https:" || url.username || url.password || url.port
      || !/^(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+$/.test(url.hostname)) return null;
  const known = Object.values(SITES).includes(url.href)
    || ["https://www.youtube.com/results", "https://duckduckgo.com/"].includes(url.origin + url.pathname);
  return { url: url.href, label: url.hostname, ...(known ? {} : { confirm: `Abrir ${url.hostname}` }) };
}

/**
 * Turns the AI's choice into a request the handlers know, or null. The names
 * and the fields must match the list exactly; nothing is corrected or guessed.
 */
export function checkAction(choice) {
  if (choice === null || typeof choice !== "object" || !Object.hasOwn(ACTIONS, choice.action)) return null;
  const { action, ...values } = choice;
  const { fields, confirm, afterReading } = ACTIONS[action];
  const names = Object.keys(fields);
  if (Object.keys(values).length !== names.length
      || !names.every((name) => Object.hasOwn(values, name) && fits(fields[name], values[name]))) return null;
  if (action === "open-site") {
    const page = site(values.url);
    return page && { request: { kind: action, url: page.url, label: page.label }, confirm: page.confirm, afterReading: afterReading(page), detail: page.url };
  }
  const label = action === "open-app" ? { label: APPS.find(([id]) => id === values.appId)[1] } : {};
  return { request: { kind: action, ...values, ...label }, confirm, afterReading: afterReading?.({ ...values, ...label }) };
}

/**
 * A short plan, { steps: [choice, …] }: each step passes the same list, and one
 * bad step refuses them all. Looking and reading are not steps, and the Wi-Fi
 * is never cut in the middle of a plan. Null when it is not one.
 */
export function checkPlan({ steps, ...rest }) {
  if (!Array.isArray(steps) || steps.length < 1 || steps.length > 5 || Object.keys(rest).length > 0) return null;
  const checked = steps.map(checkAction);
  if (!checked.every((step) => step && (ACTIONS[step.request.kind].onHost || step.confirm || step.afterReading))) return null;
  const here = checked.filter((step) => !ACTIONS[step.request.kind].onHost);
  return {
    kind: "plan",
    host: checked.filter((step) => !here.includes(step)).map((step) => step.request),
    here: here.map((step) => ({ request: step.request, label: `${step.confirm ?? step.afterReading}${step.detail ? ` (${step.detail})` : ""}` })),
  };
}
