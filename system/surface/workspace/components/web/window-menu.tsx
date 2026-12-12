import type { Dispatch } from 'react';
import { Maximize2, Minus, PanelsTopLeft, Expand, X, MoveUpRight } from 'lucide-react';
import { DropdownMenuItem, DropdownMenuSeparator } from '@/components/ui/dropdown-menu';
import type { WindowState, WindowAction } from '@/lib/web/windows';
import { useWebI18n } from '../central/preferences-context';
export function WindowMenu({ win, dispatch }: { win: WindowState; dispatch: Dispatch<WindowAction> }) {
 const { t } = useWebI18n();
 return <><DropdownMenuItem onSelect={() => dispatch({ type: 'restore', appId: win.appId })}><MoveUpRight aria-hidden="true"/>{t('web.shell.restore')}</DropdownMenuItem><DropdownMenuItem onSelect={() => dispatch({ type: 'compact', appId: win.appId })}><PanelsTopLeft aria-hidden="true"/>{t('web.shell.compactMode')}</DropdownMenuItem><DropdownMenuItem onSelect={() => dispatch({ type: 'maximize', appId: win.appId })}><Maximize2 aria-hidden="true"/>{win.mode === 'maximized' ? t('web.shell.windowMenu.returnPrevious') : t('web.shell.maximize')}</DropdownMenuItem><DropdownMenuItem onSelect={() => dispatch({ type: 'minimize', appId: win.appId })}><Minus aria-hidden="true"/>{t('web.shell.minimize')}</DropdownMenuItem><DropdownMenuItem onSelect={() => dispatch({ type: 'immersive', appId: win.appId })}><Expand aria-hidden="true"/>{win.mode === 'immersive' ? t('web.shell.windowMenu.exitImmersive') : t('web.shell.windowMenu.immersive')}</DropdownMenuItem><DropdownMenuSeparator/><DropdownMenuItem onSelect={() => dispatch({ type: 'close', appId: win.appId })}><X aria-hidden="true"/>{t('meridian.text.0726')}</DropdownMenuItem></>;
}
