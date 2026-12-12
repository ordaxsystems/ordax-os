import { getSurfaceDestination, SURFACE_DESTINATION_IDS } from '../surface/destination-catalog.mjs';

// Surface presentation targets only: these IDs never assert installed apps or grants.
export const HOME_SHORTCUTS_PREFERENCE_ID = 'surface.favorite-shortcuts';
// Aura has its own entry point and is never offered as a favorite, so it is
// not part of the selectable set this preference owns. Consumers must not
// filter it out again: an unselectable id left in the stored value made the
// panel's empty state unreachable after unchecking every visible favorite.
const ids = SURFACE_DESTINATION_IDS.filter(id => id !== 'intelligence');
export const HOME_SHORTCUTS = Object.freeze(
  ids.map(id => Object.freeze({ id, name: getSurfaceDestination(id).label })),
);
const allowed = new Set(ids);
const defaultValue = ids.join(',');
// Stored values written before Aura left the selectable set may still carry
// it; they canonicalize by dropping it instead of failing recovery and
// resetting every other choice to the default.
const legacyMaxLength = [...SURFACE_DESTINATION_IDS].join(',').length;

/** @param {unknown} value */
function validate(value) {
  if (typeof value !== 'string' || value.length > legacyMaxLength) throw new TypeError('Invalid favorite shortcut selection');
  const selected = value === '' ? [] : value.split(',');
  if (new Set(selected).size !== selected.length
    || selected.some(id => id !== 'intelligence' && !allowed.has(id))) {
    throw new TypeError('Invalid favorite shortcut selection');
  }
  // One canonical ordering, independent of removal/re-addition sequence.
  return ids.filter(id => selected.includes(id)).join(',');
}

export const homeShortcutsPreference = Object.freeze({
  id: HOME_SHORTCUTS_PREFERENCE_ID, sectionId: 'workspace', label: 'Central',
  title: 'Atalhos favoritos', description: 'Escolha atalhos da interface; isso não instala aplicativos.',
  defaultValue, validate,
});

/** @param {unknown} [value] */
export function readFavoriteShortcutIds(value = defaultValue) {
  const valid = validate(value);
  return Object.freeze(valid === '' ? [] : valid.split(','));
}

export function setFavoriteShortcutValue(value, id, included) {
  if (!allowed.has(id) || typeof included !== 'boolean') throw new TypeError('Invalid favorite shortcut change');
  const selected = new Set(readFavoriteShortcutIds(value));
  if (included) selected.add(id); else selected.delete(id);
  return ids.filter(id => selected.has(id)).join(',');
}
