import { type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { useWebAccount } from './account-context';
import { SpaceMembersPanel } from './space-members-panel';
import { SpaceProfileAppsPanel } from './space-profile-apps';
import { useWebI18n } from './preferences-context';

// The operational Spaces view must never substitute a fictitious collection
// for the authorized account or imply that example members are real.
export function SpacesExperience({ children, onOpen }: { children: ReactNode; onOpen: (title: string) => void }) {
  const { authorized, identity, catalog, offline } = useWebAccount();
  const { t } = useWebI18n();
  const accountStateLabel = t(offline ? 'web.spaces.accountState.offline'
    : identity.state === 'signed-out' ? 'web.spaces.accountState.signedOut'
    : authorized.ready ? 'web.spaces.accountState.confirmed'
    : identity.state === 'signed-in' ? (catalog.state === 'loading' ? 'web.spaces.accountState.loading' : 'web.spaces.accountState.unavailable')
    : 'web.spaces.accountState.unconfirmed');

  return <div className="meridian-spaces-experience">
    <div className="meridian-spaces-context">
      <span><strong>{t('web.spaces.heading')}</strong><small>{accountStateLabel}</small></span>
      {!authorized.ready && <div className="meridian-spaces-context-actions">
        <Button variant="outline" onClick={() => onOpen('Minha conta')}>{t('web.spaces.openAccount')}</Button>
      </div>}
    </div>
    {children}
    <SpaceProfileAppsPanel/>
    <SpaceMembersPanel/>
    <details className="meridian-integration-note"><summary><span className="meridian-integration-status">{t('web.spaces.partiallyConnected')}</span> {t('web.spaces.pendingIntegrations')}</summary><p>{t('web.spaces.integrationNote')}</p></details>
  </div>;
}
