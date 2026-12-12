import { createElement, useEffect, useLayoutEffect, useRef, useState, type Dispatch, type ReactNode } from 'react';
import { Bell, Search, LayoutGrid, Monitor, MoreHorizontal, ChevronDown, ChevronRight, Sparkles, WalletCards, Settings, Clock3, ShieldCheck, PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { SIDEBAR_LAYOUT, sidebarBrandMarkup, mountNativeSidebarFit, sidebarIsExpanded } from '../../../ui/sidebar-layout.mjs';
import { sidebarProfileButtonMarkup } from '../../../ui/sidebar-account.mjs';
import { mountSidebarHints } from '../../../ui/sidebar-hints.mjs';
import { presentationDestination } from '../../presentation.mjs';
import { favorites, navigation, getWindowIcon, getWindowTitle, matchesNavigationQuery, displayCentralName, displayCentralCaption } from './config';
import { AppIcon } from './primitives';
import { useWebAccount } from './account-context';
import { useWebPreferences, useWebI18n } from './preferences-context';
import { HOME_SHORTCUTS_PREFERENCE_ID, readFavoriteShortcutIds } from '../../../../services/preferences/home-shortcuts.mjs';
import { moveDockFocus, orderDockWindows, scrollDockFromWheel } from '../../../../services/surface/dock-navigation.mjs';
import { bestSearchMatchIndex } from '../../../../services/surface/search-ranking.mjs';
import { shouldSubmitTextInputOnEnter } from '../../../ui/keyboard-submit.mjs';
import type { DesktopAction, DesktopState } from './desktop-state';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';

type Props = {onSidebarChange:(mode:'collapsed'|'expanded')=>void;state:DesktopState;dispatch:Dispatch<DesktopAction>;view:'central'|'desktop';onToggleView:()=>void;onCentral:()=>void};
// Canonical window titles are identity; only their presentation localizes.
const WINDOW_LABEL_IDS:Record<string,string>={'Início':'shell.destination.home','Espaços':'shell.destination.spaces','Aplicativos':'shell.destination.apps','Dispositivos':'shell.destination.devices','Loja':'app.store.title','Projetos':'shell.nav.destination.projects','Arquivos':'app.files.title','Internet':'shell.nav.destination.internet','Configurações':'app.settings.title','Ajustes':'app.settings.title','Atividades':'shell.nav.destination.activities','Continuidade':'desktopShell.continuity','Minha conta':'shell.nav.destination.account','Notificações':'sidebar.notifications'};
export function WorkspaceNavigation({state,dispatch,view,onToggleView,onCentral,onSidebarChange}:Props) {
  const destination=presentationDestination(view);
  const DestinationIcon=destination.target==='desktop'?Monitor:LayoutGrid;
  const {snapshot}=useWebPreferences();
  const {t,locale}=useWebI18n();
  const {authorized,offline,sidebarAccount}=useWebAccount(id=>t(id));
  const pinnedIds=new Set(readFavoriteShortcutIds(snapshot[HOME_SHORTCUTS_PREFERENCE_ID]));
  const pinned=favorites.filter(item=>pinnedIds.has(item.id));
  const [startOpen,setStartOpen]=useState(false);
  const [search,setSearch]=useState('');
  const [expanded,setExpanded]=useState(false);
  const collapseLabel=t(expanded?'shell.sidebar.collapse':'shell.sidebar.expand');
  const [menuContainer,setMenuContainer]=useState<HTMLElement|null>(null);
  const sidebar=useRef<HTMLDivElement>(null);
  const nav=useRef<HTMLElement>(null);
  const hintHost=useRef<HTMLDivElement>(null);
  const menuTrigger=useRef<HTMLElement|null>(null);
  const menuNavigated=useRef(false);
  const dock=useRef<HTMLDivElement>(null);
  const [edges,setEdges]=useState({start:false,end:false});
  function openMenu(trigger?:HTMLElement) {menuTrigger.current=trigger??document.activeElement as HTMLElement;menuNavigated.current=false;setSearch('');setStartOpen(true);}
  useLayoutEffect(()=>{setMenuContainer(sidebar.current?.closest<HTMLElement>('.window-workspace')??null);},[]);
  useEffect(()=>{
    function key(event:globalThis.KeyboardEvent){if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'&&!document.querySelector('dialog[open],[role="dialog"][data-state="open"]')&&!document.activeElement?.shadowRoot?.querySelector('dialog[open]')){event.preventDefault();openMenu();}}
    document.addEventListener('keydown',key);return()=>document.removeEventListener('keydown',key);
  },[]);
  useEffect(()=>{if(!hintHost.current||!sidebar.current)return;const hints=mountSidebarHints(hintHost.current,sidebar.current);return()=>hints.destroy();},[]);
  useLayoutEffect(()=>{
    const host=nav.current,rail=sidebar.current;if(!host||!rail)return;
    const measure=()=>setExpanded(sidebarIsExpanded(rail));
    measure();
    // Native and Web share the measured overflow and keyboard-focus behavior.
    const fit=mountNativeSidebarFit(host,measure);
    const observer=new ResizeObserver(measure);
    observer.observe(rail);
    return()=>{observer.disconnect();fit.destroy();};
  },[]);
  useLayoutEffect(()=>{
    const host=dock.current;if(!host)return;
    const measure=()=>{const value={start:host.scrollLeft>2,end:host.scrollLeft+host.clientWidth<host.scrollWidth-2};setEdges(previous=>previous.start===value.start&&previous.end===value.end?previous:value);};
    const onWheel=(event:WheelEvent)=>scrollDockFromWheel(event,host);
    measure();host.addEventListener('scroll',measure,{passive:true});host.addEventListener('wheel',onWheel,{passive:false});const observer=new ResizeObserver(measure);observer.observe(host);return()=>{host.removeEventListener('scroll',measure);host.removeEventListener('wheel',onWheel);observer.disconnect();};
  },[state.windows]);
  const activeWindow=state.windows.find(window=>window.title===state.active&&!window.minimized);
  const active=activeWindow ? getWindowTitle(activeWindow.title) : undefined;
  const railDestinations=navigation.filter(item=>item.rail&&item.name!=='Início');
  // Favorite destinations the rail/home already open (Editor 3D, Terminal)
  // belong in the command menu too, deduped against the navigation names.
  // Search matches both the canonical pt-BR identity and the localized
  // display name/caption, so either language finds the destination.
  const menuDisplay=(item:{name:string;target?:string;caption?:string;captionId?:string})=>displayCentralName(t,item.target??item.name)+' '+displayCentralName(t,item.name)+' '+displayCentralCaption(t,item);
  const menuItems=[...navigation,...favorites.filter(item=>!navigation.some(entry=>entry.name===item.name)),{name:'Atividades',icon:Clock3},{name:'Continuidade',icon:Clock3},{name:'Minha conta',icon:ShieldCheck},{name:'Notificações',icon:Bell}].filter(item=>item.name!=='Início'&&matchesNavigationQuery(item,search,locale,menuDisplay(item)));
  const homeMatch=matchesNavigationQuery({name:'Central Início'},search,locale,t('shell.presentation.centralTitle')+' '+displayCentralName(t,'Início'));
  const dockItems=[...pinned.map(item=>({...item,pinned:true})),...orderDockWindows(state.windows.filter(window=>!pinned.some(item=>getWindowTitle(item.name)===getWindowTitle(window.title))),(window:{dockOrdinal?:number})=>window.dockOrdinal).map(window=>({id:window.title,name:window.title,icon:getWindowIcon(window.title),tone:'green' as const,pinned:false}))];
  function open(title:string){menuNavigated.current=startOpen;setStartOpen(false);dispatch({type:'open',title:getWindowTitle(title)});}
  function home(){menuNavigated.current=startOpen;setStartOpen(false);dispatch({type:'show-desktop'});onCentral();}
  // Enter opens the best-ranked visible result (exact/prefix label before an
  // incidental substring or caption-only match), like the Native menu;
  // arrows move between the search field and the result list.
  function menuKeyDown(event:React.KeyboardEvent<HTMLElement>) {
    const list=event.currentTarget.closest('.desktop-start-menu')?.querySelector('.desktop-menu-apps');
    const items=list?Array.from(list.querySelectorAll<HTMLElement>('.desktop-menu-item')):[];
    const input=event.currentTarget.closest('.desktop-start-menu')?.querySelector<HTMLInputElement>('.desktop-menu-search input');
    if (event.target===input && shouldSubmitTextInputOnEnter(event)) {
      const candidates=[...(homeMatch?[{name:'Central',label:'Central',caption:t('shell.destination.home')}]:[]),...menuItems.map(item=>({...item,label:displayCentralName(t,item.name)}))];
      if (!candidates.length) return;
      event.preventDefault();
      const best=bestSearchMatchIndex(candidates.map(item=>({label:displayCentralName(t,item.name),haystack:item.name+' '+((item as {target?:string}).target??'')+' '+((item as {caption?:string}).caption??'')+' '+menuDisplay(item)})),search,locale);
      const chosen=candidates[best<0?0:best];
      if (homeMatch && best<=0) home(); else open((chosen as {target?:string}).target??chosen.name);
      return;
    }
    if (event.key!=='ArrowDown'&&event.key!=='ArrowUp') return;
    if (!items.length) return;
    event.preventDefault();
    const index=items.indexOf(document.activeElement as HTMLElement);
    if (event.target===input) { (event.key==='ArrowDown'?items[0]:items[items.length-1]).focus({preventScroll:true}); return; }
    if (index<0) return;
    const next=event.key==='ArrowDown'?items[index+1]:items[index-1];
    if (next) next.focus({preventScroll:true}); else input?.focus({preventScroll:true});
  }
  const renderRailItem=(item:(typeof railDestinations)[number], index:number)=>(
    <div className="meridian-nav-destination" key={item.name}>
      {item.group==='ecossistema'&&index===0&&<p className="meridian-nav-label">{t('desktopShell.groupEcosystem')}</p>}
      <Button variant="ghost" className="os-nav-item" aria-label={displayCentralName(t,item.name)} title={displayCentralName(t,item.name)} aria-current={(item.target??item.name)===active?(view==='central'?'page':'true'):undefined} data-active={(item.target??item.name)===active} onClick={()=>open(item.target??item.name)}>
        <item.icon aria-hidden="true"/><span>{displayCentralName(t,item.name)}</span>
      </Button>
    </div>
  );
  const items=(<>
    <div className="meridian-native-nav-group" data-nav-group="principal">
      {railDestinations.filter(item=>item.group!=='ecossistema').map(renderRailItem)}
    </div>
    <div className="meridian-native-nav-group" data-nav-group="ecossistema">
      {railDestinations.filter(item=>item.group==='ecossistema').map(renderRailItem)}
    </div>
    <Button variant="ghost" className="os-nav-item meridian-nav-more" data-nav-menu-more hidden aria-label={t('shell.sidebar.more')} title={t('shell.sidebar.more')} onClick={event=>openMenu(event.currentTarget)}>
      <MoreHorizontal aria-hidden="true"/><span>{t('shell.sidebar.more')}</span>
    </Button>
  </>);
  const slots:Record<string,ReactNode>={
    brand:<button type="button" className="meridian-brand-home" aria-label={t('web.central.nav.brandAria')} onClick={home} dangerouslySetInnerHTML={{__html:sidebarBrandMarkup()}}/>,
    home:<><button className="meridian-rail-space" aria-label={t('shell.nav.spaceSwitchCurrent',{space:authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):t('shell.nav.spaceNone')})} title={t('shell.nav.spaceSwitchTitle',{space:authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):t('web.central.nav.chooseContextLower')})} onClick={()=>open('Espaços')}><span><WalletCards size="1.25rem" aria-hidden="true"/></span><span><small>{t('shell.nav.spaceEyebrow')}</small><strong>{authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):t('shell.nav.spaceChoose')}</strong></span><ChevronDown size="0.875rem" aria-hidden="true"/></button>{view==='central'&&<Button variant="ghost" className="os-nav-item meridian-home-destination" data-window-home aria-label={displayCentralName(t,'Início')} title={displayCentralName(t,'Início')} data-active={!activeWindow} aria-current={!activeWindow?'page':undefined} onClick={home}><LayoutGrid aria-hidden="true"/><span>{displayCentralName(t,'Início')}</span></Button>}</>,
    navigation:items,
    account:<><div className="meridian-rail-context"><i/><span>{offline?t('sidebar.account.offline'):t('shell.nav.sessionBrowser')}<small>{authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):t('shell.nav.sessionContext')}</small></span></div><div className="meridian-rail-utilities"><button aria-label={displayCentralName(t,'Continuidade')} title={displayCentralName(t,'Continuidade')} onClick={()=>open('Continuidade')}><Clock3 size="1.125rem" aria-hidden="true"/></button><button aria-label={displayCentralName(t,'Notificações')} title={displayCentralName(t,'Notificações')} onClick={()=>open('Notificações')}><Bell size="1.125rem" aria-hidden="true"/></button><button aria-label={displayCentralName(t,'Ajustes')} title={displayCentralName(t,'Ajustes')} onClick={()=>open('Configurações')}><Settings size="1.125rem" aria-hidden="true"/></button></div><section className="account sidebar-account" aria-label={isolateDisplayText(sidebarAccount.displayName)} onClick={event=>{if((event.target as HTMLElement).closest('[data-sidebar-account-open]'))open('Minha conta');}} dangerouslySetInnerHTML={{__html:sidebarProfileButtonMarkup(sidebarAccount,false,activeWindow?.title==='Minha conta')}}/></>,
    auxiliary:<button type="button" className="sidebar-collapse" aria-label={collapseLabel} title={collapseLabel} aria-controls="workspace-sidebar" aria-expanded={expanded} onClick={()=>onSidebarChange(expanded?'collapsed':'expanded')}>{expanded?<PanelLeftClose size="1rem" aria-hidden="true"/>:<PanelLeftOpen size="1rem" aria-hidden="true"/>}</button>,
  };
  return <Dialog open={startOpen} onOpenChange={setStartOpen}>
    <DialogContent placement="custom" portalContainer={menuContainer} overlayClassName="meridian-navigation-overlay" className="desktop-start-menu meridian-navigation-menu" onCloseAutoFocus={event=>{event.preventDefault();if(menuNavigated.current)return;const target=menuTrigger.current?.getClientRects().length&&menuTrigger.current.tabIndex>=0?menuTrigger.current:menuContainer?.querySelector<HTMLElement>('[data-navigation-trigger]');target?.focus({preventScroll:true});}}><DialogTitle>{t('web.central.nav.menuTitle')}</DialogTitle><DialogDescription>{t('shell.nav.description')}</DialogDescription><label className="desktop-menu-search" role="search" aria-label={t('web.central.nav.searchDestinations')}><Search size="1.0625rem" aria-hidden="true"/><input aria-label={t('web.central.nav.searchDestinations')} placeholder={t('shell.nav.placeholder')} value={search} onChange={event=>setSearch(event.target.value)} onKeyDown={menuKeyDown}/></label><div className="desktop-menu-apps" onKeyDown={menuKeyDown}>{homeMatch&&<Button variant="ghost" className="desktop-menu-item" onClick={home}><LayoutGrid aria-hidden="true"/>{t('shell.presentation.centralTitle')}<ChevronRight aria-hidden="true"/></Button>}{menuItems.map(item=><Button variant="ghost" key={item.name} className="desktop-menu-item" onClick={()=>open('target'in item&&item.target?item.target:item.name)}><item.icon aria-hidden="true"/>{displayCentralName(t,item.name)}<ChevronRight className="ml-auto" aria-hidden="true"/></Button>)}</div>{!menuItems.length&&!homeMatch&&<p role="status">{t('shell.nav.empty')}</p>}</DialogContent>
    <div ref={sidebar} id="workspace-sidebar" className="os-sidebar workspace-sidebar ordax-product-sidebar meridian-rail">{SIDEBAR_LAYOUT.map(slot=>createElement(slot.tag,{key:slot.key,className:slot.className,'data-sidebar-slot':slot.key,ref:slot.key==='navigation'?nav:undefined,'aria-label':slot.key==='navigation'?t('shell.nav.primaryAria'):undefined},slots[slot.key]))}</div><div ref={hintHost} data-sidebar-hint-host/>
    <div className="desktop-taskbar workspace-navigation meridian-taskbar" role="group" aria-label={t('shell.nav.bottomAria')}><div className="meridian-taskbar-start"><Button variant="ghost" size="icon" data-workspace-switch aria-label={view==='central'?t('shell.presentation.desktop'):t('shell.presentation.central')} title={view==='central'?t('settings.preference.startup.option.desktop'):t('shell.nav.presentationCentralBackTitle')} aria-pressed={view==='desktop'} onClick={onToggleView}><DestinationIcon aria-hidden="true"/></Button><button className="meridian-launcher" aria-label={t('shell.nav.openMenu')} aria-keyshortcuts="Control+K" title={t('web.central.nav.menuTitle')} data-navigation-trigger onClick={event=>openMenu(event.currentTarget)}><LayoutGrid size="1.1875rem" aria-hidden="true"/></button><button className="meridian-dock-search" aria-label={t('shell.nav.searchApps')} title={t('shell.nav.searchShortcut')} onClick={event=>openMenu(event.currentTarget)}><Search size="1.125rem" aria-hidden="true"/></button></div><div className="meridian-dock-frame" data-start={edges.start} data-end={edges.end}><div ref={dock} className="desktop-running-apps meridian-dock" role="group" aria-label={t('shell.nav.dockAria')} onKeyDown={event=>moveDockFocus(event,event.currentTarget,'.desktop-task')}>{dockItems.map(item=>{const window=state.windows.find(window=>getWindowTitle(window.title)===getWindowTitle(item.name));const selected=!!window&&!window.minimized&&state.active===window.title;const label=selected?t('settings.preference.active'):window?.minimized?t('shell.nav.dockState.minimized'):window?t('shell.nav.dockState.open'):t('shell.nav.dockState.pinned');const dockLabel=displayCentralName(t,item.name);return <Button variant="ghost" className="desktop-task" key={item.id} data-window-restore={window?.title} data-pinned={item.pinned} data-open={!!window} data-active={selected} data-minimized={window?.minimized??false} aria-label={window?t(window.minimized?'web.central.dock.restoreAria':selected?'web.central.dock.activeAria':'web.central.dock.focusAria',{title:displayCentralName(t,window.title),state:label}):t('web.central.dock.openAria',{title:dockLabel,state:label})} aria-current={selected?'true':undefined} title={t('web.central.dock.title',{title:dockLabel,state:label})} onClick={()=>window?dispatch({type:window.minimized?'open':'focus',title:window.title}):open(item.name)}><AppIcon icon={item.icon} tone={item.tone}/><span className="meridian-dock-label">{dockLabel}</span></Button>;})}</div><span className="meridian-dock-edge start" aria-hidden>‹</span><span className="meridian-dock-edge end" aria-hidden>›</span></div><div className="meridian-taskbar-end"><button aria-label={displayCentralName(t,'Notificações')} title={displayCentralName(t,'Notificações')} onClick={()=>open('Notificações')}><Bell size="1.125rem" aria-hidden="true"/></button><button aria-label={t('shell.nav.systemWebAria')} title={t('shell.nav.systemWebTitle')} onClick={()=>open('Configurações')}><ShieldCheck size="1.125rem" aria-hidden="true"/><span>{t('web.central.nav.web')}</span></button></div></div>
  </Dialog>;
}
