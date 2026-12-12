import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { captureFirstRunFocus, restoreFirstRunFocus } from "../system/surface/ui/first-run-presentation-state.mjs";
import { translateFirstRunText } from "../system/services/i18n/first-run.mjs";

const src = readFileSync(new URL("../system/surface/ui/first-run.mjs", import.meta.url), "utf8");

test("PF1 guidance/meta created once, translated per render", () => {
  assert.equal((src.match(/ordax-first-run-guidance/g) || []).length, 1);
  assert.equal((src.match(/ordax-first-run-welcome-meta/g) || []).length, 1);
  assert.match(src, /progressAccessibilityLabel\.textContent = translateFirstRunText/);
  assert.doesNotMatch(src, /createTextNode\("Acessibilidade"\)/);
});

function fakeButton(action, dataset) {
  return { attributes: [{ name: "data-first-run-action", value: action }],
    dataset, id: "", disabled: false, hidden: false, focused: false,
    getAttribute(n) { return n === "data-first-run-action" ? action : null; },
    closest() { return null; }, focus() { this.focused = true; } };
}
function overlayWith(buttons) {
  return { contains: () => true,
    querySelectorAll: () => buttons,
    querySelector: () => null };
}

test("PF2 focus returns to clicked space card, not first", () => {
  const cards = ["work", "study", "family"].map(id => fakeButton("spaces-toggle", { spaceId: id }));
  const intent = captureFirstRunFocus(overlayWith(cards), cards[2]);
  assert.equal(restoreFirstRunFocus(overlayWith(cards), intent), true);
  assert.equal(cards[2].focused, true);
  assert.equal(cards[0].focused, false);
});

test("PF3 focus returns to flipped aura toggle, not first", () => {
  const toggles = ["processOnDevice", "readOpenedFiles"].map(id => fakeButton("aura-toggle", { auraSetting: id }));
  const intent = captureFirstRunFocus(overlayWith(toggles), toggles[1]);
  restoreFirstRunFocus(overlayWith(toggles), intent);
  assert.equal(toggles[1].focused, true);
  assert.equal(toggles[0].focused, false);
});

test("PF4/PF5 strings translate in every locale", () => {
  const keys = ["Mais longa, mais forte.", "Celular", "Aprova pelo celular.", "Crie o PIN",
    "Confirme o PIN", "Descrever minha rotina",
    " “Aura, organize as fotos do celular por lugar.”"];
  for (const locale of ["en-US", "es-ES", "de-DE", "fr-FR"])
    for (const k of keys) assert.notEqual(translateFirstRunText(locale, k), k, `${locale} ${k}`);
  assert.doesNotMatch(src, /describe\.title = "/);
  assert.doesNotMatch(src, /createTextNode\(label\)/);
});

test("secret pre-validation uses the contract validator (whitespace/>128)", () => {
  // The wizard delegates to the contract validator instead of keeping a
  // weaker inline copy of the 6-128 / non-whitespace rule.
  assert.match(src, /validateLocalSessionSecret\(localSessionSecretDraft\)/);
  assert.doesNotMatch(src, /localSessionSecretDraft\.length > 128/);
});

test("locale/time-zone choices persist on change, not only when leaving welcome", () => {
  // Interruption on the welcome step must resume in the picked language:
  // onChange writes the regional preferences immediately (validated),
  // instead of waiting for go() to leave the step.
  const onChange = src.slice(src.indexOf("const onChange"), src.indexOf("const onKeyDown"));
  assert.match(onChange, /preferencePort\.set\(REGIONAL_LOCALE_PREFERENCE_ID, draft\.locale\)/);
  assert.match(onChange, /preferencePort\.set\(REGIONAL_TIME_ZONE_PREFERENCE_ID, draft\.timeZone\)/);
  assert.match(onChange, /REGIONAL_LOCALE_OPTIONS\.some/);
  assert.match(onChange, /isSupportedRegionalTimeZone\(event\.target\.value\)/);
});

test("use-now completes with the chosen locale instead of forcing pt-BR", () => {
  const useNow = src.slice(src.indexOf('kind === "use-now"'), src.indexOf('kind === "enter-anyway"'));
  assert.doesNotMatch(useNow, /draft\.locale = "pt-BR"/);
});
