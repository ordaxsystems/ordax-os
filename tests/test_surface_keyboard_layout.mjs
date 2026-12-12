import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import {
  FIRST_RUN_TRANSLATION_LOCALES,
  translateFirstRunText,
} from "../system/services/i18n/first-run.mjs";

const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");
const firstRunUi = await read("system/surface/ui/first-run.mjs");
const settingsUi = await read("system/surface/ui/settings-overview-controls.mjs");

test("first-run keyboard summary names the applied layout, never a detected configured one", () => {
  const summary = firstRunUi.match(/const summaryValue = keyboardLayoutSnapshot[\s\S]*?;\n/);
  assert.ok(summary, "keyboard summary must exist");
  assert.match(summary[0], /keyboardLayoutSnapshot\.appliedLayoutId/);
  assert.doesNotMatch(summary[0], /configuredLayoutId/);
  assert.doesNotMatch(firstRunUi, /· detectado/);
  // Configured state stays visible in the details, read-only.
  assert.match(firstRunUi, /keyboardLayoutOption\(keyboardLayoutSnapshot\.configuredLayoutId\)/);
  assert.doesNotMatch(firstRunUi, /keyboardLayoutPort\.(?:configure|apply)\(/);
});

test("keyboard summary copy is catalogued in every first-run locale", () => {
  for (const locale of FIRST_RUN_TRANSLATION_LOCALES) {
    assert.notEqual(
      translateFirstRunText(locale, "em uso nesta sessão"),
      "em uso nesta sessão",
      `${locale}: in-use marker`,
    );
    assert.notEqual(
      translateFirstRunText(locale, "Português (Brasil) · ABNT2"),
      "Português (Brasil) · ABNT2",
      `${locale}: ABNT2 label`,
    );
    assert.ok(translateFirstRunText(locale, "Detectando…").length > 0);
  }
});

test("settings re-reads the keyboard owner on each arrival, not once per mount", () => {
  assert.doesNotMatch(settingsUi, /keyboardLayoutPrimed/);
  assert.match(settingsUi, /keyboardLayoutWasVisible/);
  assert.match(
    settingsUi,
    /const arrived = visible && !keyboardLayoutWasVisible;[\s\S]*?if \(arrived\) void refreshKeyboardLayout\(\);/,
  );
});
