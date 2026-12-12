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
  return base.map((row) => [...row].map((key) => {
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

// Aplica uma tecla ao campo. `key` é um caractere, ou "Backspace"/"Enter"/
// " " (espaço). Retorna true se o valor mudou ou o Enter foi despachado.
export function applyOskKey(field, key) {
  if (!isOskField(field)) return false;
  const value = String(field.value ?? "");
  let start = field.selectionStart ?? value.length;
  let end = field.selectionEnd ?? start;
  if (start === null) start = value.length;
  if (end === null) end = start;

  if (key === "Enter") {
    if (String(field.tagName).toUpperCase() === "TEXTAREA") {
      return insertText(field, "\n", start, end);
    }
    fire(field, "keydown", { key: "Enter", code: "Enter" });
    fire(field, "keyup", { key: "Enter", code: "Enter" });
    return true;
  }
  if (key === "Backspace") {
    if (start === end && start === 0) return false;
    const from = start === end ? start - 1 : start;
    field.value = value.slice(0, from) + value.slice(end);
    placeCursor(field, from);
    fire(field, "input", { inputType: "deleteContentBackward", data: null });
    return true;
  }
  if (typeof key !== "string" || key.length === 0) return false;
  return insertText(field, key, start, end);
}

function insertText(field, text, start, end) {
  const value = String(field.value ?? "");
  field.value = value.slice(0, start) + text + value.slice(end);
  placeCursor(field, start + text.length);
  fire(field, "input", { inputType: "insertText", data: text });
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

const STYLE = `
.ordax-osk{position:fixed;left:50%;transform:translateX(-50%);bottom:12px;z-index:2147483000;
 background:rgba(24,26,32,.96);border:1px solid rgba(255,255,255,.18);border-radius:14px;
 padding:10px;box-shadow:0 12px 40px rgba(0,0,0,.5);display:none;flex-direction:column;gap:6px;
 font-family:system-ui,sans-serif;user-select:none;max-width:min(96vw,760px)}
.ordax-osk[data-open="true"]{display:flex}
.ordax-osk-row{display:flex;gap:6px;justify-content:center}
.ordax-osk button{appearance:none;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.08);
 color:#f2f3f5;border-radius:8px;min-width:44px;height:44px;padding:0 10px;font-size:16px;cursor:pointer}
.ordax-osk button:hover{background:rgba(255,255,255,.18)}
.ordax-osk button:active{background:rgba(120,170,255,.45)}
.ordax-osk button[data-osk-active="true"]{background:rgba(120,170,255,.55)}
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
// foco abre o teclado; fechar é pelo botão ✕ ou tirando o foco do campo.
// `options.translate` é opcional: chamadores antigos (só o documento)
// seguem no fallback pt-BR do SOURCE. Reanexar com um translate novo
// não duplica listeners (retorna false), só troca os labels/fileiras —
// assim quem instalou cedo sem locale não trava o teclado em pt-BR.
export function attachOnScreenKeyboard(documentObject, options = {}) {
  if (!documentObject?.addEventListener) return false;
  const existing = installed.get(documentObject);
  if (existing) {
    if (typeof options?.translate === "function") {
      existing.setTranslate(options.translate);
    }
    return false;
  }
  const listenerController = new AbortController();
  const { signal } = listenerController;
  let translate = resolveTranslate(options?.translate);
  installed.set(documentObject, {
    controller: listenerController,
    setTranslate(next) {
      translate = resolveTranslate(next);
      if (panel) render();
    },
  });

  let field = null;
  let shift = false;
  let symbols = false;
  let accents = false;
  let panel = null;

  const close = () => {
    field = null;
    if (panel) panel.dataset.open = "false";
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
      documentObject.body?.append(panel);
    }
    panel.setAttribute("aria-label", translate("osk.ariaLabel"));
    panel.replaceChildren();
    for (const row of oskRows({ shift, symbols, accents, translate })) {
      const rowNode = documentObject.createElement("div");
      rowNode.className = "ordax-osk-row";
      for (const key of row) rowNode.append(keyButton(key, key));
      panel.append(rowNode);
    }
    const bottom = documentObject.createElement("div");
    bottom.className = "ordax-osk-row";
    bottom.append(
      keyButton("⇧", "__shift", shift, "", translate("osk.shift")),
      keyButton(translate("osk.accentsLabel"), "__accents", accents, "",
        translate("osk.accents")),
      keyButton(symbols ? "ABC" : "#@!", "__symbols", symbols, "",
        translate("osk.symbols")),
      keyButton(translate("osk.space"), " ", false, "ordax-osk-space"),
      keyButton("⌫", "Backspace", false, "ordax-osk-wide",
        translate("osk.backspace")),
      keyButton(translate("osk.enter"), "Enter", false, "ordax-osk-wide"),
      keyButton("✕", "__close", false, "", translate("osk.close")),
    );
    panel.append(bottom);
    panel.dataset.open = field ? "true" : "false";
    ensureFieldVisible();
  };

  // Tela baixa: rola só o necessário para o campo sair de trás do painel.
  // Nunca move o foco; sem layout mensurável (testes), não faz nada.
  const ensureFieldVisible = () => {
    const view = documentObject.defaultView;
    if (!field || !panel || !view?.scrollBy) return;
    const rect = field.getBoundingClientRect?.();
    const panelHeight = panel.getBoundingClientRect?.().height ?? 0;
    if (!rect || !panelHeight) return;
    const delta = oskScrollDelta(rect.bottom, view.innerHeight ?? 0, panelHeight);
    if (delta > 0) view.scrollBy(0, delta);
  };

  const keyButton = (label, key, active = false, className = "", ariaLabel = "") => {
    const button = documentObject.createElement("button");
    button.type = "button";
    button.tabIndex = -1;
    if (className) button.className = className;
    if (ariaLabel) button.setAttribute("aria-label", ariaLabel);
    button.textContent = label;
    button.dataset.oskKey = key;
    if (active) button.dataset.oskActive = "true";
    button.addEventListener("click", () => {
      if (key === "__close") return close();
      if (key === "__shift") { shift = !shift; return render(); }
      if (key === "__accents") { accents = !accents; symbols = false; return render(); }
      if (key === "__symbols") { symbols = !symbols; accents = false; return render(); }
      if (field) applyOskKey(field, key);
      if (shift && key.length === 1 && key !== key.toLowerCase()) {
        shift = false; render();
      }
    }, { signal });
    return button;
  };

  documentObject.addEventListener("focusin", (event) => {
    if (isOskField(event.target)) {
      field = event.target;
      render();
    }
  }, { capture: true, signal });
  documentObject.addEventListener("focusout", (event) => {
    if (event.target === field) {
      // Clique numa tecla não tira o foco (mousedown prevenido); se o foco
      // saiu de verdade, fecha depois que o novo foco assentar.
      setTimeout(() => {
        if (!isOskField(documentObject.activeElement)) close();
      }, 0);
    }
  }, { capture: true, signal });
  return true;
}

// Remove o teclado deste documento: aborta os listeners (focusin/focusout,
// painel e teclas) e tira painel/estilo, permitindo reinstalar limpo.
export function detachOnScreenKeyboard(documentObject) {
  const record = installed.get(documentObject);
  if (!record) return false;
  record.controller.abort();
  installed.delete(documentObject);
  documentObject.querySelector?.(".ordax-osk")?.remove?.();
  return true;
}
