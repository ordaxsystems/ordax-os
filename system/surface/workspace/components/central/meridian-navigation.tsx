import {translateSurfaceMessage} from '../../../../services/i18n/surface.mjs';
import {REGIONAL_LOCALE_PREFERENCE_ID} from '../../../../services/preferences/regional.mjs';
import { createElement, useEffect, useLayoutEffect, useRef, useState, type Dispatch, type ReactNode } from 'react';
import { Bell, Search, LayoutGrid, Monitor, MoreHorizontal, ChevronDown, ChevronRight, Sparkles, WalletCards, Settings, Clock3, ShieldCheck, PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { SIDEBAR_LAYOUT, sidebarBrandMarkup, mountNativeSidebarFit, sidebarIsExpanded } from '../../../ui/sidebar-layout.mjs';
import { sidebarProfileButtonMarkup } from '../../../ui/sidebar-account.mjs';
import { mountSidebarHints } from '../../../ui/sidebar-hints.mjs';
import { presentationDestination } from '../../presentation.mjs';
import { favorites, navigation, getWindowIcon, getWindowTitle, matchesNavigationQuery } from './config';
import { AppIcon } from './primitives';
import { useWebAccount } from './account-context';
import { useWebPreferences } from './preferences-context';
import { HOME_SHORTCUTS_PREFERENCE_ID, readFavoriteShortcutIds } from '../../../../services/preferences/home-shortcuts.mjs';
import { moveDockFocus, orderDockWindows, scrollDockFromWheel } from '../../../../services/surface/dock-navigation.mjs';
import { bestSearchMatchIndex } from '../../../../services/surface/search-ranking.mjs';
import { shouldSubmitTextInputOnEnter } from '../../../ui/keyboard-submit.mjs';
import type { DesktopAction, DesktopState } from './desktop-state';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';

type Props = {onSidebarChange:(mode:'collapsed'|'expanded')=>void;state:DesktopState;dispatch:Dispatch<DesktopAction>;view:'central'|'desktop';onToggleView:()=>void;onCentral:()=>void};
export function WorkspaceNavigation({state,dispatch,view,onToggleView,onCentral,onSidebarChange}:Props) {
  const destination=presentationDestination(view);
  const DestinationIcon=destination.target==='desktop'?Monitor:LayoutGrid;
  const {snapshot}=useWebPreferences();
  const locale=String(snapshot[REGIONAL_LOCALE_PREFERENCE_ID]??'pt-BR');
  const {authorized,offline,sidebarAccount}=useWebAccount(id=>translateSurfaceMessage(locale,id));
  const pinnedIds=new Set(readFavoriteShortcutIds(snapshot[HOME_SHORTCUTS_PREFERENCE_ID]));
  const pinned=favorites.filter(item=>pinnedIds.has(item.id));
  const [startOpen,setStartOpen]=useState(false);
  const [search,setSearch]=useState('');
  const [expanded,setExpanded]=useState(false);
  const collapseLabel=translateSurfaceMessage(String(snapshot[REGIONAL_LOCALE_PREFERENCE_ID]??'pt-BR'),expanded?'shell.sidebar.collapse':'shell.sidebar.expand');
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
  const menuItems=[...navigation,...favorites.filter(item=>!navigation.some(entry=>entry.name===item.name)),{name:'Atividades',icon:Clock3},{name:'Continuidade',icon:Clock3},{name:'Minha conta',icon:ShieldCheck},{name:'Notificações',icon:Bell}].filter(item=>item.name!=='Início'&&matchesNavigationQuery(item,search,locale));
  const homeMatch=matchesNavigationQuery({name:'Central Início'},search,locale);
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
      const candidates=[...(homeMatch?[{name:'Central',caption:'Início'}]:[]),...menuItems];
      if (!candidates.length) return;
      event.preventDefault();
      const best=bestSearchMatchIndex(candidates.map(item=>({label:item.name,haystack:item.name+' '+((item as {target?:string}).target??'')+' '+((item as {caption?:string}).caption??'')})),search,locale);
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
      {item.group==='ecossistema'&&index===0&&<p className="meridian-nav-label">Ecossistema</p>}
      <Button variant="ghost" className="os-nav-item" aria-label={item.name} title={item.name} aria-current={(item.target??item.name)===active?(view==='central'?'page':'true'):undefined} data-active={(item.target??item.name)===active} onClick={()=>open(item.target??item.name)}>
        <item.icon aria-hidden="true"/><span>{item.name}</span>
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
    <Button variant="ghost" className="os-nav-item meridian-nav-more" data-nav-menu-more hidden aria-label="Mais destinos" title="Mais destinos" onClick={event=>openMenu(event.currentTarget)}>
      <MoreHorizontal aria-hidden="true"/><span>Mais destinos</span>
    </Button>
  </>);
  const slots:Record<string,ReactNode>={
    brand:<button type="button" className="meridian-brand-home" aria-label="OrdaX Central" onClick={home} dangerouslySetInnerHTML={{__html:sidebarBrandMarkup()}}/>,
    home:<><button className="meridian-rail-space" aria-label={`Trocar Space, atual: ${authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):'nenhum selecionado'}`} title={`Trocar Space: ${authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):'escolher contexto'}`} onClick={()=>open('Espaços')}><span><WalletCards size="1.25rem" aria-hidden="true"/></span><span><small>SEU SPACE</small><strong>{authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):'Escolher contexto'}</strong></span><ChevronDown size="0.875rem" aria-hidden="true"/></button>{view==='central'&&<Button variant="ghost" className="os-nav-item meridian-home-destination" data-window-home aria-label="Início" title="Início" data-active={!activeWindow} aria-current={!activeWindow?'page':undefined} onClick={home}><LayoutGrid aria-hidden="true"/><span>Início</span></Button>}</>,
    navigation:items,
    account:<><div className="meridian-rail-context"><i/><span>{offline?'Sem conexão':'Sessão do navegador'}<small>{authorized.activeSpace?isolateDisplayText(authorized.activeSpace.name):'Contexto sob seu controle'}</small></span></div><div className="meridian-rail-utilities"><button aria-label="Continuidade" title="Continuidade" onClick={()=>open('Continuidade')}><Clock3 size="1.125rem" aria-hidden="true"/></button><button aria-label="Notificações" title="Notificações" onClick={()=>open('Notificações')}><Bell size="1.125rem" aria-hidden="true"/></button><button aria-label="Ajustes" title="Ajustes" onClick={()=>open('Configurações')}><Settings size="1.125rem" aria-hidden="true"/></button></div><section className="account sidebar-account" aria-label={isolateDisplayText(sidebarAccount.displayName)} onClick={event=>{if((event.target as HTMLElement).closest('[data-sidebar-account-open]'))open('Minha conta');}} dangerouslySetInnerHTML={{__html:sidebarProfileButtonMarkup(sidebarAccount,false,activeWindow?.title==='Minha conta')}}/></>,
    auxiliary:<button type="button" className="sidebar-collapse" aria-label={collapseLabel} title={collapseLabel} aria-controls="workspace-sidebar" aria-expanded={expanded} onClick={()=>onSidebarChange(expanded?'collapsed':'expanded')}>{expanded?<PanelLeftClose size="1rem" aria-hidden="true"/>:<PanelLeftOpen size="1rem" aria-hidden="true"/>}</button>,
  };
  return <Dialog open={startOpen} onOpenChange={setStartOpen}>
    <DialogContent placement="custom" portalContainer={menuContainer} overlayClassName="meridian-navigation-overlay" className="desktop-start-menu meridian-navigation-menu" onCloseAutoFocus={event=>{event.preventDefault();if(menuNavigated.current)return;const target=menuTrigger.current?.getClientRects().length&&menuTrigger.current.tabIndex>=0?menuTrigger.current:menuContainer?.querySelector<HTMLElement>('[data-navigation-trigger]');target?.focus({preventScroll:true});}}><DialogTitle>Aplicativos e navegação</DialogTitle><DialogDescription>Encontre um destino. Escape fecha este menu.</DialogDescription><label className="desktop-menu-search" role="search" aria-label="Pesquisar destinos"><Search size="1.0625rem" aria-hidden="true"/><input aria-label="Pesquisar destinos" placeholder="Apps, Spaces e recursos" value={search} onChange={event=>setSearch(event.target.value)} onKeyDown={menuKeyDown}/></label><div className="desktop-menu-apps" onKeyDown={menuKeyDown}>{homeMatch&&<Button variant="ghost" className="desktop-menu-item" onClick={home}><LayoutGrid aria-hidden="true"/>Central<ChevronRight aria-hidden="true"/></Button>}{menuItems.map(item=><Button variant="ghost" key={item.name} className="desktop-menu-item" onClick={()=>open('target'in item&&item.target?item.target:item.name)}><item.icon aria-hidden="true"/>{item.name}<ChevronRight className="ml-auto" aria-hidden="true"/></Button>)}</div>{!menuItems.length&&!homeMatch&&<p role="status">Nenhum destino encontrado.</p>}</DialogContent>
    <div ref={sidebar} id="workspace-sidebar" className="os-sidebar workspace-sidebar ordax-product-sidebar meridian-rail">{SIDEBAR_LAYOUT.map(slot=>createElement(slot.tag,{key:slot.key,className:slot.className,'data-sidebar-slot':slot.key,ref:slot.key==='navigation'?nav:undefined,'aria-label':slot.key==='navigation'?'Navegação principal':undefined},slots[slot.key]))}</div><div ref={hintHost} data-sidebar-hint-host/>
    <div className="desktop-taskbar workspace-navigation meridian-taskbar" role="group" aria-label="Navegação inferior"><div className="meridian-taskbar-start"><Button variant="ghost" size="icon" data-workspace-switch aria-label={view==='central'?'Abrir área de trabalho':'Abrir Central'} title={view==='central'?'Área de trabalho':'Voltar à Central'} aria-pressed={view==='desktop'} onClick={onToggleView}><DestinationIcon aria-hidden="true"/></Button><button className="meridian-launcher" aria-label="Abrir aplicativos e navegação" aria-keyshortcuts="Control+K" title="Aplicativos e navegação" data-navigation-trigger onClick={event=>openMenu(event.currentTarget)}><LayoutGrid size="1.1875rem" aria-hidden="true"/></button><button className="meridian-dock-search" aria-label="Buscar aplicativos e recursos" title="Buscar · Ctrl K" onClick={event=>openMenu(event.currentTarget)}><Search size="1.125rem" aria-hidden="true"/></button></div><div className="meridian-dock-frame" data-start={edges.start} data-end={edges.end}><div ref={dock} className="desktop-running-apps meridian-dock" role="group" aria-label="Aplicativos fixados e abertos" onKeyDown={event=>moveDockFocus(event,event.currentTarget,'.desktop-task')}>{dockItems.map(item=>{const window=state.windows.find(window=>getWindowTitle(window.title)===getWindowTitle(item.name));const selected=!!window&&!window.minimized&&state.active===window.title;const label=selected?'Ativo':window?.minimized?'Minimizado':window?'Aberto':'Fixado';return <Button variant="ghost" className="desktop-task" key={item.id} data-window-restore={window?.title} data-pinned={item.pinned} data-open={!!window} data-active={selected} data-minimized={window?.minimized??false} aria-label={window?(window.minimized?`Restaurar janela ${window.title} · ${label}`:selected?`Janela ${window.title} ativa · ${label}`:`Focar janela ${window.title} · ${label}`):`Abrir ${item.name} · Fixado`} aria-current={selected?'true':undefined} title={`${item.name} · ${label}`} onClick={()=>window?dispatch({type:window.minimized?'open':'focus',title:window.title}):open(item.name)}><AppIcon icon={item.icon} tone={item.tone}/><span className="meridian-dock-label">{item.name}</span></Button>;})}</div><span className="meridian-dock-edge start" aria-hidden>‹</span><span className="meridian-dock-edge end" aria-hidden>›</span></div><div className="meridian-taskbar-end"><button aria-label="Notificações" title="Notificações" onClick={()=>open('Notificações')}><Bell size="1.125rem" aria-hidden="true"/></button><button aria-label="Estado do sistema: Web" title="Sistema · consultar disponibilidade" onClick={()=>open('Configurações')}><ShieldCheck size="1.125rem" aria-hidden="true"/><span>Web</span></button></div></div>
  </Dialog>;
}
