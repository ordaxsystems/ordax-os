import { useRef, useState } from 'react';
import { Search, LayoutGrid, Unplug, X } from 'lucide-react';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { webWorkspaceEntries, type WebAppId } from '@/lib/web/model';
import { AppTile } from './primitives';
import { StoreCatalogSummary } from '../store/catalog-summary';
import { useWebI18n } from '../central/preferences-context';

// A launcher must never imply that a preview or documented target is installed.
// The Web entries are browser-local tools and the official Store view; the Store
// itself still validates authority and catalog readiness via its existing port.
export function Launcher({ open, onOpenChange, onLaunch }: { open: boolean; onOpenChange: (value: boolean) => void; onLaunch: (id: WebAppId) => void }) {
  const { t, locale } = useWebI18n();
  const [query, setQuery] = useState('');
  const title = useRef<HTMLHeadingElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const normalized = query.trim().toLocaleLowerCase(locale);
  const visible = webWorkspaceEntries.filter(app => `${t(app.nameId)} ${t(app.subtitleId)}`.toLocaleLowerCase(locale).includes(normalized));
  return <Dialog open={open} onOpenChange={value => { onOpenChange(value); if (!value) setQuery(''); }}>
    <DialogContent className="web-launcher" onOpenAutoFocus={event => { if (window.matchMedia('(pointer: coarse)').matches) { event.preventDefault(); title.current?.focus(); } }}>
      <DialogTitle ref={title} tabIndex={-1}><LayoutGrid aria-hidden="true"/>{t('webLauncher.title')}</DialogTitle>
      <DialogDescription>{t('webLauncher.description')}</DialogDescription>
      <label className="web-launcher-search" role="search" aria-label={t('webLauncher.searchAria')}><Search aria-hidden="true"/><input ref={searchInput} aria-label={t('webLauncher.searchAria')} placeholder={t('webLauncher.searchPlaceholder')} value={query} onChange={e => setQuery(e.target.value)}/>{query && <Button variant="ghost" size="icon" aria-label={t('webLauncher.clearSearch')} onClick={() => { setQuery(''); searchInput.current?.focus(); }}><X aria-hidden="true"/></Button>}</label>
      <div className="web-launcher-grid" role="group" aria-label={t('webLauncher.resultsAria')}>{visible.map(app => <AppTile id={app.id} key={app.id} query={query} onOpen={id => { onLaunch(id); onOpenChange(false); setQuery(''); }}/>)}</div>
      {visible.length === 0 && <p className="web-no-results" role="status">{t('webLauncher.noResults')}</p>}
      {!query.trim() && <section aria-label={t('webHome.apps.aria')}><h3>{t('webLauncher.catalogHeading')}</h3><StoreCatalogSummary limit={8}/></section>}
      <div className="web-launcher-footer"><Unplug aria-hidden="true"/>{t('webLauncher.footer')}</div>
    </DialogContent>
  </Dialog>;
}
