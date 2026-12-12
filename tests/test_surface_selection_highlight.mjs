import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import {
  searchHighlightSegments,
  syncSearchHighlight,
} from "../system/surface/ui/search-highlight.mjs";

// Selection highlight rule: a filtered search result shows where the query
// matched, folding accents/case like the filter owners; highlighting never
// changes the text or accessible name, and re-applying is a no-op.

const read = (path) => readFile(new URL("../" + path, import.meta.url), "utf8");
const matched = (text, query, locale) =>
  searchHighlightSegments(text, query, locale).filter((s) => s.match).map((s) => s.text);
const joined = (text, query, locale) =>
  searchHighlightSegments(text, query, locale).map((s) => s.text).join("");

test("segments fold accents and case, highlight every token, keep the text", () => {
  assert.deepEqual(matched("Configurações", "config"), ["Config"]);
  assert.deepEqual(matched("São Paulo", "sao paulo"), ["São", "Paulo"]);
  assert.deepEqual(matched("Acentuação", "ACENTUACAO"), ["Acentuação"]);
  assert.deepEqual(matched("Loja de aplicativos", "aplic loja"), ["Loja", "aplic"]);
  assert.deepEqual(matched("Arquivos", "xyz"), []);
  assert.deepEqual(matched("Arquivos", "  "), []);
  for (const [text, query] of [["São Paulo", "sao"], ["Configurações", "config ura"], ["", "a"]]) {
    assert.equal(joined(text, query), text);
  }
});

test("segments paint expanded letters as one span, like the filter folds them", () => {
  // The filter now finds "strasse" inside "Straße"; the highlight must
  // paint the ß span instead of reporting no match on a visible result.
  assert.deepEqual(matched("Straße", "strasse", "de-DE"), ["Straße"]);
  assert.deepEqual(matched("Łódź", "lodz", "pl-PL"), ["Łódź"]);
  assert.equal(joined("Straße", "strasse", "de-DE"), "Straße");
});

test("sync wraps matches in mark and re-applying the same query is a no-op", () => {
  const makeNode = (kind, text = "") => ({ kind, text, className: "", children: [],
    set textContent(value) { this.text = value; },
    get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") : this.text; },
    replaceChildren(...nodes) { this.children = nodes; this.replacements = (this.replacements ?? 0) + 1; },
  });
  const element = makeNode("strong");
  element.ownerDocument = {
    createTextNode: (text) => makeNode("text", text),
    createElement: (tag) => makeNode(tag),
  };
  syncSearchHighlight(element, "São Paulo", "sao");
  assert.equal(element.textContent, "São Paulo");
  const marks = element.children.filter((c) => c.kind === "mark");
  assert.equal(marks.length, 1);
  assert.equal(marks[0].className, "ordax-search-match");
  assert.equal(marks[0].textContent, "São");
  const replacements = element.replacements;
  syncSearchHighlight(element, "São Paulo", "sao");
  assert.equal(element.replacements, replacements);
  syncSearchHighlight(element, "São Paulo", "");
  assert.equal(element.children.some((c) => c.kind === "mark"), false);
  assert.equal(element.textContent, "São Paulo");
});

test("every filtering owner highlights through the single owner", async () => {
  const owners = {
    "system/surface/ui/surface.mjs": ["syncSearchHighlight"],
    "system/surface/ui/store-overview-controls.mjs": ["syncSearchHighlight"],
    "system/surface/ui/space-switcher-controls.mjs": ["syncSearchHighlight"],
    "system/surface/ui/spaces/presentation/view.mjs": ["searchHighlightSegments", "ordax-search-match"],
    "system/surface/workspace/components/store/presentation/app.js": ["searchHighlightSegments", "ordax-search-match"],
    "system/surface/workspace/components/central/desktop.tsx": ["searchHighlightSegments", "ordax-search-match"],
    "system/surface/workspace/components/web/primitives.tsx": ["searchHighlightSegments", "ordax-search-match"],
    "system/surface/workspace/components/web/launcher.tsx": ["query={query}"],
    "system/surface/workspace/components/web/pages.tsx": ["query={query}"],
  };
  for (const [path, needles] of Object.entries(owners)) {
    const source = await read(path);
    for (const needle of needles) assert.ok(source.includes(needle), `${path} missing ${needle}`);
  }
});

test("mark style lives with the token owners, forced colors included", async () => {
  const tokens = await read("system/surface/ui/tokens.css");
  assert.match(tokens, /mark\.ordax-search-match\s*\{[^}]*background:\s*var\(--ordax-accent\)[^}]*color:\s*var\(--ordax-accent-ink\)/);
  const meridian = await read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\] mark\.ordax-search-match\{[^}]*var\(--md-accent\)[^}]*var\(--md-accent-text\)/);
  const store = await read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /mark\.ordax-search-match\{[^}]*var\(--md-accent\)[^}]*var\(--md-accent-text\)/);
  for (const sheet of [tokens, meridian, store]) {
    assert.match(sheet, /forced-colors: active\)[^{]*\{[^}]*mark\.ordax-search-match[^}]*Highlight/);
  }
  const readme = await read("system/surface/README.md");
  assert.match(readme, /## Search highlight rule/);
});
