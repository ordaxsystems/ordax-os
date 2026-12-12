import type { WebAppId } from './model';

export type WindowMode = 'normal' | 'maximized' | 'compact' | 'minimized' | 'immersive';
export type WindowState = { id: string; appId: WebAppId; x: number; y: number; width: number; height: number; mode: WindowMode; previousMode: Exclude<WindowMode, 'minimized' | 'immersive'>; layer: number };
export type WindowAction = { type: 'open'; appId: WebAppId } | { type: 'focus' | 'close' | 'minimize' | 'maximize' | 'compact' | 'immersive' | 'restore'; appId: WebAppId } | { type: 'geometry'; appId: WebAppId; x: number; y: number; width?: number; height?: number } | { type: 'desktop' } | { type: 'arrange' } | { type: 'compact-all' };
// Only user-opened windows are real session windows; never pre-open demo apps.
export const initialWindows: WindowState[] = [];
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
// previousMode is the mode restore returns to. Entering compact/minimized/
// immersive records the mode being left; transient modes keep the recorded
// return instead of erasing it, so restore never invents maximized.
const compactWindow = (win: WindowState): WindowState => win.mode === 'compact' ? win : { ...win, mode: 'compact', previousMode: win.mode === 'normal' || win.mode === 'maximized' ? win.mode : win.previousMode };
export function windowReducer(state: WindowState[], action: WindowAction): WindowState[] {
  const nextLayer = Math.max(0, ...state.map(win => win.layer)) + 1;
  // Compact-all tiles visible windows only; minimized windows stay minimized.
  if (action.type === 'compact-all') return state.map(win => win.mode === 'minimized' ? win : compactWindow(win));
  if (action.type === 'desktop') return state.map(win => win.mode === 'minimized' || win.mode === 'compact' ? win : ({ ...win, previousMode: win.mode === 'immersive' ? win.previousMode : win.mode, mode: 'minimized' }));
  if (action.type === 'arrange') {
    const visible = state.filter(win => win.mode === 'normal' || win.mode === 'maximized');
    const columns = Math.min(3, visible.length || 1), rows = Math.max(1, Math.ceil(visible.length / columns));
    return state.map(win => { const i = visible.findIndex(item => item.id === win.id); return i < 0 ? win : { ...win, mode: 'normal', previousMode: 'normal', x: 1 + i % columns * 98 / columns, y: 1 + Math.floor(i / columns) * 98 / rows, width: 98 / columns - 1, height: 98 / rows - 1 }; });
  }
  const existing = state.find(win => win.appId === action.appId);
  if (!existing && action.type === 'open') return [...state, { id: `web-${action.appId}`, appId: action.appId, x: 8 + state.length % 4 * 4, y: 8 + state.length % 4 * 4, width: 66, height: 75, mode: 'maximized', previousMode: 'normal', layer: nextLayer }];
  if (action.type === 'close') return state.filter(win => win.appId !== action.appId);
  return state.map(win => {
    if (win.appId !== action.appId) return win;
    if (action.type === 'focus') return { ...win, layer: nextLayer };
    // Restore returns to the recorded mode: a compact pane expands back to
    // the normal/maximized mode it came from, and a window minimized from
    // compact returns to compact. Only a compact pane whose recorded return
    // is itself compact (reached via immersive) expands to maximized.
    if (action.type === 'open' || action.type === 'restore') return { ...win, layer: nextLayer, mode: win.mode === 'compact' && win.previousMode === 'compact' ? 'maximized' : win.mode === 'minimized' || win.mode === 'compact' || win.mode === 'immersive' ? win.previousMode : win.mode };
    if (action.type === 'minimize') return { ...win, mode: 'minimized', previousMode: win.mode === 'minimized' || win.mode === 'immersive' ? win.previousMode : win.mode };
    if (action.type === 'compact') return compactWindow(win);
    if (action.type === 'maximize') return { ...win, layer: nextLayer, mode: win.mode === 'maximized' ? win.previousMode : 'maximized', previousMode: win.mode === 'maximized' || win.mode === 'minimized' || win.mode === 'immersive' ? win.previousMode : win.mode };
    if (action.type === 'immersive') return { ...win, layer: nextLayer, mode: win.mode === 'immersive' ? win.previousMode : 'immersive', previousMode: win.mode === 'immersive' || win.mode === 'minimized' ? win.previousMode : win.mode };
    if (action.type === 'geometry' && win.mode === 'normal') {
      const requestedWidth = action.width ?? win.width, requestedHeight = action.height ?? win.height;
      if (![action.x, action.y, requestedWidth, requestedHeight].every(Number.isFinite)) return win;
      // A size change anchors the opposite edge: growth stops at the stage
      // edge instead of shifting the window. An unchanged size is a move,
      // so the position clamps inside the stage instead.
      const resizingWidth = requestedWidth !== win.width, resizingHeight = requestedHeight !== win.height;
      let x = clamp(action.x, 0, 74), y = clamp(action.y, 0, 75);
      const width = clamp(requestedWidth, 26, resizingWidth ? 100 - x : 98);
      const height = clamp(requestedHeight, 25, resizingHeight ? 100 - y : 98);
      if (!resizingWidth) x = clamp(action.x, 0, 100 - width);
      if (!resizingHeight) y = clamp(action.y, 0, 100 - height);
      return { ...win, width, height, x, y };
    }
    return win;
  });
}
