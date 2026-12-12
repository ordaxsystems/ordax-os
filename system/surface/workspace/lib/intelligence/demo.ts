/**
 * OrdaX Intelligence — demonstration engine (presentation only).
 * Deterministic keyword matching over isolated fixtures. It never calls a model,
 * never reads user data and never executes operations. Real interpretation
 * belongs to the official OrdaX OS / Intelligence owners.
 *
 * Every rendered fixture string is a Surface message id (web.aura.*),
 * resolved with the active locale at render/export time; only proper
 * names and file names stay literal. Keyword matching accepts the demo
 * prompts and follow-ups in every catalog locale, so a localized
 * suggestion still reaches the same scenario.
 */
export type ScenarioKind = 'recipe' | 'gallery' | 'report' | 'document' | 'project' | 'mission' | 'unknown';
export type Stage = 'interpreting' | 'consulting' | 'organizing' | 'preparing';
export const stages: { id: Stage; labelId: string }[] = [
  { id: 'interpreting', labelId: 'web.aura.stage.interpreting' },
  { id: 'consulting', labelId: 'web.aura.stage.consulting' },
  { id: 'organizing', labelId: 'web.aura.stage.organizing' },
  { id: 'preparing', labelId: 'web.aura.stage.preparing' },
];

export type RecipeState = { servings: number; shopping: boolean };
export type MissionState = { phase: 'awaiting-approval' | 'running' | 'completed' | 'cancelled'; step: number };
export type ResultEntry = {
  id: string;
  kind: ScenarioKind;
  prompt: string;
  /** User-text title for unknown requests; demo scenarios use titleId. */
  title: string;
  titleId?: string | undefined;
  recipe?: RecipeState | undefined;
  mission?: MissionState | undefined;
  /** Follow-up suggestion message ids, resolved (and submitted) localized. */
  followUps: string[];
  /** Live model reply for prompts outside the demo scenarios. */
  ai?: { state: 'loading' | 'ready' | 'error'; answer: string; steps: string[]; error?: string; errorId?: string } | undefined;
};

export type Translate = (id: string, values?: Record<string, string | number>) => string;

/** Localized entry title; unknown requests keep the user's own words. */
export function entryTitle(entry: ResultEntry, t: Translate): string {
  return entry.titleId ? t(entry.titleId) : entry.title;
}

const norm = (v: string) => v.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');

/** Strict matching: only the six documented scenarios and their explicit variations, in any catalog locale. Anything else is 'unknown'. */
export function classify(prompt: string): ScenarioKind {
  const t = norm(prompt);
  if (/(bolo (salgado )?de atum|tuna cake|pastel (salado )?de atun|thunfischkuchen|gateau (sale )?au thon)/.test(t)
    && /(receita|bolo|recipe|cake|receta|pastel|rezept|kuchen|recette|gateau)/.test(t)) return 'recipe';
  if (/(imagen|imagem|foto|galeria|image|photo|gallery|bild|galerie)/.test(t) && /salvador/.test(t)) return 'gallery';
  if (/(vendas|sales|ventas|verkauf|umsatz|ventes)/.test(t)
    && /(este|deste|do|neste) mes|mensal|this month|monthly|este mes|mensual|diesem monat|monatlich|ce mois|mensuel/.test(t)) return 'report';
  if (/\bpdf\b/.test(t) && /(analis|analiz|analy|resum|summar|zusammenfass)/.test(t)) return 'document';
  if (/(organiz|organis|organize|organizar|organisieren|organiser)/.test(t)
    && /(documentos|documents|dokumente)/.test(t) && /(tipo|type|typ)/.test(t)) return 'mission';
  if (/(analis|analiz|analy)/.test(t)
    && /((projeto|project|proyecto|projekt|projet).*(studio)|(studio).*(projeto|project|proyecto|projekt|projet)|bay of all saints)/.test(t)) return 'project';
  return 'unknown';
}

const titleIds: Record<Exclude<ScenarioKind, 'unknown'>, string> = {
  recipe: 'web.aura.title.recipe', gallery: 'web.aura.title.gallery', report: 'web.aura.title.report',
  document: 'web.aura.title.document', project: 'web.aura.title.project', mission: 'web.aura.title.mission',
};
const followUps: Record<ScenarioKind, string[]> = {
  recipe: ['web.aura.followUp.servings', 'web.aura.followUp.shopping'],
  gallery: [], report: [], document: [], project: [], mission: [], unknown: [],
};

/** Applies a follow-up to the current result when the demo understands it; otherwise returns null. */
export function refine(entry: ResultEntry, prompt: string): ResultEntry | null {
  const t = norm(prompt);
  if (entry.kind === 'recipe' && entry.recipe) {
    const match = t.match(/(\d+|duas|dois|tres|quatro|cinco|seis|oito|dez|two|three|four|five|six|eight|ten|dos|cuatro|ocho|diez|zwei|drei|vier|funf|sechs|acht|zehn|deux|trois|quatre|cinq|huit|dix)\s*(pessoa|people|personas|personen|personnes|servings|porciones|portionen|portions)/);
    const words: Record<string, number> = {
      dois: 2, duas: 2, tres: 3, quatro: 4, cinco: 5, seis: 6, oito: 8, dez: 10,
      two: 2, three: 3, four: 4, five: 5, six: 6, eight: 8, ten: 10,
      dos: 2, cuatro: 4, ocho: 8, diez: 10,
      zwei: 2, drei: 3, vier: 4, funf: 5, sechs: 6, acht: 8, zehn: 10,
      deux: 2, trois: 3, quatre: 4, cinq: 5, huit: 8, dix: 10,
    };
    if (match?.[1]) { const n = Number(match[1]) || words[match[1]] || 0; if (n > 0 && n <= 50) return { ...entry, recipe: { ...entry.recipe, servings: n } }; }
    if (/(lista de compras|shopping list|lista de la compra|einkaufsliste|liste de courses)/.test(t)) return { ...entry, recipe: { ...entry.recipe, shopping: true } };
  }
  return null;
}

export function createResult(prompt: string, id: string): ResultEntry {
  const kind = classify(prompt);
  return {
    id, kind, prompt,
    title: kind === 'unknown' ? (prompt.length > 48 ? `${prompt.slice(0, 48)}…` : prompt) : '',
    titleId: kind === 'unknown' ? undefined : titleIds[kind],
    followUps: followUps[kind],
    recipe: kind === 'recipe' ? { servings: 6, shopping: false } : undefined,
    mission: kind === 'mission' ? { phase: 'awaiting-approval', step: 1 } : undefined,
    ai: kind === 'unknown' ? { state: 'loading', answer: '', steps: [] } : undefined,
  };
}

export function missionReducer(state: MissionState, action: 'approve' | 'advance' | 'cancel'): MissionState {
  if (action === 'cancel') return state.phase === 'completed' ? state : { ...state, phase: 'cancelled' };
  if (action === 'approve') return state.phase === 'awaiting-approval' ? { phase: 'running', step: 2 } : state;
  if (state.phase !== 'running') return state;
  return state.step >= 4 ? { phase: 'completed', step: 5 } : { ...state, step: state.step + 1 };
}

/** Fixture quantities are for 6 servings. */
export const recipeIngredients = [
  { qty: 2, unitId: 'web.aura.recipe.unit.tunaCans', shopId: 'web.aura.recipe.shop.tuna' },
  { qty: 2, unitId: 'web.aura.recipe.unit.eggs', shopId: 'web.aura.recipe.shop.eggs' },
  { qty: 1, unitId: 'web.aura.recipe.unit.milkCup', shopId: 'web.aura.recipe.shop.milk' },
  { qty: 2, unitId: 'web.aura.recipe.unit.flourCups', shopId: 'web.aura.recipe.shop.flour' },
  { qty: 1, unitId: 'web.aura.recipe.unit.tomato', shopId: 'web.aura.recipe.shop.tomato' },
  { qty: 1, unitId: 'web.aura.recipe.unit.onion', shopId: 'web.aura.recipe.shop.onion' },
  { qty: 0.5, unitId: 'web.aura.recipe.unit.oilCup', shopId: 'web.aura.recipe.shop.oil' },
  { qty: 1, unitId: 'web.aura.recipe.unit.bakingPowder', shopId: 'web.aura.recipe.shop.bakingPowder' },
];
export function scaleQty(qty: number, servings: number) {
  const v = Math.round((qty * servings / 6) * 4) / 4;
  const whole = Math.floor(v); const frac = v - whole;
  const f = frac === 0.25 ? '¼' : frac === 0.5 ? '½' : frac === 0.75 ? '¾' : '';
  return whole === 0 ? (f || '¼') : `${whole}${f ? ` ${f}` : ''}`;
}

export const demoCommands: { labelId: string; promptId: string }[] = [
  { labelId: 'web.aura.command.recipe.label', promptId: 'web.aura.command.recipe.prompt' },
  { labelId: 'web.aura.command.gallery.label', promptId: 'web.aura.command.gallery.prompt' },
  { labelId: 'web.aura.command.report.label', promptId: 'web.aura.command.report.prompt' },
  // "Documento" reuses the identical existing catalog message.
  { labelId: 'meridian.text.0994', promptId: 'web.aura.command.document.prompt' },
  { labelId: 'web.aura.command.project.label', promptId: 'web.aura.command.project.prompt' },
  { labelId: 'web.aura.command.mission.label', promptId: 'web.aura.command.mission.prompt' },
];

/**
 * Result content fixtures — single source for what the result views render
 * and what copy/PDF export writes, so copying a result never drops the
 * content shown on screen. Values are message ids (plus raw numbers,
 * formatted with Intl at render/export); file names stay literal.
 */
export const recipeContent = {
  timeId: 'web.aura.recipe.time', difficultyId: 'web.aura.recipe.difficulty',
  leadId: 'web.aura.recipe.lead',
  extraIngredientId: 'web.aura.recipe.extraIngredient',
  stepIds: ['web.aura.recipe.step.preheat', 'web.aura.recipe.step.blend', 'web.aura.recipe.step.flour', 'web.aura.recipe.step.fold', 'web.aura.recipe.step.bake'],
  tipId: 'web.aura.recipe.tip',
  variationId: 'web.aura.recipe.variation',
};
export const galleryCaptionIds = ['web.aura.gallery.caption.lacerda', 'web.aura.gallery.caption.pelourinho', 'web.aura.gallery.caption.barra', 'web.aura.gallery.caption.landscape'];
export const reportContent = {
  kpis: [
    { kind: 'currency' as const, value: 12480, labelId: 'web.aura.report.kpi.revenue', deltaPercent: 12 },
    // "Pedidos" reuses the identical existing catalog message.
    { kind: 'number' as const, value: 320, labelId: 'meridian.text.0752', deltaPercent: 8 },
    { kind: 'currency' as const, value: 39, labelId: 'web.aura.report.kpi.averageTicket', deltaPercent: 4 },
  ],
  days: [5, 8, 6, 9, 7, 11, 10, 6, 12, 9, 8, 13, 11, 10, 14, 9, 12, 15, 11, 13, 10, 16, 12, 14, 11, 17, 13, 15, 12, 18],
  products: [
    { nameId: 'web.aura.report.product.miniatures', share: 38 },
    { nameId: 'web.aura.report.product.dioramas', share: 27 },
    { nameId: 'web.aura.report.product.prints', share: 18 },
    { nameId: 'web.aura.report.product.others', share: 17 },
  ],
};
export const documentContent = {
  summaryId: 'web.aura.document.summary',
  detailIds: ['web.aura.document.detail.margin', 'web.aura.document.detail.expansion'],
};
export type ProjectFinding = {
  icon: 'code' | 'warn' | 'ok' | 'idea';
  titleId?: string; title?: string; titleValues?: Record<string, string | number>;
  subId?: string; sub?: string; subValues?: Record<string, string | number>;
  tone?: string;
};
export const projectContent: { sectionId: string; findings: ProjectFinding[] }[] = [
  { sectionId: 'web.aura.project.section.summary', findings: [
    { icon: 'code', titleId: 'web.aura.project.finding.filesChanged', titleValues: { count: 12 }, subId: 'web.aura.project.finding.filesChangedSub' },
    { icon: 'warn', titleId: 'web.aura.project.finding.perfWarnings', titleValues: { count: 3 }, subId: 'web.aura.project.finding.toCheck', tone: 'warn' },
    { icon: 'ok', titleId: 'web.aura.project.finding.mapsOk', subId: 'web.aura.project.finding.auditPassed', subValues: { passed: 46, total: 46 }, tone: 'ok' },
    { icon: 'idea', titleId: 'web.aura.project.finding.nextSteps', subId: 'web.aura.project.finding.nextStepsSub' },
  ] },
  { sectionId: 'web.aura.project.section.changes', findings: [
    { icon: 'code', title: 'scenes/harbor.umap', sub: '+142 −38' },
    { icon: 'code', title: 'materials/water.uasset', subId: 'web.aura.project.finding.shaderUpdated' },
  ] },
  { sectionId: 'web.aura.project.section.problems', findings: [
    { icon: 'warn', titleId: 'web.aura.project.finding.drawCalls', subId: 'web.aura.project.finding.perFrame', subValues: { count: 2400 }, tone: 'warn' },
    { icon: 'warn', titleId: 'web.aura.project.finding.textureNoMipmaps', sub: 'buildings_atlas', tone: 'warn' },
  ] },
  { sectionId: 'web.aura.project.section.suggestions', findings: [
    { icon: 'idea', titleId: 'web.aura.project.finding.groupBoats', subId: 'web.aura.project.finding.reducesDrawCalls' },
    { icon: 'idea', titleId: 'web.aura.project.finding.generateMipmaps', subId: 'web.aura.project.finding.memorySaving' },
  ] },
];
export const missionContent = {
  steps: [
    { titleId: 'web.aura.mission.step.analyzing', subId: 'web.aura.mission.step.analyzingSub', subValues: { count: 1248 } },
    { titleId: 'web.aura.mission.step.classifying', subId: 'web.aura.mission.step.classifyingSub' },
    { titleId: 'web.aura.mission.step.preparing', subId: 'web.aura.mission.step.preparingSub' },
    { titleId: 'web.aura.mission.step.executing', subId: 'web.aura.mission.step.executingSub' },
    { titleId: 'web.aura.mission.step.finishing', subId: 'web.aura.mission.step.finishingSub' },
  ] as { titleId: string; subId: string; subValues?: Record<string, string | number> }[],
  counts: [
    // "Documentos"/"Imagens" reuse the identical existing catalog messages.
    { value: 432, labelId: 'ownerApps.tab.docs' },
    { value: 621, labelId: 'shell.space.images' },
    { value: 128, labelId: 'web.aura.mission.count.models' },
    { value: 67, labelId: 'web.aura.mission.count.videos' },
  ],
  phaseLabel: {
    'awaiting-approval': 'web.aura.mission.phase.awaitingApproval',
    running: 'web.aura.mission.phase.running',
    completed: 'web.aura.mission.phase.completed',
    cancelled: 'web.aura.mission.phase.cancelled',
  } as Record<MissionState['phase'], string>,
};

/** Locale number/currency/percent formatting for fixture values. */
export function formatDemoNumber(locale: string, value: number): string {
  return new Intl.NumberFormat(locale).format(value);
}
export function formatDemoCurrency(locale: string, value: number): string {
  return new Intl.NumberFormat(locale, { style: 'currency', currency: 'BRL', maximumFractionDigits: 0 }).format(value);
}
export function formatDemoPercent(locale: string, percent: number, signed = false): string {
  return new Intl.NumberFormat(locale, {
    style: 'percent', maximumFractionDigits: 0,
    ...(signed ? { signDisplay: 'exceptZero' as const } : {}),
  }).format(percent / 100);
}
