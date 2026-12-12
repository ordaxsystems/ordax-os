// Single owner for byte-size display. Divisors are binary (1024), so the
// labels are the binary units (KiB/MiB/GiB/TiB), matching the store model
// catalog. Rounding must never leave a value at the unit ceiling: a size
// that rounds to 1024 of one unit is displayed as 1 of the next.
const UNITS = Object.freeze(["B", "KiB", "MiB", "GiB", "TiB"]);

export function formatByteSize(bytes, locale = "en-US") {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  let precision = unit >= 3 && value < 10 ? 1 : 0;
  if (unit < UNITS.length - 1 && Number(value.toFixed(precision)) >= 1024) {
    value /= 1024;
    unit += 1;
    precision = unit >= 3 && value < 10 ? 1 : 0;
  }
  const formatted = new Intl.NumberFormat(locale, {
    minimumFractionDigits: precision,
    maximumFractionDigits: precision,
    useGrouping: false,
  }).format(value);
  return `${formatted} ${UNITS[unit]}`;
}
