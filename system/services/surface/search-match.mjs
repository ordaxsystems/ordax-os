/**
 * One search-matching rule for every Surface search box.
 *
 * Matching is display-only filtering over an already-authorized catalog:
 * a hit never confers authority. Accents and case fold away, and every
 * whitespace-separated query token must appear somewhere in the haystack,
 * so token order and repeated spaces never change the result.
 *
 * Folding is more than stripping combining marks: letters that never
 * decompose in NFD (ß, æ, œ, ø, ł, đ, þ, ð, ŋ) are expanded to the
 * transliteration an owner actually types — doubly so on the on-screen
 * keyboard, where those letters may not exist at all. Without the
 * expansion, "strasse" could never find "Straße" and "lodz" never
 * "Łódź". The Turkish dotless ı folds to i on both sides, so a title
 * with a capital I stays findable by typing "i" in a tr locale (where
 * toLocaleLowerCase would otherwise turn the title's I into ı while
 * the typed query keeps its dotted i).
 */
export const SEARCH_FOLD_EXPANSIONS = Object.freeze({
  "ß": "ss", "ẞ": "ss",
  "æ": "ae", "Æ": "ae",
  "œ": "oe", "Œ": "oe",
  "ø": "o", "Ø": "o",
  "ł": "l", "Ł": "l",
  "đ": "d", "Đ": "d",
  "ð": "d", "Ð": "d",
  "þ": "th", "Þ": "th",
  "ŋ": "n", "Ŋ": "n",
  "ħ": "h", "Ħ": "h",
  "ŧ": "t", "Ŧ": "t",
  "ı": "i",
});

const EXPANSION_PATTERN = new RegExp(
  `[${Object.keys(SEARCH_FOLD_EXPANSIONS).join("")}]`, "g");

export function expandSearchFold(text) {
  return String(text).replace(EXPANSION_PATTERN, (char) => SEARCH_FOLD_EXPANSIONS[char]);
}

export function foldSearchText(value, locale = "pt-BR") {
  return expandSearchFold(
    String(value ?? "")
      .normalize("NFD")
      .replace(/\p{M}/gu, ""),
  )
    .toLocaleLowerCase(locale)
    // After locale lowercasing, a Turkish capital I has become dotless
    // ı; fold it to i so it meets the typed query on equal terms.
    .replace(/ı/g, "i")
    .trim();
}

export function matchesSearchQuery(haystack, query, locale = "pt-BR") {
  const tokens = foldSearchText(query, locale).split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return true;
  const folded = foldSearchText(haystack, locale);
  return tokens.every((token) => folded.includes(token));
}
