/**
 * OrdaX Intelligence — demonstration engine (presentation only).
 * Deterministic keyword matching over isolated fixtures. It never calls a model,
 * never reads user data and never executes operations. Real interpretation
 * belongs to the official OrdaX OS / Intelligence owners.
 */
export type ScenarioKind = 'recipe' | 'gallery' | 'report' | 'document' | 'project' | 'mission' | 'unknown';
export type Stage = 'interpreting' | 'consulting' | 'organizing' | 'preparing';
export const stages: { id: Stage; label: string }[] = [
  { id: 'interpreting', label: 'Interpretando' },
  { id: 'consulting', label: 'Consultando' },
  { id: 'organizing', label: 'Organizando' },
  { id: 'preparing', label: 'Preparando' },
];

export type RecipeState = { servings: number; shopping: boolean };
export type MissionState = { phase: 'awaiting-approval' | 'running' | 'completed' | 'cancelled'; step: number };
export type ResultEntry = {
  id: string;
  kind: ScenarioKind;
  prompt: string;
  title: string;
  recipe?: RecipeState | undefined;
  mission?: MissionState | undefined;
  followUps: string[];
  /** Live model reply for prompts outside the demo scenarios. */
  ai?: { state: 'loading' | 'ready' | 'error'; answer: string; steps: string[]; error?: string } | undefined;
};

const norm = (v: string) => v.toLocaleLowerCase('pt-BR').normalize('NFD').replace(/[\u0300-\u036f]/g, '');

/** Strict matching: only the six documented scenarios and their explicit variations. Anything else is 'unknown'. */
export function classify(prompt: string): ScenarioKind {
  const t = norm(prompt);
  if (/bolo (salgado )?de atum/.test(t) && /receita|bolo/.test(t)) return 'recipe';
  if (/(imagen|imagem|foto|galeria)/.test(t) && /salvador/.test(t)) return 'gallery';
  if (/vendas/.test(t) && /(este|deste|do|neste) mes|mensal/.test(t)) return 'report';
  if (/\bpdf\b/.test(t) && /analis|resum/.test(t)) return 'document';
  if (/organiz/.test(t) && /documentos/.test(t) && /tipo/.test(t)) return 'mission';
  if (/analis/.test(t) && /(projeto.*studio|studio.*projeto|bay of all saints)/.test(t)) return 'project';
  return 'unknown';
}

const titles: Record<ScenarioKind, string> = {
  recipe: 'Bolo salgado de atum', gallery: 'Imagens de Salvador', report: 'Vendas do mês', document: 'Relatório Financeiro 2024',
  project: 'Projeto Bay of All Saints', mission: 'Organizar documentos por tipo', unknown: 'Solicitação não reconhecida',
};
const followUps: Record<ScenarioKind, string[]> = {
  recipe: ['Adapte para quatro pessoas', 'Faça minha lista de compras'],
  gallery: [], report: [], document: [], project: [], mission: [], unknown: [],
};

/** Applies a follow-up to the current result when the demo understands it; otherwise returns null. */
export function refine(entry: ResultEntry, prompt: string): ResultEntry | null {
  const t = norm(prompt);
  if (entry.kind === 'recipe' && entry.recipe) {
    const match = t.match(/(\d+|duas|dois|tres|quatro|cinco|seis|oito|dez)\s*pessoa/);
    const words: Record<string, number> = { dois: 2, duas: 2, tres: 3, quatro: 4, cinco: 5, seis: 6, oito: 8, dez: 10 };
    if (match?.[1]) { const n = Number(match[1]) || words[match[1]] || 0; if (n > 0 && n <= 50) return { ...entry, recipe: { ...entry.recipe, servings: n } }; }
    if (/lista de compras|compras/.test(t)) return { ...entry, recipe: { ...entry.recipe, shopping: true } };
  }
  return null;
}

export function createResult(prompt: string, id: string): ResultEntry {
  const kind = classify(prompt);
  return {
    id, kind, prompt, title: kind === 'unknown' ? (prompt.length > 48 ? `${prompt.slice(0, 48)}…` : prompt) : titles[kind], followUps: followUps[kind],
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
  { qty: 2, unit: 'latas de atum', shop: 'Atum em lata' }, { qty: 2, unit: 'ovos', shop: 'Ovos' },
  { qty: 1, unit: 'xícara de leite', shop: 'Leite' }, { qty: 2, unit: 'xícaras de farinha de trigo', shop: 'Farinha de trigo' },
  { qty: 1, unit: 'tomate picado', shop: 'Tomate' }, { qty: 1, unit: 'cebola picada', shop: 'Cebola' },
  { qty: 0.5, unit: 'xícara de óleo', shop: 'Óleo' }, { qty: 1, unit: 'colher de sopa de fermento', shop: 'Fermento químico' },
];
export function scaleQty(qty: number, servings: number) {
  const v = Math.round((qty * servings / 6) * 4) / 4;
  const whole = Math.floor(v); const frac = v - whole;
  const f = frac === 0.25 ? '¼' : frac === 0.5 ? '½' : frac === 0.75 ? '¾' : '';
  return whole === 0 ? (f || '¼') : `${whole}${f ? ` ${f}` : ''}`;
}

export const demoCommands: { label: string; prompt: string }[] = [
  { label: 'Receita', prompt: 'Mostre uma receita de bolo de atum' },
  { label: 'Galeria', prompt: 'Mostre imagens de Salvador' },
  { label: 'Relatório', prompt: 'Mostre minhas vendas deste mês' },
  { label: 'Documento', prompt: 'Analise este PDF' },
  { label: 'Projeto', prompt: 'Analise meu projeto no Studio' },
  { label: 'Missão', prompt: 'Organize meus documentos por tipo' },
];

/**
 * Result content fixtures — single source for what the result views render
 * and what copy/PDF export writes, so copying a result never drops the
 * content shown on screen.
 */
export const recipeContent = {
  time: '45 minutos', difficulty: 'Fácil',
  lead: 'Uma receita prática e saborosa, perfeita para refeições rápidas.',
  extraIngredient: 'Sal e temperos a gosto',
  steps: ['Preaqueça o forno a 180 °C e unte uma forma.', 'Bata no liquidificador ovos, leite e óleo.', 'Misture a farinha e, por último, o fermento.', 'Incorpore atum, tomate e cebola.', 'Asse por cerca de 35 minutos até dourar.'],
  tip: 'Escorra bem o atum e deixe o bolo descansar 10 minutos antes de cortar.',
  variation: 'Troque o atum por frango desfiado ou adicione milho e azeitonas.',
};
export const galleryCaptions = ['Elevador Lacerda ao pôr do sol', 'Pelourinho com casarões coloridos', 'Farol da Barra ao entardecer', 'Paisagem ilustrativa OrdaX'];
export const reportContent = {
  kpis: [{ value: 'R$ 12.480', label: 'Receita total', delta: '+12%' }, { value: '320', label: 'Pedidos', delta: '+8%' }, { value: 'R$ 39', label: 'Ticket médio', delta: '+4%' }],
  days: [5, 8, 6, 9, 7, 11, 10, 6, 12, 9, 8, 13, 11, 10, 14, 9, 12, 15, 11, 13, 10, 16, 12, 14, 11, 17, 13, 15, 12, 18],
  products: [{ name: 'Miniaturas', share: 38 }, { name: 'Dioramas', share: 27 }, { name: 'Impressões', share: 18 }, { name: 'Outros', share: 17 }],
};
export const documentContent = {
  summary: 'Este relatório apresenta crescimento de 18% na receita em relação ao ano anterior, com destaque para o segmento de produtos digitais.',
  details: ['Página 2: margem operacional estável em 22%.', 'Página 3: expansão internacional prevista para o 2º semestre.'],
};
export type ProjectFinding = { icon: 'code' | 'warn' | 'ok' | 'idea'; title: string; sub: string; tone?: string };
export const projectContent: Record<string, ProjectFinding[]> = {
  Resumo: [{ icon: 'code', title: '12 arquivos modificados', sub: 'nas últimas 24 horas' }, { icon: 'warn', title: '3 avisos de performance', sub: 'a serem verificados', tone: 'warn' }, { icon: 'ok', title: 'Mapas e colisões ok', sub: 'última auditoria passou (46/46)', tone: 'ok' }, { icon: 'idea', title: 'Próximos passos', sub: 'otimizar LOD e ajustar iluminação' }],
  Alterações: [{ icon: 'code', title: 'scenes/harbor.umap', sub: '+142 −38' }, { icon: 'code', title: 'materials/water.uasset', sub: 'shader atualizado' }],
  Problemas: [{ icon: 'warn', title: 'Draw calls elevados no porto', sub: '2.400 por quadro', tone: 'warn' }, { icon: 'warn', title: 'Textura 8K sem mipmaps', sub: 'buildings_atlas', tone: 'warn' }],
  Sugestões: [{ icon: 'idea', title: 'Agrupar instâncias de barcos', sub: 'reduz draw calls' }, { icon: 'idea', title: 'Gerar mipmaps', sub: 'economia de memória' }],
};
export const missionContent = {
  steps: [{ t: 'Analisando arquivos', s: '1.248 arquivos de exemplo' }, { t: 'Classificando por tipo', s: 'Documentos, imagens, modelos, vídeos' }, { t: 'Preparando organização', s: 'Prévia das pastas' }, { t: 'Executando organização', s: 'Movimentação simulada' }, { t: 'Concluindo e gerando relatório', s: 'Recibo de demonstração' }],
  counts: [{ value: '432', label: 'Documentos' }, { value: '621', label: 'Imagens' }, { value: '128', label: 'Modelos 3D' }, { value: '67', label: 'Vídeos' }],
  phaseLabel: { 'awaiting-approval': 'Aguardando autorização', running: 'Em execução', completed: 'Concluída (demonstração)', cancelled: 'Cancelada' } as Record<MissionState['phase'], string>,
};
