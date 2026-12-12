import { lazy, Suspense, useEffect, useRef, useState, type Dispatch, type CSSProperties } from 'react';
import { ChevronDown, ChevronUp, Copy, Minus, PanelBottom, Square, X, type LucideIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import type { PresentationProps } from './desktop';
import { WindowContent } from './window-content';
import { SurfaceErrorBoundary } from './error-boundary';
import type { DesktopAction, DesktopState } from './desktop-state';
import { WindowAppIcon } from './primitives';
import { runWorkspaceActionWithDeadline } from '../../lib/action-deadline.mjs';
import { useWebI18n } from './preferences-context';
import { displayCentralName } from './config';

export type WindowControl = { id: string; label: string; title: string; icon: LucideIcon; action: DesktopAction; expanded?: boolean };

// Stable module identity. No dropdown code is loaded before the first compact app.
const CompactActions = lazy(() => runWorkspaceActionWithDeadline(() => import('./compact-actions')).then(module => ({ default: module.CompactActions })));

function ExpandCompactAction({ title, dispatch, failed = false }: { title: string; dispatch: Dispatch<DesktopAction>; failed?: boolean }) {
  const { t } = useWebI18n();
  return <><Button variant="ghost" size="icon" aria-label={t('web.central.window.expandLabel', { title: displayCentralName(t, title) })} title={failed ? t('web.central.window.actionsUnavailableTitle') : t('web.central.window.actionsLoadingTitle')} onClick={() => dispatch({ type: 'restore', title })}><Copy aria-hidden="true"/></Button>{failed && <span className="sr-only" role="status">{t('web.central.window.actionsLoadFailed')}</span>}</>;
}

type Props = PresentationProps & { state: DesktopState; dispatch: Dispatch<DesktopAction> };

// One stable parent keeps each app mounted through view and window-mode changes.
export function WindowLayer({ state, dispatch, ...presentation }: Props) {
  const { t } = useWebI18n();
  const layer = useRef<HTMLDivElement>(null);
  // One explicit close operation survives a compact-window layout transition.
  const [openCompactMenuId, setOpenCompactMenuId] = useState<string | null>(null);
  const previousActive = useRef<string | null>(null);
  const panes = useRef(new Map<string, HTMLElement>());
  const compact = state.windows.filter(w => !w.minimized && w.mode === 'compact');
  const regular = state.windows.filter(w => !w.minimized && w.mode !== 'compact').at(-1);
  const activeWindow = state.windows.find(w => w.title === state.active);
  useEffect(() => {
    if (state.active) {
      const pane = panes.current.get(state.active);
      if (pane && !pane.contains(document.activeElement)) pane.focus({ preventScroll: true });
    }
    else if (previousActive.current) {
      const tasks = layer.current?.parentElement?.querySelectorAll<HTMLButtonElement>('[data-window-restore]');
      const task = Array.from(tasks ?? []).find(node => node.dataset.windowRestore === previousActive.current && node.getClientRects().length > 0);
      const home = Array.from(layer.current?.parentElement?.querySelectorAll<HTMLButtonElement>('[data-window-home]') ?? []).find(node => node.getClientRects().length > 0);
      (task ?? home)?.focus({ preventScroll: true });
    }
    previousActive.current = state.active;
    // Minimizing/closing a non-active pane (or collapsing the compact strip)
    // hides or removes the focused control without changing the active
    // window; the effect must still run so focus returns to the active pane
    // instead of being dropped on <body>.
  }, [state.active, activeWindow, state.windows, state.compactCollapsed]);
  return <div ref={layer} className="workspace-windows" role="group" aria-label={t('web.central.window.groupAria')} data-compact-count={compact.length} style={{ '--compact-columns': Math.max(1, compact.length) } as CSSProperties}>
    {state.windows.map(window => {
      const selected = window.mode === 'compact' || window.title === regular?.title;
      const collapsed = window.mode === 'compact' && state.compactCollapsed;
      const displayTitle = displayCentralName(t, window.title);
      const controls: WindowControl[] = [
        ...(window.mode === 'compact' ? [{ id: 'toggle-compact', label: t(collapsed ? 'web.central.window.expandPanelLabel' : 'web.central.window.collapsePanelLabel', { title: displayTitle }), title: collapsed ? t('web.central.window.expandPanel') : t('web.central.window.collapsePanel'), icon: collapsed ? ChevronUp : ChevronDown, action: { type: 'toggle-compact' as const, collapsed: !collapsed }, expanded: !collapsed }] : []),
        { id: 'minimize', label: t('surface.window.minimize', { app: displayTitle }), title: t('web.central.window.minimize'), icon: Minus, action: { type: 'minimize', title: window.title } },
        { id: 'compact', label: window.mode === 'compact' ? t('web.central.window.expandLabel', { title: displayTitle }) : t('web.central.window.compactLabel', { title: displayTitle }), title: window.mode === 'compact' ? t('web.central.window.expand') : t('web.central.window.compactMode'), icon: window.mode === 'compact' ? Copy : PanelBottom, action: { type: window.mode === 'compact' ? 'restore' : 'compact', title: window.title } },
        ...(window.mode !== 'compact' ? [{ id: 'maximize', label: t(window.mode === 'maximized' ? 'surface.window.restore' : 'surface.window.maximize', { app: displayTitle }), title: window.mode === 'maximized' ? t('web.central.window.restoreSize') : t('web.central.window.maximize'), icon: window.mode === 'maximized' ? Copy : Square, action: { type: 'maximize' as const, title: window.title } }] : []),
      ];
      return <section key={window.title} ref={node => { if (node) panes.current.set(window.title, node); else panes.current.delete(window.title); }} role="region" tabIndex={-1}
        aria-label={t('web.central.window.aria', { title: displayTitle })} className="desktop-window workspace-window" hidden={window.minimized || !selected}
        style={window.mode === 'compact' ? { '--compact-column': compact.findIndex(pane => pane.title === window.title) + 1 } as CSSProperties : undefined} data-compact-selected={window.title === state.compactActive} data-mode={window.mode} data-active={state.active === window.title} data-maximized={window.mode === 'maximized'} data-collapsed={collapsed}
        onFocus={() => { if (state.active !== window.title) dispatch({ type: 'focus', title: window.title }); }}
        onPointerDown={() => { if (state.active !== window.title) dispatch({ type: 'focus', title: window.title }); }}>
        <header className="desktop-titlebar">
          <SurfaceErrorBoundary label={t('web.central.error.area.windowHeader', { title: displayTitle })} fallback={() => <><span className="desktop-window-title"><span title={displayTitle}>{displayTitle}</span></span><div className="desktop-window-controls"><Button variant="ghost" size="icon" className="window-close" aria-label={t('surface.window.close', { app: displayTitle })} title={t('meridian.text.0726')} onClick={() => dispatch({ type: 'close', title: window.title })}><X aria-hidden="true"/></Button></div></>}>
          <span className="desktop-window-title" data-switchable={window.mode === 'compact' && compact.length > 1 && window.title === state.compactActive}><span className="desktop-window-mark" aria-hidden="true"><WindowAppIcon title={window.title}/></span><h2 className="desktop-window-title-text" title={displayTitle}>{displayTitle}</h2>{window.mode === 'compact' && compact.length > 1 && window.title === state.compactActive && <select className="compact-window-switcher" aria-label={t('web.central.window.compactSwitcherAria')} value={window.title} onChange={event => { setOpenCompactMenuId(null); dispatch({ type: 'focus', title: event.target.value }); }}>{compact.map(pane => <option key={pane.title} value={pane.title}>{displayCentralName(t, pane.title)}</option>)}</select>}</span>
          <div className="desktop-window-controls">
            <div className="window-secondary-actions">{controls.map(control => <Button key={control.id} variant="ghost" size="icon" aria-label={control.label} aria-expanded={control.expanded} title={control.title} onClick={() => dispatch(control.action)}><control.icon aria-hidden="true"/></Button>)}</div>
            {window.mode === 'compact' && <div className="compact-actions-overflow"><SurfaceErrorBoundary label={t('web.central.error.area.compactActions')} fallback={() => <ExpandCompactAction title={window.title} dispatch={dispatch} failed/>}><Suspense fallback={<ExpandCompactAction title={window.title} dispatch={dispatch}/>}><CompactActions title={window.title} controls={controls} open={openCompactMenuId === window.title} onOpenChange={open => setOpenCompactMenuId(open ? window.title : null)} onAction={action => { setOpenCompactMenuId(null); dispatch(action); }}/></Suspense></SurfaceErrorBoundary></div>}
            <Button variant="ghost" size="icon" className="window-close" aria-label={t('surface.window.close', { app: displayTitle })} title={t('meridian.text.0726')} onClick={() => dispatch({ type: 'close', title: window.title })}><X aria-hidden="true"/></Button>
          </div>
          </SurfaceErrorBoundary>
        </header>
        <div className="desktop-window-body" hidden={collapsed}>
          <WindowContent {...presentation} title={window.title} initialPrompt={window.initialPrompt} open={title => dispatch({ type: 'open', title })}/>
        </div>
      </section>;
    })}
  </div>;
}
