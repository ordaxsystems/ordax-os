import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from 'react';
import { Mic, Send, Sparkles, Square, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useIntelligenceClient } from './client-context';
import { useWebAccount } from '../central/account-context';
import { meridianHomeContextKey } from '../../../ui/meridian-home-context.mjs';
import { deriveAuthorizedSpaces } from '../../../../services/spaces/authorized-view.mjs';
import { getSurfaceWindowTitle } from '../../../../services/surface/destination-catalog.mjs';
import './aura-content.css';

const AURA_CONVERSATION_DEADLINE_MS = 120_000;
type Props = { initialPrompt?: { text: string; scopeKey?: string } | undefined };
type ResultState =
  | { state: 'idle' }
  | { state: 'pending'; prompt: string; partial: string }
  | { state: 'unavailable' }
  | { state: 'error' }
  | { state: 'timeout' };

/** Aura consumes the OS Intelligence port; all transcript data stays in Surface memory. */
export function AuraContent({ initialPrompt }: Props) {
  const { client, snapshot, conversation } = useIntelligenceClient();
  const turns = useSyncExternalStore(conversation.subscribe, conversation.getSnapshot, conversation.getSnapshot);
  const { session, identity, authorized } = useWebAccount();
  const scopeKey = meridianHomeContextKey(identity, authorized.activeSpace);
  const scoped = conversation.getScope() === scopeKey;
  const visibleTurns = scoped ? turns : [];
  const productName = getSurfaceWindowTitle('intelligence');
  const [prompt, setPrompt] = useState('');
  const [voiceState, setVoiceState] = useState<'idle' | 'recording' | 'processing' | 'error'>('idle');
  const recorderRef = useRef<MediaRecorder | null>(null);
  const [result, setResult] = useState<ResultState>({ state: 'idle' });
  const activeRequest = useRef<AbortController | null>(null);
  const requestGeneration = useRef(0);
  const consumedInitialPrompt = useRef<Props['initialPrompt']>(undefined);

  // Scope is presentation isolation, never authorization; Native still checks
  // Identity and Space itself. Hide stale data before the effect can run.
  useEffect(() => {
    if (conversation.getScope() === scopeKey) return;
    requestGeneration.current++;
    activeRequest.current?.abort();
    activeRequest.current = null;
    conversation.bindScope(scopeKey);
    setResult({ state: 'idle' });
    setPrompt('');
  }, [conversation, scopeKey]);

  useEffect(() => {
    setResult({ state: 'idle' });
    return () => { requestGeneration.current++; activeRequest.current?.abort(); activeRequest.current = null; };
  }, [client]);

  useEffect(() => {
    if (snapshot.state !== 'degraded' && snapshot.state !== 'error') return;
    if (activeRequest.current) {
      requestGeneration.current++;
      activeRequest.current.abort();
      activeRequest.current = null;
      setResult({ state: 'unavailable' });
    }
  }, [snapshot.state]);

  const stop = useCallback(() => {
    requestGeneration.current++;
    activeRequest.current?.abort();
    activeRequest.current = null;
    setResult({ state: 'idle' });
  }, []);

  const startNewConversation = () => {
    stop();
    conversation.clear();
    setPrompt('');
  };

  const run = useCallback(async (raw: string) => {
    const normalized = raw.trim();
    // Synchronous in-flight guard: pending state alone lets two submits in
    // the same tick both send, aborting the first request after it started.
    if (!normalized || activeRequest.current || conversation.getScope() !== scopeKey) return;
    // The current OS ports, not a render-time closure, determine whether
    // this presentation is still showing the same subject and authorized Space.
    const liveIdentity = session.identity.getSnapshot();
    const liveAuthorized = deriveAuthorizedSpaces(
      liveIdentity, session.spaces.getSnapshot(), session.selection.getSnapshot());
    if (meridianHomeContextKey(liveIdentity, liveAuthorized.activeSpace) !== scopeKey) return;
    if (snapshot.state !== 'ready' || !snapshot.inferenceAvailable) {
      setResult({ state: 'unavailable' });
      return;
    }
    const controller = new AbortController();
    activeRequest.current = controller;
    const generation = ++requestGeneration.current;
    const context = conversation.context();
    setResult({ state: 'pending', prompt: normalized, partial: '' });
    let timedOut = false;
    const watchdog = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, AURA_CONVERSATION_DEADLINE_MS);
    try {
      const response = await client.ask(normalized, {
        context,
        signal: controller.signal,
        onDelta: (delta: string) => {
          if (controller.signal.aborted || generation !== requestGeneration.current) return;
          setResult(current => current.state === 'pending'
            ? { ...current, partial: (current.partial + delta).slice(0, 65536) }
            : current);
        },
      });
      if (controller.signal.aborted || generation !== requestGeneration.current) return;
      conversation.record(normalized, response);
      setPrompt('');
      setResult({ state: 'idle' });
    } catch {
      if (generation !== requestGeneration.current || (controller.signal.aborted && !timedOut)) return;
      setResult(timedOut ? { state: 'timeout' }
        : client.getSnapshot().state !== 'ready' ? { state: 'unavailable' } : { state: 'error' });
    } finally {
      clearTimeout(watchdog);
      if (activeRequest.current === controller) activeRequest.current = null;
    }
  }, [client, conversation, scopeKey, session, snapshot.inferenceAvailable, snapshot.state]);

  useEffect(() => {
    if (initialPrompt === undefined || consumedInitialPrompt.current === initialPrompt) return;
    consumedInitialPrompt.current = initialPrompt;
    // A window can receive a Home request before it mounts, or remount
    // with an earlier request still stored in the desktop reducer.
    // Unscoped and wrong-context requests are intentionally discarded.
    if (initialPrompt.scopeKey !== scopeKey) return;
    setPrompt(initialPrompt.text);
    void run(initialPrompt.text);
  }, [initialPrompt, run]);


  // Voice conversation: mic -> transcribe -> llama -> speak (host pipeline).
  // Audio stays on device; spoken answer plays from the host wav when a TTS
  // engine exists, otherwise speechSynthesis reads the same answer aloud.
  const toggleVoice = useCallback(async () => {
    if (voiceState === 'recording') { recorderRef.current?.stop(); return; }
    if (voiceState !== 'idle' || activeRequest.current) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onstop = async () => {
        stream.getTracks().forEach(track => track.stop());
        setVoiceState('processing');
        try {
          const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
          const audioBase64 = await new Promise<string>((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result).split(',', 2)[1] || '');
            reader.onerror = () => reject(new Error('audio-read-failed'));
            reader.readAsDataURL(blob);
          });
          const response = await fetch('/__ordax/native/voice-conversation', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ audioBase64, mimeType: blob.type }),
          });
          const payload = await response.json().catch(() => null);
          if (!response.ok || !payload?.transcript || !payload?.answer) throw new Error(payload?.reason || 'voice-unavailable');
          conversation.record(payload.transcript, {
            text: payload.answer, engineId: 'voice', modelId: payload.modelId || 'llama',
          });
          if (payload.audioBase64) {
            const audio = new Audio('data:' + (payload.audioMimeType || 'audio/wav') + ';base64,' + payload.audioBase64);
            void audio.play().catch(() => undefined);
          } else if ('speechSynthesis' in window) {
            const utterance = new SpeechSynthesisUtterance(payload.answer);
            utterance.lang = 'pt-BR';
            window.speechSynthesis.speak(utterance);
          }
          setVoiceState('idle');
        } catch { setVoiceState('error'); }
      };
      recorderRef.current = recorder;
      recorder.start();
      setVoiceState('recording');
    } catch { setVoiceState('error'); }
  }, [conversation, voiceState]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (result.state !== 'pending') void run(prompt);
  }

  const pending = scoped && result.state === 'pending';
  const available = snapshot.state === 'ready' && snapshot.inferenceAvailable;
  const serviceLabel = snapshot.state === 'ready' ? 'Pronta · ' + snapshot.modelId
    : snapshot.state === 'busy' ? 'Motor em uso · aguarde a liberação'
    : snapshot.state === 'error' ? 'Falha no serviço de IA local'
    : 'Motor de IA não disponível nesta sessão';

  return <section className="aura-experience" aria-label="Conversa com Aura">
    <header className="aura-toolbar">
      <div className="desktop-content-heading"><Sparkles aria-hidden="true"/><h2>{productName}</h2></div>
      <Button type="button" variant="outline" size="sm" onClick={startNewConversation} disabled={!visibleTurns.length && !pending && !prompt.trim()}>
        <Plus aria-hidden="true"/> Nova conversa
      </Button>
    </header>
    <p className="service-state" role="status" data-intelligence-state={snapshot.state}>{serviceLabel}</p>
    <div className="aura-thread" role="log" aria-label="Mensagens desta conversa" aria-live="polite">
      {visibleTurns.length === 0 && !pending && <p className="aura-thread-empty">Faça uma pergunta para começar. As respostas reais aparecerão aqui quando o motor estiver pronto.</p>}
      {visibleTurns.map(turn => <div key={turn.id} className="aura-exchange">
        <article className="aura-turn" data-speaker="user"><span className="aura-speaker">Você</span><p>{turn.prompt}</p></article>
        <article className="aura-turn" data-speaker="aura"><span className="aura-speaker">{productName}</span><p>{turn.answer}</p><p className="service-state">{turn.engineId} · {turn.modelId}</p></article>
      </div>)}
      {pending && <div className="aura-exchange" aria-busy="true">
        <article className="aura-turn" data-speaker="user"><span className="aura-speaker">Você</span><p>{result.prompt}</p></article>
        <article className="aura-turn" data-speaker="aura"><span className="aura-speaker">{productName} · processando</span><p>{result.partial || 'Aguardando resposta do motor…'}</p></article>
      </div>}
    </div>
    <form className="aura-search" onSubmit={submit}>
      <Sparkles className="aura-star" aria-hidden="true"/>
      <input aria-label="Pergunta para a Aura" placeholder={available ? 'Pergunte ou continue a conversa…' : 'Aguardando disponibilidade do motor…'} value={scoped ? prompt : ''} onChange={event => setPrompt(event.target.value)} disabled={pending || !scoped}/>
      <Button type="button" variant="outline" onClick={() => void toggleVoice()} disabled={pending || voiceState === 'processing' || !scoped} aria-label={voiceState === 'recording' ? 'Parar gravação e enviar' : 'Falar com a Aura'} aria-pressed={voiceState === 'recording'}>
        {voiceState === 'recording' ? <Square aria-hidden="true"/> : <Mic aria-hidden="true"/>}
        {voiceState === 'recording' ? 'Parar' : voiceState === 'processing' ? 'Ouvindo…' : 'Falar'}
      </Button>
      {pending ? <Button type="button" variant="outline" onClick={stop} aria-label="Interromper espera da resposta"><Square aria-hidden="true"/> Parar</Button>
        : <Button type="submit" className="send-button" aria-label="Enviar pergunta" disabled={!available || !scoped || !prompt.trim()}><Send aria-hidden="true"/></Button>}
    </form>
    {scoped && result.state === 'unavailable' && <p className="desktop-unconnected aura-feedback" role="status">O motor não está pronto. Sua pergunta foi preservada; tente novamente quando estiver disponível.</p>}
    {scoped && result.state === 'error' && <p className="desktop-unconnected aura-feedback" role="alert">Não foi possível concluir a solicitação. A pergunta foi preservada para nova tentativa.</p>}
    {scoped && result.state === 'timeout' && <p className="desktop-unconnected aura-feedback" role="alert">A Aura não respondeu dentro do prazo. A espera foi encerrada; nenhuma resposta foi confirmada.</p>}
    {voiceState === 'error' && <p className="desktop-unconnected aura-feedback" role="alert">Voz indisponível: verifique microfone, transcrição (whisper) e o motor local (llama). Nada foi enviado para fora do aparelho.</p>}
    <p className="aura-footnote">Conversa temporária nesta sessão da Surface. Sem sincronização ou memória persistente; somente respostas confirmadas entram no contexto.</p>
  </section>;
}
