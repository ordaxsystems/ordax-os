import { ArrowUpRight, FolderKanban, Layers3, Monitor, ShieldCheck, Bell, ChevronDown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AppTile, PanelHeading } from './primitives';
import { IntelligenceSurface } from '@/components/intelligence/surface';
import { getWebApp, webWorkspaceEntries, type WebAppId } from '@/lib/web/model';
import { useWebI18n } from '../central/preferences-context';

export function WorkspaceHome({ onOpen, onLauncher }: { onOpen: (id: WebAppId) => void; onLauncher: () => void }) {
  const { t } = useWebI18n();
  return <div className="web-home">
    <header className="web-welcome">
      <div>
        <span className="web-overline">{t('web.shell.home.overline')}</span>
        <h1>{t('web.shell.home.welcome')}</h1>
        <p>{t('web.shell.home.welcomeDetail')}</p>
      </div>
      <Button variant="outline" className="web-home-space" onClick={() => onOpen('spaces')}>
        <Layers3 aria-hidden="true"/><span>{t('web.shell.home.noActiveSpace')}</span><ChevronDown aria-hidden="true"/>
      </Button>
    </header>

    <div className="web-home-overview">
      <section className="web-home-ai" aria-label={t('web.shell.home.intelligenceAria')}>
        <IntelligenceSurface presentation="compact" onExpand={() => onOpen('assistant')}/>
      </section>
      <section className="web-home-environment" aria-label={t('web.shell.app.settings.subtitle')}>
        <h2>{t('web.shell.app.settings.subtitle')}</h2>
        <p>{t('web.shell.home.environmentDetail')}</p>
        <div className="web-environment-actions">
          <Button variant="ghost" onClick={() => onOpen('spaces')}>
            <Layers3 aria-hidden="true"/><strong>{t('webHome.ecosystem.spaces.name')}</strong><small>{t('web.shell.notConnected')}</small>
          </Button>
          <Button variant="ghost" onClick={() => onOpen('settings')}>
            <Monitor aria-hidden="true"/><strong>{t('account.card.appearance')}</strong><small>{t('web.shell.home.thisSession')}</small>
          </Button>
          <Button variant="ghost" asChild>
            <a href="/conta/" target="_blank" rel="noopener noreferrer"><ShieldCheck aria-hidden="true"/><strong>{t('shell.nav.destination.account')}</strong><small>{t('web.shell.home.manageProfile')}</small><span className="sr-only">{t('web.shell.home.opensNewTab')}</span></a>
          </Button>
        </div>
        <Button variant="ghost" className="web-environment-settings" onClick={() => onOpen('settings')}>
          {t('web.shell.environmentSettings')} <ArrowUpRight aria-hidden="true"/>
        </Button>
      </section>
    </div>

    <section className="web-featured" aria-label={t('webLauncher.title')}>
      <PanelHeading title={t('webLauncher.title')} onOpen={onLauncher}/>
      <div className="web-featured-apps">
        {webWorkspaceEntries.map(app => <AppTile key={app.id} id={app.id} onOpen={onOpen}/>)}
      </div>
    </section>

    <div className="web-home-continuity">
      <section className="web-recent" aria-label={t('web.shell.home.recentProjectsAria')}>
        <PanelHeading title={t('home.continuation.title')} onOpen={() => onOpen('projects')}/>
        <div className="web-recent-empty">
          <FolderKanban aria-hidden="true"/>
          <div><h3>{t('web.shell.home.nextProject')}</h3><p>{t(getWebApp('projects').serviceId)}</p></div>
          <Button variant="ghost" size="icon" title={t('webHome.projects.open')} aria-label={t('webHome.projects.open')} onClick={() => onOpen('projects')}><ArrowUpRight aria-hidden="true"/></Button>
        </div>
      </section>
      <section className="web-home-activity" aria-label={t('web.shell.home.activityAria')}>
        <PanelHeading title={t('webHome.activity.open')} onOpen={() => onOpen('activity')}/>
        <div className="web-activity-empty"><Bell aria-hidden="true"/><p>{t(getWebApp('activity').serviceId)}</p></div>
      </section>
    </div>
  </div>;
}
