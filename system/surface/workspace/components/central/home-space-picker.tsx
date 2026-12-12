import { useEffect, useId, useState } from 'react';
import { ArrowUpRight, Layers3 } from 'lucide-react';
import { deriveAuthorizedSpaces } from '../../../../services/spaces/authorized-view.mjs';
import { meridianHomeContextKey } from '../../../ui/meridian-home-context.mjs';
import { useWebAccount } from './account-context';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';
import { useWebI18n } from './preferences-context';

// Navigation context only: the Account-owned selection runtime validates the
// current subject and catalog. No local persistence or permission grant.
export function HomeSpacePicker({ onManage }: { onManage: () => void }) {
  const { session, identity, authorized, offline } = useWebAccount();
  const { t } = useWebI18n();
  const selectId = useId();
  const [error, setError] = useState<string | null>(null);
  const active = authorized.activeSpace;
  const choices = authorized.ready
    ? authorized.visibleSpaces.filter(space => space.state === 'active') : [];

  useEffect(() => { setError(null); }, [identity.state, identity.subjectId, active?.id, offline]);

  function choose(spaceId: string) {
    setError(null);
    // Verify again at the click boundary; UI renders can precede revocation.
    if (session.surface.getSnapshot().connectivity === 'offline') {
      setError('shell.home.spacePicker.error.offline');
      return;
    }
    const liveIdentity = session.identity.getSnapshot();
    const live = deriveAuthorizedSpaces(
      liveIdentity, session.spaces.getSnapshot(), session.selection.getSnapshot(),
    );
    // A queued change from an old render must not select or clear a Space in
    // a different account or previously selected Space. The same canonical
    // context key already scopes the entire Web workspace.
    if (!live.ready || !authorized.ready
      || meridianHomeContextKey(liveIdentity, live.activeSpace)
        !== meridianHomeContextKey(identity, active)) {
      setError('shell.home.spacePicker.error.contextChanged');
      return;
    }
    try {
      if (spaceId === '') session.selection.clear();
      else {
        const liveSpaces: typeof authorized.visibleSpaces = live.visibleSpaces;
        const match = liveSpaces.find(space => space.id === spaceId && space.state === 'active');
        if (!match) throw new Error('Space no longer authorized');
        session.selection.select(match.id);
      }
    } catch {
      setError('shell.home.spacePicker.error.failed');
    }
  }

  return <div className="meridian-context meridian-home-space-picker" role="group" aria-label={t('shell.home.spacePicker.aria')}>
    <Layers3 aria-hidden="true"/>
    <div className="meridian-home-space-picker-body">
      <label htmlFor={selectId}>{t('shell.home.spacePicker.label')}</label>
      {authorized.ready && !offline && choices.length === 0
        ? <p className="meridian-home-space-picker-empty" role="status">{t('shell.home.spacePicker.empty')}<small>{t('shell.home.spacePicker.emptyDetail')}</small></p>
        : <><select id={selectId} data-home-space-picker-select="" value={active?.id ?? ''} disabled={offline || !authorized.ready || choices.length === 0} onChange={event => choose(event.currentTarget.value)}>
        <option value="">{offline ? t('home.status.network.disconnected') : authorized.ready ? t('shell.home.spacePicker.choose') : t('shell.home.spacePicker.loading')}</option>
        {choices.map(space => <option key={space.id} value={space.id}>{isolateDisplayText(space.name)}</option>)}
      </select>
      <small>{t('shell.home.spacePicker.note')}</small></>}
      {error && <small role="alert" className="meridian-home-space-picker-error">{t(error)}</small>}
    </div>
    <button type="button" onClick={onManage} title={t('shell.home.spacePicker.manage')} aria-label={t('shell.home.spacePicker.manage')}>{authorized.ready && !offline && choices.length === 0 ? <span>{t('shell.home.spacePicker.consult')}</span> : null}<ArrowUpRight size="1.0625rem" aria-hidden="true"/></button>
  </div>;
}
