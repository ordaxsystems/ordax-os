import { useState } from 'react';
import { Search } from 'lucide-react';
import { webWorkspaceEntries, type WebAppId, type WebView } from '@/lib/web/model';
import { AppContent, type Appearance } from './app-content';
import { AppTile } from './primitives';
import { WorkspaceHome } from './home';
import { StoreCatalogSummary } from '../store/catalog-summary';
import { IntelligenceSurface } from '@/components/intelligence/surface';
import { useWebI18n } from '../central/preferences-context';
export function WorkspacePages({ page, onOpen, onLauncher, appearance, onAppearance }: { page: WebView; onOpen: (id: WebAppId) => void; onLauncher: () => void; appearance: Appearance; onAppearance: (value: Appearance) => void }) {
  const { t, locale } = useWebI18n();
  const [query, setQuery] = useState('');
  const normalizedQuery = query.trim().toLocaleLowerCase(locale);
  const visibleApps = webWorkspaceEntries.filter(app => `${t(app.nameId)} ${t(app.subtitleId)}`.toLocaleLowerCase(locale).includes(normalizedQuery));
  return <div className="web-pages">{(['home', 'assistant', 'projects', 'spaces', 'apps', 'store'] as const).map(id => <section key={id} hidden={page !== id} className={`web-page web-page-${id}`} aria-label={t('webPages.pageAria', { name: id === 'assistant' ? t('webPages.name.assistant') : id === 'home' ? t('shell.destination.home') : id === 'projects' ? t('shell.nav.destination.projects') : id === 'spaces' ? t('webHome.ecosystem.spaces.name') : id === 'apps' ? t('shell.destination.apps') : t('app.store.title') })}>
    {id === 'home' ? <WorkspaceHome onOpen={onOpen} onLauncher={onLauncher}/> : id === 'assistant' ? <IntelligenceSurface presentation="page" onOpenStudio={() => onOpen('studio')}/> : id === 'store' ? <AppContent id={id} onOpen={onOpen} appearance={appearance} onAppearance={onAppearance}/> : <><header className="web-page-heading"><div><span>{t('web.shell.workspaceEyebrow')} / {(id === 'projects' ? t('shell.nav.destination.projects') : id === 'apps' ? t('shell.destination.apps') : t('webHome.ecosystem.spaces.name')).toLocaleUpperCase(locale)}</span><h1>{id === 'projects' ? t('shell.nav.destination.projects') : id === 'spaces' ? t('webHome.ecosystem.spaces.name') : id === 'apps' ? t('webLauncher.title') : t('app.store.title')}</h1></div><small>{id === 'apps' ? t('webPages.note.apps') : t('webPages.note.official')}</small></header>{id === 'apps' ? <><label className="web-inline-search" role="search" aria-label={t('webPages.searchAria')}><Search aria-hidden="true"/><input aria-label={t('webPages.searchAria')} placeholder={t('webPages.searchPlaceholder')} value={query} onChange={e => setQuery(e.target.value)}/></label><div className="web-page-apps">{visibleApps.map(app => <AppTile key={app.id} id={app.id} query={query} onOpen={onOpen}/>)}</div>{visibleApps.length === 0 && <p className="web-no-results" role="status">{t('webPages.noResults')}{' '}<button type="button" onClick={() => setQuery('')}>{t('webPages.clearSearch')}</button></p>}{!query.trim() && <section aria-label={t('webHome.apps.aria')}><h2>{t('webLauncher.catalogHeading')}</h2><StoreCatalogSummary limit={12}/></section>}</> : <AppContent id={id} onOpen={onOpen} appearance={appearance} onAppearance={onAppearance}/>}</>}
  </section>)}</div>;
}
