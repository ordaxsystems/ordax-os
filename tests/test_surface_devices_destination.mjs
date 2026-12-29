import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import { PREFERENCE_RUNTIME_SCHEMA } from "../system/contracts/preference-runtime.mjs";
import { createDesktopShellMarkup } from "../system/surface/ui/desktop-shell.mjs";
import { createSurfaceLocalization } from "../system/services/i18n/surface.mjs";

function localizationFor(locale) {
  const snapshot = Object.freeze({
    "appearance.theme": "system",
    "accessibility.contrast": "standard",
    "accessibility.motion": "full",
    "accessibility.text-scale": "standard",
    "regional.locale": locale,
    "regional.time-zone": "America/Bahia",
  });
  return createSurfaceLocalization(Object.freeze({
    schema: PREFERENCE_RUNTIME_SCHEMA,
    getSnapshot: () => snapshot,
    set() {},
    subscribe: () => () => {},
  }));
}

function buttonsIn(markup) {
  return [...markup.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)]
    .map(([, attributes, body]) => ({ attributes, body }));
}

test("devices destination opens the devices page of Settings", () => {
  for (const [locale, label] of [["pt-BR", "Dispositivos"], ["en-US", "Devices"]]) {
    const localization = localizationFor(locale);
    try {
      const devices = buttonsIn(createDesktopShellMarkup(localization)).filter(({ attributes }) =>
        attributes.includes('data-meridian-destination="devices"')
        || attributes.includes('data-meridian-menu-destination="devices"'));
      assert.equal(devices.length, 2, `${locale}: home card and navigation menu entry`);
      for (const { attributes, body } of devices) {
        assert.doesNotMatch(attributes, /\bdisabled\b/);
        assert.ok(attributes.includes('data-launch-app="settings"'));
        assert.ok(attributes.includes('data-app-target="devices"'));
        assert.ok(body.includes(label), `${locale}: named`);
      }
    } finally {
      localization.dispose();
    }
  }
});

test("every native account target resolves to a real account section", async () => {
  const [shell, account] = await Promise.all([
    readFile(new URL("../system/surface/ui/desktop-shell.mjs", import.meta.url), "utf8"),
    readFile(new URL("../system/surface/ui/account-overview-controls.mjs", import.meta.url), "utf8"),
  ]);
  const sections = new Set(
    [...account.matchAll(/Object\.freeze\(\{ id: "(\w+)", messageId: "account\.section\./g)]
      .map((match) => match[1]),
  );
  assert.ok(sections.size > 0, "account sections inventoried");
  // The account owner maps the profiles alias into the spaces section.
  sections.add("profiles");
  const targets = [...shell.matchAll(/\{ appId: "account", target: "(\w+)" \}/g)]
    .map((match) => match[1]);
  assert.ok(targets.length > 0, "native account targets inventoried");
  for (const target of targets) {
    assert.ok(sections.has(target), `account target ${target} is a real section`);
  }
  assert.ok(!targets.includes("devices"), "devices carries no account target");
});
