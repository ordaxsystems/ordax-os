// One owner for choosing which visible search result Enter opens. Filtering
// decides membership; ranking only orders the Enter target so an exact or
// prefix label match wins over an incidental substring (searching "tema"
// must not open "Sistema") and over a description-only match.
function foldSearchText(value, locale) {
  return String(value ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase(locale)
    .trim()
    .replace(/\s+/g, " ");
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
  if (foldSearchText(haystack, locale).includes(foldedQuery)) return 4;
  return 5;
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
