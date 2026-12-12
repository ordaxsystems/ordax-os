import { useEffect, useState } from 'react';
import { useProfileCatalogReader, type ProfileCatalogData } from './profile-catalog-context';
import { Panel } from './primitives';
import { runWorkspaceActionWithDeadline } from '../../lib/action-deadline.mjs';
import { useStoreCatalog } from '../store/catalog-context';
import { projectProfileStoreAppStatus } from '../../../../services/profile-packs/store-app-status.mjs';
import { useWebI18n } from './preferences-context';
// Display labels for the canonical Store status identities; semantics stay
// with the Store projector, only presentation is localized here.
const STORE_STATUS_IDS: Readonly<Record<string, string>> = Object.freeze({
  unknown: 'store.state.unknown', 'not-listed': 'store.state.not-listed',
  installed: 'store.state.installed', 'update-available': 'store.state.update-available',
  available: 'web.spaces.storeStatus.available', blocked: 'store.state.blocked',
  'failed-retained': 'web.spaces.storeStatus.failedRetained', 'in-progress': 'store.state.in-progress',
  installing: 'store.state.installing', updating: 'store.state.updating', removing: 'store.state.removing',
  staged: 'store.state.staged', unavailable: 'home.space.stateUnavailable',
});
const storeStatusId = (status: string) => STORE_STATUS_IDS[status] ?? 'store.state.unknownState';


const APP_STATUSES = new Set(['unknown','not-listed','installed','update-available','available','blocked','failed-retained','in-progress','installing','updating','removing','staged','unavailable']);
// Read-only design-preview consumer; not a user-facing destination.
// Space composition for live users is owned by SpaceProfileAppsPanel.
export function ProfileCatalogPanel() {
  const { t } = useWebI18n();
  const readCatalog = useProfileCatalogReader();
  const storeSnapshot = useStoreCatalog();
  const [catalog, setCatalog] = useState<ProfileCatalogData | null>(null);
  const [category, setCategory] = useState('');
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    if (!readCatalog) { setFailed(true); return () => controller.abort(); }
    void runWorkspaceActionWithDeadline(() => readCatalog(controller.signal)).then(value => {
      if (!controller.signal.aborted) { setCatalog(value); setCategory(''); }
    }).catch(() => { if (!controller.signal.aborted) { setFailed(true); controller.abort(); } });
    return () => controller.abort();
  }, [attempt, readCatalog]);
  const entries = catalog?.entries ?? null;
  const categories = catalog?.categories;
  type Category = NonNullable<ProfileCatalogData['categories']>['roots'][number];
  const flatten = (nodes: readonly Category[]): Category[] => nodes.flatMap(node => [node, ...flatten(node.children)]);
  const options = categories ? flatten(categories.roots).filter(node => node.profileCount > 0) : [];
  const visibleEntries = entries?.filter(entry => !category || entry.category === category || categories?.getCategory(entry.category)?.ancestorIds.includes(category));
  return <Panel title={t('account.section.profiles.title')} className="meridian-service-page">
    <span className="meridian-mock-badge">{t('webProfile.badge')}</span>
    <h3>{t('webProfile.heading')}</h3>
    <p className="service-state">{t('webProfile.intro')}</p>
    <section aria-label={t('webProfile.catalogAria')} className="meridian-profile-catalog">
      <h3>{t('webProfile.publishedHeading')}</h3>
      <p>{t('webProfile.explainer')}</p>
      {entries && categories && <div className="meridian-profile-filter"><label htmlFor="profile-category">{t('webProfile.category')}</label><select id="profile-category" value={category} onChange={event => setCategory(event.target.value)}>
        <option value="">{t('webProfile.allCategories', { count: entries.length })}</option>
        {options.map(node => <option key={node.id} value={node.id}>{[...node.ancestorIds.map((id: string) => categories.getCategory(id)?.label), node.label].join(' / ')} ({node.profileCount})</option>)}
      </select><p role="status">{t('webProfile.count', { visible: visibleEntries?.length ?? 0, total: entries.length })}</p></div>}
      {entries && !categories && <p role="status">{t('webProfile.categoriesUnavailable')}</p>}
      {failed ? <div role="alert"><p>{t('webProfile.loadFailed')}</p><button onClick={() => setAttempt(value => value + 1)}>{t('webProfile.retry')}</button></div>
        : entries === null ? <p role="status">{t('webProfile.loading')}</p>
        : entries.length === 0 ? <p>{t('webProfile.empty')}</p>
        : visibleEntries?.length === 0 ? <p>{t('webProfile.emptyCategory')}</p>
        : visibleEntries?.map(entry => <article key={`${entry.slug}@${entry.version}`}>
          <h4>{entry.title} <small>{t('webProfile.version', { version: entry.version })}</small></h4>
          <p>{t('webProfile.declared')}</p>
          <details><summary>{t('webProfile.references')}</summary>
            <h5>{t('webProfile.appIds')}</h5><ul>{projectProfileStoreAppStatus({ apps: entry.apps, storeSnapshot }).entries.map(app => <li key={app.appId}>{app.appId} — {t(storeStatusId(app.status))}{app.installedVersion ? ` · ${t('webProfile.installedVersion', { version: app.installedVersion })}` : ''}{app.availableVersion ? ` · ${t('webProfile.catalogVersion', { version: app.availableVersion })}` : ''}</li>)}</ul>
            <h5>{t('webProfile.templates')}</h5><ul>{entry.templates.map((template: string) => <li key={template}>{template}</li>)}</ul>
          </details>
          <p className="service-state">{t('webProfile.applyUnavailable')}</p>
        </article>)}
    </section>
  </Panel>;
}
