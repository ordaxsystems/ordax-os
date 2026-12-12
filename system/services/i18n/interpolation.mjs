import { assertLocalizationMessageValue } from "../../contracts/localization.mjs";

export const LOCALIZATION_INTERPOLATION_MAX_TEXT_LENGTH = 4096;

// Display-only bidi safety for interpolated and directly rendered user data
// (SSID, Space/project/file names, account and notification text). Stored
// values are never rewritten: identity stays byte-identical in datasets,
// contracts and persistence; only the rendered string is neutralized.
const BIDI_CONTROL_PATTERN = /[\u202A-\u202E\u2066-\u2069]/g;
const DISPLAY_CONTROL_PATTERN = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F]/g;
const STRONG_RTL_PATTERN = /[\u0590-\u05FF\u0600-\u06FF\u0700-\u074F\u0750-\u077F\u0780-\u07BF\u07C0-\u07FF\u0800-\u085F\u08A0-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFC]/;

export function neutralizeDisplayControls(value) {
  return String(value)
    .replace(BIDI_CONTROL_PATTERN, "")
    .replace(DISPLAY_CONTROL_PATTERN, "");
}

export function isolateDisplayText(value) {
  const text = neutralizeDisplayControls(value);
  return STRONG_RTL_PATTERN.test(text) ? `\u2068${text}\u2069` : text;
}

const PLACEHOLDER_PATTERN = /\{([A-Za-z][A-Za-z0-9]*)\}/g;

function assertValues(value) {
  if (value === undefined) return {};
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError("Localization interpolation values must be an object");
  }
  return value;
}

function interpolationValue(value, key) {
  const resolved = assertLocalizationMessageValue(
    value,
    `Localization interpolation value ${key}`,
  );
  if (typeof resolved === "string") {
    if (resolved.length > LOCALIZATION_INTERPOLATION_MAX_TEXT_LENGTH) {
      throw new RangeError(
        `Localization interpolation value ${key} exceeds ${LOCALIZATION_INTERPOLATION_MAX_TEXT_LENGTH} UTF-16 code units`,
      );
    }
    return isolateDisplayText(resolved);
  }
  return String(resolved);
}

export function interpolateLocalizationMessage(text, values = {}) {
  if (typeof text !== "string") {
    throw new TypeError("Localization message text must be a string");
  }
  const resolvedValues = assertValues(values);
  return text.replace(PLACEHOLDER_PATTERN, (match, key) => {
    if (!Object.prototype.hasOwnProperty.call(resolvedValues, key)) return match;
    const value = resolvedValues[key];
    if (value === undefined || value === null) return match;
    return interpolationValue(value, key);
  });
}
