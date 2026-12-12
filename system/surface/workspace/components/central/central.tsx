import { defaultSidebarForPresentation, resolveSidebarMode } from '../../presentation.mjs';
import { useEffect, useReducer, useRef, useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { Desktop, WorkspaceNavigation } from './desktop';
import { desktopReducer, initialDesktopState } from './desktop-state';
import { WindowLayer } from './window-layer';
import { SurfaceErrorBoundary } from './error-boundary';
import { MeridianHome } from './meridian-home';
import { useWebPreferences, useWebI18n } from './preferences-context';
import { displayCentralName } from './config';
import { useWebAccount } from './account-context';
import { createMeridianContextStateCache, meridianHomeContextKey } from '../../../ui/meridian-home-context.mjs';

type PresentationState = {
  windows: typeof initialDesktopState;
  view: 'central' | 'desktop';
  sidebarMode: 'auto' | 'collapsed' | 'expanded';
};
const initialPresentation: PresentationState = {
  windows: initialDesktopState, view: 'central', sidebarMode: 'auto',
};

// Window contents are presentation state, not portable account data. Remount
// the Web workspace when its authoritative identity or active authorized
// Space changes, before old content can appear as a new context, but keep
// each Space's window layout in the context cache so switching back restores
// it. A different subject owns no cached layout. Reconnection alone must not
// discard the workspace.
export function Central() {
  const {identity, authorized} = useWebAccount();
  const cacheRef = useRef<ReturnType<typeof createMeridianContextStateCache> | null>(null);
  if (cacheRef.current === null) cacheRef.current = createMeridianContextStateCache();
  const cache = cacheRef.current;
  const contextKey = meridianHomeContextKey(identity, authorized.activeSpace);
  const previousKey = useRef<string | null>(null);
  useEffect(() => {
    const previous = previousKey.current;
    previousKey.current = contextKey;
    if (previous === null || previous === contextKey) return;
    // The remount destroyed the control that switched Space. Only when focus
    // was lost to <body> (a restored window pane claims it first) land on
    // the visible Space picker instead of leaving keyboard focus nowhere.
    if (document.activeElement !== document.body) return;
    const picker = document.querySelector<HTMLSelectElement>('[data-home-space-picker-select]');
    if (picker && !picker.disabled && picker.getClientRects().length > 0 && !picker.closest('[inert]')) {
      picker.focus({ preventScroll: true });
    }
  }, [contextKey]);
  return <SessionScopedCentral
    key={contextKey}
    initialPresentation={cache.read(identity, authorized.activeSpace, initialPresentation)}
    onPresentationChange={state => cache.write(identity, authorized.activeSpace, state)}
  />;
}

function SessionScopedCentral({ initialPresentation, onPresentationChange }: {
  initialPresentation: PresentationState;
  onPresentationChange: (state: PresentationState) => void;
}) {
  const {theme} = useWebPreferences();
  const {t} = useWebI18n();
  const [windows, dispatch] = useReducer(desktopReducer, initialPresentation.windows);
  const compact = windows.windows.some(window => !window.minimized && window.mode === 'compact');
  const regular = windows.windows.some(window => !window.minimized && window.mode !== 'compact');
  const [view, setView] = useState<'central' | 'desktop'>(initialPresentation.view);
  const [sidebarMode, setSidebarMode] = useState<'auto' | 'collapsed' | 'expanded'>(initialPresentation.sidebarMode);
  const reportRef = useRef(onPresentationChange);
  reportRef.current = onPresentationChange;
  useEffect(() => {
    reportRef.current({ windows, view, sidebarMode });
  }, [windows, view, sidebarMode]);
  const [example, setExample] = useState<string | null>(null);
  function changeView(next: 'central' | 'desktop') {
    if (next !== view) { setView(next); setSidebarMode(defaultSidebarForPresentation(next)); }
  }
  const open = (title: string) => dispatch({ type: 'open', title });
  return <div className="window-workspace meridian-workspace" data-view={view} data-sidebar={sidebarMode} data-compact={compact ? (windows.compactCollapsed ? 'collapsed' : 'expanded') : 'none'} data-running={windows.windows.length > 0}>
    <div className="workspace-stage">
      <div className="central-presentation" hidden={view !== 'central'}><div className="os-shell"><main className="os-main" aria-label={t('shell.presentation.centralTitle')}><div className="central-content" inert={regular}><SurfaceErrorBoundary label={t('web.central.error.area.central')}><MeridianHome theme={theme} onOpen={open} onExample={setExample}/></SurfaceErrorBoundary></div></main></div></div>
      <div className="desktop-presentation" hidden={view !== 'desktop'}><SurfaceErrorBoundary label={t('web.central.error.area.desktop')}><Desktop onCentral={() => changeView('central')} dispatch={dispatch}/></SurfaceErrorBoundary></div>
    </div>
    <div className="compact-reservation" aria-hidden="true"/>
    <SurfaceErrorBoundary label={t('web.central.error.area.navigation')}><WorkspaceNavigation onSidebarChange={next => setSidebarMode(resolveSidebarMode(view, next))} state={windows} dispatch={dispatch} view={view} onToggleView={() => changeView(view === 'central' ? 'desktop' : 'central')} onCentral={() => changeView('central')}/></SurfaceErrorBoundary>
    <WindowLayer state={windows} dispatch={dispatch} onCentral={() => { dispatch({type:'show-desktop'}); changeView('central'); }}/>
    <SurfaceErrorBoundary label={t('web.central.error.area.example')}><Dialog open={example !== null} onOpenChange={open => {if(!open)setExample(null);}}><DialogContent><DialogHeader><DialogTitle>{example === null ? null : displayCentralName(t, example)}</DialogTitle><DialogDescription>{t('web.central.example.preview')}</DialogDescription></DialogHeader><p>{t('web.central.example.body')}</p><p className="meridian-example-note">{t('web.central.example.mockNote')}</p></DialogContent></Dialog></SurfaceErrorBoundary>
  </div>;
}
