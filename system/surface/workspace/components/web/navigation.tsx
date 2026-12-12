import { Link } from '@tanstack/react-router';
import { Settings2, Unplug } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getWebApp, webNavigation, webWorkspaceEntries, type WebAppId, type WebView } from '@/lib/web/model';
import { AppIcon } from './primitives';

type Props = {
  page: WebView;
  intelligence: boolean;
  active?: WebAppId;
  onOpen: (id: WebAppId) => void;
  onNavigate: (view: WebView) => void;
};

export function WorkspaceNavigation({ page, intelligence, active, onOpen, onNavigate }: Props) {
  return <div className="web-navigation-content">
    <nav aria-label="Navegação OrdaX Web">
      {webNavigation.map(item => {
        const selected = item.kind === 'page' ? page === item.id : item.kind === 'panel' ? intelligence : active === item.app;
        const className = `web-nav-link ${selected ? 'selected' : ''}`;
        const content = <><item.icon aria-hidden="true"/><span>{item.title}</span></>;
        return item.kind === 'page'
          ? <Button asChild variant="ghost" key={item.id} className={className}>
              <Link to="." search={{ view: item.id }} title={item.title} aria-current={selected ? 'page' : undefined} onClick={() => onNavigate(item.id)}>{content}</Link>
            </Button>
          : <Button variant="ghost" key={item.id} className={className} title={item.title} aria-pressed={selected} onClick={() => { if (item.app) onOpen(item.app); }}>{content}</Button>;
      })}
    </nav>
    <div className="web-sidebar-favorites">
      <span>Acesso rápido</span>
      {webWorkspaceEntries.map(app => <Button key={app.id} variant="ghost" className="web-favorite" title={`Abrir ${getWebApp(app.id).name}`} onClick={() => onOpen(app.id)}><AppIcon id={app.id} small/><span>{app.name}</span></Button>)}
    </div>
    <div className="web-sidebar-bottom">
      <Button variant="ghost" className="web-favorite" title="Ajustes do ambiente" onClick={() => onOpen('settings')}><Settings2 aria-hidden="true"/><span>Ajustes</span></Button>
      <div className="web-sidebar-status"><Unplug aria-hidden="true"/><div><strong>Protótipo visual</strong><span>Serviços não conectados</span></div></div>
    </div>
  </div>;
}
