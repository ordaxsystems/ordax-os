import {
  ACCESSIBILITY_TEXT_SCALE_PREFERENCE_ID,
  accessibilityTextScalePreference,
} from "./accessibility.mjs";
import {
  DISPLAY_SCALE_PREFERENCE_ID,
  displayScalePreference,
} from "./display.mjs";

// Single projection owner for the two scale preferences. Every surface that
// can be visible before or outside the app canvas (boot screen, body-portaled
// dialogs/toasts) reads the same attributes, so compositions apply the saved
// scale as soon as the preference store is readable instead of waiting for
// the workspace mount.
function validated(definition, value) {
  try {
    return definition.validate(value);
  } catch {
    return definition.defaultValue;
  }
}

export function resolveScalePreferences(snapshot) {
  return Object.freeze({
    textScale: validated(
      accessibilityTextScalePreference,
      snapshot?.[ACCESSIBILITY_TEXT_SCALE_PREFERENCE_ID],
    ),
    displayScale: validated(
      displayScalePreference,
      snapshot?.[DISPLAY_SCALE_PREFERENCE_ID],
    ),
  });
}

export function applyScalePreferences(element, snapshot) {
  const scale = resolveScalePreferences(snapshot);
  element.setAttribute("data-ordax-text-scale", scale.textScale);
  element.setAttribute("data-ordax-display-scale", scale.displayScale);
  return scale;
}
