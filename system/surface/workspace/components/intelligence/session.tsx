import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef, type ReactNode } from 'react';
import { activeEntry, flowFor, initialSession, sessionReducer, type SessionAction, type SessionState } from '@/lib/intelligence/session';
import { classify, entryTitle, type ResultEntry } from '@/lib/intelligence/demo';
import { useWebI18n } from '../central/preferences-context';
import { askIntelligence } from '@/lib/intelligence/ai.functions';
import { createUnsavedExitGuard } from '../../../../services/surface/unsaved-exit-guard.mjs';
import { prefersReducedMotion } from '../../../ui/motion-preference.mjs';

type Ctx = { state: SessionState; dispatch: (a: SessionAction) => void; submit: (prompt: string) => void };
const SessionContext = createContext<Ctx | null>(null);
const reduced = () => typeof window !== 'undefined' && prefersReducedMotion(window);

/** Owns the one Intelligence session; every presentation reads it, so results survive switching between them. */
export function IntelligenceSessionProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(sessionReducer, initialSession);
  const { t } = useWebI18n();
  const ref = useRef(state); ref.current = state;
  const timers = useRef<number[]>([]);
  const submitting = useRef(false);
  useEffect(() => () => timers.current.forEach(t => window.clearTimeout(t)), []);

  // The composer draft lives in this session owner; closing or reloading
  // with it unsent asks first. Submitting clears it, so clean exits pass.
  const draft = state.draft;
  useEffect(() => {
    if (!draft.trim()) return;
    const guard = createUnsavedExitGuard(window, () => true);
    return () => guard.dispose();
  }, [draft]);

  const submit = useCallback((raw: string) => {
    const prompt = raw.trim(); const s = ref.current;
    // Synchronous guard: stage state alone lets two submits in the same tick
    // both arm timers and both fire the live ask; the reducer only dedupes
    // the state transition, not these side effects.
    if (!prompt || s.stage || submitting.current) return;
    submitting.current = true;
    const flow = flowFor(s, prompt);
    const step = reduced() ? 80 : flow.length === 2 ? 300 : 520;
    const current = activeEntry(s);
    const live = flow.length !== 2 && classify(prompt) === 'unknown';
    dispatch({ type: 'begin', prompt });
    flow.slice(1).forEach((st, k) => timers.current.push(window.setTimeout(() => dispatch({ type: 'stage', stage: st }), (k + 1) * step)));
    const id = `r${Date.now()}`;
    const shown = new Promise<void>(res => timers.current.push(window.setTimeout(() => { submitting.current = false; dispatch({ type: 'complete', prompt, id }); res(); }, flow.length * step)));
    if (live) {
      const apply = (ai: NonNullable<ResultEntry['ai']>) => void shown.then(() => dispatch({ type: 'ai', id, ai }));
      askIntelligence({ data: { prompt: prompt.slice(0, 2000), ...(current ? { context: entryTitle(current, t).slice(0, 300) } : {}) } })
        .then(r => apply(r.ok ? { state: 'ready', ...r.reply } : { state: 'error', answer: '', steps: [], errorId: r.messageId }))
        .catch(() => apply({ state: 'error', answer: '', steps: [], errorId: 'web.aura.ai.connectionFailed' }));
    }
  }, [t]);

  const active = activeEntry(state);
  const phase = active?.mission?.phase; const step = active?.mission?.step; const activeId = active?.id;
  useEffect(() => {
    if (!activeId || phase !== 'running') return;
    const t = window.setTimeout(() => dispatch({ type: 'mission', id: activeId, action: 'advance' }), reduced() ? 300 : 1300);
    return () => window.clearTimeout(t);
  }, [activeId, phase, step]);

  const value = useMemo(() => ({ state, dispatch, submit }), [state, submit]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
export function useIntelligenceSession() {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error('IntelligenceSessionProvider is missing');
  return ctx;
}
