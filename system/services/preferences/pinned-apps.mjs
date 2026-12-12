// Owner-pinned installed apps shown in the dock. Presentation only: pinning
// never installs an app, grants capability, or asserts launchability; the
// runtime catalog still decides whether a pinned id can open.
export const PINNED_APPS_PREFERENCE_ID = 'surface.pinned-apps';
export const PINNED_APPS_MAX = 12;
const APP_ID_RE = /^[a-z][a-z0-9-]{0,63}$/;

function validate(value) {
  if (typeof value !== 'string' || value.length > PINNED_APPS_MAX * 65) {
    throw new TypeError('Invalid pinned app selection');
  }
  const selected = value === '' ? [] : value.split(',');
  if (selected.length > PINNED_APPS_MAX
    || new Set(selected).size !== selected.length
    || selected.some(id => !APP_ID_RE.test(id))) {
    throw new TypeError('Invalid pinned app selection');
  }
  return selected.join(',');
}

export const pinnedAppsPreference = Object.freeze({
  id: PINNED_APPS_PREFERENCE_ID, sectionId: 'workspace', label: 'Central',
  title: 'Apps fixados', description: 'Apps instalados fixados no dock; isso não instala aplicativos.',
  defaultValue: '', validate,
});

export function readPinnedAppIds(value = '') {
  const valid = validate(value);
  return Object.freeze(valid === '' ? [] : valid.split(','));
}

/** Toggle one app; returns the new canonical value, or null at the cap. */
export function togglePinnedAppValue(value, appId) {
  if (!APP_ID_RE.test(appId ?? '')) throw new TypeError('Invalid pinned app change');
  const selected = [...readPinnedAppIds(value)];
  const index = selected.indexOf(appId);
  if (index >= 0) selected.splice(index, 1);
  else if (selected.length >= PINNED_APPS_MAX) return null;
  else selected.push(appId);
  return selected.join(',');
}
