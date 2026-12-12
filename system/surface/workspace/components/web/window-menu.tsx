import type { Dispatch } from 'react';
import { Maximize2, Minus, PanelsTopLeft, Expand, X, MoveUpRight } from 'lucide-react';
import { DropdownMenuItem, DropdownMenuSeparator } from '@/components/ui/dropdown-menu';
import type { WindowState, WindowAction } from '@/lib/web/windows';
export function WindowMenu({ win, dispatch }: { win: WindowState; dispatch: Dispatch<WindowAction> }) {
 return <><DropdownMenuItem onSelect={() => dispatch({ type: 'restore', appId: win.appId })}><MoveUpRight aria-hidden="true"/>Restaurar</DropdownMenuItem><DropdownMenuItem onSelect={() => dispatch({ type: 'compact', appId: win.appId })}><PanelsTopLeft aria-hidden="true"/>Modo compacto</DropdownMenuItem><DropdownMenuItem onSelect={() => dispatch({ type: 'maximize', appId: win.appId })}><Maximize2 aria-hidden="true"/>{win.mode === 'maximized' ? 'Retornar ao modo anterior' : 'Maximizar'}</DropdownMenuItem><DropdownMenuItem onSelect={() => dispatch({ type: 'minimize', appId: win.appId })}><Minus aria-hidden="true"/>Minimizar</DropdownMenuItem><DropdownMenuItem onSelect={() => dispatch({ type: 'immersive', appId: win.appId })}><Expand aria-hidden="true"/>{win.mode === 'immersive' ? 'Sair do modo imersivo' : 'Modo imersivo'}</DropdownMenuItem><DropdownMenuSeparator/><DropdownMenuItem onSelect={() => dispatch({ type: 'close', appId: win.appId })}><X aria-hidden="true"/>Fechar</DropdownMenuItem></>;
}
