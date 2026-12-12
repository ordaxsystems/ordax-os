import { StoreExperience } from '@/components/store/meridian-store';
import { AssetImage } from '@/components/asset-image';
import { useState, type ReactNode } from 'react';
import { Folder, Search, LayoutGrid, List, ChevronRight, Clock3, Star, Trash2, Plus, ArrowUpRight, Code2, FileText, Play, Terminal, Unplug, Send, MessageSquare, ScanLine, WandSparkles, Workflow, ShieldCheck, Layers3, Image, Globe2, ArrowLeft, ArrowRight, RotateCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { getWebApp, type WebAppId } from '@/lib/web/model';
import { AppIcon, ServiceEmpty } from './primitives';
import { IntelligenceSurface } from '@/components/intelligence/surface';
import mark from '@ordax-brand/ordax-symbol.png';
import landscape from '@/assets/ordax-landscape.jpg';
import { useWebI18n } from '../central/preferences-context';

export type Appearance = { wallpaper: boolean; compact: boolean };
type AppProps = { id: WebAppId; appearance: Appearance; onAppearance: (value: Appearance) => void; onOpen: (id: WebAppId) => void };
function Toolbar({ children }: { children: ReactNode }) { return <div className="web-app-toolbar">{children}</div>; }

function FilesApp() {
  const { t } = useWebI18n();
  const [place, setPlace] = useState('myFiles');
  const [layout, setLayout] = useState('grid');
  const [query, setQuery] = useState('');
  return <div className="web-file-app"><nav className="web-app-navigation" aria-label={t('web.shell.files.placesAria')}>{[{ id: 'myFiles', labelId: 'web.shell.files.myFiles', icon: Folder }, { id: 'recent', labelId: 'web.shell.recent', icon: Clock3 }, { id: 'favorites', labelId: 'meridian.text.0287', icon: Star }, { id: 'trash', labelId: 'meridian.text.0978', icon: Trash2 }].map(item => <Button variant="ghost" key={item.id} className={place === item.id ? 'selected' : ''} onClick={() => setPlace(item.id)}><item.icon aria-hidden="true"/><span>{t(item.labelId)}</span></Button>)}<span className="web-nav-caption">{t('web.shell.fileSpace')}</span><p>{t('web.shell.files.noActiveGrant')}</p></nav><div className="web-app-main"><Toolbar><span className="web-crumb"><Folder aria-hidden="true"/>{t({ myFiles: 'web.shell.files.myFiles', recent: 'web.shell.recent', favorites: 'meridian.text.0287', trash: 'meridian.text.0978' }[place] ?? 'web.shell.files.myFiles')}<ChevronRight aria-hidden="true"/></span><div className="web-toolbar-actions"><div role="group" aria-label={t('web.shell.files.viewGroup')}><Button size="icon" variant="ghost" aria-label={t('web.shell.files.viewGrid')} aria-pressed={layout === 'grid'} onClick={() => setLayout('grid')}><LayoutGrid aria-hidden="true"/></Button><Button size="icon" variant="ghost" aria-label={t('web.shell.files.viewList')} aria-pressed={layout === 'list'} onClick={() => setLayout('list')}><List aria-hidden="true"/></Button></div><Button disabled size="sm" aria-label={t('web.shell.files.newDisabledAria')} title={t('web.shell.files.notConnected')}><Plus aria-hidden="true"/>{t('web.shell.files.new')}</Button></div></Toolbar><label className="web-inline-search" role="search" aria-label={t('fileSearch.title')}><Search aria-hidden="true"/><input placeholder={t('fileSearch.title')} aria-label={t('fileSearch.title')} value={query} onChange={e => setQuery(e.target.value)}/></label><ServiceEmpty title={t('web.shell.files.placeUnavailable', { place: t({ myFiles: 'web.shell.files.myFiles', recent: 'web.shell.recent', favorites: 'meridian.text.0287', trash: 'meridian.text.0978' }[place] ?? 'web.shell.files.myFiles') })} description={t(getWebApp('files').serviceId)} icon={<Folder aria-hidden="true"/>}/><div className="web-app-status"><ShieldCheck aria-hidden="true"/>{t('web.shell.files.noFileAccessed')}<span>{layout === 'grid' ? t('web.shell.files.layoutGrid') : t('web.shell.files.layoutList')}</span></div></div></div>;
}
function StudioApp({ onOpen }: Pick<AppProps, 'onOpen'>) {
  const { t } = useWebI18n();
  const [tab, setTab] = useState('editor');
  const [bottom, setBottom] = useState('terminal');
  return <div className="web-studio-app"><Toolbar><span className="web-crumb"><Code2 aria-hidden="true"/>{t('web.shell.studio.noProjectOpen')}</span><Button disabled size="icon" variant="ghost" aria-label={t('web.shell.studio.runUnavailable')}><Play aria-hidden="true"/></Button></Toolbar><div className="web-studio-body"><nav className="web-studio-explorer" aria-label={t('web.shell.studio.explorerAria')}><span><Folder aria-hidden="true"/>{t('web.shell.studio.explorer')}</span><p>{t('web.shell.studio.registryLine1')}<br/>{t('web.shell.studio.registryLine2')}</p><Button size="sm" variant="outline" disabled aria-label={t('web.shell.studio.openProjectDisabledAria')} title={t('web.shell.app.projects.service')}>{t('web.shell.studio.openProject')}</Button></nav><div className="web-studio-editor"><div className="web-app-tabs" role="tablist" aria-label={t('web.shell.studio.areaAria')}>{[{ id: 'editor', labelId: 'devtools.tab.editor' }, { id: 'assistant', labelId: 'web.shell.studio.tabAssistant' }, { id: 'preview', labelId: 'web.shell.studio.tabPreview' }].map(item => <Button role="tab" aria-selected={tab === item.id} variant="ghost" key={item.id} onClick={() => setTab(item.id)}>{t(item.labelId)}</Button>)}</div>{tab === 'assistant' ? <IntelligenceSurface presentation="compact" onExpand={() => onOpen('assistant')}/> : <div className="web-studio-idle"><Code2 aria-hidden="true"/><h3>{tab === 'editor' ? t('web.shell.studio.ordaxStudio') : t('web.shell.studio.previewUnavailable')}</h3><p>{tab === 'editor' ? t('web.shell.studio.tagline') : t('web.shell.studio.previewNeedsHost')}</p><span>{t('web.shell.studio.runtimeNotConnected')}</span></div>}</div></div><div className="web-studio-terminal"><div className="web-app-tabs" role="tablist" aria-label={t('web.shell.studio.diagnosticsAria')}>{[{ id: 'terminal', labelId: 'terminal.title' }, { id: 'problems', labelId: 'web.shell.studio.tabProblems' }, { id: 'output', labelId: 'devtools.outputLabel' }].map(item => <Button role="tab" aria-selected={bottom === item.id} variant="ghost" key={item.id} onClick={() => setBottom(item.id)}>{t(item.labelId)}</Button>)}</div><p><Terminal aria-hidden="true"/> {bottom === 'terminal' ? t('web.shell.studio.terminalUnavailable') : t('web.shell.studio.panelUnavailable', { panel: t(bottom === 'problems' ? 'web.shell.studio.tabProblems' : 'devtools.outputLabel') })}</p></div></div>;
}
function InternetApp() {
  const { t } = useWebI18n();
  const [query, setQuery] = useState('');
  const [error, setError] = useState('');
  function openAddress(e: React.FormEvent) {
    e.preventDefault();
    const address = query.trim();
    try {
      const url = new URL(address.includes('://') ? address : `https://${address}`);
      if (!address || !['http:', 'https:'].includes(url.protocol) || !url.hostname.includes('.') || url.username || url.password) { setError('web.shell.internet.invalidAddress'); return; }
      const opened = window.open(url.href, '_blank', 'noopener,noreferrer');
      if (!opened) { setError('web.shell.internet.popupBlocked'); return; }
      setError('');
    } catch { setError('web.shell.internet.invalidAddress'); }
  }
  return <div className="web-internet-app"><Toolbar><Button disabled size="icon" variant="ghost" aria-label={t('web.shell.internet.backUnavailable')}><ArrowLeft aria-hidden="true"/></Button><Button disabled size="icon" variant="ghost" aria-label={t('web.shell.internet.forwardUnavailable')}><ArrowRight aria-hidden="true"/></Button><Button disabled size="icon" variant="ghost" aria-label={t('web.shell.internet.reloadUnavailable')}><RotateCw aria-hidden="true"/></Button><span className="web-browser-address"><ShieldCheck aria-hidden="true"/>{t('web.shell.internet.newTab')}</span></Toolbar><div className="web-browser-home"><AssetImage className="web-browser-earth" src={landscape} alt={t('web.shell.internet.earthAlt')} width={1920} height={640}/><div className="web-browser-brand"><AssetImage src={mark} alt="" width={50} height={50}/><h2>OrdaX</h2></div><form onSubmit={openAddress}><Search aria-hidden="true"/><input aria-label={t('web.shell.internet.address')} placeholder={t('web.shell.internet.addressPlaceholder')} value={query} onChange={e => setQuery(e.target.value)}/><Button type="submit" variant="ghost" size="icon" aria-label={t('web.shell.internet.openAddressNewTab')}><ArrowUpRight aria-hidden="true"/></Button></form>{error && <p role="alert">{t(error)}</p>}<div className="web-browser-links">{[{ name: 'OrdaX', url: 'https://ordax.com.br/' }, { name: 'GitHub', url: 'https://github.com/ordaxsystems' }].map(site => <Button asChild variant="outline" key={site.name}><a href={site.url} target="_blank" rel="noopener noreferrer"><Globe2 aria-hidden="true"/>{site.name}<ArrowUpRight aria-hidden="true"/></a></Button>)}</div><p className="web-browser-note">{t('web.shell.internet.hostNote')}</p></div></div>;
}
function ResourceApp({ id, onOpen }: { id: 'projects' | 'spaces' | 'image-viewer' | 'notes'; onOpen: AppProps['onOpen'] }) {
  const { t } = useWebI18n();
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const app = getWebApp(id);
  const appName = t(app.nameId);
  const labels = id === 'projects' ? [{ id: 'all', labelId: 'meridian.text.0804' }, { id: 'recent', labelId: 'web.shell.recent' }, { id: 'favorites', labelId: 'meridian.text.0287' }] : id === 'spaces' ? [{ id: 'all', labelId: 'meridian.text.0804' }, { id: 'personal', labelId: 'web.shell.filter.personal' }, { id: 'shared', labelId: 'web.shell.filter.shared' }] : [{ id: 'all', labelId: 'web.shell.filter.allF' }, { id: 'favorites', labelId: 'web.shell.favoritesF' }];
  const newActionId = id === 'spaces' ? 'web.shell.resource.newSpace' : id === 'projects' ? 'web.shell.resource.newProject' : id === 'notes' ? 'notes.newNote' : 'web.shell.resource.import';
  const searchPlaceholderId = id === 'projects' ? 'web.shell.resource.searchPlaceholder.projects' : id === 'spaces' ? 'web.shell.resource.searchPlaceholder.spaces' : id === 'notes' ? 'web.shell.resource.searchPlaceholder.notes' : 'web.shell.resource.searchPlaceholder.imageViewer';
  return <div className="web-resource-app"><Toolbar><span className="web-crumb"><app.icon aria-hidden="true"/>{appName}</span><Button disabled size="sm" aria-label={t('web.shell.resource.newDisabledAria', { action: t(newActionId) })} title={t('web.shell.serviceNotConnected')}><Plus aria-hidden="true"/>{t(newActionId)}</Button></Toolbar><label className="web-inline-search" role="search" aria-label={t('web.shell.resource.searchInAria', { app: appName })}><Search aria-hidden="true"/><input aria-label={t('web.shell.resource.searchInAria', { app: appName })} placeholder={t(searchPlaceholderId)} value={query} onChange={e => setQuery(e.target.value)}/></label><div className="web-app-tabs" role="tablist" aria-label={t('web.shell.resource.filtersAria', { app: appName })}>{labels.map(label => <Button role="tab" aria-selected={filter === label.id} variant="ghost" onClick={() => setFilter(label.id)} key={label.id}>{t(label.labelId)}</Button>)}</div><ServiceEmpty title={t('web.shell.resource.appNotConnected', { app: appName })} description={t(app.serviceId)} icon={<app.icon aria-hidden="true"/>}/>{id === 'projects' && <Button className="web-resource-secondary" variant="outline" onClick={() => onOpen('studio')}><Code2 aria-hidden="true"/>{t('web.shell.resource.openStudioInterface')}<ArrowUpRight aria-hidden="true"/></Button>}<div className="web-app-status"><Unplug aria-hidden="true"/>{t(app.ownerId)}</div></div>;
}
function SettingsApp({ appearance, onAppearance }: Pick<AppProps, 'appearance' | 'onAppearance'>) {
  const { t } = useWebI18n();
  return <div className="web-settings-app"><div className="web-settings-heading"><h2>{t('web.shell.settingsApp.heading')}</h2><p>{t('web.shell.settingsApp.previewNote')}</p></div><div className="web-setting"><div><h3>{t('web.shell.settingsApp.wallpaper')}</h3><p>{t('web.shell.settingsApp.wallpaperDetail')}</p></div><Switch aria-label={t('web.shell.settingsApp.wallpaperToggle')} checked={appearance.wallpaper} onCheckedChange={value => onAppearance({ ...appearance, wallpaper: value })}/></div><div className="web-setting"><div><h3>{t('web.shell.settingsApp.compactSidebar')}</h3><p>{t('web.shell.settingsApp.compactSidebarDetail')}</p></div><Switch aria-label={t('web.shell.settingsApp.compactSidebar')} checked={appearance.compact} onCheckedChange={value => onAppearance({ ...appearance, compact: value })}/></div><div className="web-setting"><div><h3>{t('web.shell.settingsApp.syncTitle')}</h3><p>{t('web.shell.settingsApp.officialServiceNotConnected')}</p></div><Switch disabled aria-label={t('web.shell.settingsApp.syncUnavailable')} checked={false}/></div><div className="web-setting"><div><h3>{t('web.shell.settingsApp.permissionsTitle')}</h3><p>{t('web.shell.settingsApp.permissionsDetail')}</p></div><ShieldCheck aria-hidden="true"/></div></div>;
}
export function AppContent({ id, appearance, onAppearance, onOpen }: AppProps) {
  const { t } = useWebI18n();
  if (id === 'files') return <FilesApp/>;
  if (id === 'studio') return <StudioApp onOpen={onOpen}/>;
  if (id === 'internet') return <InternetApp/>;
  if (id === 'assistant') return <IntelligenceSurface presentation="panel" onOpenStudio={() => onOpen('studio')} onExpand={() => onOpen('assistant')}/>;
  if (id === 'settings') return <SettingsApp appearance={appearance} onAppearance={onAppearance}/>;
  if (id === 'store') return <StoreExperience/>;
  if (id === 'projects' || id === 'spaces' || id === 'image-viewer' || id === 'notes') return <ResourceApp id={id} onOpen={onOpen}/>;
  return <ServiceEmpty title={t('web.shell.notificationsUnavailable')} description={t(getWebApp(id).serviceId)}/>;
}