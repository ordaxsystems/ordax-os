import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { AssetImage } from '@/components/asset-image';
import { Clock3, Users, Flame, ShoppingCart, Heart, ChevronLeft, ChevronRight, X, Maximize2, ZoomIn, ZoomOut, FileText, AlertTriangle, CheckCircle2, FileCode2, Lightbulb, ArrowUpRight, Check, Circle, Loader2, ShieldAlert, Unplug, LayoutGrid, Rows3 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { documentContent, galleryCaptions, missionContent, projectContent, recipeContent, recipeIngredients, reportContent, scaleQty, type MissionState, type ProjectFinding, type ResultEntry } from '@/lib/intelligence/demo';
import recipeImg from '@/assets/demo-recipe.jpg';
import sal1 from '@/assets/demo-salvador-1.jpg';
import sal2 from '@/assets/demo-salvador-2.jpg';
import sal3 from '@/assets/demo-salvador-3.jpg';
import landscape from '@/assets/ordax-landscape.jpg';

function Tabs({ items, value, onChange, label, children }: { items: string[]; value: string; onChange: (v: string) => void; label: string; children: ReactNode }) {
  const baseId = useId().replace(/:/g, '');
  const tabId = (index: number) => `${baseId}-tab-${index}`;
  const selectedIndex = Math.max(0, items.indexOf(value));
  // APG tabs pattern: one tab in the tab order (roving tabindex),
  // Left/Right/Home/End move and activate, panel labelled by its tab.
  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = items.length - 1;
    const next = event.key === 'ArrowRight' ? (index + 1) % items.length
      : event.key === 'ArrowLeft' ? (index - 1 + items.length) % items.length
      : event.key === 'Home' ? 0
      : event.key === 'End' ? last
      : null;
    if (next === null) return;
    event.preventDefault();
    onChange(items[next]!);
    (event.currentTarget.parentElement?.children[next] as HTMLElement | undefined)?.focus();
  }
  const panelId = `${baseId}-panel`;
  return <><div className="oi-tabs" role="tablist" aria-label={label}>{items.map((item, index) => <button type="button" role="tab" id={tabId(index)} aria-selected={value === item} aria-controls={panelId} tabIndex={index === selectedIndex ? 0 : -1} key={item} onClick={() => onChange(item)} onKeyDown={event => onKeyDown(event, index)}>{item}</button>)}</div><div role="tabpanel" id={panelId} aria-labelledby={tabId(selectedIndex)}>{children}</div></>;
}
function Card({ children, className = '' }: { children: ReactNode; className?: string }) { return <section className={`oi-card ${className}`}>{children}</section>; }
export function DemoTag() { return <span className="oi-demo-tag">Demonstração · dados fictícios</span>; }

function Recipe({ entry, onPrompt }: { entry: ResultEntry; onPrompt: (p: string) => void }) {
  const [tab, setTab] = useState('Ingredientes');
  const [saved, setSaved] = useState(false);
  const r = entry.recipe ?? { servings: 6, shopping: false };
  const [checked, setChecked] = useState<string[]>([]);
  return <div className="oi-recipe">
    <AssetImage className="oi-recipe-photo" src={recipeImg} alt="Fatias de bolo salgado de atum" width={1024} height={768}/>
    <div className="oi-recipe-body">
      <h2>Bolo salgado de atum</h2>
      <div className="oi-chips"><span><Clock3 aria-hidden="true"/>{recipeContent.time}</span><span aria-live="polite"><Users aria-hidden="true"/>{r.servings} porções</span><span><Flame aria-hidden="true"/>{recipeContent.difficulty}</span></div>
      <p className="oi-lead">{recipeContent.lead}</p>
      <Card><Tabs label="Seções da receita" items={['Ingredientes', 'Modo de preparo', 'Dicas', 'Variações']} value={tab} onChange={setTab}>
        {tab === 'Ingredientes' && <ul className="oi-ingredients">{recipeIngredients.map(i => <li key={i.unit}>{scaleQty(i.qty, r.servings)} {i.unit}</li>)}<li>{recipeContent.extraIngredient}</li></ul>}
        {tab === 'Modo de preparo' && <ol className="oi-steps">{recipeContent.steps.map(s => <li key={s}>{s}</li>)}</ol>}
        {tab === 'Dicas' && <p className="oi-text">{recipeContent.tip}</p>}
        {tab === 'Variações' && <p className="oi-text">{recipeContent.variation}</p>}</Tabs>
      </Card>
      {r.shopping && <Card className="oi-shopping"><h3><ShoppingCart aria-hidden="true"/>Lista de compras · {r.servings} porções</h3><ul role="list">{recipeIngredients.map(i => <li key={i.shop}><label><input type="checkbox" checked={checked.includes(i.shop)} onChange={() => setChecked(c => c.includes(i.shop) ? c.filter(x => x !== i.shop) : [...c, i.shop])}/>{i.shop}</label></li>)}</ul></Card>}
      <div className="oi-actions">
        {!r.shopping && <Button variant="outline" onClick={() => onPrompt('Faça minha lista de compras')}>Lista de compras</Button>}
        {r.servings !== 4 && <Button variant="outline" onClick={() => onPrompt('Adapte para quatro pessoas')}>Versão para 4 pessoas</Button>}
        <Button onClick={() => setSaved(v => !v)} aria-pressed={saved}><Heart aria-hidden="true"/>{saved ? 'Marcada nesta sessão' : 'Salvar receita'}</Button>
      </div>
      {saved && <p className="oi-note"><Unplug aria-hidden="true"/>Armazenamento não conectado — marcação apenas nesta sessão.</p>}
    </div>
  </div>;
}

const photoSources = [{ src: sal1, w: 1280, h: 768 }, { src: sal2, w: 1024, h: 768 }, { src: sal3, w: 1024, h: 768 }, { src: landscape, w: 1920, h: 640 }];
const photos = photoSources.map((p, k) => ({ ...p, alt: galleryCaptions[k]! }));
function Gallery() {
  const [i, setI] = useState(0);
  const [mode, setMode] = useState<'destaque' | 'grade'>('destaque');
  const [zoom, setZoom] = useState<number | null>(null);
  const zoomOpener = useRef<HTMLElement | null>(null);
  const openZoom = (index: number, event: { currentTarget: HTMLElement }) => { zoomOpener.current = event.currentTarget; setZoom(index); };
  const closeZoom = () => { setZoom(null); zoomOpener.current?.focus(); };
  const go = (d: number) => setI(v => (v + d + photos.length) % photos.length);
  const onKeys = (e: import('react').KeyboardEvent) => {
    if (zoom !== null || e.altKey || e.ctrlKey || e.metaKey) return;
    const rtl = document.documentElement.dir === 'rtl';
    if (e.key === 'ArrowRight') { e.preventDefault(); go(rtl ? -1 : 1); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); go(rtl ? 1 : -1); }
    else if (e.key === 'Home') { e.preventDefault(); setI(0); }
    else if (e.key === 'End') { e.preventDefault(); setI(photos.length - 1); }
  };
  return <div className="oi-gallery" role="group" aria-roledescription="carrossel" aria-label="Imagens de Salvador" onKeyDown={onKeys}>
    <div className="oi-row-head"><h2>Imagens de Salvador</h2><div className="oi-seg" role="group" aria-label="Modo de visualização"><Button size="icon" variant="ghost" aria-label="Modo destaque" aria-pressed={mode === 'destaque'} onClick={() => setMode('destaque')}><Rows3 aria-hidden="true"/></Button><Button size="icon" variant="ghost" aria-label="Modo grade" aria-pressed={mode === 'grade'} onClick={() => setMode('grade')}><LayoutGrid aria-hidden="true"/></Button></div></div>
    {mode === 'destaque' ? <>
      <div className="oi-hero-photo"><AssetImage src={photos[i]!.src} alt={photos[i]!.alt} width={photos[i]!.w} height={photos[i]!.h}/><Button size="icon" variant="secondary" className="oi-nav-l" aria-label="Imagem anterior" onClick={() => go(-1)}><ChevronLeft aria-hidden="true"/></Button><Button size="icon" variant="secondary" className="oi-nav-r" aria-label="Próxima imagem" onClick={() => go(1)}><ChevronRight aria-hidden="true"/></Button><Button size="icon" variant="secondary" className="oi-zoom" aria-label="Ampliar imagem" onClick={event => openZoom(i, event)}><Maximize2 aria-hidden="true"/></Button><span className="oi-caption" aria-hidden="true">{photos[i]!.alt} · {i + 1}/{photos.length}</span><span className="sr-only" role="status">{photos[i]!.alt} — {i + 1}/{photos.length}</span></div>
      <div className="oi-thumbs">{photos.map((p, k) => <button type="button" key={p.alt} aria-label={`Ver ${p.alt} (${k + 1}/${photos.length})`} aria-current={k === i ? true : undefined} onClick={() => setI(k)}><AssetImage src={p.src} alt="" loading="lazy" width={p.w} height={p.h}/></button>)}</div>
    </> : <div className="oi-grid">{photos.map((p, k) => <button type="button" key={p.alt} onClick={event => openZoom(k, event)} aria-label={`Ampliar ${p.alt} (${k + 1}/${photos.length})`} aria-current={k === i ? true : undefined}><AssetImage src={p.src} alt="" loading="lazy" width={p.w} height={p.h}/></button>)}</div>}
    <p className="oi-note"><Unplug aria-hidden="true"/>Imagens ilustrativas da demonstração; busca na Web não conectada.</p>
    {zoom !== null && <div className="oi-lightbox" role="dialog" aria-modal="true" aria-label={`${photos[zoom]!.alt} (${zoom + 1}/${photos.length})`} onClick={closeZoom} onKeyDown={e => { if (e.key === 'Escape') closeZoom(); else if (e.key === 'Tab') { e.preventDefault(); e.currentTarget.querySelector('button')?.focus(); } }}><AssetImage src={photos[zoom]!.src} alt={photos[zoom]!.alt} width={photos[zoom]!.w} height={photos[zoom]!.h}/><Button autoFocus size="icon" variant="secondary" aria-label="Fechar imagem ampliada" onClick={closeZoom}><X aria-hidden="true"/></Button></div>}
  </div>;
}

const days = reportContent.days;
function Report() {
  const [hover, setHover] = useState<number | null>(14);
  const [view, setView] = useState('Gráfico');
  const max = Math.max(...days);
  return <div className="oi-report">
    <div className="oi-kpis">{reportContent.kpis.map(k => <Card key={k.label}><strong>{k.value}</strong><span>{k.label}</span><em>{k.delta}</em></Card>)}</div>
    <Card><div className="oi-row-head"><h3>Vendas diárias</h3></div><Tabs label="Visualização" items={['Gráfico', 'Tabela']} value={view} onChange={setView}>
      {view === 'Gráfico' ? <div className="oi-bars" role="group" aria-label="Gráfico de vendas diárias fictícias" onMouseLeave={() => setHover(null)}>{days.map((d, k) => <button type="button" key={k} style={{ height: `${(d / max) * 100}%` }} className={hover === k ? 'on' : ''} onMouseEnter={() => setHover(k)} onFocus={() => setHover(k)} onClick={() => setHover(k)} onBlur={() => setHover(null)} aria-label={`Dia ${k + 1}: R$ ${d * 80}`}/>)}{hover !== null && <span className="oi-tip" style={{ left: `${(hover / days.length) * 100}%` }}>R$ {days[hover]! * 80}<small>dia {hover + 1}</small></span>}</div>
        : <table className="oi-table"><caption>Vendas diárias dos últimos 7 dias</caption><thead><tr><th scope="col">Dia</th><th scope="col">Pedidos</th><th scope="col">Receita</th></tr></thead><tbody>{days.slice(-7).map((d, k) => <tr key={k}><td>{24 + k}</td><td>{d}</td><td>R$ {d * 80}</td></tr>)}</tbody></table>}</Tabs>
    </Card>
    <Card><h3>Principais produtos</h3>{reportContent.products.map(p => <div className="oi-meter" key={p.name}><span>{p.name}</span><i aria-hidden="true"><b style={{ width: `${p.share}%` }}/></i><small>{p.share}%</small></div>)}</Card>
  </div>;
}

const ZOOM_MIN = 50;
const ZOOM_MAX = 200;
const ZOOM_STEP = 25;
function DocumentView() {
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(100);
  const [more, setMore] = useState(false);
  const zoomValueId = useId();
  const atZoomMin = zoom <= ZOOM_MIN;
  const atZoomMax = zoom >= ZOOM_MAX;
  return <div className="oi-doc">
    <div className="oi-doc-viewer">
      <div className="oi-doc-pages">{[1, 2, 3].map(p => <button type="button" key={p} aria-current={page === p} aria-label={`Página ${p}`} onClick={() => setPage(p)}><span>{p}</span></button>)}</div>
      <div className="oi-doc-canvas"><div className="oi-doc-tools" role="group" aria-label="Zoom do documento"><Button size="icon" variant="ghost" aria-label="Diminuir zoom" aria-describedby={zoomValueId} aria-disabled={atZoomMin} title={atZoomMin ? `Zoom mínimo de ${ZOOM_MIN}%` : undefined} className={atZoomMin ? 'opacity-50 cursor-not-allowed' : undefined} onClick={() => { if (!atZoomMin) setZoom(z => Math.max(ZOOM_MIN, z - ZOOM_STEP)); }}><ZoomOut aria-hidden="true"/></Button><output id={zoomValueId} aria-live="polite" aria-label={`Zoom ${zoom}%`}>{zoom}%</output><Button size="icon" variant="ghost" aria-label="Aumentar zoom" aria-describedby={zoomValueId} aria-disabled={atZoomMax} title={atZoomMax ? `Zoom máximo de ${ZOOM_MAX}%` : undefined} className={atZoomMax ? 'opacity-50 cursor-not-allowed' : undefined} onClick={() => { if (!atZoomMax) setZoom(z => Math.min(ZOOM_MAX, z + ZOOM_STEP)); }}><ZoomIn aria-hidden="true"/></Button></div>
        <div className="oi-doc-sheet" style={{ transform: `scale(${zoom / 100})`, marginRight: `${280 * (zoom / 100 - 1)}px`, marginBottom: `${280 * 4 / 3 * (zoom / 100 - 1)}px` }}>{page === 1 ? <><AssetImage src={landscape} alt="" width={1920} height={640}/><h4>Relatório Financeiro 2024</h4><p>OrdaX · documento fictício</p></> : <><h4>Página {page}</h4>{[1, 2, 3, 4, 5, 6].map(l => <i key={l}/>)}</>}</div>
      </div>
    </div>
    <div className="oi-doc-side"><Card><h3><FileText aria-hidden="true"/>Resumo do documento</h3><p className="oi-text">{documentContent.summary}</p>{more && <ul className="oi-list">{documentContent.details.map(d => <li key={d}>{d}</li>)}</ul>}<Button variant="outline" size="sm" onClick={() => setMore(v => !v)}>{more ? 'Ocultar detalhes' : 'Ver análise completa'}</Button></Card>
      <p className="oi-note"><Unplug aria-hidden="true"/>Documento de exemplo. Leitura de arquivos reais não conectada.</p></div>
  </div>;
}

function Project({ onOpen }: { onOpen?: (() => void) | undefined }) {
  const [tab, setTab] = useState('Resumo');
  const icons: Record<ProjectFinding['icon'], typeof FileCode2> = { code: FileCode2, warn: AlertTriangle, ok: CheckCircle2, idea: Lightbulb };
  const items = projectContent;
  return <div className="oi-project">
    <div className="oi-project-cover"><AssetImage src={sal1} alt="Prévia do projeto Bay of All Saints" width={1280} height={768}/><div><strong>Bay of All Saints</strong><span>Unreal Engine 5 · projeto fictício</span></div></div>
    <Card><Tabs label="Análise do projeto" items={Object.keys(items)} value={tab} onChange={setTab}><ul className="oi-findings" role="list">{items[tab]!.map(it => { const Icon = icons[it.icon]; return <li key={it.title} className={it.tone}><Icon aria-hidden="true"/><div><strong>{it.title}</strong><span>{it.sub}</span></div></li>; })}</ul></Tabs></Card>
    <div className="oi-actions">{onOpen && <Button onClick={onOpen}>Abrir interface do Studio<ArrowUpRight aria-hidden="true"/></Button>}</div>
    <p className="oi-note"><Unplug aria-hidden="true"/>Registro de projetos e Runtime não conectados — análise ilustrativa.</p>
  </div>;
}

const missionSteps = missionContent.steps;
function Mission({ mission, onMission }: { mission: MissionState; onMission: (a: 'approve' | 'advance' | 'cancel') => void }) {
  const pct = mission.phase === 'completed' ? 100 : Math.round(((mission.step - 1) / missionSteps.length) * 100);
  return <div className="oi-mission">
    <Card><div className="oi-row-head"><div><h3>Organizando documentos</h3><span className="oi-sub">{mission.phase === 'completed' ? 'Concluída (demonstração)' : mission.phase === 'cancelled' ? 'Cancelada' : `${Math.min(mission.step, 5)} de 5 etapas`}</span></div><strong className="oi-pct">{pct}%</strong></div>
      <div className="oi-progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-valuetext={`${pct}%`} aria-label="Progresso da missão"><b style={{ width: `${pct}%` }}/></div>
      <ol className="oi-mission-steps" role="list">{missionSteps.map((st, k) => { const n = k + 1; const done = mission.phase === 'completed' || n < mission.step; const current = n === mission.step && mission.phase !== 'completed'; return <li key={st.t} className={done ? 'done' : current ? 'current' : ''} aria-current={current ? 'step' : undefined}>{done ? <Check aria-hidden="true"/> : current ? (mission.phase === 'running' ? <Loader2 className="animate-spin" aria-hidden="true"/> : <ShieldAlert aria-hidden="true"/>) : <Circle aria-hidden="true"/>}<div><strong>{st.t}</strong><span>{current && mission.phase === 'awaiting-approval' ? 'Aguardando sua autorização' : st.s}</span></div></li>; })}</ol>
    </Card>
    <Card><h3>O que será feito</h3><div className="oi-kpis small">{missionContent.counts.map(c => <div key={c.label}><strong>{c.value}</strong><span>{c.label}</span></div>)}</div></Card>
    {mission.phase === 'awaiting-approval' && <div className="oi-approval" role="alert"><ShieldAlert aria-hidden="true"/><div><strong>Autorização necessária</strong><p>Esta é uma simulação. Nenhum arquivo real será movido.</p></div></div>}
    <div className="oi-actions">
      {mission.phase === 'awaiting-approval' && <><Button variant="outline" onClick={() => onMission('cancel')}>Cancelar</Button><Button onClick={() => onMission('approve')}>Aprovar simulação<ArrowUpRight aria-hidden="true"/></Button></>}
      {mission.phase === 'running' && <Button variant="outline" onClick={() => onMission('cancel')}>Interromper</Button>}
    </div>
    {mission.phase === 'completed' && <p className="oi-note ok"><CheckCircle2 aria-hidden="true"/>Recibo de demonstração · nenhuma operação real foi executada.</p>}
    {mission.phase === 'cancelled' && <p className="oi-note"><X aria-hidden="true"/>Missão cancelada. Nada foi alterado.</p>}
  </div>;
}

function Unknown({ entry, onPrompt }: { entry: ResultEntry; onPrompt: (p: string) => void }) {
  const ai = entry.ai;
  if (ai?.state === 'loading') return <div className="oi-unknown" aria-live="polite"><Loader2 className="animate-spin" aria-hidden="true"/><h2>Gerando resposta…</h2><p>Consultando o modelo de IA para “{entry.prompt}”.</p></div>;
  if (ai?.state === 'ready') return <Card className="oi-ai">
    <span className="oi-sim-tag">Gerado por IA · prévia provisória</span>
    <div className="oi-ai-answer">{ai.answer.split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>)}</div>
    {ai.steps.length > 0 && <><h3><Lightbulb aria-hidden="true"/>Próximos passos</h3><ol className="oi-ai-steps" role="list">{ai.steps.map(s => <li key={s}><button type="button" onClick={() => onPrompt(s)}>{s}<ArrowUpRight aria-hidden="true"/></button></li>)}</ol></>}
    <p className="oi-note"><ShieldAlert aria-hidden="true"/>A IA pode errar e não executou nenhuma ação no OrdaX.</p>
  </Card>;
  return <div className="oi-unknown"><Unplug aria-hidden="true"/><h2>Não foi possível responder</h2><p>{ai?.error ?? 'Nenhuma resposta foi gerada.'}</p><Button variant="outline" onClick={() => onPrompt(entry.prompt)}>Tentar novamente</Button></div>;
}

export function ResultRenderer({ entry, onPrompt, onMission, onOpenStudio }: { entry: ResultEntry; onPrompt: (p: string) => void; onMission: (a: 'approve' | 'advance' | 'cancel') => void; onOpenStudio?: (() => void) | undefined }) {
  switch (entry.kind) {
    case 'recipe': return <Recipe entry={entry} onPrompt={onPrompt}/>;
    case 'gallery': return <Gallery/>;
    case 'report': return <Report/>;
    case 'document': return <DocumentView/>;
    case 'project': return <Project onOpen={onOpenStudio}/>;
    case 'mission': return entry.mission ? <Mission mission={entry.mission} onMission={onMission}/> : null;
    default: return <Unknown entry={entry} onPrompt={onPrompt}/>;
  }
}
