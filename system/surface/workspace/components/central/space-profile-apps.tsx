import { useEffect, useState } from 'react';
import type { validateSpace } from '../../../../contracts/spaces.mjs';
import { projectSpaceProfileStoreStatus } from '../../../../services/spaces/profile-store-status.mjs';
import { useStoreCatalog } from '../store/catalog-context';
import { useProfileCatalogReader, type ProfileEntry } from './profile-catalog-context';
import { useWebAccount } from './account-context';
import { Panel } from './primitives';
import { Button } from '@/components/ui/button';
import { runWorkspaceActionWithDeadline } from '../../lib/action-deadline.mjs';
import './space-profile-apps.css';
import { useWebI18n } from './preferences-context';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';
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


type Space = ReturnType<typeof validateSpace>;
type AppRow = Readonly<{
  appId: string;
  status: string;
  installedVersion: string | null;
  availableVersion: string | null;
}>;
type Projection = Readonly<{
  state: string;
  profile: string | null;
  profileVersion?: number;
  entries: readonly AppRow[];
}>;
type CatalogRead =
  | Readonly<{ state: 'loading' | 'failed'; entries: null }>
  | Readonly<{ state: 'ready'; entries: readonly ProfileEntry[] }>;

const EMPTY_PROFILES: readonly ProfileEntry[] = Object.freeze([]);

const projectionMessageIds: Readonly<Record<string, string>> = Object.freeze({
  'no-profile': 'webSpaceApps.projection.no-profile',
  'profile-unpinned': 'webSpaceApps.projection.profile-unpinned',
  'profile-invalid-binding': 'webSpaceApps.projection.profile-invalid-binding',
  'profile-not-listed': 'webSpaceApps.projection.profile-not-listed',
  'profile-kind-mismatch': 'webSpaceApps.projection.profile-kind-mismatch',
  'space-inactive': 'webSpaceApps.projection.space-inactive',
});

export function SpaceProfileAppsStatus({ projection }: { projection: Projection }) {
  const { t } = useWebI18n();
  if (projection.state !== 'ready' && projection.state !== 'store-unavailable') {
    return <p role="status" className="service-state">{t(projectionMessageIds[projection.state] ?? 'webSpaceApps.projection.unknown')}</p>;
  }
  return <>
    <p className="service-state">{t('web.spaces.profileApps.linkedComposition', { profile: projection.profile ?? '' })}</p>
    {projection.state === 'store-unavailable' && <p role="status" className="service-state">{t('webSpaceApps.storeUnavailable')}</p>}
    {projection.entries.length === 0
      ? <p className="service-state">{t('webSpaceApps.noApps')}</p>
      : <ul className="meridian-space-app-list" role="list">{projection.entries.map(app =>
          <li key={app.appId}>
            <span className="meridian-space-app-details">
              <strong>{app.appId}</strong>
              {(app.installedVersion || app.availableVersion) && <small>
                {app.installedVersion ? t('store.version.installed', { version: app.installedVersion }) : ''}
                {app.installedVersion && app.availableVersion ? ' · ' : ''}
                {app.availableVersion ? t('web.spaces.profileApps.storeVersion', { version: app.availableVersion }) : ''}
              </small>}
            </span>
            <span className="meridian-space-app-state" data-state={app.status}>{t(storeStatusId(app.status))}</span>
          </li>,
        )}</ul>}
  </>;
}

function ActiveSpaceApps({ space }: { space: Space }) {
  const { t } = useWebI18n();
  const readCatalog = useProfileCatalogReader();
  const storeSnapshot = useStoreCatalog();
  const [catalog, setCatalog] = useState<CatalogRead>({ state: 'loading', entries: null });
  const [attempt, setAttempt] = useState(0);
  const pinned = space.profilePack?.includes('@') ?? false;

  // No separate Profile cache or Store inventory. Abort reads on selection change,
  // session teardown and unmount; keyed mounting prevents stale Space rows.
  useEffect(() => {
    if (!pinned) return;
    const controller = new AbortController();
    setCatalog({ state: 'loading', entries: null });
    if (!readCatalog) {
      setCatalog({ state: 'failed', entries: null });
      return () => controller.abort();
    }
    void runWorkspaceActionWithDeadline(() => readCatalog(controller.signal)).then(result => {
      if (!controller.signal.aborted) setCatalog({ state: 'ready', entries: result.entries });
    }).catch(() => {
      if (!controller.signal.aborted) { setCatalog({ state: 'failed', entries: null }); controller.abort(); }
    });
    return () => controller.abort();
  }, [readCatalog, pinned, space.profilePack, attempt]);

  let content;
  if (pinned && catalog.state === 'loading') {
    content = <p role="status" className="service-state">{t('webSpaceApps.loading')}</p>;
  } else if (pinned && catalog.state === 'failed') {
    content = <div role="alert"><p>{t('webSpaceApps.loadFailed')}</p><Button variant="outline" onClick={() => setAttempt(value => value + 1)}>{t('settings.display.host.retry')}</Button></div>;
  } else {
    try {
      const projection = projectSpaceProfileStoreStatus({
        space, profiles: catalog.state === 'ready' ? catalog.entries : EMPTY_PROFILES, storeSnapshot,
      });
      content = <SpaceProfileAppsStatus projection={projection} />;
    } catch {
      content = <p role="alert" className="service-state">{t('webSpaceApps.invalid')}</p>;
    }
  }

  return <Panel title={t('webSpaceApps.title')} className="meridian-account-spaces meridian-space-profile-apps">
    <p className="meridian-space-app-intro">{t('web.spaces.profileApps.intro', { name: isolateDisplayText(space.name) })}</p>
    {content}
    <p className="meridian-space-app-footnote">{t('webSpaceApps.footnote')}</p>
  </Panel>;
}

export function SpaceProfileAppsPanel() {
  const { authorized, identity, offline } = useWebAccount();
  const active = !offline && authorized.ready && identity.state === 'signed-in' ? authorized.activeSpace : null;
  if (!active) return null;
  return <ActiveSpaceApps key={`${identity.subjectId}:${active.id}:${active.profilePack ?? ''}`} space={active} />;
}
