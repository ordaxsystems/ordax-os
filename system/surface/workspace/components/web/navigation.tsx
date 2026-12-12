import { Link } from '@tanstack/react-router';
import { Settings2, Unplug } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getWebApp, webNavigation, webWorkspaceEntries, type WebAppId, type WebView } from '@/lib/web/model';
import { AppIcon } from './primitives';
import { useWebI18n } from '../central/preferences-context';

type Props = {
  page: WebView;
  intelligence: boolean;
  active?: WebAppId;
  onOpen: (id: WebAppId) => void;
  onNavigate: (view: WebView) => void;
};

export function WorkspaceNavigation({ page, intelligence, active, onOpen, onNavigate }: Props) {
  const { t } = useWebI18n();
  return <div className="web-navigation-content">
    <nav aria-label={t('web.shell.navigation.aria')}>
      {webNavigation.map(item => {
        const selected = item.kind === 'page' ? page === item.id : item.kind === 'panel' ? intelligence : active === item.app;
        const className = `web-nav-link ${selected ? 'selected' : ''}`;
        const content = <><item.icon aria-hidden="true"/><span>{t(item.titleId)}</span></>;
        return item.kind === 'page'
          ? <Button asChild variant="ghost" key={item.id} className={className}>
              <Link to="." search={{ view: item.id }} title={t(item.titleId)} aria-current={selected ? 'page' : undefined} onClick={() => onNavigate(item.id)}>{content}</Link>
            </Button>
          : <Button variant="ghost" key={item.id} className={className} title={t(item.titleId)} aria-pressed={selected} onClick={() => { if (item.app) onOpen(item.app); }}>{content}</Button>;
      })}
    </nav>
    <div className="web-sidebar-favorites">
      <span>{t('shell.home.quickAccess')}</span>
      {webWorkspaceEntries.map(app => <Button key={app.id} variant="ghost" className="web-favorite" title={t('surface.launcher.open', { app: t(getWebApp(app.id).nameId) })} onClick={() => onOpen(app.id)}><AppIcon id={app.id} small/><span>{t(app.nameId)}</span></Button>)}
    </div>
    <div className="web-sidebar-bottom">
      <Button variant="ghost" className="web-favorite" title={t('web.shell.environmentSettings')} onClick={() => onOpen('settings')}><Settings2 aria-hidden="true"/><span>{t('app.settings.title')}</span></Button>
      <div className="web-sidebar-status"><Unplug aria-hidden="true"/><div><strong>{t('web.shell.navigation.prototype')}</strong><span>{t('web.shell.navigation.servicesNotConnected')}</span></div></div>
    </div>
  </div>;
}
