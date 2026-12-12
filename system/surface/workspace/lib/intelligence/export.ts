import { documentContent, entryTitle, formatDemoCurrency, formatDemoNumber, formatDemoPercent, galleryCaptionIds, missionContent, projectContent, recipeContent, recipeIngredients, reportContent, scaleQty, type ResultEntry, type Translate } from './demo';
import { pdfSafeText } from './pdf-text.mjs';

export const SIMULATION_NOTICE_ID = 'web.aura.export.simulationNotice';
export const AI_NOTICE_ID = 'web.aura.export.aiNotice';

/** Fixture placeholder values (counts) formatted for the export locale. */
function localizedValues(locale: string, values?: Record<string, string | number>) {
  if (!values) return undefined;
  return Object.fromEntries(Object.entries(values).map(([key, value]) =>
    [key, typeof value === 'number' ? formatDemoNumber(locale, value) : value]));
}

/** Plain-text export of a result in the active locale; carries the same content the result view shows, plus the notice that applies to it. */
export function entryToText(e: ResultEntry, t: Translate, locale: string): string {
  const lines = ['OrdaX Intelligence', entryTitle(e, t), t('web.aura.export.request', { prompt: e.prompt }), ''];
  if (e.kind === 'unknown') {
    if (e.ai?.state === 'ready') {
      lines.push(e.ai.answer, '');
      if (e.ai.steps.length) lines.push(t('web.aura.export.nextStepsHeading'), ...e.ai.steps.map((s, i) => `${i + 1}. ${s}`), '');
      lines.push(t(AI_NOTICE_ID));
    } else lines.push(t('web.aura.export.noAnswerAvailable'));
    return lines.join('\n');
  }
  lines.push(t(SIMULATION_NOTICE_ID), '');
  if (e.kind === 'recipe' && e.recipe) {
    lines.push(t(recipeContent.leadId),
      t('web.aura.export.recipeMeta', { time: t(recipeContent.timeId), count: formatDemoNumber(locale, e.recipe.servings), difficulty: t(recipeContent.difficultyId) }),
      '', t('web.aura.export.ingredientsHeading'),
      ...recipeIngredients.map(i => `- ${scaleQty(i.qty, e.recipe!.servings)} ${t(i.unitId)}`),
      `- ${t(recipeContent.extraIngredientId)}`, '', t('web.aura.export.preparationHeading'),
      ...recipeContent.stepIds.map((s, i) => `${i + 1}. ${t(s)}`), '',
      t('web.aura.export.tipsLine', { tip: t(recipeContent.tipId) }),
      t('web.aura.export.variationsLine', { variation: t(recipeContent.variationId) }));
    if (e.recipe.shopping) lines.push('', t('web.aura.export.shoppingHeading'), ...recipeIngredients.map(i => `[ ] ${t(i.shopId)}`));
  }
  if (e.kind === 'gallery') lines.push(t('web.aura.export.imagesHeading'), ...galleryCaptionIds.map(c => `- ${t(c)}`));
  if (e.kind === 'report') {
    lines.push(...reportContent.kpis.map(k => `${t(k.labelId)}: ${k.kind === 'currency' ? formatDemoCurrency(locale, k.value) : formatDemoNumber(locale, k.value)} (${formatDemoPercent(locale, k.deltaPercent, true)})`),
      '', t('web.aura.export.dailySalesHeading'),
      ...reportContent.days.map((d, k) => t('web.aura.export.dailySalesLine', { day: formatDemoNumber(locale, k + 1), orders: formatDemoNumber(locale, d), amount: formatDemoCurrency(locale, d * 80) })),
      '', t('web.aura.export.topProductsHeading'),
      ...reportContent.products.map(p => `- ${t(p.nameId)}: ${formatDemoPercent(locale, p.share)}`));
  }
  if (e.kind === 'document') lines.push(t('web.aura.export.documentSummaryHeading'), t(documentContent.summaryId), ...documentContent.detailIds.map(d => `- ${t(d)}`));
  if (e.kind === 'project') {
    for (const section of projectContent) lines.push(`${t(section.sectionId)}:`,
      ...section.findings.map(f => `- ${f.titleId ? t(f.titleId, localizedValues(locale, f.titleValues)) : f.title} — ${f.subId ? t(f.subId, localizedValues(locale, f.subValues)) : f.sub}`), '');
  }
  if (e.mission) {
    lines.push(t('web.aura.export.missionState', { phase: t(missionContent.phaseLabel[e.mission.phase]) }),
      ...missionContent.steps.map((s, k) => `${k + 1}. ${t(s.titleId)} — ${t(s.subId, localizedValues(locale, s.subValues))}`),
      '', ...missionContent.counts.map(c => `${t(c.labelId)}: ${formatDemoNumber(locale, c.value)}`));
  }
  if (e.followUps.length) lines.push('', t('web.aura.export.suggestedNextSteps'), ...e.followUps.map(f => `- ${t(f)}`));
  return lines.join('\n').trim();
}

export async function exportEntryPdf(e: ResultEntry, t: Translate, locale: string) {
  const { jsPDF } = await import('jspdf');
  const doc = new jsPDF({ unit: 'pt', format: 'a4' });
  const w = doc.internal.pageSize.getWidth() - 96; const h = doc.internal.pageSize.getHeight();
  const notices = new Set([t(SIMULATION_NOTICE_ID), t(AI_NOTICE_ID)]);
  let y = 56;
  for (const line of pdfSafeText(entryToText(e, t, locale)).split('\n')) {
    const bold = y === 56 || notices.has(line);
    doc.setFont('helvetica', bold ? 'bold' : 'normal').setFontSize(y === 56 ? 16 : 11);
    for (const part of doc.splitTextToSize(line || ' ', w) as string[]) {
      if (y > h - 48) { doc.addPage(); y = 56; }
      doc.text(part, 48, y); y += 16;
    }
  }
  doc.save(`ordax-intelligence-${e.id}.pdf`);
}
