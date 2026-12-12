import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createDesktopShellMarkup } from "../system/surface/ui/desktop-shell.mjs";
import { SETTINGS_SECTIONS, isSettingsSection } from "../system/services/surface/settings-sections.mjs";
import { translateSurfaceMessage } from "../system/services/i18n/surface.mjs";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";

const LOCALES = ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"];
const normalize = (value, locale) =>
  String(value).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase(locale).trim();

function localizationFor(locale) {
  return {
    schema: "ordax.localization/2",
    getLocale: () => locale,
    getProfile: () => createLocaleProfile(locale),
    subscribe: () => () => {},
    translate: (messageId, values) => translateSurfaceMessage(locale, messageId, values),
  };
}

function navigationItems(locale) {
  const html = createDesktopShellMarkup(localizationFor(locale));
  const menu = html.slice(html.indexOf("data-native-navigation-menu"));
  return [...menu.matchAll(/<button[^>]*data-nav-menu-item[^>]*>(.*?)<\/button>/gs)].map((match) => ({
    attrs: match[0].slice(0, match[0].indexOf(">")),
    text: match[1].replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim(),
  }));
}

test("every canonical Settings section is findable by name in navigation search in all locales", () => {
  assert.ok(SETTINGS_SECTIONS.length > 0);
  for (const locale of LOCALES) {
    const items = navigationItems(locale);
    for (const section of SETTINGS_SECTIONS) {
      const label = translateSurfaceMessage(locale, section.messageId);
      const hits = items.filter((item) =>
        normalize(item.text, locale).includes(normalize(label, locale)));
      assert.equal(hits.length, 1, `${locale} ${section.id} (${label})`);
      assert.match(hits[0].attrs, /data-launch-app="settings"/);
      assert.ok(
        hits[0].attrs.includes(`data-app-target="${section.id}"`),
        `${locale} ${section.id} must open Settings on its own section`,
      );
      assert.ok(isSettingsSection(section.id));
    }
  }
});

test("Settings view and navigation search share one section owner", async () => {
  const controls = await readFile(
    new URL("../system/surface/ui/settings-overview-controls.mjs", import.meta.url), "utf8");
  const shell = await readFile(
    new URL("../system/surface/ui/desktop-shell.mjs", import.meta.url), "utf8");
  assert.match(controls, /from "\.\.\/\.\.\/services\/surface\/settings-sections\.mjs"/);
  assert.match(shell, /from "\.\.\/\.\.\/services\/surface\/settings-sections\.mjs"/);
  // No second hard-coded section list in either consumer.
  assert.doesNotMatch(controls, /id: "appearance", messageId:/);
  assert.doesNotMatch(shell, /id: "appearance", messageId:/);
  // Locale changes relabel section entries instead of collapsing them to the app title.
  assert.match(shell, /data-nav-menu-settings-section|navMenuSettingsSection/);
});
