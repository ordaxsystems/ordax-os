import assert from "node:assert/strict";
import test from "node:test";

import {
  applyOskKey,
  attachOnScreenKeyboard,
  isOskField,
  oskRows,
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
