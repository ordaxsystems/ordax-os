import { foldSearchText as foldSharedSearchText } from "./search-match.mjs";

// One owner for choosing which visible search result Enter opens. Filtering
// decides membership; ranking only orders the Enter target so an exact or
// prefix label match wins over an incidental substring (searching "tema"
// must not open "Sistema") and over a description-only match.
//
// Filtering is token-AND in any order (search-match.mjs), so ranking must
// understand tokens too: a phrase-only rank made every multi-token query
// fall back to rendered order, and a description that happened to contain
// the typed phrase outranked the app whose label contained every token in
// another order ("texto editor" opened Sistema, not Editor de Texto).
function foldSearchText(value, locale) {
  // The folding rule itself is the shared search-match SSOT (accents,
  // non-decomposing letters and case); ranking only adds whitespace
  // collapsing so a multi-word query compares as one phrase.
  return foldSharedSearchText(value, locale).replace(/\s+/g, " ");
}

export function searchMatchRank(label, haystack, query, locale = "pt-BR") {
  const foldedQuery = foldSearchText(query, locale);
  if (!foldedQuery) return 0;
  const foldedLabel = foldSearchText(label, locale);
  if (foldedLabel === foldedQuery) return 0;
  if (foldedLabel.startsWith(foldedQuery)) return 1;
  const words = foldedLabel.split(/[^a-z0-9]+/).filter(Boolean);
  if (words.some((word) => word.startsWith(foldedQuery))) return 2;
  if (foldedLabel.includes(foldedQuery)) return 3;
  const tokens = foldedQuery.split(" ").filter(Boolean);
  if (tokens.length > 1 && tokens.every((token) => foldedLabel.includes(token))) return 4;
  const foldedHaystack = foldSearchText(haystack, locale);
  if (foldedHaystack.includes(foldedQuery)) return 5;
  if (tokens.length > 1 && tokens.every((token) => foldedHaystack.includes(token))) return 6;
  return 7;
}

// candidates: [{ label, haystack }] in rendered order. Returns the index of
// the best-ranked candidate, keeping rendered order inside one rank, or -1
// when there are no candidates.
export function bestSearchMatchIndex(candidates, query, locale = "pt-BR") {
  let bestIndex = -1;
  let bestRank = Number.POSITIVE_INFINITY;
  candidates.forEach((candidate, index) => {
    const rank = searchMatchRank(candidate.label, candidate.haystack, query, locale);
    if (rank < bestRank) {
      bestRank = rank;
      bestIndex = index;
    }
  });
  return bestIndex;
}
