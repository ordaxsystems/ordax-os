import { UsersRound } from 'lucide-react';
import { useLayoutEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { createScopedMemberActionAttempts } from '../../../../services/spaces/member-action-attempts.mjs';
import { createMemberPageAnchors } from '../../../../services/spaces/member-page-anchors.mjs';
import type { validateSpaceMembersPage } from '../../../../contracts/space-members.mjs';
import type { validateSpaceActorCapability } from '../../../../contracts/space-actor-capability.mjs';
import { useWebAccount } from './account-context';
import { runWorkspaceActionWithDeadline } from '../../lib/action-deadline.mjs';
import './space-members-panel.css';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';
import { useWebI18n } from './preferences-context';

type SpaceMember = ReturnType<typeof validateSpaceMembersPage>['members'][number];
type ActorCapability = ReturnType<typeof validateSpaceActorCapability>;
type LoadState = 'idle' | 'loading' | 'ready' | 'error';
type ActionRole = 'admin' | 'member' | 'viewer';
type ActionKind = 'change-role' | 'suspend' | 'reactivate' | 'remove';

const roleLabelIds: Readonly<Record<string, string>> = Object.freeze({
  owner: 'account.spaces.access.owner',
  admin: 'web.spaces.members.role.admin',
  member: 'account.spaces.access.member',
  viewer: 'web.spaces.members.role.viewer',
});
const stateLabelIds: Readonly<Record<string, string>> = Object.freeze({ active: 'account.spaces.state.active', suspended: 'web.spaces.members.state.suspended' });

function isProjectedActionAllowed(member: SpaceMember, action: ActionKind, role?: ActionRole) {
  if (action === 'change-role') {
    return role !== undefined && role !== member.role && member.actions.canChangeRole && member.actions.assignableRoles.includes(role);
  }
  if (action === 'suspend') return member.actions.canSuspend;
  if (action === 'reactivate') return member.actions.canReactivate;
  return member.actions.canRemove;
}

export function SpaceMembersPanel() {
  const { authorized, identity, members, actorCapability, membershipActions, offline } = useWebAccount();
  const { t } = useWebI18n();
  const subjectId = identity.state === 'signed-in' ? identity.subjectId : null;
  const spaceId = authorized.activeSpace?.id ?? null;
  const activeSpaceName = authorized.activeSpace?.name ?? null;
  // A committed view context, not a second membership or capability cache.
  // Layout effects invalidate old async completions before the next view paints.
  const currentContext = useRef({ subjectId, spaceId, offline, members, actorCapability, membershipActions });
  const membersReadGeneration = useRef(0);
  const membersReadInFlight = useRef<{ spaceId: string; cursor: string | null; append: boolean } | null>(null);
  const capabilityReadGeneration = useRef(0);
  const attempts = useRef(createScopedMemberActionAttempts(() => crypto.randomUUID()));
  const pageAnchors = useRef(createMemberPageAnchors());
  const lastKnownSubject = useRef<string | null>(subjectId);
  const actionGeneration = useRef(0);
  const pendingAction = useRef(false);
  const [items, setItems] = useState<readonly SpaceMember[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [windowCursor, setWindowCursor] = useState<string | null>(null);
  const [loadState, setLoadState] = useState<LoadState>('idle');
  const [capabilityState, setCapabilityState] = useState<LoadState>('idle');
  const [capability, setCapability] = useState<ActorCapability | null>(null);
  const [actionPending, setActionPending] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  async function readPage(targetSpaceId: string, cursor: string | null, append: boolean) {
    const pending = membersReadInFlight.current;
    if (pending?.spaceId === targetSpaceId && pending.cursor === cursor && pending.append === append) return;
    const generation = ++membersReadGeneration.current;
    const isCurrent = () => {
      const current = currentContext.current;
      return current.subjectId === subjectId
        && current.spaceId === targetSpaceId
        && !current.offline
        && current.members === members
        && membersReadGeneration.current === generation;
    };
    membersReadInFlight.current = { spaceId: targetSpaceId, cursor, append };
    setLoadState('loading');
    try {
      const page = await runWorkspaceActionWithDeadline(() => members.list({ spaceId: targetSpaceId, cursor }));
      if (!isCurrent()) return;
      pageAnchors.current.record({ cursor, members: page.members, append });
      setItems(previous => append ? [...previous, ...page.members] : page.members);
      setNextCursor(page.nextCursor);
      setLoadState('ready');
    } catch {
      if (!isCurrent()) return;
      setLoadState('error');
    } finally {
      if (isCurrent()) membersReadInFlight.current = null;
    }
  }

  async function readCapability(targetSpaceId: string) {
    const generation = ++capabilityReadGeneration.current;
    const isCurrent = () => {
      const current = currentContext.current;
      return current.subjectId === subjectId
        && current.spaceId === targetSpaceId
        && !current.offline
        && current.actorCapability === actorCapability
        && capabilityReadGeneration.current === generation;
    };
    setCapabilityState('loading');
    setCapability(null);
    try {
      const value = await runWorkspaceActionWithDeadline(() => actorCapability.read({ spaceId: targetSpaceId }));
      if (!isCurrent()) return;
      setCapability(value);
      setCapabilityState('ready');
    } catch {
      if (!isCurrent()) return;
      setCapabilityState('error');
    }
  }

  async function reloadRemoteState(targetSpaceId: string, cursor: string | null = null) {
    // Re-query only this page window. Never mix pre-mutation rows with fresh results.
    membersReadGeneration.current += 1;
    membersReadInFlight.current = null;
    pageAnchors.current.reset();
    setWindowCursor(cursor);
    setItems([]);
    setNextCursor(null);
    await Promise.all([
      readPage(targetSpaceId, cursor, false),
      readCapability(targetSpaceId),
    ]);
  }

  async function runAction(action: ActionKind, member: SpaceMember, role?: ActionRole) {
    if (spaceId === null || subjectId === null || offline || identity.state !== 'signed-in'
      || authorized.activeSpace?.id !== spaceId || capabilityState !== 'ready'
      || capability?.spaceId !== spaceId || capability.userId !== subjectId
      || capability.state !== 'active' || !capability.canManageMembers
      || pendingAction.current || actionPending !== null
      || !isProjectedActionAllowed(member, action, role)) return;
    const generation = actionGeneration.current;
    const isCurrent = () => {
      const current = currentContext.current;
      return current.subjectId === subjectId
        && current.spaceId === spaceId
        && !current.offline
        && current.membershipActions === membershipActions
        && current.actorCapability === actorCapability
        && actionGeneration.current === generation;
    };
    const returnCursor = pageAnchors.current.cursorFor(member.userId);
    const key = [action, member.userId, role ?? null].join(':');
    pendingAction.current = true;
    setActionPending(key);
    setActionError(null);
    setActionNotice(null);
    // The capability displayed when the page was loaded may have been revoked.
    // Re-read the existing Account port immediately before any mutation. A
    // failed authorization read cannot create an idempotency attempt or write.
    setCapabilityState('loading');
    let mutationStarted = false;
    try {
      const verified = await runWorkspaceActionWithDeadline(() => actorCapability.read({ spaceId }));
      if (!isCurrent()) return;
      if (verified.spaceId !== spaceId || verified.userId !== subjectId) {
        setCapability(null);
        setCapabilityState('error');
        setActionError('web.spaces.members.errorConfirmPermission');
        return;
      }
      setCapability(verified);
      setCapabilityState('ready');
      if (verified.state !== 'active' || !verified.canManageMembers) {
        setActionError('web.spaces.members.errorRevoked');
        return;
      }
      // The server remains the final authority if row-level grants changed
      // after this check. Retain the original idempotency key for uncertain
      // attempts, and never submit automatically.
      const attempt = attempts.current.begin({ subjectId, spaceId, action, targetUserId: member.userId, role: role ?? null });
      mutationStarted = true;
      if (action === 'change-role' && role) await runWorkspaceActionWithDeadline(() => membershipActions.changeMemberRole(spaceId, member.userId, role, attempt.idempotencyKey));
      else if (action === 'suspend') await runWorkspaceActionWithDeadline(() => membershipActions.suspendMember(spaceId, member.userId, attempt.idempotencyKey));
      else if (action === 'reactivate') await runWorkspaceActionWithDeadline(() => membershipActions.reactivateMember(spaceId, member.userId, attempt.idempotencyKey));
      else if (action === 'remove') await runWorkspaceActionWithDeadline(() => membershipActions.removeMember(spaceId, member.userId, attempt.idempotencyKey));
      attempt.confirm();
      if (isCurrent()) {
        await reloadRemoteState(spaceId, returnCursor);
        if (isCurrent()) setActionNotice('web.spaces.members.noticeConfirmed');
      }
    } catch {
      if (isCurrent()) {
        if (!mutationStarted) {
          setCapability(null);
          setCapabilityState('error');
          setActionError('web.spaces.members.errorRevalidate');
        } else {
          setActionError('web.spaces.members.errorNotConfirmed');
          await readCapability(spaceId);
        }
      }
    } finally {
      if (isCurrent()) {
        pendingAction.current = false;
        setActionPending(null);
      }
    }
  }

  // A lost connection is not a sign-out: retain uncertain retry keys in memory.
  // Forget keys on an explicit sign-out or a confirmed account change only.
  useLayoutEffect(() => {
    if (identity.state === 'signed-out'
      || (subjectId !== null && lastKnownSubject.current !== null && lastKnownSubject.current !== subjectId)) {
      attempts.current.clear();
    }
    if (identity.state === 'signed-out') lastKnownSubject.current = null;
    else if (subjectId !== null) lastKnownSubject.current = subjectId;
  }, [identity.state, subjectId]);
  useLayoutEffect(() => {
    currentContext.current = { subjectId, spaceId, offline, members, actorCapability, membershipActions };
    membersReadGeneration.current += 1;
    membersReadInFlight.current = null;
    pageAnchors.current.reset();
    capabilityReadGeneration.current += 1;
    actionGeneration.current += 1;
    pendingAction.current = false;
    setItems([]);
    setNextCursor(null);
    setWindowCursor(null);
    setCapability(null);
    setActionError(null);
    setActionNotice(null);
    setActionPending(null);
    if (spaceId === null || offline) {
      setLoadState('idle');
      setCapabilityState('idle');
      return;
    }
    void Promise.all([
      readPage(spaceId, null, false),
      readCapability(spaceId),
    ]);
  }, [spaceId, subjectId, offline, members, actorCapability, membershipActions]);

  if (spaceId === null) return null;

  const initialLoading = loadState === 'loading' && items.length === 0;
  const loadingMore = loadState === 'loading' && items.length > 0;
  // The actor capability is advisory UI data; only the current signed-in subject
  // and authorized Space can enable actions, and the server remains authoritative.
  const capabilityCurrent = capabilityState === 'ready' && capability?.spaceId === spaceId
    && capability.userId === subjectId && identity.state === 'signed-in' && !offline;
  const canManageMembers = capabilityCurrent && capability.state === 'active' && capability.canManageMembers === true;
  return <section className="meridian-space-members" aria-labelledby="space-members-title">
    <header>
      <span className="meridian-space-symbol"><UsersRound aria-hidden="true"/></span>
      <div><small>{t('web.spaces.members.kicker')}</small><h3 id="space-members-title">{activeSpaceName ? isolateDisplayText(activeSpaceName) : activeSpaceName}</h3><p>{t('web.spaces.members.intro')}</p></div>
    </header>
    {!offline && <div className="meridian-space-members-capability" data-state={capabilityState}>
      {capabilityState === 'loading' ? <span role="status">{t('web.spaces.members.capabilityLoading')}</span>
        : capabilityState === 'error' ? <><span>{t('web.spaces.members.capabilityError')}</span><Button variant="outline" onClick={() => void readCapability(spaceId)}>{t('settings.display.host.retry')}</Button></>
        : capabilityCurrent ? <span>{t('web.spaces.members.yourRole', { role: t(roleLabelIds[capability.role] ?? 'web.spaces.members.role.unknown') })} {t(canManageMembers ? 'web.spaces.members.manageAuthorized' : capability.state === 'suspended' ? 'web.spaces.members.suspendedAccess' : 'web.spaces.members.readOnly')}</span>
        : capabilityState === 'ready' ? <span>{t('web.spaces.members.capabilityInvalid')}</span> : null}
    </div>}
    {actionError && <div className="meridian-space-members-action-error" role="alert">{t(actionError)}</div>}
    {actionNotice && <p className="meridian-space-members-confirmation" role="status">{t(actionNotice)}</p>}
    {offline ? <div className="meridian-space-members-state" role="status"><strong>{t('home.status.network.disconnected')}</strong><span>{t('web.spaces.members.offlineNote')}</span></div>
      : initialLoading ? <div className="meridian-space-members-state" role="status"><strong>{t('web.spaces.members.loading')}</strong><span>{t('web.spaces.members.loadingNote')}</span></div>
      : loadState === 'error' && items.length === 0 ? <div className="meridian-space-members-state" role="alert"><strong>{t('web.spaces.members.loadError')}</strong><span>{t('web.spaces.members.loadErrorNote')}</span><Button variant="outline" onClick={() => void readPage(spaceId, windowCursor, false)}>{t('settings.display.host.retry')}</Button>{windowCursor !== null && <Button variant="outline" onClick={() => { setActionNotice(null); void reloadRemoteState(spaceId); }}>{t('web.spaces.members.backToStart')}</Button>}</div>
      : <>
        {items.length > 0 ? <div className="meridian-space-members-list" role="list" aria-label={t('web.spaces.members.loadedAria')} aria-busy={loadingMore}>{items.map(member => {
          const memberRole = String(member.role);
          const memberState = String(member.state);
          const actions = member.actions;
          // The current role is displayed separately. A change selector must
          // never pretend that a current, non-assignable role is its first option.
          const assignableRoles = actions.assignableRoles.filter((role: ActionRole) => role !== member.role);
          const editable = canManageMembers && ((actions.canChangeRole && assignableRoles.length > 0) || actions.canSuspend || actions.canReactivate || actions.canRemove);
          return <article key={member.userId} role="listitem" className="meridian-space-member-row" data-state={memberState}>
            <span className="meridian-space-member-avatar" aria-hidden="true"><UsersRound aria-hidden="true"/></span>
            <div className="meridian-space-member-identity"><strong>{isolateDisplayText(member.userId)}</strong><small>{t('web.spaces.members.accountId')}</small></div>
            <span className="meridian-space-member-role">{t(roleLabelIds[memberRole] ?? 'web.spaces.members.role.unknown')}</span>
            <span className="meridian-space-member-state">{t(stateLabelIds[memberState] ?? 'web.spaces.members.state.unknown')}</span>
            {editable && <div className="meridian-space-member-actions" role="group" aria-label={t('web.spaces.members.actionsFor', { userId: member.userId })}>
              {actions.canChangeRole && assignableRoles.length > 0 && <label><span>{t('web.spaces.members.changeRole')}</span><select value="" disabled={actionPending !== null} aria-label={t('web.spaces.members.changeRoleFor', { userId: member.userId })} onChange={event => void runAction('change-role', member, event.currentTarget.value as ActionRole)}><option value="" disabled>{t('web.spaces.members.chooseRole')}</option>{assignableRoles.map((role: ActionRole) => <option key={role} value={role}>{t(roleLabelIds[role])}</option>)}</select></label>}
              {actions.canSuspend && <Button variant="outline" disabled={actionPending !== null} onClick={() => void runAction('suspend', member)}>{t('web.spaces.members.suspend')}</Button>}
              {actions.canReactivate && <Button variant="outline" disabled={actionPending !== null} onClick={() => void runAction('reactivate', member)}>{t('web.spaces.members.reactivate')}</Button>}
              {actions.canRemove && <Button variant="outline" disabled={actionPending !== null} onClick={() => { if (window.confirm(t('web.spaces.members.removeConfirm', { userId: member.userId, spaceName: activeSpaceName ?? '' }))) void runAction('remove', member); }}>{t('meridian.text.0894')}</Button>}
            </div>}
            {/* A manager whose row projection grants nothing must see why the
                row has no actions instead of a silent gap next to editable
                rows. The reason stays with the server projection; authority
                is never inferred from the member role here. */}
            {canManageMembers && !editable && <span className="meridian-space-member-no-actions">{t('web.spaces.members.noActions')}</span>}
          </article>;
        })}</div>
          : <div className="meridian-space-members-state" role="status"><strong>{t(windowCursor === null ? 'web.spaces.members.noneReturned' : 'web.spaces.members.noneInSegment')}</strong><span>{t('web.spaces.members.emptyNote')}</span></div>}
        <footer>
          <span>{t(items.length === 1 ? 'web.spaces.members.loadedOne' : 'web.spaces.members.loadedOther', { count: items.length })}{nextCursor ? ` · ${t('web.spaces.members.moreResults')}` : ''}</span>
          {windowCursor !== null && <span className="meridian-space-members-window">{t('web.spaces.members.segmentNote')}</span>}
          {loadState === 'error' && items.length > 0 && <span role="alert">{t('web.spaces.members.pageError')}</span>}
          {/* Not disabled while loading: disabling the focused button drops
              keyboard focus to <body>; readPage already dedupes the same
              in-flight page, so a repeat click cannot append twice. */}
          {nextCursor && <Button variant="outline" disabled={actionPending !== null} aria-busy={loadingMore || undefined} onClick={() => void readPage(spaceId, nextCursor, true)}>{t(loadingMore ? 'web.spaces.members.loadingMore' : loadState === 'error' ? 'web.spaces.members.retryPage' : 'web.spaces.members.loadMore')}</Button>}
          {loadState !== 'loading' && <Button variant="outline" disabled={actionPending !== null} onClick={() => { if (!membersReadInFlight.current && !pendingAction.current) { setActionNotice(null); void reloadRemoteState(spaceId, windowCursor); } }}>{t(windowCursor === null ? 'ownerApps.docs.refresh' : 'web.spaces.members.refreshSegment')}</Button>}
          {windowCursor !== null && loadState !== 'loading' && <Button variant="outline" disabled={actionPending !== null} onClick={() => { if (!membersReadInFlight.current && !pendingAction.current) { setActionNotice(null); void reloadRemoteState(spaceId); } }}>{t('web.spaces.members.backToStart')}</Button>}
        </footer>
      </>}
  </section>;
}
