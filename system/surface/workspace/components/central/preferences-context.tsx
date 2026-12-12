import { HOME_SHORTCUTS_PREFERENCE_ID, setFavoriteShortcutValue } from '../../../../services/preferences/home-shortcuts.mjs';
import { createContext, useContext, useLayoutEffect, useSyncExternalStore, type ReactNode } from 'react';
import type { createPreferenceRuntime } from '../../../../services/preferences/runtime.mjs';
import { ACCESSIBILITY_CONTRAST_PREFERENCE_ID, ACCESSIBILITY_MOTION_PREFERENCE_ID, ACCESSIBILITY_TEXT_SCALE_PREFERENCE_ID, applyAccessibilityPreferences } from '../../../../services/preferences/accessibility.mjs';
import { applyColorAppearance, resolveColorAppearance, selectColorTheme } from '../../../../services/preferences/color-palette.mjs';
import { DISPLAY_SCALE_PREFERENCE_ID } from '../../../../services/preferences/display.mjs';
import { createDocumentColorSchemeOwner } from '../../../ui/color-scheme.mjs';
import { applyScalePreferences } from '../../../../services/preferences/scale.mjs';

type Preferences = ReturnType<typeof createPreferenceRuntime>;
const PreferencesContext = createContext<Preferences | null>(null);

export function WebPreferencesProvider({ port, children }: { port: Preferences; children: ReactNode }) {
  const snapshot = useSyncExternalStore(port.subscribe, port.getSnapshot, port.getSnapshot);
  const { colorTheme, scheme: theme } = resolveColorAppearance(snapshot);
  const contrast = String(snapshot[ACCESSIBILITY_CONTRAST_PREFERENCE_ID]);
  const motion = String(snapshot[ACCESSIBILITY_MOTION_PREFERENCE_ID]);
  const textScale = String(snapshot[ACCESSIBILITY_TEXT_SCALE_PREFERENCE_ID]);
  const displayScale = String(snapshot[DISPLAY_SCALE_PREFERENCE_ID]);
  useLayoutEffect(() => {
    const root = document.documentElement;
    const documentColorScheme = createDocumentColorSchemeOwner(root);
    documentColorScheme.apply({ colorTheme, scheme: theme });
    applyColorAppearance(root, snapshot);
    const previousAttributes = ['data-ordax-text-scale', 'data-ordax-display-scale', 'data-ordax-contrast', 'data-ordax-motion'].map(name => [name, root.getAttribute(name)] as const);
    applyScalePreferences(root, snapshot);
    applyAccessibilityPreferences(root, snapshot);
    return () => {
      for (const [name, value] of previousAttributes) {
        if (value === null) root.removeAttribute(name);
        else root.setAttribute(name, value);
      }
      documentColorScheme.restore();
    };
  }, [theme, colorTheme, contrast, motion, textScale, displayScale]);
  return <PreferencesContext.Provider value={port}>{children}</PreferencesContext.Provider>;
}

export function useWebPreferences() {
  const port = useContext(PreferencesContext);
  if (port === null) throw new Error('Web preferences composition is missing');
  const snapshot = useSyncExternalStore(port.subscribe, port.getSnapshot, port.getSnapshot);
  const persistence = useSyncExternalStore(port.subscribe, port.getPersistenceSnapshot, port.getPersistenceSnapshot);
  const appearance = resolveColorAppearance(snapshot);
  const theme: 'light' | 'dark' = appearance.scheme;
  const colorTheme = appearance.colorTheme;
  const preferences = port;
  function setColorTheme(value: string) {
    selectColorTheme(preferences, value);
  }
  function setFavoriteShortcut(id: string, included: boolean) {
    const value = preferences.getSnapshot()[HOME_SHORTCUTS_PREFERENCE_ID];
    preferences.set(HOME_SHORTCUTS_PREFERENCE_ID, setFavoriteShortcutValue(value, id, included));
  }
  return { preferences, theme, colorTheme, persistence, setColorTheme, snapshot, setPreference: port.set, setFavoriteShortcut };
}
