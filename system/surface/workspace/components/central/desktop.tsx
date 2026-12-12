import { ServiceOverview } from './service-overview';
import { SpacesExperience } from './spaces-experience';
import { FavoriteShortcutsPanel } from './favorite-shortcuts';
import { WebNotificationCenter } from './notifications';
import { lazy, Suspense, useState, type Dispatch } from 'react';
import { LayoutGrid, ChevronRight, WalletCards } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AccountPanel, AppIcon, Panel } from './primitives';
import { favorites, shortcuts, type AppItem } from './config';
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

  const open = (title: string) => dispatch({ type: 'open', title });
  const desktopShortcuts = [
    { id: 'central', name: 'Central', icon: LayoutGrid, tone: 'lime' as const },
    ...shortcuts,
  ];
  return <main className="classic-desktop" aria-label="Área de trabalho OrdaX">
    <section className="desktop-shortcuts" aria-label="Atalhos da área de trabalho" onKeyDown={event => moveDesktopShortcutFocus(event.nativeEvent, event.currentTarget, '[data-desktop-app]')}>
      {desktopShortcuts.map(item => <Button variant="ghost" className="desktop-shortcut" data-desktop-app={item.id} title={item.name} key={item.id} onClick={() => item.id === 'central' ? onCentral() : open(item.name)}>
        <DesktopShortcutIcon item={item}/><span>{item.name}</span>
      </Button>)}
    </section>
  </main>;
}
export function DesktopContent({ title, initialPrompt, open }: PresentationProps & { initialPrompt?: { text: string; scopeKey?: string }; title: string; open: (title: string) => void }) {
  if (title === 'Aura') return <Suspense fallback={<p className="service-state" role="status">Carregando Aura…</p>}><AuraContent initialPrompt={initialPrompt}/></Suspense>;
  if (title === 'Loja') return <Suspense fallback={<p className="service-state" role="status">Carregando Loja…</p>}><Store/></Suspense>;
  if (title === 'Minha conta') return <AccountPanel onOpen={open}/>;
  if (title === 'Projetos' || title === 'Arquivos') return <ServiceOverview area={title === 'Projetos' ? 'projects' : 'files'} onOpen={open}/>;
  if (title === 'Aplicativos') return <FavoriteShortcutsPanel onOpen={open} showHelp className="meridian-service-page meridian-apps-page"/>;
  if (title === 'Notificações') return <WebNotificationCenter/>;
  if (title === 'Atividades') return <ServiceOverview area="activity" onOpen={open}/>;
  if (title === 'Dispositivos') return <ServiceOverview area="devices" onOpen={open}/>;
  if (title === 'Continuidade') return <ServiceOverview area="continuity" onOpen={open}/>;
  if (title === 'Espaços') return <SpacesExperience onOpen={open}><SpacesPanel/></SpacesExperience>;
  if (title === 'Configurações') return <Suspense fallback={<p className="service-state" role="status">Carregando Ajustes…</p>}><SettingsExperience onOpen={open}/></Suspense>;
  return <div className="desktop-empty"><AppIcon icon={favorites.find(a => a.name === title)?.icon ?? LayoutGrid} tone={favorites.find(a => a.name === title)?.tone ?? 'green'}/><h2>{title}</h2><p>Este aplicativo ainda não está conectado.</p></div>;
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
  const { session, identity, catalog, selection, authorized, offline } = useWebAccount();
  const [error, setError] = useState<string | null>(null);
  const [refreshPending, setRefreshPending] = useState(false);
  const [query, setQuery] = useState('');
  const loading = catalog.state === 'loading';
  const kinds = { personal: 'Pessoal', work: 'Trabalho', professional: 'Profissional' };
  const visible = authorized.ready ? authorized.visibleSpaces.filter(space => matchesSearchQuery(space.name, query)) : [];
  const message = offline ? 'Sem conexão. Seus Spaces serão consultados quando a conexão voltar.' : loading ? 'Carregando seus Spaces…'
    : identity.state !== 'signed-in' ? identity.state === 'signed-out' ? 'Entre na conta para consultar seus Spaces.' : 'O serviço de conta não está disponível neste ambiente.'
    : catalog.state === 'error' ? 'Não foi possível consultar seus Spaces. Tente atualizar a conexão.'
    : authorized.ready ? 'Nenhum Space está disponível para esta conta.' : 'A consulta de Spaces não está disponível.';
  function selectSpace(id: string) {
    setError(null);
    if (session.surface.getSnapshot().connectivity === 'offline') {
      setError('Reconecte antes de escolher um Space.');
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
      setError('O contexto da conta mudou. Atualize seus Spaces para continuar.');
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
      setError('Este Space não está disponível. Atualize a conexão e escolha novamente.');
    }
  }
  return <Panel title="Seus Spaces" className="meridian-account-spaces" actionControl={<Button variant="outline" disabled={offline || loading || refreshPending} onClick={() => { setError(null); setRefreshPending(true); void runWorkspaceActionWithDeadline(() => session.refresh()).catch(() => setError('Não foi possível atualizar a conexão. Tente novamente.')).finally(() => setRefreshPending(false)); }}>{loading || refreshPending ? 'Consultando…' : 'Atualizar conexão'}</Button>}>
    <p className="meridian-account-spaces-scope">Spaces autorizados pela sua conta. A seleção atual vale apenas enquanto esta página estiver aberta; após recarregar, escolha o Space novamente.</p>
    {authorized.activeSpace && <section className="meridian-account-space-active" aria-label="Espaço em uso"><span className="meridian-space-symbol"><WalletCards aria-hidden="true"/></span><div><small>ESPAÇO EM USO</small><h3>{isolateDisplayText(authorized.activeSpace.name)}</h3><p>{kinds[authorized.activeSpace.kind as keyof typeof kinds]} · Contexto selecionado nesta sessão</p></div><Button variant="outline" onClick={() => selectSpace('')}>Limpar seleção</Button></section>}
    {authorized.ready && authorized.visibleSpaces.length > 0 ? <>
      <div className="meridian-account-spaces-tools"><label role="search" aria-label="Buscar nos meus espaços">Buscar nos meus espaços<input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Nome do espaço"/></label><span>{visible.length} de {authorized.visibleSpaces.length} espaços</span></div>
      {visible.length ? <div className="meridian-account-space-grid">{visible.map(space => <article key={space.id} className="meridian-account-space-card" data-selected={authorized.activeSpace?.id === space.id}>
        <span className="meridian-space-symbol"><WalletCards aria-hidden="true"/></span><span className="meridian-space-kind">{kinds[space.kind as keyof typeof kinds]}</span>
        <h3>{searchHighlightSegments(isolateDisplayText(space.name), query).map((segment, index) => segment.match ? <mark className="ordax-search-match" key={index}>{segment.text}</mark> : <span key={index}>{segment.text}</span>)}</h3><p>{space.state === 'archived' ? 'Espaço arquivado' : authorized.activeSpace?.id === space.id ? 'Selecionado nesta sessão' : 'Disponível na sua conta'}</p>
        <dl><div><dt>Perfil vinculado</dt><dd>{space.profilePack ?? 'Nenhum perfil vinculado'}</dd></div></dl>
        <Button variant={authorized.activeSpace?.id === space.id ? 'outline' : 'default'} disabled={offline || !authorized.ready || space.state !== 'active' || authorized.activeSpace?.id === space.id} aria-pressed={authorized.activeSpace?.id === space.id} onClick={() => selectSpace(space.id)}>{space.state === 'archived' ? 'Arquivado' : authorized.activeSpace?.id === space.id ? 'Selecionado' : 'Usar este espaço'}</Button>
      </article>)}</div> : <div className="meridian-account-spaces-empty" role="status"><h3>Nenhum espaço corresponde à busca.</h3><Button variant="outline" onClick={() => setQuery('')}>Limpar busca</Button></div>}
    </> : <div className="meridian-account-spaces-empty" role="status" data-integration={!authorized.ready && !loading && (offline || identity.state !== 'signed-out') ? 'pending' : undefined}><WalletCards aria-hidden="true"/><h3>{offline ? 'Sem conexão com a conta' : loading ? 'Consultando sua conta' : authorized.ready ? 'Seus espaços aparecerão aqui' : identity.state === 'signed-out' ? 'Entre para ver seus espaços' : identity.state === 'signed-in' ? 'Não foi possível carregar seus espaços' : 'Conexão com a conta pendente'}</h3><p>{message}</p></div>}
    {error && <p className="service-state" role="alert">{error}</p>}
    <p className="service-state" role="status">{authorized.activeSpace ? 'Space atual: ' + isolateDisplayText(authorized.activeSpace.name) : authorized.ready ? 'Escolha um Space para definir o contexto desta sessão.' : 'Nenhum contexto de Space está disponível.'}</p>
    <p className="service-state">A escolha vale nesta sessão e não concede acesso a arquivos, dispositivos ou IA.</p>
  </Panel>;
}
