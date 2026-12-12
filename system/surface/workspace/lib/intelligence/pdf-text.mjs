// The PDF export uses jsPDF's built-in helvetica, whose encoding is WinAnsi.
// Characters outside WinAnsi are not dropped by jsPDF: they are written as
// unrelated glyphs (an arrow becomes "!'", an emoji becomes mojibake), which
// silently corrupts an AI answer in the exported file. Until a Unicode font
// is embedded (see the pdf-font delivery), the PDF path transliterates
// deterministically: WinAnsi text passes through untouched, common symbols
// become their ASCII spelling, invisible format characters are removed, and
// anything else becomes "?" — visible and honest, never garbage bytes.
// The copy-to-clipboard path does not use this; it stays faithful.

const WIN_ANSI_EXTRA = new Set([
  0x20ac, 0x201a, 0x0192, 0x201e, 0x2026, 0x2020, 0x2021, 0x02c6, 0x2030,
  0x0160, 0x2039, 0x0152, 0x017d, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022,
  0x2013, 0x2014, 0x02dc, 0x2122, 0x0161, 0x203a, 0x0153, 0x017e, 0x0178,
]);

const TRANSLITERATION = new Map([
  ['\u2192', '->'], ['\u2190', '<-'], ['\u2191', '^'], ['\u2193', 'v'],
  ['\u21d2', '=>'], ['\u2194', '<->'],
  ['\u2713', '[x]'], ['\u2714', '[x]'], ['\u2717', '[ ]'], ['\u2718', '[ ]'],
  ['\u2605', '*'], ['\u2606', '*'], ['\u26a0', '(!)'],
  ['\u25cf', '\u2022'], ['\u25aa', '\u2022'], ['\u25e6', '\u2022'],
  ['\u2264', '<='], ['\u2265', '>='], ['\u2260', '!='], ['\u2212', '-'],
  ['\u00d7', '\u00d7'],
]);

const INVISIBLE = new Set(['\u200b', '\u200c', '\u200d', '\ufeff', '\ufe0f']);

function isWinAnsi(codePoint) {
  return (codePoint >= 0x20 && codePoint <= 0x7e)
    || (codePoint >= 0xa0 && codePoint <= 0xff)
    || WIN_ANSI_EXTRA.has(codePoint);
}

export function pdfSafeText(text) {
  let out = '';
  for (const char of String(text).normalize('NFC')) {
    if (char === '\n' || char === '\t') { out += char === '\t' ? '  ' : char; continue; }
    if (INVISIBLE.has(char)) continue;
    const codePoint = char.codePointAt(0);
    if (codePoint >= 0x1f3fb && codePoint <= 0x1f3ff) continue; // emoji skin tone
    if (isWinAnsi(codePoint)) { out += char; continue; }
    out += TRANSLITERATION.get(char) ?? '?';
  }
  return out;
}
