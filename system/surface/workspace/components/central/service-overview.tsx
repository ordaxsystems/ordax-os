import { Camera, Mic, Monitor, Folder, FileText, Layers3, Clock3, Users, ShieldCheck, ArrowRight, type LucideIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Panel } from './primitives';
import { IntegrationNote } from './integration-note';
import { useWebI18n } from './preferences-context';

const pages = {
  projects: { titleId: 'meridian.text.0756', subtitleId: 'web.spaces.service.projects.subtitle', icon: Folder, messageId: 'web.spaces.service.projects.message', features: [['web.spaces.service.projects.feature1.title', 'web.spaces.service.projects.feature1.body', Layers3], ['desktopShell.continuity', 'web.spaces.service.projects.feature2.body', Clock3], ['web.spaces.service.projects.feature3.title', 'web.spaces.service.projects.feature3.body', Users]] },
  files: { titleId: 'app.files.title', subtitleId: 'web.spaces.service.files.subtitle', icon: FileText, messageId: 'web.spaces.service.files.message', features: [['web.spaces.service.files.feature1.title', 'web.spaces.service.files.feature1.body', Folder], ['shell.home.preview.recent', 'web.spaces.service.files.feature2.body', Clock3], ['web.spaces.service.files.feature3.title', 'web.spaces.service.files.feature3.body', ShieldCheck]] },
  devices: { titleId: 'web.spaces.service.devices.title', subtitleId: 'web.spaces.service.devices.subtitle', icon: Monitor, messageId: 'web.spaces.service.devices.message', features: [['web.spaces.service.devices.feature1.title', 'web.spaces.service.devices.feature1.body', Camera], ['settings.section.audio', 'web.spaces.service.devices.feature2.body', Mic], ['web.spaces.service.devices.feature3.title', 'web.spaces.service.devices.feature3.body', Monitor]] },
  activity: { titleId: 'shell.nav.destination.activities', subtitleId: 'web.spaces.service.activity.subtitle', icon: Clock3, messageId: 'web.spaces.service.activity.message', features: [['meridian.text.0756', 'web.spaces.service.activity.feature1.body', Folder], ['app.files.title', 'web.spaces.service.activity.feature2.body', FileText], ['meridian.text.0424', 'web.spaces.service.activity.feature3.body', Layers3]] },
  continuity: { titleId: 'desktopShell.continuity', subtitleId: 'web.spaces.service.continuity.subtitle', icon: Layers3, messageId: 'web.spaces.service.continuity.message', features: [['web.spaces.service.continuity.feature1.title', 'web.spaces.service.continuity.feature1.body', Layers3], ['home.status.sync.label', 'web.spaces.service.continuity.feature2.body', Clock3], ['web.spaces.service.continuity.feature3.title', 'web.spaces.service.continuity.feature3.body', ShieldCheck]] },
} satisfies Record<string, {titleId:string;subtitleId:string;icon:LucideIcon;messageId:string;features:[string,string,LucideIcon][]}>;

// Presentation of existing plans only. These cards never grant or execute a capability.
export function ServiceOverview({area,onOpen}:{area:keyof typeof pages;onOpen:(title:string)=>void}) {
  const page=pages[area];
  const { t } = useWebI18n();
  return <Panel title={t(page.titleId)} className="meridian-service-page">
    <p className="meridian-service-intro">{t(page.subtitleId)}</p>
    <section className="meridian-service-state" aria-label={t('web.spaces.service.availabilityAria')}><span className="meridian-service-icon"><page.icon size="1.75rem" aria-hidden="true"/></span><div><span className="meridian-integration-status">{t('web.spaces.integration.pending')}</span><h3>{t('web.spaces.service.notConnectedHeading')}</h3><p>{t(page.messageId)}</p></div></section>
    <section aria-label={t('web.spaces.service.plannedAria')}><header className="meridian-service-heading"><h3>{t('web.spaces.service.plannedHeading')}</h3><span className="meridian-mock-badge">{t('web.spaces.service.plannedBadge')}</span></header><div className="meridian-capability-grid">{page.features.map(([titleId,descriptionId,Icon])=><article key={titleId}><Icon size="1.375rem" aria-hidden="true"/><h4>{t(titleId)}</h4><p>{t(descriptionId)}</p><small>{t('web.spaces.integration.pending')}</small></article>)}</div></section>
    <nav className="meridian-service-links" aria-label={t('web.spaces.service.continueAria')}><Button variant="outline" onClick={()=>onOpen('Espaços')}>{t('web.spaces.service.mySpaces')}<ArrowRight size="1rem" aria-hidden="true"/></Button><Button variant="ghost" onClick={()=>onOpen('Minha conta')}>{t('web.spaces.service.accountIdentity')}<ArrowRight size="1rem" aria-hidden="true"/></Button></nav>
    <IntegrationNote area={area}/>
  </Panel>;
}
