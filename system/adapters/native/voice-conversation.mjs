// Native voice conversation port: mic audio -> host transcribe/llama/TTS
// pipeline. This adapter is the only presentation-side owner of the native
// endpoint; shared workspace UI consumes the port and never names the
// native transport, so the Web composition simply composes no voice port
// and the Aura voice action degrades honestly there.
export function createNativeVoiceConversation(windowRef = globalThis.window) {
  if (!windowRef || typeof windowRef.fetch !== "function") return null;
  return Object.freeze({
    async converse({ audioBase64, mimeType, locale }) {
      const response = await windowRef.fetch("/__ordax/native/voice-conversation", {
        method: "POST",
        cache: "no-store",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ audioBase64, mimeType, locale }),
      });
      const payload = await response.json().catch(() => null);
      if (!response?.ok || !payload?.transcript || !payload?.answer) {
        throw new Error(payload?.reason || "voice-unavailable");
      }
      return payload;
    },
  });
}
