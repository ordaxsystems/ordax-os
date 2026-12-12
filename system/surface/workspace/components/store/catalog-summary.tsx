import { useStoreCatalog } from './catalog-context';
import { useWebI18n, useWebPreferences } from '../central/preferences-context';
import { REGIONAL_LOCALE_PREFERENCE_ID } from '../../../../services/preferences/regional.mjs';
import { useWebAccount } from '../central/account-context';
import { storeAppStatusLabel } from './app-status-labels';
import { translateSurfaceMessage } from '../../../../services/i18n/surface.mjs';
import { projectStoreCatalogPreview, storeEntryVisualState } from '../../../ui/store-entry-presentation.mjs';

// Read-only rows from the exact StoreCatalogProvider snapshot. This does not
// register an executable app, grant permissions, or issue lifecycle requests.
export function StoreCatalogSummary({ limit = 6 }: { limit?: number }) {
  const snapshot = useStoreCatalog();
  const { snapshot: preferences } = useWebPreferences();
  const locale = String(preferences[REGIONAL_LOCALE_PREFERENCE_ID] ?? 'pt-BR');
  const t = (messageId: string, values?: Record<string, string>) => translateSurfaceMessage(locale, messageId, values);
  const { identity, offline } = useWebAccount();
  const { t } = useWebI18n();
  // The catalog is an OS-owned read-only port, not an authentication grant.
  // Never retain its rendered rows after this Web session loses authority.
  if (identity.state !== 'signed-in' || offline) {
    const message = offline ? t('store.catalogSummary.offline')
      : identity.state === 'signed-out' ? t('store.catalogSummary.signedOut')
      : t('store.catalogSummary.accountUnavailable');
    return <p className="service-state" role="status" data-store-session-state={offline ? 'offline' : identity.state}>{message}</p>;
  }
  if (snapshot.state !== 'ready') {
    return <p className="service-state" role="status">{t('store.catalogSummary.unavailable')}</p>;
  }
  if (snapshot.entries.length === 0) {
    return <p className="service-state" role="status">{t('store.catalogSummary.empty')}</p>;
  }
  const preview = projectStoreCatalogPreview(snapshot, limit, locale);
  return <div className="ordax-web-catalog-summary" role="group" aria-label={t('store.catalogSummary.aria')}>
    <ul className="ordax-web-catalog-list" role="list">
      {preview.entries.map((entry: typeof snapshot.entries[number]) => {
        const visual = storeEntryVisualState(entry);
        return <li key={entry.appId} data-store-entry-state={visual.state} data-store-update-available={visual.updateAvailable}>
          <strong>{entry.title}</strong>
          <small>{storeAppStatusLabel(visual.updateAvailable ? 'update-available' : visual.state, t)}</small>
          {(entry.installedVersion !== null || entry.availableVersion !== null) && <small className="ordax-web-catalog-versions">
            {entry.installedVersion !== null && <>{t('store.version.installed', { version: entry.installedVersion })}</>}
            {entry.installedVersion !== null && entry.availableVersion !== null && ' · '}
            {entry.availableVersion !== null && <>{t('store.catalogSummary.availableVersion', { version: entry.availableVersion })}</>}
          </small>}
          {visual.blockedReason !== null && <small className="ordax-web-catalog-blocked">{t('store.catalogSummary.blockedReason', { reason: visual.blockedReason })}</small>}
        </li>;
      })}
    </ul>
    {preview.total > preview.entries.length && <p className="service-state">{preview.total - preview.entries.length === 1 ? t('store.catalogSummary.moreOne') : t('store.catalogSummary.moreMany', { count: new Intl.NumberFormat(locale).format(preview.total - preview.entries.length) })}</p>}
    <small className="service-state">{t('store.catalogSummary.readOnly')}</small>
  </div>;
}
