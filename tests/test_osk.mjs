import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  applyOskKey,
  attachOnScreenKeyboard,
  createOskKeyRepeater,
  isOskField,
  oskRows,
  oskScrollDelta,
  revealOskField,
} from "../system/surface/ui/osk.mjs";

function fakeField(value = "", type = "password") {
  const events = [];
  return {
    tagName: "INPUT",
    type,
    value,
    selectionStart: value.length,
    selectionEnd: value.length,
    events,
    setSelectionRange(start, end) {
      this.selectionStart = start;
      this.selectionEnd = end;
    },
    dispatchEvent(event) {
      events.push(event);
      return true;
    },
  };
}

test("osk reconhece campo de senha/texto e ignora o resto", () => {
  assert.equal(isOskField(fakeField()), true);
  assert.equal(isOskField(fakeField("", "text")), true);
  assert.equal(isOskField({ tagName: "TEXTAREA", value: "" }), true);
  assert.equal(isOskField(fakeField("", "checkbox")), false);
  assert.equal(isOskField({ tagName: "BUTTON" }), false);
  assert.equal(isOskField({ ...fakeField(), disabled: true }), false);
  assert.equal(isOskField(null), false);
});

test("osk digita no cursor e dispara input real", () => {
  const field = fakeField("senha");
  field.selectionStart = field.selectionEnd = 2;
  assert.equal(applyOskKey(field, "X"), true);
  assert.equal(field.value, "seXnha");
  assert.equal(field.selectionStart, 3);
  const input = field.events.at(-1);
  assert.equal(input.type, "input");
  assert.equal(input.inputType, "insertText");
  assert.equal(input.data, "X");
  assert.equal(input.bubbles, true);
});

test("osk backspace apaga seleção ou caractere anterior", () => {
  const field = fakeField("abc");
  assert.equal(applyOskKey(field, "Backspace"), true);
  assert.equal(field.value, "ab");
  assert.equal(field.events.at(-1).inputType, "deleteContentBackward");
  field.selectionStart = 0;
  field.selectionEnd = 2;
  applyOskKey(field, "Backspace");
  assert.equal(field.value, "");
  assert.equal(applyOskKey(field, "Backspace"), false);
});

test("osk enter despacha keydown/keyup sem mudar o valor", () => {
  const field = fakeField("abc");
  assert.equal(applyOskKey(field, "Enter"), true);
  assert.equal(field.value, "abc");
  assert.deepEqual(field.events.map((e) => e.type), ["keydown", "keyup"]);
  assert.equal(field.events[0].key, "Enter");
});

test("osk linhas: shift maiúsculas/dígitos e símbolos", () => {
  const plain = oskRows().flat();
  for (const key of ["1", "q", "a", "z", "0", "m"]) assert.ok(plain.includes(key));
  const shifted = oskRows({ shift: true }).flat();
  assert.ok(shifted.includes("Q"));
  assert.ok(shifted.includes("!"));
  const symbols = oskRows({ symbols: true }).flat();
  for (const key of ["@", "#", "-", "_", ".", "/", ":"]) {
    assert.ok(symbols.includes(key), key);
  }
});

test("osk camada de acentos pt-BR completa, com shift maiúsculo", () => {
  const accents = oskRows({ accents: true }).flat();
  for (const key of ["ç", "á", "é", "í", "ó", "ú", "â", "ê", "ô", "ã", "õ", "à", "ü"]) {
    assert.ok(accents.includes(key), key);
  }
  const shifted = oskRows({ accents: true, shift: true }).flat();
  for (const key of ["Ç", "Á", "É", "Í", "Ó", "Ú", "Â", "Ê", "Ô", "Ã", "Õ", "À", "Ü"]) {
    assert.ok(shifted.includes(key), key);
  }
  // Acentos vencem símbolos; digitar acento é inserção normal no cursor.
  assert.deepEqual(oskRows({ accents: true, symbols: true }), oskRows({ accents: true }));
  const field = fakeField("ma");
  assert.equal(applyOskKey(field, "ç"), true);
  applyOskKey(field, "ã");
  assert.equal(field.value, "maçã");
  assert.equal(field.events.at(-1).data, "ã");
});

test("osk rolagem mantém o campo visível atrás do painel em tela baixa", () => {
  // Viewport 600, painel 280: campo terminando em 500 fica atrás do painel.
  assert.equal(oskScrollDelta(500, 600, 280), 188);
  assert.equal(oskScrollDelta(312, 600, 280), 0);
  assert.equal(oskScrollDelta(200, 600, 280), 0);
  assert.equal(oskScrollDelta(900, 1080, 280), 108);
});

function fakeRevealField(bottom, { afterCenter = null, withScrollIntoView = true } = {}) {
  const field = {
    rect: { bottom },
    centerCalls: 0,
    getBoundingClientRect() { return this.rect; },
  };
  if (withScrollIntoView) {
    field.scrollIntoView = () => {
      field.centerCalls += 1;
      if (afterCenter !== null) field.rect = { bottom: afterCenter };
    };
  }
  return field;
}

function fakeView(innerHeight = 600) {
  const scrolled = [];
  return {
    innerHeight,
    scrolled,
    scrollBy(x, y) { scrolled.push([x, y]); },
  };
}

test("osk revelar campo: já visível não rola nada", () => {
  const field = fakeRevealField(200);
  const view = fakeView(600);
  assert.equal(revealOskField(field, 280, view), 0);
  assert.equal(field.centerCalls, 0);
  assert.deepEqual(view.scrolled, []);
});

test("osk revelar campo: ancestral rolável tira o campo de trás do painel", () => {
  // Desktop: body overflow:hidden (a janela não rola) e o campo mora num
  // painel overflow:auto — scrollIntoView centraliza e a janela nem mexe.
  const field = fakeRevealField(500, { afterCenter: 200 });
  const view = fakeView(600);
  assert.equal(revealOskField(field, 280, view), 0);
  assert.equal(field.centerCalls, 1);
  assert.deepEqual(view.scrolled, []);
});

test("osk revelar campo: sem scrollIntoView, a janela rola o delta inteiro", () => {
  const field = fakeRevealField(500, { withScrollIntoView: false });
  const view = fakeView(600);
  assert.equal(revealOskField(field, 280, view), 188);
  assert.deepEqual(view.scrolled, [[0, 188]]);
});

test("osk revelar campo: ancestral no limite, a janela rola só o restante", () => {
  const stuck = fakeRevealField(500, { afterCenter: 500 });
  const viewA = fakeView(600);
  assert.equal(revealOskField(stuck, 280, viewA), 188);
  assert.deepEqual(viewA.scrolled, [[0, 188]]);
  const partial = fakeRevealField(500, { afterCenter: 450 });
  const viewB = fakeView(600);
  assert.equal(revealOskField(partial, 280, viewB), 138);
  assert.deepEqual(viewB.scrolled, [[0, 138]]);
});

test("attach instala uma vez por documento", () => {
  const listeners = {};
  const doc = {
    addEventListener(type, fn) { listeners[type] = fn; },
  };
  assert.equal(attachOnScreenKeyboard(doc), true);
  assert.equal(attachOnScreenKeyboard(doc), false);
  assert.equal(typeof listeners.focusin, "function");
  assert.equal(typeof listeners.focusout, "function");
});

test("osk enter submete o formulário como o Enter físico", () => {
  const field = fakeField("123456");
  let submitted = 0;
  field.form = { requestSubmit() { submitted += 1; } };
  assert.equal(applyOskKey(field, "Enter"), true);
  assert.equal(submitted, 1);
  assert.deepEqual(field.events.map((e) => e.type), ["keydown", "keyup"]);
  // Handler que veta no keydown continua vetando a submissão.
  const vetoed = fakeField("123456");
  vetoed.form = { requestSubmit() { submitted += 1; } };
  vetoed.dispatchEvent = (event) => {
    vetoed.events.push(event);
    if (event.type === "keydown") event.defaultPrevented = true;
    return true;
  };
  applyOskKey(vetoed, "Enter");
  assert.equal(submitted, 1);
});

test("osk em campo number recusa letra sem apagar o número", () => {
  const field = fakeField("12", "number");
  assert.equal(applyOskKey(field, "a"), false);
  assert.equal(field.value, "12");
  assert.equal(applyOskKey(field, "."), true);
  assert.equal(applyOskKey(field, "."), false);
  assert.equal(applyOskKey(field, "5"), true);
  assert.equal(field.value, "12.5");
});

test("osk segurar a tecla repete após a pausa e para no stop", () => {
  let applied = 0;
  const pending = new Map();
  let nextId = 1;
  const timers = {
    setTimeout(fn, ms) { const id = nextId++; pending.set(id, { fn, ms, repeat: false }); return id; },
    clearTimeout(id) { pending.delete(id); },
    setInterval(fn, ms) { const id = nextId++; pending.set(id, { fn, ms, repeat: true }); return id; },
    clearInterval(id) { pending.delete(id); },
  };
  const repeater = createOskKeyRepeater(() => { applied += 1; }, timers);
  repeater.start();
  assert.equal(applied, 1);
  const [delay] = [...pending.values()];
  assert.equal(delay.ms, 450);
  delay.fn();
  const [repeat] = [...pending.values()].filter((t) => t.repeat);
  assert.equal(repeat.ms, 60);
  repeat.fn(); repeat.fn();
  assert.equal(applied, 3);
  repeater.stop();
  assert.equal([...pending.values()].filter((t) => t.repeat).length, 0);
  assert.equal(repeater.active, false);
});

test("osk backspace apaga o grafema inteiro, não metade dele", () => {
  // a + acento combinante, emoji ZWJ, bandeira e tom de pele: cada um é
  // um grafema só; apagar por code unit deixava resíduo no campo.
  for (const cluster of ["a\u0301", "👩‍💻", "🇧🇷", "👍🏽", "e\u0302\u0323"]) {
    const field = fakeField(`x${cluster}`);
    assert.equal(applyOskKey(field, "Backspace"), true, cluster);
    assert.equal(field.value, "x", cluster);
    assert.equal(field.selectionStart, 1, cluster);
  }
  // Cursor no meio do cluster apaga o cluster inteiro, sem órfão.
  const field = fakeField("a👩‍💻b");
  field.selectionStart = field.selectionEnd = 3;
  applyOskKey(field, "Backspace");
  assert.equal(field.value, "ab");
  // Fileira de acentos decomposta vira teclas de grafema, não de marca.
  const rows = oskRows({
    accents: true,
    translate: (id) => (id === "osk.accentRows" ? "a\u0301e\u0301|ç" : id),
  });
  assert.deepEqual(rows, [["a\u0301", "e\u0301"], ["ç"]]);
});

test("osk respeita maxlength como o teclado físico", () => {
  const pin = fakeField("12345");
  pin.maxLength = 6;
  assert.equal(applyOskKey(pin, "6"), true);
  assert.equal(pin.value, "123456");
  const eventsBefore = pin.events.length;
  assert.equal(applyOskKey(pin, "7"), false);
  assert.equal(pin.value, "123456");
  assert.equal(pin.events.length, eventsBefore);
  // Substituir seleção libera espaço; grafema que não cabe inteiro não
  // entra partido (maxlength conta unidades UTF-16).
  pin.selectionStart = 0;
  pin.selectionEnd = 2;
  assert.equal(applyOskKey(pin, "9"), true);
  assert.equal(pin.value, "93456");
  const tight = fakeField("ab");
  tight.maxLength = 3;
  assert.equal(applyOskKey(tight, "👍🏽"), false);
  assert.equal(tight.value, "ab");
  // Sem maxlength (-1 do DOM) nada muda.
  const free = fakeField("abc");
  free.maxLength = -1;
  assert.equal(applyOskKey(free, "d"), true);
});

test("osk dispara beforeinput cancelável antes de mudar o valor", () => {
  const field = fakeField("ab");
  const seen = [];
  field.dispatchEvent = (event) => {
    seen.push([event.type, field.value]);
    if (event.type === "beforeinput") event.defaultPrevented = true;
    return true;
  };
  assert.equal(applyOskKey(field, "c"), false);
  assert.equal(field.value, "ab");
  assert.deepEqual(seen, [["beforeinput", "ab"]]);
  assert.equal(applyOskKey(field, "Backspace"), false);
  assert.equal(field.value, "ab");
});

class FakeElement {
  constructor(doc, tagName) {
    this.ownerDocument = doc;
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.attributes = new Map();
    this.listeners = new Map();
    this.parentNode = null;
    this.textContent = "";
    this.className = "";
    this.tabIndex = -1;
  }
  append(...elements) {
    for (const el of elements) { el.parentNode = this; this.children.push(el); }
  }
  replaceChildren(...elements) {
    for (const el of this.children) el.parentNode = null;
    this.children = [];
    this.append(...elements);
  }
  remove() {
    const parent = this.parentNode;
    if (parent) parent.children = parent.children.filter((el) => el !== this);
    this.parentNode = null;
  }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  addEventListener(name, fn) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(fn);
  }
  dispatch(name, event = {}) {
    event.target ??= this;
    for (const fn of this.listeners.get(name) ?? []) fn(event);
  }
  focus() {
    this.ownerDocument.activeElement = this;
    this.dispatch("focusin", { target: this });
  }
}

function fakeDocument() {
  const listeners = new Map();
  const doc = {
    activeElement: null,
    createElement: (tag) => new FakeElement(doc, tag),
    addEventListener(name, fn) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(fn);
    },
    dispatch(name, event) {
      for (const fn of listeners.get(name) ?? []) fn(event);
    },
    querySelector(selector) {
      return doc.body.children.find((el) => `.${el.className}` === selector) ?? null;
    },
  };
  doc.head = new FakeElement(doc, "head");
  doc.body = new FakeElement(doc, "body");
  return doc;
}

function panelButtons(panel) {
  const found = [];
  const walk = (node) => {
    for (const child of node.children) {
      if (child.tagName === "BUTTON") found.push(child);
      walk(child);
    }
  };
  walk(panel);
  return found;
}

test("osk toggles têm aria-pressed, announcer anuncia camada e limite", async () => {
  const doc = fakeDocument();
  assert.equal(attachOnScreenKeyboard(doc), true);
  const field = {
    tagName: "INPUT", type: "password", value: "123456", maxLength: 6,
    selectionStart: 6, selectionEnd: 6,
    setSelectionRange() {}, dispatchEvent: () => true,
    focus() { doc.activeElement = this; },
  };
  doc.activeElement = field;
  doc.dispatch("focusin", { target: field });
  const panel = doc.querySelector(".ordax-osk");
  const announcer = doc.querySelector(".ordax-osk-announcer");
  assert.ok(panel && announcer);
  assert.equal(announcer.getAttribute("aria-live"), "polite");
  const byKey = (key) => panelButtons(panel).find((b) => b.dataset.oskKey === key);
  for (const key of ["__shift", "__accents", "__symbols"]) {
    assert.equal(byKey(key).getAttribute("aria-pressed"), "false", key);
  }
  assert.equal(byKey("a").getAttribute("aria-pressed"), null);
  // Roving tabindex: uma tecla tabulável, o resto fora da ordem de Tab.
  assert.equal(panelButtons(panel).filter((b) => b.tabIndex === 0).length, 1);
  // Limite atingido é anunciado, não silencioso.
  byKey("7").dispatch("click");
  assert.equal(field.value, "123456");
  assert.match(announcer.textContent, /Limite de 6 caracteres/);
  // Troca de camada anuncia e reflete no aria-pressed.
  byKey("__shift").dispatch("click");
  assert.equal(byKey("__shift").getAttribute("aria-pressed"), "true");
  assert.match(announcer.textContent, /Maiúsculas ativado/);
  byKey("__shift").dispatch("click");
  assert.equal(byKey("__shift").getAttribute("aria-pressed"), "false");
  assert.match(announcer.textContent, /Maiúsculas desativado/);
});

test("osk preserva foco na tecla no render e Escape devolve ao campo", async () => {
  const doc = fakeDocument();
  attachOnScreenKeyboard(doc);
  const field = {
    tagName: "INPUT", type: "text", value: "", maxLength: -1,
    selectionStart: 0, selectionEnd: 0,
    setSelectionRange() {}, dispatchEvent: () => true,
    focus() { doc.activeElement = this; },
  };
  doc.activeElement = field;
  doc.dispatch("focusin", { target: field });
  const panel = doc.querySelector(".ordax-osk");
  const byKey = (key) => panelButtons(panel).find((b) => b.dataset.oskKey === key);
  // Foco numa tecla (Tab/switch) não fecha o painel no focusout do campo.
  byKey("__shift").focus();
  doc.dispatch("focusout", { target: field, relatedTarget: byKey("__shift") });
  await new Promise((resolve) => setTimeout(resolve, 5));
  assert.equal(panel.dataset.open, "true");
  // Ativar shift re-renderiza: o foco continua na tecla equivalente.
  byKey("__shift").dispatch("click");
  assert.equal(doc.activeElement?.dataset?.oskKey, "__shift");
  assert.equal(byKey("__shift").tabIndex, 0);
  // Setas movem entre teclas; Escape fecha e devolve o foco ao campo.
  panel.dispatch("keydown", { key: "ArrowRight", target: doc.activeElement, preventDefault() {} });
  assert.equal(doc.activeElement?.dataset?.oskKey, "__accents");
  panel.dispatch("keydown", { key: "Escape", target: doc.activeElement, preventDefault() {} });
  assert.equal(panel.dataset.open, "false");
  assert.equal(doc.activeElement, field);
});
