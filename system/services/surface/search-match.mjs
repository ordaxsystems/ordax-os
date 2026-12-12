/**
 * One search-matching rule for every Surface search box.
 *
 * Matching is display-only filtering over an already-authorized catalog:
 * a hit never confers authority. Accents and case fold away, and every
 * whitespace-separated query token must appear somewhere in the haystack,
 * so token order and repeated spaces never change the result.
 */
export function foldSearchText(value, locale = "pt-BR") {
  return String(value ?? "")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLocaleLowerCase(locale)
    .trim();
}

export function matchesSearchQuery(haystack, query, locale = "pt-BR") {
  const tokens = foldSearchText(query, locale).split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return true;
  const folded = foldSearchText(haystack, locale);
  return tokens.every((token) => folded.includes(token));
}
