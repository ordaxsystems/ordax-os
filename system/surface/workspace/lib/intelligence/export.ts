import { documentContent, galleryCaptions, missionContent, projectContent, recipeContent, recipeIngredients, reportContent, scaleQty, type ResultEntry } from './demo';
import { pdfSafeText } from './pdf-text.mjs';

export const SIMULATION_NOTICE = 'AVISO: Simulação de demonstração com dados fictícios. Nenhum provedor, arquivo ou operação real foi utilizado.';
export const AI_NOTICE = 'AVISO: Resposta gerada por IA em prévia provisória. Pode conter erros; nenhuma ação foi executada no OrdaX.';

/** Plain-text export of a result; carries the same content the result view shows, plus the notice that applies to it. */
export function entryToText(e: ResultEntry): string {
  const lines = ['OrdaX Intelligence', e.title, `Solicitação: ${e.prompt}`, ''];
  if (e.kind === 'unknown') {
    if (e.ai?.state === 'ready') {
      lines.push(e.ai.answer, '');
      if (e.ai.steps.length) lines.push('Próximos passos:', ...e.ai.steps.map((s, i) => `${i + 1}. ${s}`), '');
      lines.push(AI_NOTICE);
    } else lines.push('Nenhuma resposta disponível.');
    return lines.join('\n');
  }
  lines.push(SIMULATION_NOTICE, '');
  if (e.kind === 'recipe' && e.recipe) {
    lines.push(recipeContent.lead, `${recipeContent.time} · ${e.recipe.servings} porções · ${recipeContent.difficulty}`, '', 'Ingredientes:', ...recipeIngredients.map(i => `- ${scaleQty(i.qty, e.recipe!.servings)} ${i.unit}`), `- ${recipeContent.extraIngredient}`, '', 'Modo de preparo:', ...recipeContent.steps.map((s, i) => `${i + 1}. ${s}`), '', `Dicas: ${recipeContent.tip}`, `Variações: ${recipeContent.variation}`);
    if (e.recipe.shopping) lines.push('', 'Lista de compras:', ...recipeIngredients.map(i => `[ ] ${i.shop}`));
  }
  if (e.kind === 'gallery') lines.push('Imagens:', ...galleryCaptions.map(c => `- ${c}`));
  if (e.kind === 'report') {
    lines.push(...reportContent.kpis.map(k => `${k.label}: ${k.value} (${k.delta})`), '', 'Vendas diárias:', ...reportContent.days.map((d, k) => `Dia ${k + 1}: ${d} pedidos · R$ ${d * 80}`), '', 'Principais produtos:', ...reportContent.products.map(p => `- ${p.name}: ${p.share}%`));
  }
  if (e.kind === 'document') lines.push('Resumo do documento:', documentContent.summary, ...documentContent.details.map(d => `- ${d}`));
  if (e.kind === 'project') {
    for (const [section, findings] of Object.entries(projectContent)) lines.push(`${section}:`, ...findings.map(f => `- ${f.title} — ${f.sub}`), '');
  }
  if (e.mission) {
    lines.push(`Estado da missão: ${missionContent.phaseLabel[e.mission.phase]}`, ...missionContent.steps.map((s, k) => `${k + 1}. ${s.t} — ${s.s}`), '', ...missionContent.counts.map(c => `${c.label}: ${c.value}`));
  }
  if (e.followUps.length) lines.push('', 'Próximos passos sugeridos:', ...e.followUps.map(f => `- ${f}`));
  return lines.join('\n').trim();
}

export async function exportEntryPdf(e: ResultEntry) {
  const { jsPDF } = await import('jspdf');
  const doc = new jsPDF({ unit: 'pt', format: 'a4' });
  const w = doc.internal.pageSize.getWidth() - 96; const h = doc.internal.pageSize.getHeight();
  let y = 56;
  for (const line of pdfSafeText(entryToText(e)).split('\n')) {
    const bold = y === 56 || line.startsWith('AVISO');
    doc.setFont('helvetica', bold ? 'bold' : 'normal').setFontSize(y === 56 ? 16 : 11);
    for (const part of doc.splitTextToSize(line || ' ', w) as string[]) {
      if (y > h - 48) { doc.addPage(); y = 56; }
      doc.text(part, 48, y); y += 16;
    }
  }
  doc.save(`ordax-intelligence-${e.id}.pdf`);
}
