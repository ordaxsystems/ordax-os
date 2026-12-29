// Teclado virtual clicável (OSK) — o notebook do dono tem o teclado quebrado,
// então todo campo de texto/senha precisa ser digitável com mouse/trackpad.
// Sem biblioteca externa: painel fixo embaixo, botões que não roubam o foco
// (mousedown com preventDefault) e inserção na posição do cursor com evento
// `input` real, para os handlers existentes (validação, rascunho, submit)
// enxergarem a digitação como se viesse do teclado físico.
//
// Labels and the accent layer come from the i18n catalog (osk.* in
// owner-system-panels catalogs, 5 locales) via the injected
// translate; without one (or if it does not know an id yet), the
// pt-BR source catalog is the fallback, never a raw message id. The
// accent rows are keyboard data per locale, not copy.
import { OWNER_SYSTEM_PANELS_SOURCE_MESSAGES } from "../../services/i18n/catalog/owner-system-panels.mjs";

function fallbackTranslate(id, params = {}) {
  const text = OWNER_SYSTEM_PANELS_SOURCE_MESSAGES[id] ?? id;
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

function resolveTranslate(translate) {
  if (typeof translate !== "function") return fallbackTranslate;
  return (id, params = {}) => {
    try {
      const translated = translate(id, params);
      return typeof translated === "string" && translated && translated !== id
        ? translated
        : fallbackTranslate(id, params);
    } catch {
      return fallbackTranslate(id, params);
    }
  };
}

const TEXT_TYPES = new Set([
  "", "text", "password", "email", "search", "tel", "url", "number",
]);

const LETTER_ROWS = [
  "1234567890",
  "qwertyuiop",
  "asdfghjkl",
  "zxcvbnm",
];
const SYMBOL_ROWS = [
  "!@#$%^&*()",
  "-_=+[]{}|\\",
  ";:'\",.<>/?",
  "`~",
];
const SHIFTED_DIGITS = ")!@#$%^&*(";
// Camada de acentos por locale (osk.accentRows no catálogo, fileiras
// separadas por "|"): caracteres diretos, sem dead-key (o dono digita
// com mouse; compor acento+letra seria dois cliques e um estado
// invisível). Sem translate, o fallback é a fileira pt-BR do SOURCE.
// Shift maiusculiza via toUpperCase, com ß virando ẞ (não "SS").
function accentRows(translate) {
  const rows = translate("osk.accentRows")
    .split("|")
    .map((row) => row.trim())
    .filter(Boolean);
  return rows.length > 0
    ? rows
    : OWNER_SYSTEM_PANELS_SOURCE_MESSAGES["osk.accentRows"].split("|");
}

// Grafemas, não unidades UTF-16: apagar "á" decomposto (a + U+0301),
// emoji com ZWJ/modificador ou bandeira (par de indicadores regionais)
// um code unit por vez deixava metade do caractere no campo (surrogate
// órfão, acento flutuante). Intl.Segmenter é a fonte; o fallback manual
// cobre marcas combinantes, seletores de variação, modificadores de tom
// de pele, sequências ZWJ e pares regionais.
const segmenter = (() => {
  try {
    return typeof Intl !== "undefined" && Intl.Segmenter
      ? new Intl.Segmenter(undefined, { granularity: "grapheme" })
      : null;
  } catch {
    return null;
  }
})();

export function oskGraphemes(text) {
  const value = String(text ?? "");
  if (!value) return [];
  if (segmenter) return [...segmenter.segment(value)].map((part) => part.segment);
  const clusters = [];
  let regionalPending = false;
  for (const char of value) {
    const code = char.codePointAt(0);
    const joinsPrevious = clusters.length > 0 && (
      /[\p{M}\uFE0E\uFE0F]/u.test(char)
      || (code >= 0x1F3FB && code <= 0x1F3FF)
      || char === "\u200D"
      || clusters.at(-1).endsWith("\u200D")
      || (regionalPending && code >= 0x1F1E6 && code <= 0x1F1FF)
    );
    if (joinsPrevious) clusters[clusters.length - 1] += char;
    else clusters.push(char);
    regionalPending = code >= 0x1F1E6 && code <= 0x1F1FF && !joinsPrevious;
  }
  return clusters;
}

// Intervalo [start,end) expandido às fronteiras de grafema: seleção
// programática pode cair no meio de um cluster, e apagar/inserir ali
// partiria o caractere.
function graphemeSpan(value, start, end) {
  let from = start;
  let to = end;
  let index = 0;
  for (const cluster of oskGraphemes(value)) {
    const next = index + cluster.length;
    if (index < start && start < next) from = index;
    if (index < end && end < next) to = next;
    index = next;
  }
  return [from, to];
}

export function isOskField(element) {
  if (!element || element.disabled || element.readOnly) return false;
  const tag = String(element.tagName || "").toUpperCase();
  if (tag === "TEXTAREA") return true;
  if (tag !== "INPUT") return false;
  return TEXT_TYPES.has(String(element.type || "text").toLowerCase());
}

export function oskRows({ shift = false, symbols = false, accents = false, translate } = {}) {
  const base = accents
    ? accentRows(resolveTranslate(translate))
    : symbols ? SYMBOL_ROWS : LETTER_ROWS;
  return base.map((row) => oskGraphemes(row).map((key) => {
    if (!shift) return key;
    if (key === "ß") return "ẞ";
    if (key.toLowerCase() !== key.toUpperCase()) return key.toUpperCase();
    const digit = "0123456789".indexOf(key);
    if (digit >= 0) return SHIFTED_DIGITS[digit];
    return key;
  }));
}

function fire(field, type, init = {}) {
  const view = field.ownerDocument?.defaultView ?? globalThis;
  let event;
  try {
    const Ctor = type === "input" ? view.InputEvent : view.KeyboardEvent;
    event = new Ctor(type, { bubbles: true, cancelable: true, ...init });
  } catch {
    event = { type, bubbles: true, ...init };
  }
  field.dispatchEvent(event);
  return event;
}

// Aplica uma tecla ao campo. `key` é um grafema, ou "Backspace"/"Enter"/
// " " (espaço). Retorna true se o valor mudou ou o Enter foi despachado.
// Respeita o mesmo contrato do teclado físico: `beforeinput` cancelável
// (handler que veta a digitação veta também o OSK) e `maxlength` (o PIN
// de 6 dígitos do first-run era furável clicando além do limite).
export function applyOskKey(field, key) {
  if (!isOskField(field)) return false;
  const value = String(field.value ?? "");
  let start = field.selectionStart ?? value.length;
  let end = field.selectionEnd ?? start;
  if (start === null) start = value.length;
  if (end === null) end = start;
  start = Math.min(Math.max(0, start), value.length);
  end = Math.min(Math.max(start, end), value.length);

  if (key === "Enter") {
    if (String(field.tagName).toUpperCase() === "TEXTAREA") {
      return insertText(field, "\n", start, end);
    }
    // Enter físico num campo de formulário submete implicitamente; o
    // keydown sintético sozinho não (evento não-confiável nunca dispara
    // a submissão implícita), então PIN/formulário só com handler de
    // submit ficava morto no OSK. Quem veta no keydown (preventDefault)
    // continua vetando; sem form, só os eventos, como antes.
    const down = fire(field, "keydown", { key: "Enter", code: "Enter" });
    if (!down.defaultPrevented && typeof field.form?.requestSubmit === "function") {
      try {
        field.form.requestSubmit();
      } catch {
        // Formulário sem botão de submit válido: os eventos já foram.
      }
    }
    fire(field, "keyup", { key: "Enter", code: "Enter" });
    return true;
  }
  if (key === "Backspace") {
    if (start === end && start === 0) return false;
    // Sem seleção, apaga o grafema inteiro antes do cursor; com seleção,
    // expande às fronteiras para não deixar metade de um cluster.
    const [from, to] = start === end
      ? graphemeSpan(value, start - 1, start)
      : graphemeSpan(value, start, end);
    if (!fireBeforeInput(field, "deleteContentBackward", null)) return false;
    field.value = value.slice(0, from) + value.slice(to);
    placeCursor(field, from);
    fire(field, "input", { inputType: "deleteContentBackward", data: null });
    return true;
  }
  if (typeof key !== "string" || key.length === 0) return false;
  // Campo number: o navegador sanitiza valor inválido para "" ao atribuir,
  // então uma letra apagaria o número inteiro já digitado. Só o alfabeto
  // de um número (dígitos, um ponto, um expoente, sinal no início/após e).
  if (String(field.type || "").toLowerCase() === "number"
      && !numberKeyAllowed(value, key, start, end)) return false;
  return insertText(field, key, start, end);
}

function numberKeyAllowed(value, key, start, end) {
  if (!/^[0-9.eE+-]$/.test(key)) return false;
  const next = value.slice(0, start) + key + value.slice(end);
  // Prefixo válido de número: sinal opcional, dígitos com um ponto,
  // expoente opcional com sinal — nunca um estado que sanitize para "".
  return /^[+-]?(\d+\.?\d*|\.\d+)?([eE][+-]?\d*)?$/.test(next) && next !== "";
}

function fireBeforeInput(field, inputType, data) {
  const event = fire(field, "beforeinput", { inputType, data });
  return event?.defaultPrevented !== true;
}

// Segurar a tecla repete, como o teclado físico: primeiro disparo
// imediato, pausa inicial e depois cadência fixa. `stop` é idempotente
// e cancela os dois timers; quem chama liga pointerup/leave/cancel.
export function createOskKeyRepeater(apply, timers = {}) {
  const setTimer = timers.setTimeout ?? globalThis.setTimeout;
  const clearTimer = timers.clearTimeout ?? globalThis.clearTimeout;
  const setRepeat = timers.setInterval ?? globalThis.setInterval;
  const clearRepeat = timers.clearInterval ?? globalThis.clearInterval;
  let delay = null;
  let repeat = null;
  const stop = () => {
    if (delay !== null) clearTimer(delay);
    if (repeat !== null) clearRepeat(repeat);
    delay = null;
    repeat = null;
  };
  return {
    start() {
      stop();
      apply();
      delay = setTimer(() => {
        delay = null;
        repeat = setRepeat(apply, 60);
      }, 450);
    },
    stop,
    get active() { return delay !== null || repeat !== null; },
  };
}

function insertText(field, text, start, end) {
  const value = String(field.value ?? "");
  const [from, to] = graphemeSpan(value, start, end);
  let inserted = text;
  const max = field.maxLength;
  if (typeof max === "number" && Number.isFinite(max) && max >= 0) {
    // maxlength conta unidades UTF-16 (contrato HTML); o que não couber
    // inteiro como grafema não entra partido.
    let available = max - (value.length - (to - from));
    if (available <= 0) return false;
    inserted = "";
    for (const cluster of oskGraphemes(text)) {
      if (cluster.length > available) break;
      inserted += cluster;
      available -= cluster.length;
    }
    if (!inserted) return false;
  }
  if (!fireBeforeInput(field, "insertText", inserted)) return false;
  field.value = value.slice(0, from) + inserted + value.slice(to);
  placeCursor(field, from + inserted.length);
  fire(field, "input", { inputType: "insertText", data: inserted });
  return true;
}

function placeCursor(field, position) {
  try {
    field.setSelectionRange?.(position, position);
  } catch {
    // number/email em alguns motores recusam seleção; o valor já mudou.
  }
}

// Quanto rolar a página para o campo focado não ficar atrás do painel
// (tela baixa: o painel fixo embaixo cobre o campo). 0 = já visível.
// Margem de 8px entre o campo e o topo do painel.
export function oskScrollDelta(fieldBottom, viewportHeight, panelHeight) {
  const visibleBottom = viewportHeight - panelHeight - 8;
  return fieldBottom > visibleBottom ? fieldBottom - visibleBottom : 0;
}

// Traz o campo focado para fora da faixa do painel. Rolar só a janela
// não basta: na shell do desktop o body é overflow:hidden e os campos
// vivem em painéis com rolagem própria (overflow:auto) — a janela não
// rola, o delta virava no-op e o campo continuava atrás do painel
// justamente no desktop, onde o OSK é global. scrollIntoView rola cada
// ancestral rolável; centrar o campo o tira da faixa inferior do painel.
// Depois mede de novo e a janela rola só o que ainda faltar (fluxos de
// página rolável, ex.: first-run). Retorna quanto a janela rolou: 0
// quando o ancestral bastou ou o campo já estava visível.
export function revealOskField(field, panelHeight, view) {
  if (!field || !view) return 0;
  const viewportHeight = view.innerHeight ?? 0;
  let rect = field.getBoundingClientRect?.();
  if (!rect || !panelHeight) return 0;
  let delta = oskScrollDelta(rect.bottom, viewportHeight, panelHeight);
  if (delta <= 0) return 0;
  if (typeof field.scrollIntoView === "function") {
    try {
      field.scrollIntoView({ block: "center", inline: "nearest" });
    } catch {
      try {
        field.scrollIntoView();
      } catch {
        // Motor sem rolagem programável: resta o scroll da janela abaixo.
      }
    }
    rect = field.getBoundingClientRect?.();
    if (rect) delta = oskScrollDelta(rect.bottom, viewportHeight, panelHeight);
  }
  if (delta > 0 && typeof view.scrollBy === "function") {
    view.scrollBy(0, delta);
    return delta;
  }
  return 0;
}

const STYLE = `
.ordax-osk{position:fixed;left:50%;transform:translateX(-50%);bottom:12px;z-index:2147483000;
 background:rgba(4,22,31,.97);border:1px solid rgba(255,255,255,.2);border-radius:18px;
 padding:10px;box-shadow:0 12px 40px rgba(0,0,0,.5);display:none;flex-direction:column;gap:6px;
 font-family:system-ui,sans-serif;user-select:none;max-width:min(96vw,760px)}
.ordax-osk[data-open="true"]{display:flex}
.ordax-osk-row{display:flex;gap:6px;justify-content:center}
.ordax-osk button{appearance:none;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.08);
 color:#f6f3e7;border-radius:10px;min-width:44px;height:44px;padding:0 10px;font-size:16px;white-space:nowrap;cursor:pointer}
.ordax-osk button:hover{background:rgba(255,255,255,.18)}
.ordax-osk button:active{background:rgba(244,178,106,.45)}
.ordax-osk button[data-osk-active="true"]{background:rgba(244,178,106,.5)}
.ordax-osk button:focus-visible{outline:2px solid #f4b26a;outline-offset:2px}
.ordax-osk-announcer{position:absolute;width:1px;height:1px;margin:-1px;padding:0;
 overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}
.ordax-osk .ordax-osk-wide{flex:1}
.ordax-osk .ordax-osk-space{flex:4}
@media (max-height:600px){
 .ordax-osk{bottom:6px;padding:6px;gap:4px}
 .ordax-osk-row{gap:4px}
 .ordax-osk button{min-width:38px;height:36px;font-size:15px}
}
`;

const installed = new WeakMap();

// Instala uma vez por documento: qualquer campo de texto/senha que ganhar
// foco abre o teclado; fechar é pelo botão ✕, Escape ou tirando o foco do
// campo. `options.translate` é opcional: chamadores antigos (só o
// documento) seguem no fallback pt-BR do SOURCE. Reanexar com um
// translate novo não duplica listeners (retorna false), só troca os
// labels/fileiras — assim quem instalou cedo sem locale não trava o
// teclado em pt-BR.
//
// Acessibilidade: as camadas (shift/acentos/símbolos) são toggles com
// aria-pressed; como o foco fica no campo durante o clique, a troca de
// camada e o limite de caracteres são anunciados numa live region
// persistente fora do painel (dentro dele, o display:none do fechado e
// o replaceChildren do render matariam o anúncio). Quem navega por
// teclado/switch alcança o painel por Tab (roving tabindex: uma tecla
// tabulável, setas movem, Escape fecha e devolve o foco ao campo) e o
// render preserva a tecla focada em vez de derrubar o foco no body.
export function attachOnScreenKeyboard(documentObject, options = {}) {
  if (!documentObject?.addEventListener) return false;
  const existing = installed.get(documentObject);
  if (existing) {
    if (typeof options?.translate === "function") {
      existing.setTranslate(options.translate);
    }
    if (options?.touchOnly !== undefined) existing.touchOnly = options.touchOnly === true;
    return false;
  }
  const listenerController = new AbortController();
  const { signal } = listenerController;
  let translate = resolveTranslate(options?.translate);

  let field = null;
  let shift = false;
  let symbols = false;
  let accents = false;
  let panel = null;
  let announcer = null;
  let rovingKey = null;

  const record = {
    controller: listenerController,
    nodes: [],
    touchOnly: options?.touchOnly === true,
    setTranslate(next) {
      translate = resolveTranslate(next);
      if (panel) render();
    },
  };
  installed.set(documentObject, record);

  const announce = (message) => {
    if (!announcer) return;
    // Limpar antes: repetir a mesma mensagem anuncia de novo.
    announcer.textContent = "";
    announcer.textContent = String(message ?? "");
  };

  const insidePanel = (element) => {
    let node = element;
    while (node) {
      if (node === panel) return true;
      node = node.parentNode ?? node.parentElement ?? null;
    }
    return false;
  };

  const panelButtons = () => {
    const found = [];
    const walk = (node) => {
      for (const child of node?.children ?? []) {
        if (String(child.tagName).toUpperCase() === "BUTTON") found.push(child);
        walk(child);
      }
    };
    walk(panel);
    return found;
  };

  const focusButton = (button) => {
    if (!button) return;
    rovingKey = button.dataset?.oskKey ?? rovingKey;
    for (const other of panelButtons()) {
      other.tabIndex = other === button ? 0 : -1;
    }
    try { button.focus?.({ preventScroll: true }); } catch { button.focus?.(); }
  };

  const close = () => {
    const target = field;
    field = null;
    if (panel) panel.dataset.open = "false";
    // Fechar com o foco numa tecla devolve o foco ao campo; fechar porque
    // o foco foi para outro lugar não rouba o foco de volta.
    if (target && insidePanel(documentObject.activeElement)) {
      try { target.focus?.({ preventScroll: true }); } catch { target.focus?.(); }
    }
  };

  const render = () => {
    if (!panel) {
      const style = documentObject.createElement("style");
      style.textContent = STYLE;
      documentObject.head?.append(style);
      panel = documentObject.createElement("div");
      panel.className = "ordax-osk";
      panel.setAttribute("role", "group");
      // Nunca roubar o foco do campo: mousedown prevenido mantém o cursor.
      panel.addEventListener("mousedown", (event) => event.preventDefault(), { signal });
      panel.addEventListener("keydown", onPanelKeydown, { signal });
      panel.addEventListener("focusin", (event) => {
        const key = event.target?.dataset?.oskKey;
        if (key !== undefined) {
          rovingKey = key;
          for (const button of panelButtons()) {
            button.tabIndex = button === event.target ? 0 : -1;
          }
        }
      }, { signal });
      announcer = documentObject.createElement("div");
      announcer.className = "ordax-osk-announcer";
      announcer.setAttribute("role", "status");
      announcer.setAttribute("aria-live", "polite");
      announcer.setAttribute("aria-atomic", "true");
      documentObject.body?.append(panel);
      documentObject.body?.append(announcer);
      record.nodes = [panel, announcer, style];
    }
    // O render recria as teclas; sem isto, quem estava com o foco numa
    // tecla (teclado/switch/leitor de tela) perdia o foco para o body a
    // cada troca de camada — e o focusout resultante fechava o painel.
    const focusedKey = insidePanel(documentObject.activeElement)
      ? documentObject.activeElement?.dataset?.oskKey
      : undefined;
    panel.setAttribute("aria-label", translate("osk.ariaLabel"));
    const rows = [];
    for (const row of oskRows({ shift, symbols, accents, translate })) {
      const rowNode = documentObject.createElement("div");
      rowNode.className = "ordax-osk-row";
      for (const key of row) rowNode.append(keyButton(key, key));
      rows.push(rowNode);
    }
    const bottom = documentObject.createElement("div");
    bottom.className = "ordax-osk-row";
    bottom.append(
      keyButton("⇧", "__shift", shift, "", translate("osk.shift")),
      keyButton(translate("osk.accentsLabel"), "__accents", accents, "",
        translate("osk.accents")),
      keyButton(symbols ? "ABC" : "#@!", "__symbols", symbols, "",
        translate("osk.symbols")),
      keyButton(translate("osk.space"), " ", null, "ordax-osk-space"),
      keyButton("⌫", "Backspace", null, "ordax-osk-wide",
        translate("osk.backspace")),
      keyButton(translate("osk.enter"), "Enter", null, "ordax-osk-wide"),
      keyButton("✕", "__close", null, "", translate("osk.close")),
    );
    rows.push(bottom);
    panel.replaceChildren(...rows);
    // Roving tabindex: exatamente uma tecla na ordem de Tab.
    const buttons = panelButtons();
    const tabbable = buttons.find((b) => b.dataset.oskKey === rovingKey)
      ?? buttons[0];
    for (const button of buttons) button.tabIndex = button === tabbable ? 0 : -1;
    panel.dataset.open = field ? "true" : "false";
    if (focusedKey !== undefined) {
      focusButton(buttons.find((b) => b.dataset.oskKey === focusedKey));
    }
    ensureFieldVisible();
  };

  const onPanelKeydown = (event) => {
    if (event.key === "Escape") {
      event.preventDefault?.();
      close();
      return;
    }
    const moves = {
      ArrowRight: [0, 1], ArrowLeft: [0, -1],
      ArrowDown: [1, 0], ArrowUp: [-1, 0],
    };
    if (!moves[event.key] && event.key !== "Home" && event.key !== "End") return;
    const rows = [...(panel?.children ?? [])]
      .map((row) => [...(row.children ?? [])]
        .filter((el) => String(el.tagName).toUpperCase() === "BUTTON"))
      .filter((row) => row.length > 0);
    let rowIndex = rows.findIndex((row) => row.includes(event.target));
    if (rowIndex < 0) return;
    let column = rows[rowIndex].indexOf(event.target);
    if (event.key === "Home") column = 0;
    else if (event.key === "End") column = rows[rowIndex].length - 1;
    else {
      const [dRow, dColumn] = moves[event.key];
      if (dColumn !== 0) {
        const flat = rows.flat();
        const next = flat.indexOf(event.target) + dColumn;
        if (next < 0 || next >= flat.length) return;
        event.preventDefault?.();
        focusButton(flat[next]);
        return;
      }
      rowIndex = Math.min(Math.max(0, rowIndex + dRow), rows.length - 1);
      column = Math.min(column, rows[rowIndex].length - 1);
    }
    event.preventDefault?.();
    focusButton(rows[rowIndex][column]);
  };

  // Tela baixa: traz o campo para fora da faixa do painel, rolando os
  // painéis roláveis dele e, se faltar, a janela. Nunca move o foco;
  // sem layout mensurável (testes), não faz nada.
  const ensureFieldVisible = () => {
    const view = documentObject.defaultView;
    if (!field || !panel || !view) return;
    const panelHeight = panel.getBoundingClientRect?.().height ?? 0;
    if (!panelHeight) return;
    revealOskField(field, panelHeight, view);
  };

  // `pressed` null = tecla comum; boolean = toggle com aria-pressed
  // sempre presente (true e false), não só o destaque visual.
  const keyButton = (label, key, pressed = null, className = "", ariaLabel = "") => {
    const button = documentObject.createElement("button");
    button.type = "button";
    button.tabIndex = -1;
    if (className) button.className = className;
    if (ariaLabel) button.setAttribute("aria-label", ariaLabel);
    button.textContent = label;
    button.dataset.oskKey = key;
    if (pressed !== null) {
      button.setAttribute("aria-pressed", String(pressed));
      if (pressed) button.dataset.oskActive = "true";
    }
    button.addEventListener("click", () => {
      if (key === "__close") return close();
      if (key === "__shift" || key === "__accents" || key === "__symbols") {
        if (key === "__shift") shift = !shift;
        if (key === "__accents") { accents = !accents; symbols = false; }
        if (key === "__symbols") { symbols = !symbols; accents = false; }
        const on = key === "__shift" ? shift : key === "__accents" ? accents : symbols;
        render();
        announce(translate(on ? "osk.layerOn" : "osk.layerOff",
          { label: ariaLabel || label }));
        return;
      }
      if (!field) return;
      const applied = applyOskKey(field, key);
      if (!applied && key !== "Backspace"
        && typeof field.maxLength === "number" && field.maxLength >= 0
        && String(field.value ?? "").length >= field.maxLength) {
        announce(translate("osk.maxLength", { max: field.maxLength }));
      }
      if (shift && oskGraphemes(key).length === 1
        && key.toLowerCase() !== key.toUpperCase()) {
        shift = false;
        render();
      }
    }, { signal });
    return button;
  };

  // touchOnly (the running system): on screen for fingers; with a mouse or
  // real typing it covered the very list being searched. Double-clicking a
  // field still opens it, for a notebook whose keyboard is broken.
  let physicalInput = false;
  documentObject.addEventListener("pointerdown", (event) => {
    physicalInput = record.touchOnly && event.pointerType === "mouse";
  }, { capture: true, signal });
  documentObject.addEventListener("keydown", (event) => {
    if (!record.touchOnly || physicalInput || insidePanel(event.target)) return;
    physicalInput = true;
    close();
  }, { capture: true, signal });
  documentObject.addEventListener("dblclick", (event) => {
    if (!physicalInput || !isOskField(event.target)) return;
    physicalInput = false;
    field = event.target;
    render();
  }, { capture: true, signal });
  documentObject.addEventListener("focusin", (event) => {
    if (isOskField(event.target) && !physicalInput) {
      field = event.target;
      render();
    }
  }, { capture: true, signal });
  documentObject.addEventListener("focusout", (event) => {
    if (event.target === field) {
      // Clique numa tecla não tira o foco (mousedown prevenido) e foco
      // numa tecla (Tab/switch) mantém o painel aberto; se o foco saiu
      // de verdade, fecha depois que o novo foco assentar.
      const next = event.relatedTarget;
      setTimeout(() => {
        const active = documentObject.activeElement;
        if (!isOskField(active) && !insidePanel(active) && !insidePanel(next)) {
          close();
        }
      }, 0);
    }
  }, { capture: true, signal });
  return true;
}

// Remove o teclado deste documento: aborta os listeners (focusin/focusout,
// painel e teclas) e tira painel/announcer/estilo, permitindo reinstalar
// limpo sem deixar live region órfã anunciando.
export function detachOnScreenKeyboard(documentObject) {
  const record = installed.get(documentObject);
  if (!record) return false;
  record.controller.abort();
  installed.delete(documentObject);
  for (const node of record.nodes ?? []) node?.remove?.();
  documentObject.querySelector?.(".ordax-osk")?.remove?.();
  return true;
}
