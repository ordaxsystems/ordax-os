import { useRef, useState } from 'react';
import { Pencil, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { HOME_SHORTCUTS_PREFERENCE_ID, readFavoriteShortcutIds } from '../../../../services/preferences/home-shortcuts.mjs';
import { useWebPreferences } from './preferences-context';
import { favorites, getWindowTitle } from './config';
import { AppIcon, Panel } from './primitives';

// Display names for the shortcut identities from home-shortcuts; the
// stored ids and window-title identity stay unchanged.
// Destination labels come from their existing owners (shell.nav.*,
// app.*.title, terminal.title); no second destination catalog.
const FAVORITE_NAME_IDS: Readonly<Record<string, string>> = Object.freeze({
  projects: 'shell.nav.destination.projects', files: 'app.files.title', internet: 'shell.nav.destination.internet',
  store: 'app.store.title', 'editor-3d': 'shell.nav.destination.editor3d', terminal: 'terminal.title',
});

// Both Home and the Apps window consume the same preference; no installed-app state.
// Display copy follows the regional locale preference; the canonical
// destination name still owns window identity via getWindowTitle(item.name).
export function FavoriteShortcutsPanel({ onOpen, className, showHelp = false }: { onOpen: (name: string) => void; className?: string; showHelp?: boolean }) {
  const { snapshot, persistence, setFavoriteShortcut, t } = useWebPreferences();
  const favoriteName = (item: { id: string; name: string }) => { const id = FAVORITE_NAME_IDS[item.id]; return id ? t(id) : item.name; };
  const selected = new Set(readFavoriteShortcutIds(snapshot[HOME_SHORTCUTS_PREFERENCE_ID]));
  const [editing, setEditing] = useState(false);
  const opener = useRef<HTMLButtonElement | null>(null);
  function edit(button: HTMLButtonElement) { opener.current = button; setEditing(true); }
  return <><Panel className={className} title={t('webFavorites.title')} actionControl={<Button variant="ghost" className="panel-action" aria-label={t('webFavorites.editAria')} onClick={event => edit(event.currentTarget)}><Pencil aria-hidden="true"/>{t('notes.edit')}</Button>}>
    {showHelp && <p className="service-state">{t('webFavorites.help')}</p>}
    {selected.size === 0 && <p className="service-state">{t('webFavorites.empty')}</p>}
    <div className="favorite-grid">{favorites.filter(item => selected.has(item.id)).map(item => <Button variant="ghost" className="favorite-tile" key={item.id} onClick={() => onOpen(getWindowTitle(item.name))}><AppIcon icon={item.icon} tone={item.tone}/><span>{favoriteName(item)}</span></Button>)}<Button variant="ghost" className="favorite-tile" aria-label={t('webFavorites.addAria')} onClick={event => edit(event.currentTarget)}><Plus className="size-6 text-muted-foreground" aria-hidden="true"/><span>{t('home.apps.add')}</span></Button></div>
    {persistence === 'session-only' && <p className="service-state" role="status">{t('webFavorites.sessionOnly')}</p>}
  </Panel><Dialog open={editing} onOpenChange={setEditing}><DialogContent onCloseAutoFocus={event => { event.preventDefault(); if (opener.current?.isConnected && opener.current.getClientRects().length) opener.current.focus({ preventScroll: true }); }}><DialogHeader><DialogTitle>{t('webFavorites.dialogTitle')}</DialogTitle><DialogDescription>{t('webFavorites.dialogDescription')}</DialogDescription></DialogHeader>
    <div className="favorite-choices">{favorites.map(item => <label key={item.id} className="favorite-choice"><input type="checkbox" checked={selected.has(item.id)} onChange={event => setFavoriteShortcut(item.id, event.target.checked)}/><AppIcon icon={item.icon} tone={item.tone}/><span>{favoriteName(item)}</span></label>)}</div>
    <p className="service-state" role="status">{t(persistence === 'session-only' ? 'webFavorites.persistence.session-only' : persistence === 'saved' ? 'webFavorites.persistence.saved' : persistence === 'pending' ? 'webFavorites.persistence.pending' : 'webFavorites.persistence.not-written')}</p>
    <Button onClick={() => setEditing(false)}>{t('webFavorites.done')}</Button>
  </DialogContent></Dialog></>;
}
