import {
  accessibilityContrastPreference,
  accessibilityMotionPreference,
  accessibilityTextScalePreference,
} from "./accessibility.mjs";
import { appearancePreference } from "./appearance.mjs";
import { colorPalettePreference } from "./color-palette.mjs";
import { displayScalePreference } from "./display.mjs";
import { homeShortcutsPreference } from "./home-shortcuts.mjs";
import { pinnedAppsPreference } from "./pinned-apps.mjs";
import { lookPreference } from "./look.mjs";
import { localSpacesPreference } from "../spaces/local-spaces.mjs";
import { memoryAutoCapturePreference } from "./memory.mjs";
import {
  regionalLocalePreference,
  regionalTimeZonePreference,
} from "./regional.mjs";
import {
  lastPresentationPreference,
  startupPresentationPreference,
} from "./workspace-presentation.mjs";

const DEFINITIONS = Object.freeze([
  appearancePreference,
  startupPresentationPreference,
  displayScalePreference,
  memoryAutoCapturePreference,
  accessibilityContrastPreference,
  accessibilityMotionPreference,
  accessibilityTextScalePreference,
  regionalLocalePreference,
  regionalTimeZonePreference,
  homeShortcutsPreference,
  pinnedAppsPreference,
  colorPalettePreference,
  lookPreference,
  localSpacesPreference,
  lastPresentationPreference,
]);
const BY_ID = new Map(DEFINITIONS.map((definition) => [definition.id, definition]));

if (BY_ID.size !== DEFINITIONS.length) {
  throw new TypeError("Preference ids must be unique");
}

export function listPreferenceDefinitions() {
  return DEFINITIONS;
}

export function getPreferenceDefinition(preferenceId) {
  return BY_ID.get(preferenceId) ?? null;
}

export function createPreferenceSnapshot(seed = {}) {
  if (!seed || typeof seed !== "object" || Array.isArray(seed)) {
    throw new TypeError("Preference seed must be an object");
  }

  const snapshot = {};
  for (const definition of DEFINITIONS) {
    const candidate = Object.prototype.hasOwnProperty.call(seed, definition.id)
      ? seed[definition.id]
      : definition.defaultValue;
    snapshot[definition.id] = definition.validate(candidate);
  }
  return Object.freeze(snapshot);
}

export function recoverPreferenceSnapshot(seed = {}) {
  const source = seed && typeof seed === "object" && !Array.isArray(seed) ? seed : {};
  const snapshot = {};
  for (const definition of DEFINITIONS) {
    const candidate = Object.prototype.hasOwnProperty.call(source, definition.id)
      ? source[definition.id]
      : definition.defaultValue;
    try {
      snapshot[definition.id] = definition.validate(candidate);
    } catch {
      snapshot[definition.id] = definition.defaultValue;
    }
  }
  return Object.freeze(snapshot);
}

export function setPreferenceValue(snapshot, preferenceId, value) {
  const definition = getPreferenceDefinition(preferenceId);
  if (!definition) return snapshot;
  const validated = definition.validate(value);
  if (snapshot[preferenceId] === validated) return snapshot;
  return Object.freeze({ ...snapshot, [preferenceId]: validated });
}

// One user choice that spans several preferences applies as one snapshot:
// every value validates before any of them lands, so a rejected entry
// leaves the previous snapshot untouched instead of half-applied.
export function setPreferenceValues(snapshot, entries) {
  const validated = [];
  for (const [preferenceId, value] of entries) {
    const definition = getPreferenceDefinition(preferenceId);
    if (!definition) continue;
    validated.push([preferenceId, definition.validate(value)]);
  }
  let next = snapshot;
  for (const [preferenceId, value] of validated) {
    if (next[preferenceId] === value) continue;
    next = Object.freeze({ ...next, [preferenceId]: value });
  }
  return next;
}
