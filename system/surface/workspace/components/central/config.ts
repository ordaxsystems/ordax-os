import { MERIDIAN_RAIL_DESTINATIONS } from '../../../../services/surface/meridian-navigation.mjs';
import { HOME_SHORTCUTS } from '../../../../services/preferences/home-shortcuts.mjs';
import { getSurfaceDestination, resolveSurfaceWindowTitle } from '../../../../services/surface/destination-catalog.mjs';
import { matchesSearchQuery } from '../../../../services/surface/search-match.mjs';
import { House, Bell, Settings, Sparkles, Folder, FolderOpen, LayoutGrid, Globe, WalletCards, MonitorSmartphone, BriefcaseBusiness, CirclePlus, ListTodo, Compass, Workflow, ShoppingBag, Box, Terminal, FileBox, UserRound, type LucideIcon } from 'lucide-react';

export type IconTone = 'orange' | 'violet' | 'blue' | 'green' | 'red' | 'lime' | 'ink';
export type AppItem = { id: string; name: string; icon: LucideIcon; tone: IconTone; caption?: string; captionId?: string };
export type CentralTranslate = (id: string, values?: Record<string, string | number>) => string;

const surfaceName = (id: string): string => getSurfaceDestination(id).label;

// Window/navigation identity stays the canonical pt-BR name ('Minha conta',
// 'Configurações', ...): comparisons, keys, routes and data-* never change.
// Only the rendered label is localized, through this identity -> message id
// map. Ids whose pt-BR source is identical are reused from their existing
// owners (shell.destination.*, shell.nav.*, desktopShell.*) instead of
// duplicating the source string under a web.central.* id.
export const centralIdentityMessageIds: Record<string, string> = {
  'Central': 'shell.presentation.centralTitle',
  'Início': 'shell.destination.home',
  'Aura': 'meridian.text.1155',
  'Inteligência': 'settings.section.intelligence',
  'Espaços': 'shell.destination.spaces',
  'Aplicativos': 'shell.destination.apps',
  'Dispositivos': 'shell.destination.devices',
  'Loja': 'app.store.title',
  'Projetos': 'shell.nav.destination.projects',
  'Arquivos': 'app.files.title',
  'Internet': 'shell.nav.destination.internet',
  'Editor 3D': 'shell.nav.destination.editor3d',
  'Terminal': 'terminal.title',
  'Ajustes': 'app.settings.title',
  'Configurações': 'app.settings.title', // canonical pt-BR display is 'Ajustes' (terminology glossary)
  'Notificações': 'sidebar.notifications',
  'Atividades': 'shell.nav.destination.activities',
  'Minha conta': 'shell.nav.destination.account',
  'Continuidade': 'desktopShell.continuity',
  'Trabalhar': 'web.central.mode.work',
  'Criar': 'web.central.mode.create',
  'Organizar': 'web.central.mode.organize',
  'Explorar': 'web.central.mode.explore',
  'Automatizar': 'web.central.mode.automate',
};

// Localized display label for a canonical identity. Aliases resolve to the
// managed window identity first ('Inteligência' displays as Aura). Unknown
// identities (user/Space names, example titles) display as themselves and
// are never translated.
export function displayCentralName(t: CentralTranslate, identity: string): string {
  const canonical = resolveSurfaceWindowTitle(identity);
  const messageId = centralIdentityMessageIds[canonical] ?? centralIdentityMessageIds[identity];
  return messageId ? t(messageId) : identity;
}

export function displayCentralCaption(t: CentralTranslate, item: { caption?: string; captionId?: string }): string {
  return item.captionId ? t(item.captionId) : (item.caption ?? '');
}

export const navigation: { name: string; icon: LucideIcon; target?: string; rail?: boolean; group?: 'principal' | 'ecossistema' }[] = [
  ...MERIDIAN_RAIL_DESTINATIONS.filter(item => item.key !== 'intelligence').map(item => ({name:item.name, icon:({LayoutGrid,Sparkles,WalletCards,BriefcaseBusiness,MonitorSmartphone,ShoppingBag} as Record<string,LucideIcon>)[item.icon], rail:true, group:item.group as 'principal'|'ecossistema'|undefined})),
  { name: surfaceName('projects'), icon: Folder }, { name: surfaceName('files'), icon: FolderOpen },
  { name: surfaceName('internet'), icon: Globe }, { name: 'Ajustes', icon: Settings, target: 'Configurações' },
];

export const shortcuts: AppItem[] = [
  { id: 'projects', name: surfaceName('projects'), icon: Folder, tone: 'orange', caption: 'Continue seus projetos', captionId: 'web.central.shortcut.projects.caption' },
  { id: 'files', name: surfaceName('files'), icon: FileBox, tone: 'orange', caption: 'Acesse seus documentos', captionId: 'web.central.shortcut.files.caption' },
  { id: 'apps', name: 'Aplicativos', icon: LayoutGrid, tone: 'blue', caption: 'Abra seus apps favoritos', captionId: 'web.central.shortcut.apps.caption' },
  { id: 'internet', name: surfaceName('internet'), icon: Globe, tone: 'green', caption: 'Navegação segura e privada', captionId: 'web.central.shortcut.internet.caption' },
];

export const modes = [
  { name: 'Trabalhar', icon: BriefcaseBusiness },
  { name: 'Criar', icon: CirclePlus },
  { name: 'Organizar', icon: ListTodo },
  { name: 'Explorar', icon: Compass },
  { name: 'Automatizar', icon: Workflow },
];

const shortcutAppearance: Record<string, { icon: LucideIcon; tone: IconTone }> = {
  projects: { icon: Folder, tone: 'violet' }, files: { icon: FolderOpen, tone: 'orange' },
  internet: { icon: Globe, tone: 'green' }, store: { icon: ShoppingBag, tone: 'red' },
'editor-3d': { icon: Box, tone: 'violet' },
  terminal: { icon: Terminal, tone: 'ink' },
};

const favoriteMessageIds: Record<string,string> = { projects:'shell.nav.destination.projects', files:'app.files.title', internet:'shell.nav.destination.internet', store:'app.store.title', 'editor-3d':'shell.nav.destination.editor3d', terminal:'terminal.title' };
export const favorites: AppItem[] = HOME_SHORTCUTS.map(shortcut => ({
  ...shortcut,
  messageId: favoriteMessageIds[shortcut.id],
  ...shortcutAppearance[shortcut.id],
}));

// Unavailable-service copy resolves through the catalog at render time.
// Storage reuses the existing identical pt-BR source instead of a new id.
export const unavailableServiceMessageIds = {
  projects: 'web.central.unavailable.projects',
  files: 'web.central.unavailable.files',
  activity: 'web.central.unavailable.activity',
  devices: 'web.central.unavailable.devices',
  storage: 'sidebar.storage.unavailable',
  intelligence: 'web.central.unavailable.intelligence',
} as const;

export function unavailableServiceMessage(t: CentralTranslate, area: keyof typeof unavailableServiceMessageIds): string {
  if (area === 'intelligence') {
    return t(unavailableServiceMessageIds.intelligence, { app: displayCentralName(t, getSurfaceDestination('intelligence').windowTitle) });
  }
  return t(unavailableServiceMessageIds[area]);
}


// Window chrome reuses destination metadata instead of keeping a second identity catalog.
const panelIcons: Record<string, LucideIcon> = {
  'Configurações': Settings,
  'Notificações': Bell,
  'Atividades': ListTodo,
  'Minha conta': UserRound,
};

export function getWindowIcon(title: string): LucideIcon {
  return navigation.find(app => app.name === title)?.icon
    ?? favorites.find(app => app.name === title)?.icon
    ?? panelIcons[title]
    ?? LayoutGrid;
}

// Presentation labels resolve through the canonical destination identity when possible.
export function getWindowTitle(title: string): string {
  return resolveSurfaceWindowTitle(title);
}

// Search matches the canonical pt-BR identity/target/caption and, when the
// caller supplies it, the localized display text, with accent-insensitive
// tokens in the active locale.
export function matchesNavigationQuery(item: {name:string;target?:string;caption?:string}, query:string, locale='pt-BR', display=''): boolean {
  return matchesSearchQuery(item.name+' '+(item.target??'')+' '+(item.caption??'')+' '+display, query, locale);
}
