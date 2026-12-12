import { projectSidebarAccount, sidebarAccountMarkup } from "../../../ui/sidebar-account.mjs";
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { ArrowUpRight, Settings, ShieldCheck, WalletCards, RefreshCw, Monitor, LogOut, UserRound, ChevronRight, CircleHelp, type LucideIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getWindowIcon, unavailableServiceMessage, displayCentralName, type IconTone } from './config';
import { useWebI18n } from './preferences-context';
import { useWebAccount } from './account-context';
import { runWorkspaceActionWithDeadline } from '../../lib/action-deadline.mjs';
import { PRODUCT_FAMILY_PUBLIC_ENDPOINTS } from '../../../../contracts/product-family.mjs';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';

const accountManagementUrl = new URL('/conta/', PRODUCT_FAMILY_PUBLIC_ENDPOINTS.site.origin).href;
export function AppIcon({ icon: Icon, tone }: { icon: LucideIcon; tone: IconTone }) {
  return <span className="app-icon" data-tone={tone}><Icon aria-hidden="true"/></span>;
}
export function WindowAppIcon({ title }: { title: string }) { const Icon = getWindowIcon(title); return <Icon aria-hidden="true"/>; }
export function Avatar() { const { t } = useWebI18n(); const { displayName, initials } = useWebAccount(id => t(id)); return <span className="avatar" role="img" aria-label={isolateDisplayText(displayName)}>{initials ? isolateDisplayText(initials) : <UserRound aria-hidden="true"/>}</span>; }
export function Panel({ title, action, actionControl, onAction, children, className = '' }: { title: string; action?: ReactNode; actionControl?: ReactNode; onAction?: () => void; children: ReactNode; className?: string }) {
  return <section className={`os-panel ${className}`}><div className="panel-heading"><h2>{title}</h2>{actionControl ?? (action && <Button variant="ghost" className="panel-action" onClick={onAction}>{action}</Button>)}</div>{children}</section>;
}

export function AccountCard({ onOpen, onNotifications }: { onOpen: () => void; onNotifications: () => void }) {
  const { t } = useWebI18n();
  const { identity, offline } = useWebAccount();
  const view = projectSidebarAccount(identity, offline, id => t(id));
  return <div onClick={event => {
    const target = event.target as HTMLElement;
    if (target.closest('[data-sidebar-account-open]')) onOpen();
    else if (target.closest('[data-sidebar-notifications]')) onNotifications();
  }} dangerouslySetInnerHTML={{ __html: sidebarAccountMarkup(view) }}/>;
}

// Commands delegate to the existing identity-actions port; no local authentication.
export function AccountPanel({ onOpen }: { onOpen?: (title: string) => void } = {}) {
  const { identity, offline } = useWebAccount();
  // Account operations, errors and pending state are scoped to this subject
  // and session availability, not retained across an expired or replaced login.
  const sessionKey = JSON.stringify([identity.state, identity.subjectId, offline]);
  return <ScopedAccountPanel key={sessionKey} onOpen={onOpen}/>;
}

function ScopedAccountPanel({ onOpen }: { onOpen?: (title: string) => void }) {
  const { t } = useWebI18n();
  const { session, identity, actions, catalog, displayName, offline, authorized } = useWebAccount(id => t(id));
  const registrationHint = useId();
  const signInHint = useId();
  const [pending, setPending] = useState(false);
  const inFlight = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  // Error state holds a message id, resolved in the active locale at render.
  const [error, setError] = useState<string | null>(null);
  async function perform(action?: 'sign-in' | 'sign-out' | 'register') {
    if (inFlight.current) return;
    if (session.surface.getSnapshot().connectivity === 'offline') {
      setError('web.central.account.error.offline');
      return;
    }
    if (action !== undefined) {
      // A click from a stale painted view must not reuse old sign-in/out
      // availability. The identity-actions port remains authoritative.
      const liveIdentity = session.identity.getSnapshot();
      const allowed = session.actions.getSnapshot().supportedActions.includes(action);
      const expectedState = action === 'sign-out' ? 'signed-in' : 'signed-out';
      if (!allowed || liveIdentity.state !== expectedState
        || liveIdentity.subjectId !== identity.subjectId) {
        setError('web.central.account.error.stateChanged');
        return;
      }
    }
    inFlight.current = true;
    setPending(true); setError(null);
    try { if (action) await runWorkspaceActionWithDeadline(() => session.actions.execute(action)); else await runWorkspaceActionWithDeadline(() => session.refresh()); }
    catch { if (mounted.current) setError('web.central.account.error.operationFailed'); }
    finally { inFlight.current = false; if (mounted.current) setPending(false); }
  }
  return <Panel title={displayCentralName(t, 'Minha conta')} className="meridian-account-panel"><div className="account-service-content">
    <p className="account-page-intro">{t('web.central.account.intro')}</p>
    <section className="account-overview" aria-label={t('web.central.account.identitySessionAria')}>
      <div className="account-service-profile"><Avatar/><div><p className="meridian-eyebrow">{t('web.central.account.eyebrow')}</p><h3>{isolateDisplayText(displayName)}</h3><span className="account-service-state" data-state={offline ? "offline" : identity.state}>{offline ? t('sidebar.account.offline') : identity.state === "signed-in" ? t('web.central.account.state.connected') : identity.state === "signed-out" ? t('web.central.account.state.signedOut') : t('web.central.account.state.unavailable')}</span><p className="project-meta">{offline ? t('web.central.account.meta.offline') : identity.state === 'signed-in' ? t('web.central.account.meta.signedIn') : identity.state === 'signed-out' ? t('web.central.account.meta.signedOut') : t('web.central.account.meta.unavailable')}</p></div></div>
      <div className="account-portal-access"><a className="account-portal-primary" href={accountManagementUrl} target="_blank" rel="noopener noreferrer">{t('web.central.account.manage')}<ArrowUpRight size="1.125rem" aria-hidden="true"/><span className="sr-only">{t('web.central.account.opensNewTabSuffix')}</span></a><p>{t('web.central.account.portalNote')}</p></div>
    </section>
    <div className="account-page-grid"><section className="account-page-section" aria-labelledby="account-management-title"><header><h3 id="account-management-title">{t('web.central.account.identityProtection')}</h3><p>{t('web.central.account.identityProtectionNote')}</p></header><nav aria-label={t('web.central.account.manageNavAria')}>{[{id:'dados-pessoais',title:t('meridian.text.0109'),description:t('web.central.account.link.personal.description'),icon:UserRound},{id:'seguranca',title:t('web.central.account.link.security.title'),description:t('web.central.account.link.security.description'),icon:ShieldCheck},{id:'privacidade',title:t('web.central.account.link.privacy.title'),description:t('web.central.account.link.privacy.description'),icon:WalletCards},{id:'suporte',title:t('web.central.account.link.help.title'),description:t('web.central.account.link.help.description'),icon:CircleHelp}].map(item=><a key={item.id} className="account-management-link" href={accountManagementUrl+'#'+item.id} target="_blank" rel="noopener noreferrer"><span className="account-feature-icon"><item.icon size="1.25rem" aria-hidden="true"/></span><span><strong>{item.title}</strong><small>{item.description}</small></span><ArrowUpRight size="1.0625rem" aria-hidden="true"/><span className="sr-only">{t('web.central.account.opensPortalNewTab')}</span></a>)}</nav></section>
    <section className="account-page-section account-session-section" aria-labelledby="account-session-title"><header><h3 id="account-session-title">{t('web.central.account.inBrowser')}</h3><p>{t('web.central.account.inBrowserNote')}</p></header><dl className="account-session-facts"><div><dt>{t('web.central.account.environment')}</dt><dd><Monitor size="0.9375rem" aria-hidden="true"/>{t('web.central.account.web')}</dd></div><div><dt>{t('web.central.account.currentSpace')}</dt><dd>{identity.state !== 'signed-in' ? t('web.central.account.space.noSession')
          : !authorized.ready ? catalog.state === 'error' ? t('web.central.account.space.serviceUnavailable') : t('web.central.account.space.accessUnconfirmed')
          : authorized.activeSpace ? isolateDisplayText(authorized.activeSpace.name) : t('web.central.account.space.noneSelected')}</dd></div></dl>{onOpen && <div className="account-local-shortcuts"><button onClick={()=>onOpen('Espaços')}><WalletCards size="1.0625rem" aria-hidden="true"/>{t('web.central.account.mySpaces')}<ChevronRight size="1rem" aria-hidden="true"/></button><button onClick={()=>onOpen('Configurações')}><Settings size="1.0625rem" aria-hidden="true"/>{t('web.central.account.webPreferences')}<ChevronRight size="1rem" aria-hidden="true"/></button></div>}<div className="account-service-actions">
      <Button variant="outline" disabled={pending || offline} onClick={() => void perform()}><RefreshCw size="1rem" aria-hidden="true"/>{pending ? t('account.spaces.refreshing') : t('web.central.connection.refresh')}</Button>
      {identity.state === 'signed-out' && <Button disabled={pending || offline || !actions.supportedActions.includes('sign-in')} aria-describedby={!actions.supportedActions.includes('sign-in') ? signInHint : undefined} onClick={() => void perform('sign-in')}>{t('account.action.signIn')}</Button>}
      {identity.state === 'signed-out' && <Button variant="outline" disabled={pending || offline || !actions.supportedActions.includes('register')} aria-describedby={!actions.supportedActions.includes('register') ? registrationHint : undefined} onClick={() => void perform('register')}>{t('account.action.register')}</Button>}
      {identity.state === 'signed-in' && actions.supportedActions.includes('sign-out') && <Button variant="ghost" className="account-service-signout" disabled={pending || offline} onClick={() => void perform('sign-out')}><LogOut size="1rem" aria-hidden="true"/>{t('meridian.text.0229')}</Button>}
    </div></section></div>
    {identity.state === 'signed-out' && !actions.supportedActions.includes('sign-in') && <p className="meridian-integration-status" id={signInHint}>{t('web.central.account.signInUnavailable')}</p>}
    {identity.state === 'signed-out' && !actions.supportedActions.includes('register') && <p className="meridian-integration-status" id={registrationHint}>{t('web.central.account.registerUnavailable')}</p>}
    {error && <p role="alert" className="project-meta">{t(error)}</p>}
    <section className="account-resources" aria-labelledby="account-resources-title"><header><h3 id="account-resources-title">{t('web.central.account.resources')}</h3><p>{t('web.central.account.resources.note')}</p></header><div className="account-service-pending" role="group" aria-label={t('web.central.account.resources.pendingAria')}><section><div className="account-resource-heading"><h4>{t('home.status.storage.label')}</h4><span className="meridian-integration-status">{t('web.central.account.resources.integrationPending')}</span></div><p>{unavailableServiceMessage(t, 'storage')}</p><a href={accountManagementUrl+'#consumo'} target="_blank" rel="noopener noreferrer">{t('web.central.account.resources.usageLimits')}<ArrowUpRight size="1rem" aria-hidden="true"/><span className="sr-only">{t('web.central.account.opensNewTabSuffix')}</span></a></section><section><div className="account-resource-heading"><h4>{t('web.central.account.resources.planBilling')}</h4><span className="meridian-integration-status">{t('web.central.account.resources.integrationPending')}</span></div><p>{t('web.central.account.resources.planNote')}</p><a href={accountManagementUrl+'#assinatura'} target="_blank" rel="noopener noreferrer">{t('web.central.account.resources.planSubscription')}<ArrowUpRight size="1rem" aria-hidden="true"/><span className="sr-only">{t('web.central.account.opensNewTabSuffix')}</span></a></section></div></section>
  </div></Panel>;
}
