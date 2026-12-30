// Which of the owner's devices a request is for: "no notebook, abre o bloco de
// notas" or "abre o youtube no celular". Plain rules, no AI. A device named in
// the middle of a subject ("um texto sobre o notebook") is not an address.

const KINDS = Object.freeze({
  computador: ["computador", "pc", "desktop", "computador de mesa"],
  notebook: ["notebook", "laptop", "note"],
  celular: ["celular", "telefone", "smartphone"],
});

const fold = (text) => String(text).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
  .replace(/[^\p{L}\p{N}%-]+/gu, " ").trim();
const verbs = (stems, endings) => stems.split(" ").flatMap((stem) => endings.map((end) => stem + end));

// What a person tells a device to do. Making or writing something (cria,
// escreve, quero um…) is work for an AI, wherever the thing will be used.
const DO = [
  ...verbs("fech mostr inici entr acess instal desinstal envi mand execut apag aument abaix baix silenci mut par paus cort tir vir deix us test ativ desativ conect desconect reconect procur list copi format", ["a", "ar", "e"]),
  ...verbs("li desli reli pa", ["ga", "gar", "gue"]), ...verbs("to colo", ["ca", "car", "que"]), ...verbs("bus pesqui", ["ca", "car", "que", "sa", "sar", "se"]),
  "abre", "abrir", "abra", "abri", "bota", "botar", "bote", "poe", "por", "sobe", "subir", "suba", "diminui", "diminuir", "diminua", "reduz", "reduzir",
  "exclui", "excluir", "deleta", "deletar", "roda", "rodar", "rode", "reinicia", "reiniciar", "reinicie", "organiza", "organizar", "organize", "desfaz", "desfazer",
  "vai", "ver", "formatar", "formate", "volume", "som", "status",
].join("|");
const POLITE = "(?:(?:por favor|por gentileza|bom dia|boa tarde|boa noite|quero|queria|gostaria|gostava|pode|podia|poderia|consegue|preciso|vamos|voce|eu|tu|ordax|forge|ei|oi|ola|ai|entao|agora|me|que|de) )*";
const ORDER = new RegExp(`^${POLITE}(?:${DO})\\b`);
const QUESTION = /^(?:como (?:esta|ta|anda)|quant[oa]s?|qual|quais|o que tem|que horas|tem)\b/;
// From here on, the device at the end belongs to the subject, not to the order.
const SUBJECT = /\b(?:sobre|como|(?:para|pra|de) \p{L}+[aei]r)\b/u;

const words = (text) => [...String(text).matchAll(/\S+/g)].map((found) => ({
  at: found.index, end: found.index + found[0].length, said: fold(found[0]), stop: /[,:;–—-]$/.test(found[0]),
}));
const IN = new Set(["no", "na", "em", "pelo", "pela"]);
const OF = new Set(["o", "a", "meu", "minha", "seu", "nosso", "nossa"]);
const BEFORE = new Set(["ordax", "ei", "oi", "por", "favor", "la", "ai", "aqui"]);
const AFTER = new Set(["agora", "ai", "la", "ja", "por", "favor", "pra", "para", "mim"]);

/** Every way to call a device, the longest first. The kind counts less than a name. */
function names(devices) {
  const found = [];
  const has = (kind) => devices.some((device) => device.kind === kind);
  for (const device of devices) {
    for (const name of [device.name, ...(device.nicknames ?? [])]) if (fold(name)) found.push([fold(name), device.id, 1]);
    for (const name of KINDS[device.kind] ?? []) found.push([name, device.id, 0]);
    // Without a desktop computer, "o computador" is the notebook.
    if (device.kind === "notebook" && !has("computador")) for (const name of KINDS.computador) found.push([name, device.id, 0]);
  }
  return found;
}

const pick = (known, matches) => {
  const best = known.filter(([name]) => matches(name)).sort((a, b) => b[0].length - a[0].length || b[2] - a[2]);
  if (!best.length) return null;
  const same = best.filter(([name, , own]) => name === best[0][0] && own === best[0][2]);
  return { name: best[0][0], ids: [...new Set(same.map(([, id]) => id))] };
};

// After a device named midway, only what goes on with the order: "no
// computador na página…", never "no computador do João".
const FOLLOWS = new Set([...IN, "nos", "nas", "o", "a", "os", "as", "um", "uma"]);

/** "Abra o navegador no computador na página do Google". */
function midway(original, all, known) {
  for (let at = 1; at < all.length; at += 1) {
    if (!IN.has(all[at].said)) continue;
    const first = at + (OF.has(all[at + 1]?.said) ? 2 : 1);
    const ahead = all.slice(first).map((word) => word.said).join(" ");
    const middle = pick(known, (name) => ahead.startsWith(`${name} `));
    if (!middle) continue;
    const after = first + middle.name.split(" ").length;
    const order = all.slice(0, at).map((word) => word.said).join(" ");
    if (!FOLLOWS.has(all[after].said) || !ORDER.test(order) || SUBJECT.test(order.replace(new RegExp(`^${POLITE}`), ""))) return null;
    return { ids: middle.ids, text: `${original.slice(0, all[at - 1].end)} ${original.slice(all[after].at).trim()}` };
  }
  return null;
}

/**
 * devices: [{ id, name, kind, nicknames }]. Returns { ids, text }: the devices
 * that fit and the order without the address; null when no device was addressed.
 */
export function addressOf(text, devices) {
  const original = String(text ?? "");
  const all = words(original).filter((word) => word.said);
  const known = names(devices ?? []);
  if (!all.length || !known.length) return null;

  let start = 0;
  while (start < all.length && BEFORE.has(all[start].said)) start += 1;
  const placed = IN.has(all[start]?.said);
  let first = start + (placed ? 1 : 0);
  if (placed && OF.has(all[first]?.said)) first += 1;
  const ahead = all.slice(first).map((word) => word.said).join(" ");
  const front = pick(known, (name) => `${ahead} `.startsWith(`${name} `));
  if (front) {
    const after = first + front.name.split(" ").length;
    const rest = all.slice(after);
    const order = rest.map((word) => word.said).join(" ");
    const called = all[after - 1]?.stop === true;
    if (order && (called || (placed && (ORDER.test(order) || QUESTION.test(order))))) return { ids: front.ids, text: original.slice(rest[0].at).trim() };
  }

  let end = all.length;
  while (end > 0 && AFTER.has(all[end - 1].said)) end -= 1;
  const behind = all.slice(0, end).map((word) => word.said).join(" ");
  const back = pick(known, (name) => behind.endsWith(` ${name}`));
  if (!back) return midway(original, all, known);
  let last = end - back.name.split(" ").length;
  if (OF.has(all[last - 1]?.said) && IN.has(all[last - 2]?.said)) last -= 1;
  if (!IN.has(all[last - 1]?.said)) return null;
  last -= 1;
  while (last > 0 && ["la", "ai", "aqui"].includes(all[last - 1].said)) last -= 1;
  const order = all.slice(0, last).map((word) => word.said).join(" ");
  if (!order || SUBJECT.test(order.replace(new RegExp(`^${POLITE}`), "").replace(QUESTION, "")) || !(ORDER.test(order) || QUESTION.test(order))) return null;
  return { ids: back.ids, text: original.slice(0, all[last - 1].end).replace(/[\s,;:–—-]+$/, "") };
}

// Nothing here is undone with a second request: the owner confirms on the
// screen of the device where it would happen, whoever asked.
const RISKY = new RegExp(`^${POLITE}(?:nao )?(?:${[
  ...verbs("apag delet envi mand instal desinstal compr formata encaminh transfer remov public post", ["a", "ar", "e"]),
  ...verbs("pa desli", ["ga", "gar", "gue"]), "exclui", "excluir", "exclua", "reinicia", "reiniciar", "reinicie", "formatar", "formate", "responde", "responder", "responda", "vende", "vender", "limpa", "limpar", "limpe", "esvazia", "esvaziar", "esvazie",
].join("|")})\\b`);
const RISKY_LATER = /\b(?:e|depois|entao|para|pra) (?:apag|exclu|delet|envi|mand|pag|compr|instal|desinstal|deslig|reinici|format|public|transfer)\p{L}*/u;
export const isRisky = (text) => RISKY.test(fold(text)) || RISKY_LATER.test(fold(text));

/**
 * known: { devices, main }, as the Forge tells it; `here` marks this one.
 * { here: true, text } is for this device; { device } goes to another: true
 * when the words name it, its id when it is only the owner's choice for orders
 * without an address. Null: nobody was named, so it stays here.
 */
export function whereTo(text, known, isOrder) {
  if (!known) return null;
  const named = addressOf(text, known.devices);
  const mine = known.devices.find((device) => device.here)?.id;
  if (named) return named.ids.length === 1 && named.ids[0] === mine ? { here: true, text: named.text } : { device: true };
  return known.main && known.main !== mine && isOrder(text) ? { device: known.main } : null;
}
