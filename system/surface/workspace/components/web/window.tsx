import { useRef, type CSSProperties, type Dispatch, type PointerEvent, type RefObject } from 'react';
import { Minus, Maximize2, Minimize2, X, Grip, PanelsTopLeft, MoreHorizontal, MoveUpRight } from 'lucide-react';
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { WindowMenu } from './window-menu';
import { Button } from '@/components/ui/button';
import { getWebApp } from '@/lib/web/model';
import type { WindowState, WindowAction } from '@/lib/web/windows';
import { AppIcon } from './primitives';
import { AppContent, type Appearance } from './app-content';
import { createTitlebarDoubleClickGuard } from '../../../../services/surface/titlebar-double-click.mjs';
import { useWebI18n } from '../central/preferences-context';

type Props = { primaryPane: RefObject<HTMLDivElement | null>; window: WindowState; compactIndex: number; compactVisible: boolean; active: boolean; dispatch: Dispatch<WindowAction>; appearance: Appearance; onAppearance: (value: Appearance) => void };
type Drag = { pointerId: number; startX: number; startY: number; x: number; y: number; width: number; height: number; containerWidth: number; containerHeight: number; resize: boolean; moved: boolean };
export function AppWindow({ window: win, compactIndex, compactVisible, active, dispatch, appearance, onAppearance, primaryPane }: Props) {
  const { t } = useWebI18n();
  const app = getWebApp(win.appId);
  const appName = t(app.nameId);
  const root = useRef<HTMLElement>(null);
  const drag = useRef<Drag | null>(null);
  const titlebarDoubleClick = useRef(createTitlebarDoubleClickGuard());
  function start(e: PointerEvent<HTMLElement>, resize = false) {
    // Right/middle clicks and pen barrel buttons never move or resize.
    if (e.button !== 0) return;
    // A second pointer must not steal or restart an in-flight drag.
    if (drag.current) return;
    if (!resize && (e.target as HTMLElement).closest('button')) return;
    if (win.mode !== 'normal' || (!resize && getComputedStyle(e.currentTarget).cursor !== 'move')) { if (!resize) titlebarDoubleClick.current.recordPress(win.appId, false); return; }
    const bounds = primaryPane.current?.getBoundingClientRect();
    if (!bounds || !bounds.width || !bounds.height) return;
    drag.current = { pointerId: e.pointerId, startX: e.clientX, startY: e.clientY, x: win.x, y: win.y, width: win.width, height: win.height, containerWidth: bounds.width, containerHeight: bounds.height, resize, moved: false };
    e.currentTarget.setPointerCapture(e.pointerId);
    dispatch({ type: 'focus', appId: win.appId });
  }
  function move(e: PointerEvent<HTMLElement>) {
    const data = drag.current;
    if (!data || data.pointerId !== e.pointerId) return;
    // Same 3px threshold as the Native titlebar: a focus click with jitter
    // must not move the window.
    if (!data.moved && Math.abs(e.clientX - data.startX) + Math.abs(e.clientY - data.startY) < 3) return;
    data.moved = true;
    const dx = (e.clientX - data.startX) / data.containerWidth * 100;
    const dy = (e.clientY - data.startY) / data.containerHeight * 100;
    dispatch({ type: 'geometry', appId: win.appId, x: data.resize ? data.x : data.x + dx, y: data.resize ? data.y : data.y + dy, width: data.resize ? data.width + dx : data.width, height: data.resize ? data.height + dy : data.height });
  }
  function end(e: PointerEvent<HTMLElement>) {
    const data = drag.current;
    if (!data || data.pointerId !== e.pointerId) return;
    drag.current = null;
    if (!data.resize) titlebarDoubleClick.current.recordPress(win.appId, data.moved);
    // Geometry commits live during the drag, so a cancelled gesture (the
    // browser taking the pointer over) must revert to the drag origin,
    // exactly like the Native titlebar. Pointer-up keeps the new geometry.
    if (e.type === 'pointercancel' && data.moved) {
      dispatch({ type: 'geometry', appId: win.appId, x: data.x, y: data.y, width: data.width, height: data.height });
    }
  }
  const style = { '--window-x': `${win.x}%`, '--window-y': `${win.y}%`, '--window-width': `${win.width}%`, '--window-height': `${win.height}%`, '--window-layer': win.layer + 5, '--compact-index': compactIndex } as CSSProperties;
  return <section ref={root} aria-label={t('web.shell.window.aria', { app: appName })} className={`web-window ${active ? 'web-window-active' : ''} web-window-${win.mode} ${win.mode === 'compact' && !compactVisible ? 'web-compact-hidden' : ''}`} data-instance={win.id} style={style} onFocusCapture={() => { if (!active) dispatch({ type: 'focus', appId: win.appId }); }} onPointerDown={() => { if (!active) dispatch({ type: 'focus', appId: win.appId }); }}>
    <header className="web-window-titlebar" tabIndex={0} role="group" aria-label={t('surface.window.move', { app: appName })} onKeyDown={e => { if (!e.altKey || win.mode !== 'normal' || (e.target as HTMLElement).closest('button')) return; const dx = e.key === 'ArrowRight' ? 3 : e.key === 'ArrowLeft' ? -3 : 0; const dy = e.key === 'ArrowDown' ? 3 : e.key === 'ArrowUp' ? -3 : 0; if (!dx && !dy) return; e.preventDefault(); dispatch({ type: 'geometry', appId: win.appId, x: win.x + dx, y: win.y + dy, width: win.width, height: win.height }); }} onPointerDown={start} onPointerMove={move} onPointerUp={end} onPointerCancel={end} onDoubleClick={e => { if (e.currentTarget.contains(e.target as Node) && !(e.target as HTMLElement).closest('button') && titlebarDoubleClick.current.accepts(win.appId, e.button)) dispatch({ type: 'maximize', appId: win.appId }); }}><span><AppIcon id={win.appId} small/><h2 className="web-window-title-text">{appName}</h2><small>{t('web.shell.window.sessionResource')}</small></span><div><DropdownMenu><DropdownMenuTrigger asChild><Button variant="ghost" size="icon" aria-label={t('web.shell.window.menuAria', { app: appName })} title={t('web.shell.windowOptions')}><MoreHorizontal aria-hidden="true"/></Button></DropdownMenuTrigger><DropdownMenuContent className="web-window-menu" onPointerDown={e => e.stopPropagation()} onDoubleClick={e => e.stopPropagation()}><WindowMenu win={win} dispatch={dispatch}/></DropdownMenuContent></DropdownMenu><Button variant="ghost" size="icon" aria-label={win.mode === 'compact' ? t('web.shell.window.detachApp', { app: appName }) : t('web.shell.window.compactApp', { app: appName })} title={win.mode === 'compact' ? t('web.shell.window.detach') : t('web.shell.compactMode')} onClick={() => dispatch({ type: win.mode === 'compact' ? 'restore' : 'compact', appId: win.appId })}>{win.mode === 'compact' ? <MoveUpRight aria-hidden="true"/> : <PanelsTopLeft aria-hidden="true"/>}</Button><Button variant="ghost" size="icon" aria-label={t('surface.window.minimize', { app: appName })} title={t('web.shell.minimize')} onClick={() => dispatch({ type: 'minimize', appId: win.appId })}><Minus aria-hidden="true"/></Button><Button variant="ghost" size="icon" className="web-maximize-control" aria-label={(win.mode === 'maximized') ? t('surface.window.restore', { app: appName }) : t('surface.window.maximize', { app: appName })} title={(win.mode === 'maximized') ? t('web.shell.restore') : t('web.shell.maximize')} onClick={() => dispatch({ type: 'maximize', appId: win.appId })}>{(win.mode === 'maximized') ? <Minimize2 aria-hidden="true"/> : <Maximize2 aria-hidden="true"/>}</Button><Button className="web-window-close" variant="ghost" size="icon" aria-label={t('surface.window.close', { app: appName })} title={t('meridian.text.0726')} onClick={() => dispatch({ type: 'close', appId: win.appId })}><X aria-hidden="true"/></Button></div></header>
    <div className="web-window-content"><AppContent id={win.appId} appearance={appearance} onAppearance={onAppearance} onOpen={appId => dispatch({ type: 'open', appId })}/></div>
    {win.mode === 'normal' && <Button variant="ghost" size="icon" className="web-window-resize" aria-label={t('web.shell.window.resizeApp', { app: appName })} title={t('web.shell.window.resize')} onPointerDown={e => start(e, true)} onPointerMove={move} onPointerUp={end} onPointerCancel={end} onKeyDown={e => { if (e.key === 'Escape' && drag.current?.resize) { e.preventDefault(); const origin = drag.current; drag.current = null; dispatch({ type: 'geometry', appId: win.appId, x: origin.x, y: origin.y, width: origin.width, height: origin.height }); return; } if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return; e.preventDefault(); dispatch({ type: 'geometry', appId: win.appId, x: win.x, y: win.y, width: win.width + (e.key === 'ArrowRight' ? 3 : e.key === 'ArrowLeft' ? -3 : 0), height: win.height + (e.key === 'ArrowDown' ? 3 : e.key === 'ArrowUp' ? -3 : 0) }); }}><Grip aria-hidden="true"/></Button>}
  </section>;
}