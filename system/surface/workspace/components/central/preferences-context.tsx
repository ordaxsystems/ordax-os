import { HOME_SHORTCUTS_PREFERENCE_ID, setFavoriteShortcutValue } from '../../../../services/preferences/home-shortcuts.mjs';
import { createContext, useContext, useLayoutEffect, useSyncExternalStore, type ReactNode } from 'react';
import type { createPreferenceRuntime } from '../../../../services/preferences/runtime.mjs';
import { ACCESSIBILITY_CONTRAST_PREFERENCE_ID, ACCESSIBILITY_MOTION_PREFERENCE_ID, ACCESSIBILITY_TEXT_SCALE_PREFERENCE_ID, applyAccessibilityPreferences } from '../../../../services/preferences/accessibility.mjs';
import { applyColorAppearance, resolveColorAppearance, selectColorTheme } from '../../../../services/preferences/color-palette.mjs';
import { DISPLAY_SCALE_PREFERENCE_ID } from '../../../../services/preferences/display.mjs';
import { createDocumentColorSchemeOwner } from '../../../ui/color-scheme.mjs';
import { applyScalePreferences } from '../../../../services/preferences/scale.mjs';
import { REGIONAL_LOCALE_PREFERENCE_ID } from '../../../../services/preferences/regional.mjs';
import { translateSurfaceMessage } from '../../../../services/i18n/surface.mjs';
import { createLocaleProfile } from '../../../../contracts/locale-profile.mjs';

type Preferences = ReturnType<typeof createPreferenceRuntime>;
const PreferencesContext = createContext<Preferences | null>(null);

export function WebPreferencesProvider({ port, children }: { port: Preferences; children: ReactNode }) {
  const snapshot = useSyncExternalStore(port.subscribe, port.getSnapshot, port.getSnapshot);
  const { colorTheme, scheme: theme } = resolveColorAppearance(snapshot);
  const contrast = String(snapshot[ACCESSIBILITY_CONTRAST_PREFERENCE_ID]);
  const motion = String(snapshot[ACCESSIBILITY_MOTION_PREFERENCE_ID]);
  const textScale = String(snapshot[ACCESSIBILITY_TEXT_SCALE_PREFERENCE_ID]);
  const displayScale = String(snapshot[DISPLAY_SCALE_PREFERENCE_ID]);
  const locale = String(snapshot[REGIONAL_LOCALE_PREFERENCE_ID] ?? 'pt-BR');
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
  useLayoutEffect(() => {
    const root = document.documentElement;
    const profile = createLocaleProfile(locale);
    const previousLang = root.lang;
    const previousDir = root.dir;
    root.lang = profile.locale;
    root.dir = profile.direction;
    return () => { root.lang = previousLang; root.dir = previousDir; };
  }, [locale]);
  return <PreferencesContext.Provider value={port}>{children}</PreferencesContext.Provider>;
}

const noSubscribe = () => () => {};
const emptySnapshot = () => EMPTY_SNAPSHOT;
const EMPTY_SNAPSHOT: Record<string, unknown> = {};
// Shell/tray labels need the locale but must never crash a composition
// that mounts the shell outside the preferences provider: absent provider
// means the pt-BR source locale, not a thrown render.
export function useOptionalWebPreferences() {
  const port = useContext(PreferencesContext);
  const snapshot = useSyncExternalStore(
    port ? port.subscribe : noSubscribe,
    port ? port.getSnapshot : emptySnapshot,
    port ? port.getSnapshot : emptySnapshot,
  );
  return port ? { snapshot } : null;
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
  const locale = String(snapshot[REGIONAL_LOCALE_PREFERENCE_ID] ?? 'pt-BR');
  const t = (id: string, values?: Record<string, string | number>) => translateSurfaceMessage(locale, id, values);
  return { preferences, theme, colorTheme, persistence, setColorTheme, snapshot, setPreference: port.set, setFavoriteShortcut, locale, t };
}

/** Locale + translator for any Web component; falls back to the source
 * locale when rendered outside the preferences provider (static preview). */
export function useWebI18n() {
  const port = useContext(PreferencesContext);
  const snapshot = useSyncExternalStore(
    port ? port.subscribe : noSubscribe,
    port ? port.getSnapshot : emptySnapshot,
    port ? port.getSnapshot : emptySnapshot,
  );
  const locale = String((snapshot as Record<string, unknown>)[REGIONAL_LOCALE_PREFERENCE_ID] ?? 'pt-BR');
  const t = (id: string, values?: Record<string, string | number>) => translateSurfaceMessage(locale, id, values);
  return { locale, t };
}
