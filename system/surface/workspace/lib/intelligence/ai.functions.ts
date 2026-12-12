import type { ResultEntry } from './demo';

// Preserve the UI response contract; this presentation never invokes a provider.
// Failures carry a message id so the surface renders them in the active locale.
type PreviewResponse =
  | { ok: true; reply: Pick<NonNullable<ResultEntry['ai']>, 'answer' | 'steps'> }
  | { ok: false; status: number; messageId: string };

export async function askIntelligence(_: unknown): Promise<PreviewResponse> {
  return { ok: false, status: 503, messageId: 'web.aura.ai.notConnected' };
}
