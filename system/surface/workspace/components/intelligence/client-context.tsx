import { createContext, useContext, useMemo, useSyncExternalStore, type ReactNode } from 'react';
import { createIntelligenceClient } from '../../lib/intelligence/client.mjs';
import { createAuraConversationStore } from '../../lib/intelligence/conversation.mjs';

type IntelligenceClient = ReturnType<typeof createIntelligenceClient>;
type IntelligenceSnapshot = ReturnType<IntelligenceClient['getSnapshot']>;
export type VoiceConversationResult = {
  transcript: string; answer: string; modelId?: string;
  audioBase64?: string; audioMimeType?: string;
};
export type VoiceConversationPort = {
  converse(input: { audioBase64: string; mimeType: string; locale?: string }): Promise<VoiceConversationResult>;
};
type IntelligenceContextValue = { client: IntelligenceClient; snapshot: IntelligenceSnapshot; conversation: ReturnType<typeof createAuraConversationStore>; voiceConversation: VoiceConversationPort | null };

const IntelligenceClientContext = createContext<IntelligenceContextValue | null>(null);

/** Presentation-only injection point for the canonical Intelligence port. */
// Voice is an optional composed port (Native host pipeline). The Web
// composition passes none, so shared presentation never names a native
// transport and the voice action degrades honestly there.
export function IntelligenceClientProvider({ port, voiceConversation = null, children }: { port: unknown; voiceConversation?: VoiceConversationPort | null; children: ReactNode }) {
  const client = useMemo(() => createIntelligenceClient(port), [port]);
  const snapshot = useSyncExternalStore(client.subscribe, client.getSnapshot, client.getSnapshot);
  const conversation = useMemo(() => createAuraConversationStore(), [client]);
  const value = useMemo(() => ({ client, snapshot, conversation, voiceConversation }), [client, snapshot, conversation, voiceConversation]);
  return <IntelligenceClientContext.Provider value={value}>{children}</IntelligenceClientContext.Provider>;
}

export function useIntelligenceClient() {
  const value = useContext(IntelligenceClientContext);
  if (value === null) throw new Error('Intelligence client provider is required');
  return value;
}
