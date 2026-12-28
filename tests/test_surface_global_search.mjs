import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import { PREFERENCE_RUNTIME_SCHEMA } from "../system/contracts/preference-runtime.mjs";
import { createDesktopShellMarkup } from "../system/surface/ui/desktop-shell.mjs";
import { createSurfaceLocalization } from "../system/services/i18n/surface.mjs";
import { bestSearchMatchIndex, searchMatchRank } from "../system/services/surface/search-ranking.mjs";

function preferenceRuntime(initialLocale = "pt-BR") {
  let snapshot = Object.freeze({
    "appearance.theme": "system",
    "accessibility.contrast": "standard",
    "accessibility.motion": "full",
    "accessibility.text-scale": "standard",
    "regional.locale": initialLocale,
    "regional.time-zone": "America/Bahia",
  });
  const listeners = new Set();
  return Object.freeze({
    schema: PREFERENCE_RUNTIME_SCHEMA,
    getSnapshot() { return snapshot; },
    set(preferenceId, value) {
      snapshot = Object.freeze({ ...snapshot, [preferenceId]: value });
      for (const listener of [...listeners]) listener(snapshot);
      return snapshot;
    },
    subscribe(listener) {
      listeners.add(listener);
      listener(snapshot);
      return () => listeners.delete(listener);
    },
  });
}

test("Enter ranking prefers exact/prefix labels over substring and description matches", () => {
  const candidates = [
    { label: "Sistema", haystack: "Sistema Entrega, atualizações, conectividade" },
    { label: "Ajustes", haystack: "Ajustes Preferências compartilhadas, aparência e rede" },
    { label: "Tema", haystack: "Tema" },
  ];
  // "tema" is an incidental substring of "Sistema" but the exact label of Tema.
  assert.equal(bestSearchMatchIndex(candidates, "tema", "pt-BR"), 2);
  assert.equal(bestSearchMatchIndex(candidates, "sis", "pt-BR"), 0);
  assert.equal(bestSearchMatchIndex(candidates, "aparencia", "pt-BR"), 1);
  assert.equal(bestSearchMatchIndex(candidates, "", "pt-BR"), 0);
  assert.equal(bestSearchMatchIndex([], "tema", "pt-BR"), -1);
  assert.ok(searchMatchRank("Minha conta", "", "conta", "pt-BR")
    < searchMatchRank("Recontagem", "", "conta", "pt-BR"));
});

test("Enter ranking is token-aware: label tokens in any order beat a phrase in a description", () => {
  const candidates = [
    { label: "Sistema", haystack: "Sistema texto editor documentos" },
    { label: "Editor de Texto", haystack: "Editor de Texto escreva documentos" },
  ];
  // The filter accepts both for either token order; Enter must open the app
  // whose label carries every token, not the first rendered result or the
  // one whose description happens to contain the typed phrase verbatim.
  assert.equal(bestSearchMatchIndex(candidates, "texto editor", "pt-BR"), 1);
  assert.equal(bestSearchMatchIndex(candidates, "editor texto", "pt-BR"), 1);
  assert.ok(
    searchMatchRank("Editor de Texto", candidates[1].haystack, "texto editor", "pt-BR")
      < searchMatchRank("Sistema", candidates[0].haystack, "texto editor", "pt-BR"),
  );
  // A phrase that only the haystack carries still beats a token-only
  // haystack match, and a candidate with no token at all ranks last.
  assert.ok(
    searchMatchRank("Sistema", candidates[0].haystack, "texto editor", "pt-BR")
      < searchMatchRank("Arquivos", "Arquivos editor de texto", "texto editor", "pt-BR"),
  );
  assert.ok(
    searchMatchRank("Arquivos", "Arquivos editor de texto", "texto editor", "pt-BR")
      < searchMatchRank("Loja", "Loja aplicativos", "texto editor", "pt-BR"),
  );
});

test("navigation menu indexes app descriptions like the launcher does", () => {
  const localization = createSurfaceLocalization(preferenceRuntime("pt-BR"));
  try {
    const markup = createDesktopShellMarkup(localization);
    const menu = markup.slice(
      markup.indexOf("data-native-navigation-menu"),
      markup.indexOf("data-native-navigation-empty"),
    );
    const items = [...menu.matchAll(/<button[^>]*data-nav-menu-item[^>]*>([\s\S]*?)<\/button>/g)]
      .map((match) => ({
        attrs: match[0].slice(0, match[0].indexOf(">")),
        label: match[1].replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim(),
      }));
    const haystack = (item) => `${item.label} ${/data-nav-search="([^"]*)"/.exec(item.attrs)?.[1] ?? ""}`;
    const fold = (value) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("pt-BR");
    for (const [query, label] of [
      ["preferencias", "Ajustes"],
      ["aparencia", "Ajustes"],
      ["rede", "Ajustes"],
      ["conectividade", "Sistema"],
      ["atualiza", "Sistema"],
    ]) {
      assert.ok(
        items.some((item) => item.label === label && fold(haystack(item)).includes(query)),
        `${query} finds ${label} through its description`,
      );
    }
  } finally {
    localization.dispose();
  }
});

test("both search owners rank Enter and index descriptions", async () => {
  const [surface, shell, config, navigation] = await Promise.all([
    readFile(new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8"),
    readFile(new URL("../system/surface/ui/desktop-shell.mjs", import.meta.url), "utf8"),
    readFile(new URL("../system/surface/workspace/components/central/config.ts", import.meta.url), "utf8"),
    readFile(new URL("../system/surface/workspace/components/central/meridian-navigation.tsx", import.meta.url), "utf8"),
  ]);
  // Native filter reads the description projection; installed apps publish it.
  assert.match(surface, /button\.dataset\.navSearch/);
  assert.match(surface, /button\.dataset\.navSearch = searchText/);
  // Launcher and navigation Enter both open the best-ranked result.
  assert.equal(surface.match(/bestSearchMatchIndex\(/g)?.length, 2);
  // Locale sync refreshes the description projection without clobbering
  // installed/section items that own their label.
  assert.match(shell, /data-nav-search/);
  assert.match(shell, /data-native-navigation-installed-app/);
  // Web search indexes captions and Enter/arrows follow the Native menu.
  assert.match(config, /item\.caption/);
  assert.match(navigation, /bestSearchMatchIndex\(/);
  assert.match(navigation, /shouldSubmitTextInputOnEnter\(event\)/);
  assert.match(navigation, /ArrowDown/);
});
