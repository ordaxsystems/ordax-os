import { useEffect, useState } from 'react';
import { ArrowUpRight, ArrowRight, ShieldCheck, Monitor, Folder, Clock3, Layers3, ShoppingBag } from 'lucide-react';
import { useWebAccount } from './account-context';
import { StoreCatalogSummary } from '../store/catalog-summary';
import { HomeSpacePicker } from './home-space-picker';
import { meridianHomeContextKey } from '../../../ui/meridian-home-context.mjs';
import { useWebPreferences } from './preferences-context';
import { resolveRegionalTimeZone } from '../../../../services/preferences/regional.mjs';
import { resolveHomeScene } from '../../../../services/surface/home-scene.mjs';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';

type Props = {theme:'light'|'dark'; onOpen:(title:string)=>void; onExample:(title:string)=>void};
const ecosystems = [{nameId:'webHome.ecosystem.spaces.name',name:'Spaces',noteId:'webHome.ecosystem.spaces.note',icon:Layers3,target:'Espaços'},{nameId:'shell.destination.devices',name:'Dispositivos',noteId:'webHome.ecosystem.devices.note',icon:Monitor,target:'Dispositivos'},{nameId:'webHome.ecosystem.discover.name',name:'Descobrir',noteId:'webHome.ecosystem.discover.note',icon:ShoppingBag,target:'Loja'}];
// A keyed island removes presentation-only drafts *before* the next identity
// or authorized Space is rendered. Network heartbeat alone does not reset it.
export function MeridianHome(props:Props) {
  const {identity,authorized}=useWebAccount();
  return <MeridianHomeContext
    key={meridianHomeContextKey(identity, authorized.activeSpace)}
    {...props}
  />;
}

function MeridianHomeContext({onOpen}:Props) {
  const {identity,displayName,authorized,sidebarAccount}=useWebAccount();
  const {snapshot:preferences,t,locale}=useWebPreferences();
  const timeZone=resolveRegionalTimeZone(preferences);
  const [tab,setTab]=useState<'day'|'work'|'ecosystem'>('day');
  const [now,setNow]=useState(()=>new Date());
  useEffect(()=>{let timer:number|null=null;const tick=()=>setNow(new Date());const schedule=()=>{timer=window.setTimeout(()=>{timer=null;if(document.visibilityState==='hidden')return;tick();schedule();},60000-(Date.now()%60000)+25);};const start=()=>{if(timer===null&&document.visibilityState!=='hidden'){tick();schedule();}};const stop=()=>{if(timer!==null){window.clearTimeout(timer);timer=null;}};const onVisibility=()=>{if(document.visibilityState==='hidden')stop();else start();};document.addEventListener('visibilitychange',onVisibility);start();return()=>{document.removeEventListener('visibilitychange',onVisibility);stop();};},[]);
  const scene=resolveHomeScene(now,timeZone);
  const greeting=t(scene.greetingId).replace(/\.$/,'');
  const date=new Intl.DateTimeFormat(locale,{timeZone,weekday:'long',day:'numeric',month:'long'}).format(now);
  return <div className="meridian-home">
    <div className="meridian-page">
      <section className="meridian-welcome"><div><p className="meridian-eyebrow"><time dateTime={now.toISOString()}>{date}</time><span>·</span><span className="meridian-eyebrow-literal">{authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):t('webHome.yourSpace')}</span></p><h1>{greeting}{identity.state==='signed-in'?', '+isolateDisplayText(displayName):''}.</h1><p>{t('shell.home.tagline')}</p></div><HomeSpacePicker onManage={()=>onOpen('Espaços')}/></section>
      <div className="meridian-session-strip" role="group" aria-label={t('webHome.session.aria')}><span><Monitor size="0.9375rem" aria-hidden="true"/>{t('webHome.session.web')}</span><button onClick={()=>onOpen('Minha conta')}><ShieldCheck size="0.9375rem" aria-hidden="true"/>{t('webHome.session.account',{status:sidebarAccount.status})}</button><button onClick={()=>onOpen('Loja')}><ShoppingBag size="0.9375rem" aria-hidden="true"/>{t('shell.home.session.store')}</button><button className="meridian-integration-status" onClick={()=>onOpen('Configurações')}>{t('webHome.session.pending')}</button></div>
      <nav className="meridian-tabs" aria-label={t('webHome.tabs.aria')}>{[{id:'day' as const,labelId:'webHome.tabs.day'},{id:'work' as const,labelId:'webHome.tabs.work'},{id:'ecosystem' as const,labelId:'webHome.tabs.ecosystem'}].map(item=><button key={item.id} aria-pressed={tab===item.id} onClick={()=>setTab(item.id)}>{t(item.labelId)}</button>)}</nav>
      {tab==='ecosystem'?<section className="meridian-ecosystem"><div><p className="meridian-eyebrow">{t('webHome.ecosystem.eyebrow')}</p><h2>{t('webHome.ecosystem.headingLine1')}<br/>{t('webHome.ecosystem.headingLine2')}</h2><p>{t('webHome.ecosystem.bodyLine1')}<br/>{t('webHome.ecosystem.bodyLine2')}</p></div><div>{ecosystems.map(item=><button key={item.name} onClick={()=>onOpen(item.target)}><item.icon size="1.6875rem" aria-hidden="true"/><span><strong>{item.nameId?t(item.nameId):item.name}</strong><small>{t(item.noteId)}</small></span><ArrowUpRight size="1.1875rem" aria-hidden="true"/></button>)}</div></section>:<div className="meridian-columns"><div>
        <section className="meridian-section">
          <header><h2>{tab==='work'?t('webHome.projects.workTitle'):t('webHome.projects.dayTitle')}</h2><button onClick={()=>onOpen('Projetos')}>{t('webHome.projects.open')}<ArrowUpRight size="0.9375rem" aria-hidden="true"/></button></header>
          <div className="meridian-activity" role="status"><Folder size="1.125rem" aria-hidden="true"/><p>{t('webHome.projects.empty')}<small>{t('webHome.projects.emptyDetail')}</small></p></div>
        </section>
        <section className="meridian-section">
          <header><h2>{t('webHome.files.title')}</h2><button onClick={()=>onOpen('Arquivos')}>{t('webHome.files.open')}<ArrowUpRight size="0.9375rem" aria-hidden="true"/></button></header>
          <div className="meridian-activity" role="status"><Folder size="1.125rem" aria-hidden="true"/><p>{t('webHome.files.empty')}<small>{t('webHome.files.emptyDetail')}</small></p></div>
        </section>
        <section className="meridian-section" aria-label={t('webHome.apps.aria')}>
          <header><h2>{t('webHome.apps.title')}</h2><button onClick={()=>onOpen('Loja')}>{t('webHome.apps.open')}<ArrowUpRight size="0.9375rem" aria-hidden="true"/></button></header>
          <StoreCatalogSummary limit={4}/>
        </section>
        <section className="meridian-section">
          <header><h2>{t('webHome.activity.title')}</h2><button onClick={()=>onOpen('Atividades')}>{t('webHome.activity.open')}<ArrowUpRight size="0.9375rem" aria-hidden="true"/></button></header>
          <div className="meridian-activity"><Clock3 size="1.125rem" aria-hidden="true"/><p>{t('webHome.activity.empty')}<small>{t('webHome.activity.emptyDetail')}</small></p></div>
        </section>
      </div><aside className="meridian-day" aria-label={t('webHome.day.aria')}>
        <section><header><h2>{t('webHome.horizon.title')}</h2></header><div className="meridian-activity" role="status"><Clock3 size="1.125rem" aria-hidden="true"/><p>{t('webHome.horizon.empty')}<small>{t('webHome.horizon.emptyDetail')}</small></p></div></section>
        <section><header><h2>{t('shell.destination.devices')}</h2></header><button className="meridian-phone" onClick={()=>onOpen('Dispositivos')}><Monitor size="3.625rem" aria-hidden="true"/><span><strong>{t('webHome.devices.cardTitle')}</strong><small>{t('webHome.devices.cardDetail')}</small></span></button></section>
      </aside></div>}
      <footer className="meridian-page-footer">OrdaX <span>{t('webHome.footer.note')}</span><button onClick={()=>onOpen('Loja')}>{t('webHome.footer.explore')}<ArrowRight size="0.9375rem" aria-hidden="true"/></button></footer>
    </div>
  </div>;
}
