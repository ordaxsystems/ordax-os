import { expandSearchFold, foldSearchText } from "../../services/surface/search-match.mjs";

// Search highlight owner: a filtered result shows where the query matched.
// Matching folds accents and case the same way the search owners filter, so
// the highlighted span is exactly the span that kept the result visible.
// Highlighting is presentation only: it never changes the text, the
// accessible name, or what a search hit authorizes.

function foldWithIndexMap(value, locale) {
  let folded = "";
  const starts = [];
  const ends = [];
  let index = 0;
  for (const char of String(value)) {
    // Same folding as the search-match SSOT: all combining marks (not
    // only the U+0300 block) plus the non-decomposing letter expansions,
    // applied again after lowercasing so a Turkish I (which lowercases
    // to dotless ı) still folds to i. An expansion yields several folded
    // units for one source char; each maps back to that char's span, so
    // highlighting "ss" paints the whole ß.
    const foldedChar = expandSearchFold(
      char.normalize("NFD").replace(/\p{M}/gu, ""),
    ).toLocaleLowerCase(locale).replace(/ı/g, "i");
    for (const foldedUnit of foldedChar) {
      folded += foldedUnit;
      starts.push(index);
      ends.push(index + char.length);
    }
    index += char.length;
  }
  return { folded, starts, ends };
}

function foldQuery(query, locale) {
  return foldSearchText(query, locale);
}

// Segments of `text` split into plain and matched runs. Every whitespace
// token of the query is highlighted, matching the token-AND filter owners.
export function searchHighlightSegments(text, query, locale = "pt-BR") {
  const value = String(text ?? "");
  const tokens = [...new Set(foldQuery(query, locale).split(/\s+/).filter(Boolean))];
  if (!value || tokens.length === 0) return [{ text: value, match: false }];
  const { folded, starts, ends } = foldWithIndexMap(value, locale);
  const ranges = [];
  for (const token of tokens) {
    let from = 0;
    for (;;) {
      const at = folded.indexOf(token, from);
      if (at === -1) break;
      ranges.push([starts[at], ends[at + token.length - 1]]);
      from = at + token.length;
    }
  }
  if (ranges.length === 0) return [{ text: value, match: false }];
  ranges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const merged = [];
  for (const range of ranges) {
    const last = merged[merged.length - 1];
    if (last && range[0] <= last[1]) last[1] = Math.max(last[1], range[1]);
    else merged.push([...range]);
  }
  const segments = [];
  let cursor = 0;
  for (const [start, end] of merged) {
    if (start > cursor) segments.push({ text: value.slice(cursor, start), match: false });
    segments.push({ text: value.slice(start, end), match: true });
    cursor = end;
  }
  if (cursor < value.length) segments.push({ text: value.slice(cursor), match: false });
  return segments;
}

const applied = new WeakMap();

// Replace an element's text with highlighted runs. Re-applying the same
// text+query is a no-op, so a spontaneous re-render never collapses a
// selection anchored in the label.
export function syncSearchHighlight(element, text, query, locale = "pt-BR") {
  if (!element) return;
  const value = String(text ?? "");
  const signature = `${locale}\u0000${foldQuery(query, locale)}\u0000${value}`;
  if (applied.get(element) === signature && element.textContent === value) return;
  applied.set(element, signature);
  const documentObject = element.ownerDocument;
  const nodes = searchHighlightSegments(value, query, locale).map((segment) => {
    if (!segment.match) return documentObject.createTextNode(segment.text);
    const mark = documentObject.createElement("mark");
    mark.className = "ordax-search-match";
    mark.textContent = segment.text;
    return mark;
  });
  element.replaceChildren(...nodes);
}
