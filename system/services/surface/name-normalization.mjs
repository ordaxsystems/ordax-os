// Single owner for user-typed display names that become identity
// (Space name, device name). Visually identical variants must not
// become distinct records: NFC composition, every whitespace run
// (space, tab, newline, NBSP and other Unicode spaces) collapsed to
// one space, zero-width characters removed, edges trimmed.
export function normalizeDisplayName(value) {
  return String(value ?? "")
    .normalize("NFC")
    .replace(/[\u200b\ufeff]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}
