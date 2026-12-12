import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { AssetImage } from '@/components/asset-image';
import { Clock3, Users, Flame, ShoppingCart, Heart, ChevronLeft, ChevronRight, X, Maximize2, ZoomIn, ZoomOut, FileText, AlertTriangle, CheckCircle2, FileCode2, Lightbulb, ArrowUpRight, Check, Circle, Loader2, ShieldAlert, Unplug, LayoutGrid, Rows3 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { documentContent, formatDemoCurrency, formatDemoNumber, formatDemoPercent, galleryCaptionIds, missionContent, projectContent, recipeContent, recipeIngredients, reportContent, scaleQty, type MissionState, type ProjectFinding, type ResultEntry, type Translate } from '@/lib/intelligence/demo';
import { useWebI18n } from '../central/preferences-context';
import recipeImg from '@/assets/demo-recipe.jpg';
import sal1 from '@/assets/demo-salvador-1.jpg';
import sal2 from '@/assets/demo-salvador-2.jpg';
import sal3 from '@/assets/demo-salvador-3.jpg';
import landscape from '@/assets/ordax-landscape.jpg';

type TabItem = { value: string; label: string };
function Tabs({ items, value, onChange, label, children }: { items: TabItem[]; value: string; onChange: (v: string) => void; label: string; children: ReactNode }) {
  const baseId = useId().replace(/:/g, '');
  const tabId = (index: number) => `${baseId}-tab-${index}`;
  const selectedIndex = Math.max(0, items.findIndex(item => item.value === value));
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
    onChange(items[next]!.value);
    (event.currentTarget.parentElement?.children[next] as HTMLElement | undefined)?.focus();
  }
  const panelId = `${baseId}-panel`;
  return <><div className="oi-tabs" role="tablist" aria-label={label}>{items.map((item, index) => <button type="button" role="tab" id={tabId(index)} aria-selected={value === item.value} aria-controls={panelId} tabIndex={index === selectedIndex ? 0 : -1} key={item.value} onClick={() => onChange(item.value)} onKeyDown={event => onKeyDown(event, index)}>{item.label}</button>)}</div><div role="tabpanel" id={panelId} aria-labelledby={tabId(selectedIndex)}>{children}</div></>;
}
function Card({ children, className = '' }: { children: ReactNode; className?: string }) { return <section className={`oi-card ${className}`}>{children}</section>; }
export function DemoTag() { const { t } = useWebI18n(); return <span className="oi-demo-tag">{t('web.aura.results.demoTag')}</span>; }

/** Fixture placeholder values (counts) formatted for the active locale. */
function localizedValues(locale: string, values?: Record<string, string | number>) {
  if (!values) return undefined;
  return Object.fromEntries(Object.entries(values).map(([key, value]) =>
    [key, typeof value === 'number' ? formatDemoNumber(locale, value) : value]));
}
function findingText(t: Translate, locale: string, id: string | undefined, literal: string | undefined, values?: Record<string, string | number>) {
  return id ? t(id, localizedValues(locale, values)) : literal;
}

function Recipe({ entry, onPrompt }: { entry: ResultEntry; onPrompt: (p: string) => void }) {
  const { t, locale } = useWebI18n();
  const [tab, setTab] = useState('ingredients');
  const [saved, setSaved] = useState(false);
  const r = entry.recipe ?? { servings: 6, shopping: false };
  const [checked, setChecked] = useState<string[]>([]);
  const servings = formatDemoNumber(locale, r.servings);
  return <div className="oi-recipe">
    <AssetImage className="oi-recipe-photo" src={recipeImg} alt={t('web.aura.recipe.photoAlt')} width={1024} height={768}/>
    <div className="oi-recipe-body">
      <h2>{t('web.aura.title.recipe')}</h2>
      <div className="oi-chips"><span><Clock3 aria-hidden="true"/>{t(recipeContent.timeId)}</span><span aria-live="polite"><Users aria-hidden="true"/>{t('web.aura.recipe.servings', { count: servings })}</span><span><Flame aria-hidden="true"/>{t(recipeContent.difficultyId)}</span></div>
      <p className="oi-lead">{t(recipeContent.leadId)}</p>
      <Card><Tabs label={t('web.aura.recipe.tabs.aria')} items={[
        { value: 'ingredients', label: t('web.aura.recipe.tab.ingredients') },
        { value: 'preparation', label: t('web.aura.recipe.tab.preparation') },
        { value: 'tips', label: t('web.aura.recipe.tab.tips') },
        { value: 'variations', label: t('web.aura.recipe.tab.variations') },
      ]} value={tab} onChange={setTab}>
        {tab === 'ingredients' && <ul className="oi-ingredients">{recipeIngredients.map(i => <li key={i.unitId}>{scaleQty(i.qty, r.servings)} {t(i.unitId)}</li>)}<li>{t(recipeContent.extraIngredientId)}</li></ul>}
        {tab === 'preparation' && <ol className="oi-steps">{recipeContent.stepIds.map(s => <li key={s}>{t(s)}</li>)}</ol>}
        {tab === 'tips' && <p className="oi-text">{t(recipeContent.tipId)}</p>}
        {tab === 'variations' && <p className="oi-text">{t(recipeContent.variationId)}</p>}</Tabs>
      </Card>
      {r.shopping && <Card className="oi-shopping"><h3><ShoppingCart aria-hidden="true"/>{t('web.aura.recipe.shoppingTitle', { count: servings })}</h3><ul role="list">{recipeIngredients.map(i => <li key={i.shopId}><label><input type="checkbox" checked={checked.includes(i.shopId)} onChange={() => setChecked(c => c.includes(i.shopId) ? c.filter(x => x !== i.shopId) : [...c, i.shopId])}/>{t(i.shopId)}</label></li>)}</ul></Card>}
      <div className="oi-actions">
        {!r.shopping && <Button variant="outline" onClick={() => onPrompt(t('web.aura.followUp.shopping'))}>{t('web.aura.recipe.shoppingButton')}</Button>}
        {r.servings !== 4 && <Button variant="outline" onClick={() => onPrompt(t('web.aura.followUp.servings'))}>{t('web.aura.recipe.servesFourButton')}</Button>}
        <Button onClick={() => setSaved(v => !v)} aria-pressed={saved}><Heart aria-hidden="true"/>{saved ? t('web.aura.recipe.saved') : t('web.aura.recipe.save')}</Button>
      </div>
      {saved && <p className="oi-note"><Unplug aria-hidden="true"/>{t('web.aura.recipe.savedNote')}</p>}
    </div>
  </div>;
}

const photoSources = [{ src: sal1, w: 1280, h: 768 }, { src: sal2, w: 1024, h: 768 }, { src: sal3, w: 1024, h: 768 }, { src: landscape, w: 1920, h: 640 }];
function Gallery() {
  const { t, locale } = useWebI18n();
  const photos = photoSources.map((p, k) => ({ ...p, alt: t(galleryCaptionIds[k]!) }));
  const [i, setI] = useState(0);
  const [mode, setMode] = useState<'destaque' | 'grade'>('destaque');
  const [zoom, setZoom] = useState<number | null>(null);
  const zoomOpener = useRef<HTMLElement | null>(null);
  const openZoom = (index: number, event: { currentTarget: HTMLElement }) => { zoomOpener.current = event.currentTarget; setZoom(index); };
  const closeZoom = () => { setZoom(null); zoomOpener.current?.focus(); };
  const go = (d: number) => setI(v => (v + d + photos.length) % photos.length);
  const position = (index: number) => ({ caption: photos[index]!.alt, current: formatDemoNumber(locale, index + 1), total: formatDemoNumber(locale, photos.length) });
  const onKeys = (e: import('react').KeyboardEvent) => {
    if (zoom !== null || e.altKey || e.ctrlKey || e.metaKey) return;
    const rtl = document.documentElement.dir === 'rtl';
    if (e.key === 'ArrowRight') { e.preventDefault(); go(rtl ? -1 : 1); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); go(rtl ? 1 : -1); }
    else if (e.key === 'Home') { e.preventDefault(); setI(0); }
    else if (e.key === 'End') { e.preventDefault(); setI(photos.length - 1); }
  };
  return <div className="oi-gallery" role="group" aria-roledescription={t('web.aura.gallery.roleDescription')} aria-label={t('web.aura.title.gallery')} onKeyDown={onKeys}>
    <div className="oi-row-head"><h2>{t('web.aura.title.gallery')}</h2><div className="oi-seg" role="group" aria-label={t('web.aura.gallery.viewMode.aria')}><Button size="icon" variant="ghost" aria-label={t('web.aura.gallery.modeFeatured')} aria-pressed={mode === 'destaque'} onClick={() => setMode('destaque')}><Rows3 aria-hidden="true"/></Button><Button size="icon" variant="ghost" aria-label={t('web.aura.gallery.modeGrid')} aria-pressed={mode === 'grade'} onClick={() => setMode('grade')}><LayoutGrid aria-hidden="true"/></Button></div></div>
    {mode === 'destaque' ? <>
      <div className="oi-hero-photo"><AssetImage src={photos[i]!.src} alt={photos[i]!.alt} width={photos[i]!.w} height={photos[i]!.h}/><Button size="icon" variant="secondary" className="oi-nav-l" aria-label={t('web.aura.gallery.previous')} onClick={() => go(-1)}><ChevronLeft aria-hidden="true"/></Button><Button size="icon" variant="secondary" className="oi-nav-r" aria-label={t('web.aura.gallery.next')} onClick={() => go(1)}><ChevronRight aria-hidden="true"/></Button><Button size="icon" variant="secondary" className="oi-zoom" aria-label={t('web.aura.gallery.zoom')} onClick={event => openZoom(i, event)}><Maximize2 aria-hidden="true"/></Button><span className="oi-caption" aria-hidden="true">{t('web.aura.gallery.captionPosition', position(i))}</span><span className="sr-only" role="status">{t('web.aura.gallery.position', position(i))}</span></div>
      <div className="oi-thumbs">{photos.map((p, k) => <button type="button" key={p.alt} aria-label={t('web.aura.gallery.viewImage', position(k))} aria-current={k === i ? true : undefined} onClick={() => setI(k)}><AssetImage src={p.src} alt="" loading="lazy" width={p.w} height={p.h}/></button>)}</div>
    </> : <div className="oi-grid">{photos.map((p, k) => <button type="button" key={p.alt} onClick={event => openZoom(k, event)} aria-label={t('web.aura.gallery.enlargeImage', position(k))} aria-current={k === i ? true : undefined}><AssetImage src={p.src} alt="" loading="lazy" width={p.w} height={p.h}/></button>)}</div>}
    <p className="oi-note"><Unplug aria-hidden="true"/>{t('web.aura.gallery.note')}</p>
    {zoom !== null && <div className="oi-lightbox" role="dialog" aria-modal="true" aria-label={t('web.aura.gallery.lightbox.aria', position(zoom))} onClick={closeZoom} onKeyDown={e => { if (e.key === 'Escape') closeZoom(); else if (e.key === 'Tab') { e.preventDefault(); e.currentTarget.querySelector('button')?.focus(); } }}><AssetImage src={photos[zoom]!.src} alt={photos[zoom]!.alt} width={photos[zoom]!.w} height={photos[zoom]!.h}/><Button autoFocus size="icon" variant="secondary" aria-label={t('web.aura.gallery.closeZoom')} onClick={closeZoom}><X aria-hidden="true"/></Button></div>}
  </div>;
}

const days = reportContent.days;
function Report() {
  const { t, locale } = useWebI18n();
  const [hover, setHover] = useState<number | null>(14);
  const [view, setView] = useState('chart');
  const max = Math.max(...days);
  return <div className="oi-report">
    <div className="oi-kpis">{reportContent.kpis.map(k => <Card key={k.labelId}><strong>{k.kind === 'currency' ? formatDemoCurrency(locale, k.value) : formatDemoNumber(locale, k.value)}</strong><span>{t(k.labelId)}</span><em>{formatDemoPercent(locale, k.deltaPercent, true)}</em></Card>)}</div>
    <Card><div className="oi-row-head"><h3>{t('web.aura.report.dailySales')}</h3></div><Tabs label={t('web.aura.report.view.aria')} items={[
      { value: 'chart', label: t('web.aura.report.view.chart') },
      { value: 'table', label: t('web.aura.report.view.table') },
    ]} value={view} onChange={setView}>
      {view === 'chart' ? <div className="oi-bars" role="group" aria-label={t('web.aura.report.chart.aria')} onMouseLeave={() => setHover(null)}>{days.map((d, k) => <button type="button" key={k} style={{ height: `${(d / max) * 100}%` }} className={hover === k ? 'on' : ''} onMouseEnter={() => setHover(k)} onFocus={() => setHover(k)} onClick={() => setHover(k)} onBlur={() => setHover(null)} aria-label={t('web.aura.report.bar.aria', { day: formatDemoNumber(locale, k + 1), amount: formatDemoCurrency(locale, d * 80) })}/>)}{hover !== null && <span className="oi-tip" style={{ left: `${(hover / days.length) * 100}%` }}>{formatDemoCurrency(locale, days[hover]! * 80)}<small>{t('web.aura.report.tipDay', { day: formatDemoNumber(locale, hover + 1) })}</small></span>}</div>
        : <table className="oi-table"><caption>{t('web.aura.report.tableCaption')}</caption><thead><tr><th scope="col">{t('web.aura.report.column.day')}</th><th scope="col">{t('meridian.text.0752')}</th><th scope="col">{t('web.aura.report.column.revenue')}</th></tr></thead><tbody>{days.slice(-7).map((d, k) => <tr key={k}><td>{formatDemoNumber(locale, 24 + k)}</td><td>{formatDemoNumber(locale, d)}</td><td>{formatDemoCurrency(locale, d * 80)}</td></tr>)}</tbody></table>}</Tabs>
    </Card>
    <Card><h3>{t('web.aura.report.topProducts')}</h3>{reportContent.products.map(p => <div className="oi-meter" key={p.nameId}><span>{t(p.nameId)}</span><i aria-hidden="true"><b style={{ width: `${p.share}%` }}/></i><small>{formatDemoPercent(locale, p.share)}</small></div>)}</Card>
  </div>;
}

const ZOOM_MIN = 50;
const ZOOM_MAX = 200;
const ZOOM_STEP = 25;
function DocumentView() {
  const { t, locale } = useWebI18n();
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(100);
  const [more, setMore] = useState(false);
  const zoomValueId = useId();
  const atZoomMin = zoom <= ZOOM_MIN;
  const atZoomMax = zoom >= ZOOM_MAX;
  const zoomText = formatDemoNumber(locale, zoom);
  return <div className="oi-doc">
    <div className="oi-doc-viewer">
      <div className="oi-doc-pages">{[1, 2, 3].map(p => <button type="button" key={p} aria-current={page === p} aria-label={t('web.aura.document.page', { page: formatDemoNumber(locale, p) })} onClick={() => setPage(p)}><span>{formatDemoNumber(locale, p)}</span></button>)}</div>
      <div className="oi-doc-canvas"><div className="oi-doc-tools" role="group" aria-label={t('web.aura.document.zoom.aria')}><Button size="icon" variant="ghost" aria-label={t('web.aura.document.zoomOut')} aria-describedby={zoomValueId} aria-disabled={atZoomMin} title={atZoomMin ? t('web.aura.document.zoomMin', { zoom: formatDemoNumber(locale, ZOOM_MIN) }) : undefined} className={atZoomMin ? 'opacity-50 cursor-not-allowed' : undefined} onClick={() => { if (!atZoomMin) setZoom(z => Math.max(ZOOM_MIN, z - ZOOM_STEP)); }}><ZoomOut aria-hidden="true"/></Button><output id={zoomValueId} aria-live="polite" aria-label={t('web.aura.document.zoomValue', { zoom: zoomText })}>{formatDemoPercent(locale, zoom)}</output><Button size="icon" variant="ghost" aria-label={t('web.aura.document.zoomIn')} aria-describedby={zoomValueId} aria-disabled={atZoomMax} title={atZoomMax ? t('web.aura.document.zoomMax', { zoom: formatDemoNumber(locale, ZOOM_MAX) }) : undefined} className={atZoomMax ? 'opacity-50 cursor-not-allowed' : undefined} onClick={() => { if (!atZoomMax) setZoom(z => Math.min(ZOOM_MAX, z + ZOOM_STEP)); }}><ZoomIn aria-hidden="true"/></Button></div>
        <div className="oi-doc-sheet" style={{ transform: `scale(${zoom / 100})`, marginRight: `${280 * (zoom / 100 - 1)}px`, marginBottom: `${280 * 4 / 3 * (zoom / 100 - 1)}px` }}>{page === 1 ? <><AssetImage src={landscape} alt="" width={1920} height={640}/><h4>{t('web.aura.title.document')}</h4><p>{t('web.aura.document.sheetSubtitle')}</p></> : <><h4>{t('web.aura.document.page', { page: formatDemoNumber(locale, page) })}</h4>{[1, 2, 3, 4, 5, 6].map(l => <i key={l}/>)}</>}</div>
      </div>
    </div>
    <div className="oi-doc-side"><Card><h3><FileText aria-hidden="true"/>{t('web.aura.document.summaryTitle')}</h3><p className="oi-text">{t(documentContent.summaryId)}</p>{more && <ul className="oi-list">{documentContent.detailIds.map(d => <li key={d}>{t(d)}</li>)}</ul>}<Button variant="outline" size="sm" onClick={() => setMore(v => !v)}>{more ? t('home.status.collapse') : t('meridian.text.0825')}</Button></Card>
      <p className="oi-note"><Unplug aria-hidden="true"/>{t('web.aura.document.note')}</p></div>
  </div>;
}

function Project({ onOpen }: { onOpen?: (() => void) | undefined }) {
  const { t, locale } = useWebI18n();
  const [tab, setTab] = useState(projectContent[0]!.sectionId);
  const icons: Record<ProjectFinding['icon'], typeof FileCode2> = { code: FileCode2, warn: AlertTriangle, ok: CheckCircle2, idea: Lightbulb };
  const section = projectContent.find(s => s.sectionId === tab) ?? projectContent[0]!;
  return <div className="oi-project">
    <div className="oi-project-cover"><AssetImage src={sal1} alt={t('web.aura.project.coverAlt')} width={1280} height={768}/><div><strong>Bay of All Saints</strong><span>{t('web.aura.project.coverSubtitle')}</span></div></div>
    <Card><Tabs label={t('web.aura.project.tabs.aria')} items={projectContent.map(s => ({ value: s.sectionId, label: t(s.sectionId) }))} value={tab} onChange={setTab}><ul className="oi-findings" role="list">{section.findings.map(it => { const Icon = icons[it.icon]; const title = findingText(t, locale, it.titleId, it.title, it.titleValues); return <li key={title} className={it.tone}><Icon aria-hidden="true"/><div><strong>{title}</strong><span>{findingText(t, locale, it.subId, it.sub, it.subValues)}</span></div></li>; })}</ul></Tabs></Card>
    <div className="oi-actions">{onOpen && <Button onClick={onOpen}>{t('web.aura.project.openStudio')}<ArrowUpRight aria-hidden="true"/></Button>}</div>
    <p className="oi-note"><Unplug aria-hidden="true"/>{t('web.aura.project.note')}</p>
  </div>;
}

const missionSteps = missionContent.steps;
function Mission({ mission, onMission }: { mission: MissionState; onMission: (a: 'approve' | 'advance' | 'cancel') => void }) {
  const { t, locale } = useWebI18n();
  const pct = mission.phase === 'completed' ? 100 : Math.round(((mission.step - 1) / missionSteps.length) * 100);
  return <div className="oi-mission">
    <Card><div className="oi-row-head"><div><h3>{t('web.aura.mission.title')}</h3><span className="oi-sub">{mission.phase === 'completed' || mission.phase === 'cancelled' ? t(missionContent.phaseLabel[mission.phase]) : t('web.aura.mission.progressSteps', { step: formatDemoNumber(locale, Math.min(mission.step, 5)), total: formatDemoNumber(locale, missionSteps.length) })}</span></div><strong className="oi-pct">{formatDemoPercent(locale, pct)}</strong></div>
      <div className="oi-progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-valuetext={formatDemoPercent(locale, pct)} aria-label={t('web.aura.mission.progress.aria')}><b style={{ width: `${pct}%` }}/></div>
      <ol className="oi-mission-steps" role="list">{missionSteps.map((st, k) => { const n = k + 1; const done = mission.phase === 'completed' || n < mission.step; const current = n === mission.step && mission.phase !== 'completed'; return <li key={st.titleId} className={done ? 'done' : current ? 'current' : ''} aria-current={current ? 'step' : undefined}>{done ? <Check aria-hidden="true"/> : current ? (mission.phase === 'running' ? <Loader2 className="animate-spin" aria-hidden="true"/> : <ShieldAlert aria-hidden="true"/>) : <Circle aria-hidden="true"/>}<div><strong>{t(st.titleId)}</strong><span>{current && mission.phase === 'awaiting-approval' ? t('web.aura.mission.awaitingAuthorization') : t(st.subId, localizedValues(locale, st.subValues))}</span></div></li>; })}</ol>
    </Card>
    <Card><h3>{t('web.aura.mission.whatWillBeDone')}</h3><div className="oi-kpis small">{missionContent.counts.map(c => <div key={c.labelId}><strong>{formatDemoNumber(locale, c.value)}</strong><span>{t(c.labelId)}</span></div>)}</div></Card>
    {mission.phase === 'awaiting-approval' && <div className="oi-approval" role="alert"><ShieldAlert aria-hidden="true"/><div><strong>{t('web.aura.mission.approvalTitle')}</strong><p>{t('web.aura.mission.approvalText')}</p></div></div>}
    <div className="oi-actions">
      {mission.phase === 'awaiting-approval' && <><Button variant="outline" onClick={() => onMission('cancel')}>{t('account.memory.review.clearAllCancel')}</Button><Button onClick={() => onMission('approve')}>{t('web.aura.mission.approve')}<ArrowUpRight aria-hidden="true"/></Button></>}
      {mission.phase === 'running' && <Button variant="outline" onClick={() => onMission('cancel')}>{t('web.aura.mission.interrupt')}</Button>}
    </div>
    {mission.phase === 'completed' && <p className="oi-note ok"><CheckCircle2 aria-hidden="true"/>{t('web.aura.mission.completedNote')}</p>}
    {mission.phase === 'cancelled' && <p className="oi-note"><X aria-hidden="true"/>{t('web.aura.mission.cancelledNote')}</p>}
  </div>;
}

function Unknown({ entry, onPrompt }: { entry: ResultEntry; onPrompt: (p: string) => void }) {
  const { t } = useWebI18n();
  const ai = entry.ai;
  if (ai?.state === 'loading') return <div className="oi-unknown" aria-live="polite"><Loader2 className="animate-spin" aria-hidden="true"/><h2>{t('web.aura.unknown.generating')}</h2><p>{t('web.aura.unknown.consulting', { prompt: entry.prompt })}</p></div>;
  if (ai?.state === 'ready') return <Card className="oi-ai">
    <span className="oi-sim-tag">{t('web.aura.unknown.aiTag')}</span>
    <div className="oi-ai-answer">{ai.answer.split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>)}</div>
    {ai.steps.length > 0 && <><h3><Lightbulb aria-hidden="true"/>{t('web.aura.project.finding.nextSteps')}</h3><ol className="oi-ai-steps" role="list">{ai.steps.map(s => <li key={s}><button type="button" onClick={() => onPrompt(s)}>{s}<ArrowUpRight aria-hidden="true"/></button></li>)}</ol></>}
    <p className="oi-note"><ShieldAlert aria-hidden="true"/>{t('web.aura.unknown.aiNote')}</p>
  </Card>;
  return <div className="oi-unknown"><Unplug aria-hidden="true"/><h2>{t('web.aura.unknown.failedTitle')}</h2><p>{ai?.errorId ? t(ai.errorId) : ai?.error ?? t('web.aura.unknown.noAnswer')}</p><Button variant="outline" onClick={() => onPrompt(entry.prompt)}>{t('settings.display.host.retry')}</Button></div>;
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
