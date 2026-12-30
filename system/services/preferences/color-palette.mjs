import { APPEARANCE_PREFERENCE_ID, appearancePreference } from './appearance.mjs';

export const COLOR_PALETTE_PREFERENCE_ID = 'surface.color-palette';
// Light and dark of the one OrdaX look. "native" was a third name for the dark
// one; a saved choice of it stays valid and shows as dark.
export const COLOR_THEME_OPTIONS = appearancePreference.options;

// One presentation palette for Web and Native, independent of portable light/dark.
export const colorPalettePreference = Object.freeze({
  id: COLOR_PALETTE_PREFERENCE_ID,
  sectionId: 'workspace',
  label: 'Cores da Surface',
  title: 'Paleta de cores da Surface',
  description: 'Escolha Claro ou Escuro.',
  defaultValue: 'standard',
  validate(value) {
    if (value !== 'standard' && value !== 'native') {
      throw new TypeError('Unsupported Surface color palette: ' + String(value));
    }
    return value;
  },
});

export function resolveColorAppearance(snapshot) {
  if (snapshot[COLOR_PALETTE_PREFERENCE_ID] === 'native') {
    return Object.freeze({ colorTheme: 'native', scheme: 'dark' });
  }
  const scheme = snapshot[APPEARANCE_PREFERENCE_ID] === 'dark' ? 'dark' : 'light';
  return Object.freeze({ colorTheme: scheme, scheme });
}

// Shared projection: every shell writes the same attributes, and the
// document element is the target that also reaches body-level overlays
// (boot, lock, first-run, journey dialog) mounted outside the Surface root.
// The document color-scheme owner additionally projects canvas/meta.
export function applyColorAppearance(element, snapshot) {
  const appearance = resolveColorAppearance(snapshot);
  const attributes = {
    'data-theme': appearance.colorTheme,
    'data-ordax-theme': appearance.scheme,
    'data-ordax-palette': appearance.colorTheme === 'native' ? 'native' : 'standard',
  };
  for (const [name, value] of Object.entries(attributes)) {
    if (element.getAttribute(name) !== value) element.setAttribute(name, value);
  }
  return appearance;
}

// The entries one color choice writes. Choosing native keeps the portable
// light/dark value untouched; choosing light/dark restores the standard
// palette in the same choice, never as a second observable write.
export function colorThemeEntries(value) {
  if (value !== 'native' && !COLOR_THEME_OPTIONS.some(option => option.value === value)) {
    throw new TypeError('Unsupported Surface color theme: ' + String(value));
  }
  return value === 'native'
    ? Object.freeze([[COLOR_PALETTE_PREFERENCE_ID, 'native']])
    : Object.freeze([
        [APPEARANCE_PREFERENCE_ID, value],
        [COLOR_PALETTE_PREFERENCE_ID, 'standard'],
      ]);
}

export function selectColorTheme(preferences, value) {
  const entries = colorThemeEntries(value);
  if (typeof preferences.setMany === 'function') {
    preferences.setMany(entries);
    return;
  }
  for (const [preferenceId, entryValue] of entries) preferences.set(preferenceId, entryValue);
}
