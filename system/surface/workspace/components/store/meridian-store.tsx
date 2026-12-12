import { useEffect, useRef } from 'react';
import { useWebI18n, useWebPreferences } from '../central/preferences-context';
import { useWebAccount } from '../central/account-context';
import { useStoreCatalogPort } from './catalog-context';
import { mountStoreExperience } from '../../../ui/store-experience.mjs';
import { createStoreViewLifecycle } from '../../../ui/store-view-lifecycle.mjs';
import { createSurfaceLocalization } from '../../../../services/i18n/surface.mjs';
import template from './presentation/template.html?raw';
import styles from './presentation/styles.css?inline';
import tokens from '../../../ui/meridian.tokens.css?inline';
import '../../../ui/store.css';
import '../../../ui/store-experience.css';
import { ACCESSIBILITY_CONTRAST_PREFERENCE_ID, ACCESSIBILITY_MOTION_PREFERENCE_ID } from '../../../../services/preferences/accessibility.mjs';

const presentationAssets = { template, styles, tokens };

/** Web composition uses only canonical Account and Store ports; no new session. */
export function StoreExperience() {
  const { identity, offline } = useWebAccount();
  const { t } = useWebI18n();
  if (identity.state !== 'signed-in' || offline) {
    const message = offline ? t('web.store.session.offline')
      : identity.state === 'signed-out' ? t('web.store.session.signedOut')
      : t('web.store.session.accountUnavailable');
    return <div className="service-state" role="status" data-store-session-state={offline ? 'offline' : identity.state}>{message}</div>;
  }
  // Owner change destroys the previous Store instance, including unconfirmed
  // UI request receipts, focus and modal state. No lifecycle action is replayed.
  return <AuthenticatedStoreExperience key={identity.subjectId}/>;
}

function AuthenticatedStoreExperience() {
  const host = useRef<HTMLDivElement>(null);
  const instance = useRef<ReturnType<typeof mountStoreExperience> | null>(null);
  const catalogPort = useStoreCatalogPort();
  const { preferences, theme, snapshot } = useWebPreferences();
  const { t } = useWebI18n();
  useEffect(() => {
    if (!host.current) return;
    const localization = createSurfaceLocalization(preferences);
    const surfaceLifecycle = createStoreViewLifecycle(localization);
    const store = mountStoreExperience(host.current, { catalogPort, surfaceLifecycle, presentationAssets });
    instance.current = store;
    return () => { store.destroy(); instance.current = null; localization.dispose(); };
  }, [catalogPort, preferences]);
  useEffect(() => { instance.current?.setMaterial(theme === 'dark' ? 'ink' : 'paper'); }, [theme, catalogPort, preferences]);
  return <div ref={host} data-store-shared="true" data-ordax-contrast={String(snapshot[ACCESSIBILITY_CONTRAST_PREFERENCE_ID])} data-ordax-motion={String(snapshot[ACCESSIBILITY_MOTION_PREFERENCE_ID])} role="group" aria-label={t('web.store.ariaLabel')}/>;
}
