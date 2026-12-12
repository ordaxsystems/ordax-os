import { ServiceOverview } from './service-overview';
import { SpacesExperience } from './spaces-experience';
import { FavoriteShortcutsPanel } from './favorite-shortcuts';
import { WebNotificationCenter } from './notifications';
import { lazy, Suspense, useState, type Dispatch } from 'react';
import { LayoutGrid, ChevronRight, WalletCards } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AccountPanel, AppIcon, Panel } from './primitives';
import { favorites, shortcuts, displayCentralName, type AppItem } from './config';
import { useWebI18n } from './preferences-context';
import { useWebAccount } from './account-context';
import { deriveAuthorizedSpaces } from '../../../../services/spaces/authorized-view.mjs';
import { meridianHomeContextKey } from '../../../ui/meridian-home-context.mjs';
import { searchHighlightSegments } from '../../../ui/search-highlight.mjs';
import { WindowResourceLoadError } from './window-resource-error.mjs';
import { runWorkspaceActionWithDeadline } from '../../lib/action-deadline.mjs';
import type { DesktopAction, DesktopState } from './desktop-state';
import { getDesktopShortcutGlyphMarkup } from '../../../../services/surface/desktop-shortcut-glyphs.mjs';
import { moveDesktopShortcutFocus } from '../../../../services/surface/dock-navigation.mjs';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';
import { matchesSearchQuery } from '../../../../services/surface/search-match.mjs';

// One stable resource type; no fetch until the Store is actually mounted.
// Cached module-load failures are recovered by explicit page reload.
const Store = lazy(() => runWorkspaceActionWithDeadline(() => import('../store/meridian-store')).then(module => ({ default: module.StoreExperience })).catch(error => { throw new WindowResourceLoadError(error); }));
const SettingsExperience = lazy(() => runWorkspaceActionWithDeadline(() => import('./settings')).then(module => ({ default: module.WebSettings })).catch(error => { throw new WindowResourceLoadError(error); }));
const AuraContent = lazy(() => runWorkspaceActionWithDeadline(() => import('../intelligence/aura-content')).then(module => ({ default: module.AuraContent })).catch(error => { throw new WindowResourceLoadError(error); }));

export type PresentationProps = { onCentral: () => void };
type Props = PresentationProps & { dispatch: Dispatch<DesktopAction> };

function DesktopShortcutIcon({ item }: { item: AppItem }) {
  const glyph = getDesktopShortcutGlyphMarkup(item.id);
  if (!glyph) return <AppIcon icon={item.icon} tone={item.tone}/>;
  return <span className="app-icon" data-tone={item.tone} dangerouslySetInnerHTML={{ __html: glyph }}/>;
}

export function Desktop({ onCentral, dispatch }: Props) {
  const { t } = useWebI18n();
  const open = (title: string) => dispatch({ type: 'open', title });
  const desktopShortcuts = [
    { id: 'central', name: 'Central', icon: LayoutGrid, tone: 'lime' as const },
    ...shortcuts,
  ];
  return <main className="classic-desktop" aria-label={t('meridian.native.workspace')}>
    <section className="desktop-shortcuts" aria-label={t('shell.presentation.shortcuts')} onKeyDown={event => moveDesktopShortcutFocus(event.nativeEvent, event.currentTarget, '[data-desktop-app]')}>
      {desktopShortcuts.map(item => <Button variant="ghost" className="desktop-shortcut" data-desktop-app={item.id} title={displayCentralName(t, item.name)} key={item.id} onClick={() => item.id === 'central' ? onCentral() : open(item.name)}>
        <DesktopShortcutIcon item={item}/><span>{displayCentralName(t, item.name)}</span>
      </Button>)}
    </section>
  </main>;
}
export function DesktopContent({ title, initialPrompt, open }: PresentationProps & { initialPrompt?: { text: string; scopeKey?: string }; title: string; open: (title: string) => void }) {
  const { t } = useWebI18n();
  const loading = (identity: string) => <p className="service-state" role="status">{t('web.central.loading.app', { app: displayCentralName(t, identity) })}</p>;
  if (title === 'Aura') return <Suspense fallback={loading('Aura')}><AuraContent initialPrompt={initialPrompt}/></Suspense>;
  if (title === 'Loja') return <Suspense fallback={loading('Loja')}><Store/></Suspense>;
  if (title === 'Minha conta') return <AccountPanel onOpen={open}/>;
  if (title === 'Projetos' || title === 'Arquivos') return <ServiceOverview area={title === 'Projetos' ? 'projects' : 'files'} onOpen={open}/>;
  if (title === 'Aplicativos') return <FavoriteShortcutsPanel onOpen={open} showHelp className="meridian-service-page meridian-apps-page"/>;
  if (title === 'Notificações') return <WebNotificationCenter/>;
  if (title === 'Atividades') return <ServiceOverview area="activity" onOpen={open}/>;
  if (title === 'Dispositivos') return <ServiceOverview area="devices" onOpen={open}/>;
  if (title === 'Continuidade') return <ServiceOverview area="continuity" onOpen={open}/>;
  if (title === 'Espaços') return <SpacesExperience onOpen={open}><SpacesPanel/></SpacesExperience>;
  if (title === 'Configurações') return <Suspense fallback={loading('Ajustes')}><SettingsExperience onOpen={open}/></Suspense>;
  return <div className="desktop-empty"><AppIcon icon={favorites.find(a => a.name === title)?.icon ?? LayoutGrid} tone={favorites.find(a => a.name === title)?.tone ?? 'green'}/><h2>{displayCentralName(t, title)}</h2><p>{t('web.central.app.notConnected')}</p></div>;
}

export { WorkspaceNavigation } from './meridian-navigation';

export function SpacesPanel() {
  const { identity, catalog, authorized } = useWebAccount();
  // Discard owner/Space-scoped search text and stale recovery notices before
  // a different authorized context is presented. No parallel Space storage.
  const scopeKey = JSON.stringify([
    identity.state, identity.subjectId, catalog.state, authorized.ready,
    authorized.activeSpace?.id ?? null,
  ]);
  return <ScopedSpacesPanel key={scopeKey}/>;
}

function ScopedSpacesPanel() {
  const { t, locale } = useWebI18n();
  const { session, identity, catalog, selection, authorized, offline } = useWebAccount();
  // Error state holds a message id, resolved in the active locale at render.
  const [error, setError] = useState<string | null>(null);
  const [refreshPending, setRefreshPending] = useState(false);
  const [query, setQuery] = useState('');
  const loading = catalog.state === 'loading';
  const kinds = { personal: t('account.spaces.kind.personal'), work: t('account.spaces.kind.work'), professional: t('account.spaces.kind.professional') };
  const visible = authorized.ready ? authorized.visibleSpaces.filter(space => matchesSearchQuery(space.name, query, locale)) : [];
  const message = offline ? t('web.central.spaces.message.offline') : loading ? t('web.central.spaces.message.loading')
    : identity.state !== 'signed-in' ? identity.state === 'signed-out' ? t('web.central.spaces.message.signIn') : t('web.central.spaces.message.accountUnavailable')
    : catalog.state === 'error' ? t('web.central.spaces.message.queryFailed')
    : authorized.ready ? t('web.central.spaces.message.noneAvailable') : t('web.central.spaces.message.queryUnavailable');
  function selectSpace(id: string) {
    setError(null);
    if (session.surface.getSnapshot().connectivity === 'offline') {
      setError('web.central.spaces.error.reconnect');
      return;
    }
    // An event from an obsolete Space window must not change the new
    // Account or selected Space. Use the same canonical context key as
    // the Home picker and the keyed Web workspace.
    const liveIdentity = session.identity.getSnapshot();
    const live = deriveAuthorizedSpaces(
      liveIdentity, session.spaces.getSnapshot(), session.selection.getSnapshot(),
    );
    if (!authorized.ready || !live.ready
      || meridianHomeContextKey(liveIdentity, live.activeSpace)
        !== meridianHomeContextKey(identity, authorized.activeSpace)) {
      setError('shell.home.spacePicker.error.contextChanged');
      return;
    }
    try {
      if (id === '') {
        if (!live.activeSpace) throw new Error('There is no active Space to clear');
        session.selection.clear();
      } else {
        const presented = authorized.visibleSpaces.find(space => space.id === id && space.state === 'active');
        const liveSpaces: typeof authorized.visibleSpaces = live.visibleSpaces;
        const current = liveSpaces.find(space => space.id === id && space.state === 'active');
        if (!presented || !current) throw new Error('Space is no longer authorized');
        session.selection.select(id);
      }
    } catch {
      setError('web.central.spaces.error.spaceUnavailable');
    }
  }
  return <Panel title={t('account.spaces.title')} className="meridian-account-spaces" actionControl={<Button variant="outline" disabled={offline || loading || refreshPending} onClick={() => { setError(null); setRefreshPending(true); void runWorkspaceActionWithDeadline(() => session.refresh()).catch(() => setError('web.central.spaces.error.refreshFailed')).finally(() => setRefreshPending(false)); }}>{loading || refreshPending ? t('web.central.spaces.consulting') : t('web.central.connection.refresh')}</Button>}>
    <p className="meridian-account-spaces-scope">{t('web.central.spaces.scope')}</p>
    {authorized.activeSpace && <section className="meridian-account-space-active" aria-label={t('web.central.spaces.activeAria')}><span className="meridian-space-symbol"><WalletCards aria-hidden="true"/></span><div><small>{t('meridian.text.0808')}</small><h3>{isolateDisplayText(authorized.activeSpace.name)}</h3><p>{t('web.central.spaces.activeDetail', { kind: kinds[authorized.activeSpace.kind as keyof typeof kinds] })}</p></div><Button variant="outline" onClick={() => selectSpace('')}>{t('web.central.spaces.clearSelection')}</Button></section>}
    {authorized.ready && authorized.visibleSpaces.length > 0 ? <>
      <div className="meridian-account-spaces-tools"><label role="search" aria-label={t('web.central.spaces.searchLabel')}>{t('web.central.spaces.searchLabel')}<input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder={t('meridian.text.0452')}/></label><span>{t('web.central.spaces.count', { visible: new Intl.NumberFormat(locale).format(visible.length), total: new Intl.NumberFormat(locale).format(authorized.visibleSpaces.length) })}</span></div>
      {visible.length ? <div className="meridian-account-space-grid">{visible.map(space => <article key={space.id} className="meridian-account-space-card" data-selected={authorized.activeSpace?.id === space.id}>
        <span className="meridian-space-symbol"><WalletCards aria-hidden="true"/></span><span className="meridian-space-kind">{kinds[space.kind as keyof typeof kinds]}</span>
        <h3>{searchHighlightSegments(isolateDisplayText(space.name), query, locale).map((segment, index) => segment.match ? <mark className="ordax-search-match" key={index}>{segment.text}</mark> : <span key={index}>{segment.text}</span>)}</h3><p>{space.state === 'archived' ? t('web.central.spaces.state.archivedDetail') : authorized.activeSpace?.id === space.id ? t('web.central.spaces.state.selectedDetail') : t('web.central.spaces.state.availableDetail')}</p>
        <dl><div><dt>{t('web.central.spaces.profileLinked')}</dt><dd>{space.profilePack ?? t('web.central.spaces.noProfile')}</dd></div></dl>
        <Button variant={authorized.activeSpace?.id === space.id ? 'outline' : 'default'} disabled={offline || !authorized.ready || space.state !== 'active' || authorized.activeSpace?.id === space.id} aria-pressed={authorized.activeSpace?.id === space.id} onClick={() => selectSpace(space.id)}>{space.state === 'archived' ? t('account.spaces.state.archived') : authorized.activeSpace?.id === space.id ? t('fileSearch.selected') : t('web.central.spaces.use')}</Button>
      </article>)}</div> : <div className="meridian-account-spaces-empty" role="status"><h3>{t('web.central.spaces.searchEmpty')}</h3><Button variant="outline" onClick={() => setQuery('')}>{t('webPages.clearSearch')}</Button></div>}
    </> : <div className="meridian-account-spaces-empty" role="status" data-integration={!authorized.ready && !loading && (offline || identity.state !== 'signed-out') ? 'pending' : undefined}><WalletCards aria-hidden="true"/><h3>{offline ? t('web.central.spaces.empty.offline') : loading ? t('web.central.spaces.empty.loading') : authorized.ready ? t('web.central.spaces.empty.ready') : identity.state === 'signed-out' ? t('web.central.spaces.empty.signIn') : identity.state === 'signed-in' ? t('web.central.spaces.empty.failed') : t('web.central.spaces.empty.pending')}</h3><p>{message}</p></div>}
    {error && <p className="service-state" role="alert">{t(error)}</p>}
    <p className="service-state" role="status">{authorized.activeSpace ? t('web.central.spaces.current', { name: isolateDisplayText(authorized.activeSpace.name) }) : authorized.ready ? t('web.central.spaces.choosePrompt') : t('web.central.spaces.noContext')}</p>
    <p className="service-state">{t('web.central.spaces.choiceNote')}</p>
  </Panel>;
}
