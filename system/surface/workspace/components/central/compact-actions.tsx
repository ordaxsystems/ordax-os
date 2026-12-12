import { MoreHorizontal } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import type { DesktopAction } from './desktop-state';
import type { WindowControl } from './window-layer';
import { useWebI18n } from './preferences-context';
import { displayCentralName } from './config';

type Props = {
  title: string;
  controls: readonly WindowControl[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAction: (action: DesktopAction) => void;
};

// Presentation only: the existing WindowLayer owns controls, focus and dispatch.
export function CompactActions({ title, controls, open, onOpenChange, onAction }: Props) {
  const { t } = useWebI18n();
  return <DropdownMenu modal={false} open={open} onOpenChange={onOpenChange}>
    <DropdownMenuTrigger asChild><Button variant="ghost" size="icon" aria-label={t('web.central.compact.moreActionsLabel', { title: displayCentralName(t, title) })} title={t('web.central.compact.moreActions')} onClick={() => onOpenChange(true)}><MoreHorizontal aria-hidden="true"/></Button></DropdownMenuTrigger>
    <DropdownMenuContent align="end" sideOffset={6} className="compact-actions-menu">{controls.map(control => <DropdownMenuItem key={control.id} onClick={() => onAction(control.action)}><control.icon aria-hidden="true"/>{control.title}</DropdownMenuItem>)}</DropdownMenuContent>
  </DropdownMenu>;
}
