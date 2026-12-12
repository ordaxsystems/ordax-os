// Single owner for peripheral option labels (audio outputs, display
// outputs). Device names come from the host/hardware and are untrusted
// display text: bidi overrides and control characters must never spoof
// the label, and two devices reporting the same name must remain
// distinguishable in the picker instead of looking like one device.
const UNSAFE_LABEL_CHARACTERS = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/gu;

export function sanitizeDeviceLabel(name) {
  const cleaned = String(name ?? "")
    .replace(UNSAFE_LABEL_CHARACTERS, " ")
    .replace(/\s+/gu, " ")
    .trim();
  return cleaned;
}

// Returns one label per entry, in order. Only duplicates gain an ordinal
// suffix ("USB Headset (2)"); unique names render exactly as reported
// (after sanitizing). An entry whose name sanitizes to nothing falls back
// to its id so the device never disappears unnamed.
export function deviceOptionLabels(entries) {
  const bases = entries.map((entry) => sanitizeDeviceLabel(entry?.name) || String(entry?.id ?? ""));
  const totals = new Map();
  for (const base of bases) totals.set(base, (totals.get(base) ?? 0) + 1);
  const seen = new Map();
  return bases.map((base) => {
    if (totals.get(base) < 2) return base;
    const ordinal = (seen.get(base) ?? 0) + 1;
    seen.set(base, ordinal);
    return `${base} (${ordinal})`;
  });
}
