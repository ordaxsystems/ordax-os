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
const integer = (minimum, maximum) => Object.freeze({ type: "integer", minimum, maximum });

/**
 * What the AI may choose. `confirm` is the button the owner must press first:
 * anything that touches the network, the power or data needs one. Turning the
 * Wi-Fi off has none here because its handler already asks everyone.
 */
export const ACTIONS = Object.freeze({
  "open-app": { does: "abre um app do sistema", fields: { appId: { type: "string", enum: APPS.map(([id]) => id) } } },
  "open-site": { does: "abre uma página", fields: { url: { type: "string", maxLength: 500 } } },
  volume: { does: "põe o volume em um valor", fields: { percent: integer(0, 100) } },
  "volume-step": { does: "sobe ou desce o volume", fields: { step: integer(-50, 50) } },
  "volume-status": { does: "diz o volume atual", fields: none },
  mute: { does: "liga ou desliga o mudo", fields: { muted: { type: "boolean" } } },
  "wifi-status": { does: "diz como está a conexão", fields: none },
  "wifi-list": { does: "lista as redes Wi-Fi por perto", fields: none },
  "wifi-on": { does: "conecta à rede Wi-Fi salva", fields: none, confirm: "Conectar o Wi-Fi" },
  "wifi-off": { does: "desconecta o Wi-Fi", fields: none },
  "find-file": { does: "procura um arquivo da pessoa pelo nome", fields: { query: { type: "string", maxLength: 100 } } },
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
  const { fields, confirm } = ACTIONS[action];
  const names = Object.keys(fields);
  if (Object.keys(values).length !== names.length
      || !names.every((name) => Object.hasOwn(values, name) && fits(fields[name], values[name]))) return null;
  if (action === "open-site") {
    const page = site(values.url);
    return page && { request: { kind: action, url: page.url, label: page.label }, confirm: page.confirm, detail: page.url };
  }
  const label = action === "open-app" ? { label: APPS.find(([id]) => id === values.appId)[1] } : {};
  return { request: { kind: action, ...values, ...label }, confirm };
}
