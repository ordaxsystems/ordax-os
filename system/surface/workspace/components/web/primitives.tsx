import type { ReactNode } from 'react';
import { Unplug, ArrowUpRight } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getWebApp, type WebAppId } from '@/lib/web/model';
import { searchHighlightSegments } from '../../../ui/search-highlight.mjs';
import { useWebI18n } from '../central/preferences-context';

export function AppIcon({ id, small = false }: { id: WebAppId; small?: boolean }) {
  const app = getWebApp(id);
  return <span className={`web-app-icon web-tone-${app.tone} ${small ? 'web-app-icon-small' : ''}`}><app.icon aria-hidden="true" /></span>;
}
export function ServiceEmpty({ title, description, icon, children }: { title: string; description: string; icon?: ReactNode; children?: ReactNode }) {
  const { t } = useWebI18n();
  return <div className="web-service-empty"><span className="web-empty-symbol">{icon ?? <Unplug  aria-hidden="true"/>}</span><h3>{title}</h3><p>{description}</p>{children}<span className="web-status"><Unplug  aria-hidden="true"/>{t('web.shell.serviceNotConnected')}</span></div>;
}
export function SearchHighlight({ text, query }: { text: string; query?: string }) {
  return <>{searchHighlightSegments(text, query ?? '').map((segment, index) => segment.match
    ? <mark className="ordax-search-match" key={index}>{segment.text}</mark>
    : <span key={index}>{segment.text}</span>)}</>;
}
export function AppTile({ id, onOpen, query }: { id: WebAppId; onOpen: (id: WebAppId) => void; query?: string }) {
  const { t } = useWebI18n();
  const app = getWebApp(id);
  return <Button variant="ghost" className="web-app-tile" onClick={() => onOpen(id)} title={t('surface.launcher.open', { app: t(app.nameId) })}><AppIcon id={id} /><strong><SearchHighlight text={t(app.nameId)} query={query}/></strong><small><SearchHighlight text={t(app.subtitleId)} query={query}/></small></Button>;
}
export function PanelHeading({ title, onOpen }: { title: string; onOpen?: () => void }) {
  const { t } = useWebI18n();
  return <div className="web-panel-heading"><h2>{title}</h2>{onOpen && <Button variant="ghost" size="sm" onClick={onOpen}>{t('home.apps.openAll')} <ArrowUpRight  aria-hidden="true"/></Button>}</div>;
}