import { useEffect, useRef, useState } from 'react';
import { AssetImage } from '@/components/asset-image';
import { Plus, Mic, ArrowUp, History, Settings2, X, RotateCcw, Paperclip, Maximize2, Copy, Check, FileDown } from 'lucide-react';
import { toast } from 'sonner';
import { entryToText, exportEntryPdf } from '@/lib/intelligence/export';
import { copyText } from '@/lib/clipboard.mjs';
import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { demoCommands, entryTitle, stages } from '@/lib/intelligence/demo';
import { useWebI18n } from '../central/preferences-context';
import { activeEntry } from '@/lib/intelligence/session';
import { ResultRenderer, DemoTag } from './results';
import { useIntelligenceSession } from './session';
import mark from '@ordax-brand/ordax-symbol.png';
import { isolateDisplayText } from '../../../../services/i18n/interpolation.mjs';
import { shouldSubmitTextInputOnEnter } from '../../../ui/keyboard-submit.mjs';

export type Presentation = 'page' | 'panel' | 'compact';

/**
 * One Intelligence experience, rendered responsively per presentation.
 * page = expanded central area · panel = contextual side panel · compact = embedded card (Home, Studio).
 * State lives in IntelligenceSessionProvider, so all presentations show the same session.
 */
export function IntelligenceSurface({ presentation = 'page', onOpenStudio, onExpand }: { presentation?: Presentation; onOpenStudio?: (() => void) | undefined; onExpand?: (() => void) | undefined }) {
  const { state, dispatch, submit } = useIntelligenceSession();
  const { t, locale } = useWebI18n();
  const input = useRef<HTMLTextAreaElement>(null);
  const active = activeEntry(state);
  const exportable = !!active && (active.kind !== 'unknown' || active.ai?.state === 'ready');
  const busy = state.stage !== null;
  const mode = busy ? 'processing' : active ? 'result' : 'rest';
  const compact = presentation === 'compact';
  const wasBusy = useRef(busy);
  const exporting = useRef(false);
  const exportPdf = () => {
    if (!active || exporting.current) return;
    exporting.current = true;
    void exportEntryPdf(active, t, locale).then(() => toast.success(t('web.aura.surface.toast.pdfExported'), { id: 'intelligence-export-pdf' }), () => toast.error(t('web.aura.surface.toast.pdfFailed'), { id: 'intelligence-export-pdf', duration: 8000, closeButton: true })).finally(() => { exporting.current = false; });
  };
  // Copy confirmation lives on the button itself, not only in a toast that
  // expires: copying is guarded against double activation without disabling
  // the button (which would drop keyboard focus), and a result that lands
  // after the user moved to another entry is never announced as if it
  // belonged to what is on screen now. copyText is the single clipboard
  // owner and reports honestly whether the copy happened.
  const [copyState, setCopyState] = useState<{ id: string; state: 'copying' | 'copied' | 'failed' } | null>(null);
  const activeId = useRef<string | null>(null);
  activeId.current = active?.id ?? null;
  const copyPhase = active && copyState?.id === active.id ? copyState.state : null;
  const copyResult = () => {
    if (!active || copyPhase === 'copying') return;
    const entry = active;
    setCopyState({ id: entry.id, state: 'copying' });
    void copyText(entryToText(entry, t, locale)).then(copied => {
      if (activeId.current !== entry.id) return;
      if (copied) {
        setCopyState({ id: entry.id, state: 'copied' });
        toast.success(t('web.aura.surface.toast.copied'), { id: 'intelligence-copy-result' });
      } else {
        setCopyState({ id: entry.id, state: 'failed' });
        toast.error(t('web.aura.surface.toast.copyFailed'), { id: 'intelligence-copy-result', duration: 8000, closeButton: true });
      }
    });
  };
  useEffect(() => { if (wasBusy.current && !busy && presentation !== 'compact') input.current?.focus({ preventScroll: true }); wasBusy.current = busy; }, [busy, presentation]);
  useEffect(() => { const el = input.current; if (!el) return; el.style.height = 'auto'; el.style.height = `${el.scrollHeight}px`; }, [state.draft]);

  const composer = <form className="oi-composer" onSubmit={e => { e.preventDefault(); submit(state.draft); }}>
    <Button type="button" variant="ghost" size="icon" disabled aria-label={t('web.aura.surface.attach.aria')} title={t('web.aura.surface.attach.title')}><Plus aria-hidden="true"/></Button>
    <textarea ref={input} rows={1} spellCheck={true} aria-label={t('web.aura.surface.composer.aria')} placeholder={active ? t('web.aura.surface.composer.placeholderContinue') : t('web.aura.surface.composer.placeholder')} value={state.draft} onChange={e => dispatch({ type: 'draft', value: e.target.value })} onKeyDown={e => { if (shouldSubmitTextInputOnEnter(e.nativeEvent) && !e.shiftKey) { e.preventDefault(); submit(state.draft); } }}/>
    <Button type="button" variant="ghost" size="icon" disabled aria-label={t('web.aura.surface.voice.aria')} title={t('web.aura.surface.voice.title')}><Mic aria-hidden="true"/></Button>
    <Button type="submit" size="icon" className="oi-send" disabled={!state.draft.trim() || busy} aria-label={t('web.aura.surface.send.aria')}><ArrowUp aria-hidden="true"/></Button>
  </form>;

  const historyMenu = <DropdownMenu><DropdownMenuTrigger asChild><Button variant="ghost" size="icon" aria-label={t('web.aura.surface.history.aria')} title={t('web.aura.surface.history.title')}><History aria-hidden="true"/></Button></DropdownMenuTrigger><DropdownMenuContent align="end" className="oi-history"><DropdownMenuLabel>{t('web.aura.surface.history.label')}</DropdownMenuLabel>{state.entries.length === 0 ? <DropdownMenuItem disabled>{t('web.aura.surface.history.empty')}</DropdownMenuItem> : state.entries.map(e => <DropdownMenuItem key={e.id} onSelect={() => dispatch({ type: 'select', id: e.id })}>{isolateDisplayText(entryTitle(e, t))}{e.id === state.activeId ? t('web.aura.surface.history.currentSuffix') : ''}</DropdownMenuItem>)}</DropdownMenuContent></DropdownMenu>;
  const expand = onExpand && <Button variant="ghost" size="icon" aria-label={t('web.aura.surface.expand.aria')} title={t('web.aura.surface.expand.title')} onClick={onExpand}><Maximize2 aria-hidden="true"/></Button>;

  const processing = <div className="oi-processing" aria-live="polite">
    <span className="oi-sim-tag">{t('web.aura.surface.processing.tag')}</span>
    <h2>{t('web.aura.surface.processing.title')}</h2><p className="oi-pending">“{state.pending}”</p>
    <ol className="oi-stages" role="list">{stages.map((s, k) => { const idx = stages.findIndex(x => x.id === state.stage); return <li key={s.id} className={k < idx ? 'done' : k === idx ? 'current' : ''} aria-current={k === idx ? 'step' : undefined}><span/>{t(s.labelId)}</li>; })}</ol>
    {!compact && <small>{t('web.aura.surface.processing.note')}</small>}
  </div>;

  if (compact) return <div className={`oi-surface oi-compact oi-${mode}`} role="group" aria-label="OrdaX Intelligence">
    <header className="oi-compact-head"><AssetImage src={mark} alt="" width={36} height={36}/><div><span>OrdaX Intelligence</span><strong>{active ? isolateDisplayText(entryTitle(active, t)) : t('web.aura.surface.question')}</strong></div>{expand}</header>
    {busy ? processing : active ? <p className="oi-compact-note">{t('web.aura.surface.compact.ready')} <button type="button" onClick={onExpand}>{t('web.aura.surface.compact.view')}</button></p> : null}
    {composer}
    <p className="oi-foot"><Paperclip aria-hidden="true"/>{t('web.aura.surface.compact.foot')}</p>
  </div>;

  return <div className={`oi-surface oi-${presentation} oi-${mode}`}>
    <div className="oi-atmosphere" aria-hidden="true"/>
    {mode !== 'result' ? <div className="oi-center">
      {presentation === 'panel' && <div className="oi-panel-tools">{historyMenu}{expand}</div>}
      <div className={`oi-orb ${busy ? 'oi-orb-busy' : ''}`}><span className="oi-ring"/><span className="oi-ring r2"/><AssetImage src={mark} alt="" width={120} height={120}/></div>
      {busy ? processing : <div className="oi-rest">
        {presentation === 'panel' ? <h2>OrdaX <span>Intelligence</span></h2> : <h1>OrdaX <span>Intelligence</span></h1>}<p className="oi-question">{t('web.aura.surface.question')}</p>
        {composer}
        {presentation === 'page' && <div className="oi-rest-tools">{historyMenu}<Button variant="ghost" size="icon" disabled aria-label={t('web.aura.surface.settings.aria')} title={t('web.aura.surface.settings.title')}><Settings2 aria-hidden="true"/></Button></div>}
        <details className="oi-demo-commands"><summary>{t('web.aura.surface.demoCommands.title')}</summary><div>{demoCommands.map(c => <button type="button" key={c.labelId} onClick={() => submit(t(c.promptId))}>{t(c.labelId)}</button>)}</div></details>
      </div>}
    </div> : active && <div className="oi-result">
      <header className="oi-result-bar"><AssetImage src={mark} alt="" width={28} height={28}/><p title={isolateDisplayText(active.prompt)}>{isolateDisplayText(active.prompt)}</p>{active.kind !== 'unknown' && <DemoTag/>}{exportable && <><Button variant="ghost" size="icon" aria-label={copyPhase === 'copied' ? t('web.aura.surface.toast.copied') : t('web.aura.surface.copy.aria')} title={copyPhase === 'copied' ? t('web.aura.surface.copied.title') : t('web.aura.surface.copy.title')} aria-disabled={copyPhase === 'copying' || undefined} aria-busy={copyPhase === 'copying' || undefined} onClick={copyResult}>{copyPhase === 'copied' ? <Check aria-hidden="true"/> : <Copy aria-hidden="true"/>}</Button><Button variant="ghost" size="icon" aria-label={t('web.aura.surface.exportPdf')} title={t('web.aura.surface.exportPdf')} onClick={exportPdf}><FileDown aria-hidden="true"/></Button></>}{historyMenu}{expand}<Button variant="ghost" size="icon" aria-label={t('web.aura.surface.newMission')} title={t('web.aura.surface.newMission')} onClick={() => dispatch({ type: 'reset' })}><RotateCcw aria-hidden="true"/></Button><Button variant="ghost" size="icon" aria-label={t('web.aura.surface.back.aria')} title={t('web.aura.surface.back.title')} onClick={() => dispatch({ type: 'reset' })}><X aria-hidden="true"/></Button></header>
      <div className="oi-result-body" key={active.id}><ResultRenderer entry={active} onPrompt={submit} onOpenStudio={onOpenStudio} onMission={a => dispatch({ type: 'mission', id: active.id, action: a })}/></div>
      <div className="oi-result-composer">{active.followUps.length > 0 && <div className="oi-followups">{active.followUps.map(f => <button type="button" key={f} onClick={() => submit(t(f))}>{t(f)}</button>)}</div>}{composer}<p className="oi-foot"><Paperclip aria-hidden="true"/>{t('web.aura.surface.foot')}</p></div>
    </div>}
  </div>;
}
