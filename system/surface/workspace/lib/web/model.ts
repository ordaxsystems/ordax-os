import { House, Sparkles, LayoutGrid, FolderKanban, Folder, Layers3, Globe2, ShoppingBag, Settings2, Code2, FileText, Image, Bell } from 'lucide-react';
import { account } from '@/lib/account/model';

/** Presentation catalog only: these IDs are documented targets, not installed manifests.
 * Display text is never stored here: name/subtitle/owner/service are Surface
 * message ids resolved with the active locale at render time, so the app id
 * (identity, routes, window keys) never changes with language. */
export const webApps = [
  { id: 'studio', nameId: 'meridian.text.1107', subtitleId: 'meridian.text.0459', icon: Code2, tone: 'violet', ownerId: 'web.shell.owner.ordaxApps', serviceId: 'web.shell.app.studio.service' },
  { id: 'files', nameId: 'app.files.title', subtitleId: 'shell.space.title', icon: Folder, tone: 'blue', ownerId: 'web.shell.owner.ordaxAppsFileSpace', serviceId: 'web.shell.app.files.service' },
  { id: 'internet', nameId: 'shell.nav.destination.internet', subtitleId: 'web.shell.app.internet.subtitle', icon: Globe2, tone: 'cyan', ownerId: 'web.shell.app.internet.owner', serviceId: 'web.shell.app.internet.service' },
  { id: 'image-viewer', nameId: 'web.shell.app.imageViewer.name', subtitleId: 'shell.space.images', icon: Image, tone: 'violet', ownerId: 'web.shell.owner.ordaxAppsFileSpace', serviceId: 'web.shell.app.imageViewer.service' },
  { id: 'notes', nameId: 'app.notes.title', subtitleId: 'web.shell.app.notes.subtitle', icon: FileText, tone: 'mint', ownerId: 'web.shell.owner.ordaxApps', serviceId: 'web.shell.app.notes.service' },
  { id: 'projects', nameId: 'shell.nav.destination.projects', subtitleId: 'web.shell.app.projects.subtitle', icon: FolderKanban, tone: 'blue', ownerId: 'web.shell.app.projects.owner', serviceId: 'web.shell.app.projects.service' },
  { id: 'assistant', nameId: 'meridian.text.1155', subtitleId: 'web.shell.app.assistant.subtitle', icon: Sparkles, tone: 'violet', ownerId: 'web.shell.owner.intelligencePlatform', serviceId: 'web.shell.app.assistant.service' },
  { id: 'spaces', nameId: 'webHome.ecosystem.spaces.name', subtitleId: 'web.shell.app.spaces.subtitle', icon: Layers3, tone: 'mint', ownerId: 'web.shell.app.spaces.owner', serviceId: 'web.shell.app.spaces.service' },
  { id: 'settings', nameId: 'app.settings.title', subtitleId: 'web.shell.app.settings.subtitle', icon: Settings2, tone: 'neutral', ownerId: 'web.shell.owner.ordaxSurface', serviceId: 'web.shell.app.settings.service' },
  { id: 'store', nameId: 'app.store.title', subtitleId: 'web.shell.app.store.subtitle', icon: ShoppingBag, tone: 'cyan', ownerId: 'web.shell.owner.surfacePackageLifecycle', serviceId: 'web.shell.app.store.service' },
  { id: 'activity', nameId: 'sidebar.notifications', subtitleId: 'web.shell.app.activity.subtitle', icon: Bell, tone: 'neutral', ownerId: 'web.shell.owner.surfacePlatform', serviceId: 'web.shell.app.activity.service' },
] as const;
export type WebAppId = typeof webApps[number]['id'];
export const webViews = ['home', 'assistant', 'apps', 'projects', 'files', 'spaces', 'internet', 'store'] as const;
export type WebView = typeof webViews[number];
export const webNavigation: { id: WebView; titleId: string; icon: typeof House; kind: 'page' | 'app' | 'panel'; app?: WebAppId }[] = [
  { id: 'home', titleId: 'shell.destination.home', icon: House, kind: 'page' },
  { id: 'assistant', titleId: 'meridian.text.1155', icon: Sparkles, kind: 'page' },
  { id: 'apps', titleId: 'shell.destination.apps', icon: LayoutGrid, kind: 'page' },
  { id: 'projects', titleId: 'shell.nav.destination.projects', icon: FolderKanban, kind: 'page' },
  { id: 'files', titleId: 'app.files.title', icon: Folder, kind: 'app', app: 'files' },
  { id: 'spaces', titleId: 'webHome.ecosystem.spaces.name', icon: Layers3, kind: 'page' },
  { id: 'internet', titleId: 'shell.nav.destination.internet', icon: Globe2, kind: 'app', app: 'internet' },
  { id: 'store', titleId: 'app.store.title', icon: ShoppingBag, kind: 'page' },
];
export const webServices = { identity: account.connection, intelligence: 'unavailable', fileSpace: 'unavailable', projects: 'unavailable', spaces: 'unavailable', lifecycle: 'unavailable', sync: 'unavailable' } as const;
// Web-only presentation projection: these destinations have an actionable UI in
// this browser session. This is NOT an installed-app inventory or OS catalog.
// Store availability remains entirely governed by its authoritative Store port.
export const webWorkspaceEntries = webApps.filter(app => app.id === 'internet' || app.id === 'settings' || app.id === 'store');
export const getWebApp = (id: WebAppId) => webApps.find(app => app.id === id) ?? webApps[0];
export const normalizeWebView = (value: unknown): WebView => webViews.find(view => view === value) ?? 'home';
