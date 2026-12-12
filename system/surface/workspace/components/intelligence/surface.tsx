import { useEffect, useRef, useState } from 'react';
import { AssetImage } from '@/components/asset-image';
import { Plus, Mic, ArrowUp, History, Settings2, X, RotateCcw, Paperclip, Maximize2, Copy, Check, FileDown } from 'lucide-react';
import { toast } from 'sonner';
import { entryToText, exportEntryPdf } from '@/lib/intelligence/export';
import { copyText } from '@/lib/clipboard.mjs';
import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { demoCommands, stages } from '@/lib/intelligence/demo';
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
    void exportEntryPdf(active).then(() => toast.success('PDF exportado', { id: 'intelligence-export-pdf' }), () => toast.error('Falha ao gerar PDF', { id: 'intelligence-export-pdf', duration: 8000, closeButton: true })).finally(() => { exporting.current = false; });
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
    void copyText(entryToText(entry)).then(copied => {
      if (activeId.current !== entry.id) return;
      if (copied) {
        setCopyState({ id: entry.id, state: 'copied' });
        toast.success('Resultado copiado', { id: 'intelligence-copy-result' });
      } else {
        setCopyState({ id: entry.id, state: 'failed' });
        toast.error('Não foi possível copiar', { id: 'intelligence-copy-result', duration: 8000, closeButton: true });
      }
    });
  };
  useEffect(() => { if (wasBusy.current && !busy && presentation !== 'compact') input.current?.focus({ preventScroll: true }); wasBusy.current = busy; }, [busy, presentation]);
  useEffect(() => { const el = input.current; if (!el) return; el.style.height = 'auto'; el.style.height = `${el.scrollHeight}px`; }, [state.draft]);

  const composer = <form className="oi-composer" onSubmit={e => { e.preventDefault(); submit(state.draft); }}>
    <Button type="button" variant="ghost" size="icon" disabled aria-label="Anexar arquivo — não conectado" title="Anexos não conectados"><Plus aria-hidden="true"/></Button>
    <textarea ref={input} rows={1} spellCheck={true} aria-label="Comando para OrdaX Intelligence" placeholder={active ? 'Continue a partir deste resultado…' : 'Pergunte, peça ou descreva um objetivo…'} value={state.draft} onChange={e => dispatch({ type: 'draft', value: e.target.value })} onKeyDown={e => { if (shouldSubmitTextInputOnEnter(e.nativeEvent) && !e.shiftKey) { e.preventDefault(); submit(state.draft); } }}/>
    <Button type="button" variant="ghost" size="icon" disabled aria-label="Voz — não conectada" title="Entrada por voz não conectada"><Mic aria-hidden="true"/></Button>
    <Button type="submit" size="icon" className="oi-send" disabled={!state.draft.trim() || busy} aria-label="Enviar comando de demonstração"><ArrowUp aria-hidden="true"/></Button>
  </form>;

  const historyMenu = <DropdownMenu><DropdownMenuTrigger asChild><Button variant="ghost" size="icon" aria-label="Histórico desta sessão" title="Histórico"><History aria-hidden="true"/></Button></DropdownMenuTrigger><DropdownMenuContent align="end" className="oi-history"><DropdownMenuLabel>Resultados desta sessão</DropdownMenuLabel>{state.entries.length === 0 ? <DropdownMenuItem disabled>Nenhum resultado ainda</DropdownMenuItem> : state.entries.map(e => <DropdownMenuItem key={e.id} onSelect={() => dispatch({ type: 'select', id: e.id })}>{isolateDisplayText(e.title)}{e.id === state.activeId ? ' · atual' : ''}</DropdownMenuItem>)}</DropdownMenuContent></DropdownMenu>;
  const expand = onExpand && <Button variant="ghost" size="icon" aria-label="Abrir Intelligence expandido" title="Expandir" onClick={onExpand}><Maximize2 aria-hidden="true"/></Button>;

  const processing = <div className="oi-processing" aria-live="polite">
    <span className="oi-sim-tag">Simulação</span>
    <h2>Entendendo sua solicitação…</h2><p className="oi-pending">“{state.pending}”</p>
    <ol className="oi-stages" role="list">{stages.map((s, k) => { const idx = stages.findIndex(x => x.id === state.stage); return <li key={s.id} className={k < idx ? 'done' : k === idx ? 'current' : ''} aria-current={k === idx ? 'step' : undefined}><span/>{s.label}</li>; })}</ol>
    {!compact && <small>Demonstração local · nenhum provedor de IA, arquivo ou GPT envolvido</small>}
  </div>;

  if (compact) return <div className={`oi-surface oi-compact oi-${mode}`} role="group" aria-label="OrdaX Intelligence">
    <header className="oi-compact-head"><AssetImage src={mark} alt="" width={36} height={36}/><div><span>OrdaX Intelligence</span><strong>{active ? active.title : 'O que você gostaria de realizar?'}</strong></div>{expand}</header>
    {busy ? processing : active ? <p className="oi-compact-note">Resultado de demonstração pronto. <button type="button" onClick={onExpand}>Ver resultado</button></p> : null}
    {composer}
    <p className="oi-foot"><Paperclip aria-hidden="true"/>Simulação · IA não conectada</p>
  </div>;

  return <div className={`oi-surface oi-${presentation} oi-${mode}`}>
    <div className="oi-atmosphere" aria-hidden="true"/>
    {mode !== 'result' ? <div className="oi-center">
      {presentation === 'panel' && <div className="oi-panel-tools">{historyMenu}{expand}</div>}
      <div className={`oi-orb ${busy ? 'oi-orb-busy' : ''}`}><span className="oi-ring"/><span className="oi-ring r2"/><AssetImage src={mark} alt="" width={120} height={120}/></div>
      {busy ? processing : <div className="oi-rest">
        {presentation === 'panel' ? <h2>OrdaX <span>Intelligence</span></h2> : <h1>OrdaX <span>Intelligence</span></h1>}<p className="oi-question">O que você gostaria de realizar?</p>
        {composer}
        {presentation === 'page' && <div className="oi-rest-tools">{historyMenu}<Button variant="ghost" size="icon" disabled aria-label="Configurações — não conectadas" title="Configurações não conectadas"><Settings2 aria-hidden="true"/></Button></div>}
        <details className="oi-demo-commands"><summary>Comandos de demonstração</summary><div>{demoCommands.map(c => <button type="button" key={c.label} onClick={() => submit(c.prompt)}>{c.label}</button>)}</div></details>
      </div>}
    </div> : active && <div className="oi-result">
      <header className="oi-result-bar"><AssetImage src={mark} alt="" width={28} height={28}/><p title={isolateDisplayText(active.prompt)}>{isolateDisplayText(active.prompt)}</p>{active.kind !== 'unknown' && <DemoTag/>}{exportable && <><Button variant="ghost" size="icon" aria-label={copyPhase === 'copied' ? 'Resultado copiado' : 'Copiar resultado'} title={copyPhase === 'copied' ? 'Copiado' : 'Copiar'} aria-disabled={copyPhase === 'copying' || undefined} aria-busy={copyPhase === 'copying' || undefined} onClick={copyResult}>{copyPhase === 'copied' ? <Check aria-hidden="true"/> : <Copy aria-hidden="true"/>}</Button><Button variant="ghost" size="icon" aria-label="Exportar PDF" title="Exportar PDF" onClick={exportPdf}><FileDown aria-hidden="true"/></Button></>}{historyMenu}{expand}<Button variant="ghost" size="icon" aria-label="Nova missão" title="Nova missão" onClick={() => dispatch({ type: 'reset' })}><RotateCcw aria-hidden="true"/></Button><Button variant="ghost" size="icon" aria-label="Voltar ao início" title="Fechar resultado" onClick={() => dispatch({ type: 'reset' })}><X aria-hidden="true"/></Button></header>
      <div className="oi-result-body" key={active.id}><ResultRenderer entry={active} onPrompt={submit} onOpenStudio={onOpenStudio} onMission={a => dispatch({ type: 'mission', id: active.id, action: a })}/></div>
      <div className="oi-result-composer">{active.followUps.length > 0 && <div className="oi-followups">{active.followUps.map(f => <button type="button" key={f} onClick={() => submit(f)}>{f}</button>)}</div>}{composer}<p className="oi-foot"><Paperclip aria-hidden="true"/>Simulação: só os seis cenários usam dados fictícios; outros pedidos indicam IA não conectada.</p></div>
    </div>}
  </div>;
}
