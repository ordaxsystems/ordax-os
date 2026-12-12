import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from 'react';
import { Mic, Send, Sparkles, Square, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useIntelligenceClient } from './client-context';
import { useWebAccount } from '../central/account-context';
import { useWebI18n } from '../central/preferences-context';
import { meridianHomeContextKey } from '../../../ui/meridian-home-context.mjs';
import { deriveAuthorizedSpaces } from '../../../../services/spaces/authorized-view.mjs';
import { getSurfaceWindowTitle } from '../../../../services/surface/destination-catalog.mjs';
import { createUnsavedExitGuard } from '../../../../services/surface/unsaved-exit-guard.mjs';
import { INTELLIGENCE_MAX_PROMPT_CHARS } from '../../../../contracts/intelligence.mjs';
import { AURA_MAX_CONTEXT_TURNS, AURA_MAX_VISIBLE_TURNS } from '../../lib/intelligence/conversation.mjs';
import './aura-content.css';

const AURA_CONVERSATION_DEADLINE_MS = 120_000;
type Props = { initialPrompt?: { text: string; scopeKey?: string } | undefined };
type ResultState =
  | { state: 'idle' }
  | { state: 'pending'; prompt: string; partial: string }
  // Unconfirmed partial text stays visible, labelled, and never enters
  // the conversation store or the next request context.
  | { state: 'stopped'; prompt: string; partial: string }
  | { state: 'unavailable'; prompt?: string; partial?: string }
  | { state: 'error'; prompt: string; partial: string }
  | { state: 'timeout'; prompt: string; partial: string }
  | { state: 'too-long' };

/** Aura consumes the OS Intelligence port; all transcript data stays in Surface memory. */
export function AuraContent({ initialPrompt }: Props) {
  const { client, snapshot, conversation, voiceConversation } = useIntelligenceClient();
  const turns = useSyncExternalStore(conversation.subscribe, conversation.getSnapshot, conversation.getSnapshot);
  const { session, identity, authorized } = useWebAccount();
  const { t, locale } = useWebI18n();
  const scopeKey = meridianHomeContextKey(identity, authorized.activeSpace);
  const scoped = conversation.getScope() === scopeKey;
  const visibleTurns = scoped ? turns : [];
  const productName = getSurfaceWindowTitle('intelligence');
  const [prompt, setPrompt] = useState('');
  const [voiceState, setVoiceState] = useState<'idle' | 'recording' | 'processing' | 'error'>('idle');
  const recorderRef = useRef<MediaRecorder | null>(null);
  const voiceStreamRef = useRef<MediaStream | null>(null);
  const voiceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const voiceGeneration = useRef(0);
  const [result, setResult] = useState<ResultState>({ state: 'idle' });
  const activeRequest = useRef<AbortController | null>(null);
  const requestGeneration = useRef(0);
  const consumedInitialPrompt = useRef<Props['initialPrompt']>(undefined);

  // An unsent question is unsaved text: closing or reloading asks first.
  // Sending clears the prompt, so a clean exit never warns.
  useEffect(() => {
    if (!prompt.trim()) return;
    const guard = createUnsavedExitGuard(window, () => true);
    return () => guard.dispose();
  }, [prompt]);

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
      setResult(current => current.state === 'pending'
        ? { state: 'unavailable', prompt: current.prompt, partial: current.partial }
        : { state: 'unavailable' });
    }
  }, [snapshot.state]);

  const stop = useCallback(() => {
    requestGeneration.current++;
    activeRequest.current?.abort();
    activeRequest.current = null;
    setResult(current => current.state === 'pending' && current.partial
      ? { state: 'stopped', prompt: current.prompt, partial: current.partial }
      : { state: 'idle' });
  }, []);

  const startNewConversation = () => {
    stop();
    setResult({ state: 'idle' });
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
    if (normalized.length > INTELLIGENCE_MAX_PROMPT_CHARS) {
      setResult({ state: 'too-long' });
      return;
    }
    if (snapshot.state !== 'ready' || !snapshot.inferenceAvailable) {
      setResult({ state: 'unavailable' });
      return;
    }
    const controller = new AbortController();
    activeRequest.current = controller;
    const generation = ++requestGeneration.current;
    const context = conversation.context(t);
    setResult({ state: 'pending', prompt: normalized, partial: '' });
    let partialText = '';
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
          partialText = Array.from(partialText + delta).slice(-65536).join('');
          const shown = partialText;
          setResult(current => current.state === 'pending'
            ? { ...current, partial: shown }
            : current);
        },
      });
      if (controller.signal.aborted || generation !== requestGeneration.current) return;
      conversation.record(normalized, response, scopeKey);
      setPrompt('');
      setResult({ state: 'idle' });
    } catch {
      if (generation !== requestGeneration.current || (controller.signal.aborted && !timedOut)) return;
      setResult(timedOut ? { state: 'timeout', prompt: normalized, partial: partialText }
        : client.getSnapshot().state !== 'ready'
          ? { state: 'unavailable', prompt: normalized, partial: partialText }
          : { state: 'error', prompt: normalized, partial: partialText });
    } finally {
      clearTimeout(watchdog);
      if (activeRequest.current === controller) activeRequest.current = null;
    }
  }, [client, conversation, scopeKey, session, snapshot.inferenceAvailable, snapshot.state, t]);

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
  const stopVoiceCapture = useCallback(() => {
    voiceGeneration.current++;
    if (voiceTimerRef.current) clearTimeout(voiceTimerRef.current);
    voiceTimerRef.current = null;
    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (recorder && recorder.state !== 'inactive') {
      recorder.onstop = null;
      try { recorder.stop(); } catch { /* already stopped */ }
    }
    voiceStreamRef.current?.getTracks().forEach(track => track.stop());
    voiceStreamRef.current = null;
  }, []);
  // Unmount or account/Space switch: mic off, in-flight answer discarded —
  // a late voice turn must never land (or speak) in the new scope.
  useEffect(() => () => { stopVoiceCapture(); window.speechSynthesis?.cancel(); }, [scopeKey, stopVoiceCapture]);

  const toggleVoice = useCallback(async () => {
    if (voiceState === 'recording') { recorderRef.current?.stop(); return; }
    // 'error' is retryable: a denied mic or dead host must not kill the
    // button for the life of the window.
    if ((voiceState !== 'idle' && voiceState !== 'error') || activeRequest.current) return;
    if (!voiceConversation) { setVoiceState('error'); return; }
    const generation = ++voiceGeneration.current;
    const forScope = scopeKey;
    setVoiceState('processing');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (generation !== voiceGeneration.current) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      voiceStreamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      let recordedBytes = 0;
      recorder.ondataavailable = event => {
        if (!event.data.size) return;
        recordedBytes += event.data.size;
        chunks.push(event.data);
        // Host cap is 8 MiB; stop at the source instead of uploading a
        // recording the pipeline will only reject as audio-invalid.
        if (recordedBytes > 8 * 1024 * 1024 && recorder.state !== 'inactive') recorder.stop();
      };
      recorder.onerror = () => {
        if (generation !== voiceGeneration.current) return;
        stopVoiceCapture();
        setVoiceState('error');
      };
      recorder.onstop = async () => {
        if (voiceTimerRef.current) clearTimeout(voiceTimerRef.current);
        voiceTimerRef.current = null;
        stream.getTracks().forEach(track => track.stop());
        if (voiceStreamRef.current === stream) voiceStreamRef.current = null;
        if (recorderRef.current === recorder) recorderRef.current = null;
        if (generation !== voiceGeneration.current) return;
        setVoiceState('processing');
        try {
          const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
          if (!blob.size || blob.size > 8 * 1024 * 1024) throw new Error('audio-invalid');
          const bytes = new Uint8Array(await blob.arrayBuffer());
          let binary = '';
          for (let offset = 0; offset < bytes.length; offset += 0x8000) {
            binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
          }
          const payload = await voiceConversation.converse({ audioBase64: btoa(binary), mimeType: blob.type, locale });
          if (generation !== voiceGeneration.current) return;
          // Scope is part of the record contract: without it the store
          // drops the turn and the spoken exchange never appears.
          conversation.record(payload.transcript, {
            text: payload.answer, engineId: 'voice', modelId: payload.modelId || 'llama',
          }, forScope);
          if (payload.audioBase64) {
            const audio = new Audio('data:' + (payload.audioMimeType || 'audio/wav') + ';base64,' + payload.audioBase64);
            void audio.play().catch(() => undefined);
          } else if ('speechSynthesis' in window) {
            const utterance = new SpeechSynthesisUtterance(payload.answer);
            utterance.lang = locale;
            window.speechSynthesis.speak(utterance);
          }
          setVoiceState('idle');
        } catch {
          if (generation === voiceGeneration.current) setVoiceState('error');
        }
      };
      recorderRef.current = recorder;
      recorder.start(1000);
      setVoiceState('recording');
      // A forgotten recording must not run (and upload) forever.
      voiceTimerRef.current = setTimeout(() => {
        if (recorder.state !== 'inactive') recorder.stop();
      }, 60_000);
    } catch {
      if (generation === voiceGeneration.current) setVoiceState('error');
    }
  }, [conversation, voiceConversation, voiceState, locale, scopeKey, stopVoiceCapture]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (result.state !== 'pending') void run(prompt);
  }

  const pending = scoped && result.state === 'pending';
  const available = snapshot.state === 'ready' && snapshot.inferenceAvailable;
  const serviceLabel = snapshot.state === 'ready' && snapshot.modelId ? t('web.aura.chat.service.ready', { model: snapshot.modelId })
    : snapshot.state === 'busy' ? t('web.aura.chat.service.busy')
    : snapshot.state === 'error' ? t('web.aura.chat.service.error')
    : t('web.aura.chat.service.unavailable');

  return <section className="aura-experience" aria-label={t('web.aura.chat.aria')}>
    <header className="aura-toolbar">
      <div className="desktop-content-heading"><Sparkles aria-hidden="true"/><h2>{productName}</h2></div>
      <Button type="button" variant="outline" size="sm" onClick={startNewConversation} disabled={!visibleTurns.length && !pending && !prompt.trim()}>
        <Plus aria-hidden="true"/> {t('ownerApps.chat.newTitle')}
      </Button>
    </header>
    <p className="service-state" role="status" data-intelligence-state={snapshot.state}>{serviceLabel}</p>
    <div className="aura-thread" role="log" aria-label={t('web.aura.chat.thread.aria')} aria-live="polite">
      {visibleTurns.length === 0 && !pending && !(scoped && 'prompt' in result && result.prompt) && <p className="aura-thread-empty">{t('web.aura.chat.empty')}</p>}
      {visibleTurns.map(turn => <div key={turn.id} className="aura-exchange">
        <article className="aura-turn" data-speaker="user"><span className="aura-speaker">{t('web.aura.chat.you')}</span><p>{turn.prompt}</p></article>
        <article className="aura-turn" data-speaker="aura"><span className="aura-speaker">{productName}</span><p>{turn.answer}</p><p className="service-state">{turn.engineId} · {turn.modelId}</p></article>
      </div>)}
      {scoped && result.state !== 'idle' && result.state !== 'too-long' && 'prompt' in result && result.prompt && <div className="aura-exchange" aria-busy={pending || undefined}>
        <article className="aura-turn" data-speaker="user"><span className="aura-speaker">{t('web.aura.chat.you')}</span><p>{result.prompt}</p></article>
        <article className="aura-turn" data-speaker="aura"><span className="aura-speaker">{productName} · {pending ? t('web.aura.chat.speaker.processing') : t('web.aura.chat.speaker.unconfirmed')}</span><p>{result.partial || (pending ? t('web.aura.chat.pending.waiting') : t('web.aura.chat.pending.none'))}</p></article>
      </div>}
    </div>
    <form className="aura-search" onSubmit={submit}>
      <Sparkles className="aura-star" aria-hidden="true"/>
      <input spellCheck={true} aria-label={t('web.aura.chat.input.aria')} placeholder={available ? t('web.aura.chat.input.placeholder') : t('web.aura.chat.input.placeholderWaiting')} value={scoped ? prompt : ''} onChange={event => setPrompt(event.target.value)} disabled={pending || !scoped}/>
      <Button type="button" variant="outline" onClick={() => void toggleVoice()} disabled={pending || voiceState === 'processing' || !scoped} aria-label={voiceState === 'recording' ? t('web.aura.chat.voice.stopAria') : t('web.aura.chat.voice.aria')} aria-pressed={voiceState === 'recording'}>
        {voiceState === 'recording' ? <Square aria-hidden="true"/> : <Mic aria-hidden="true"/>}
        {voiceState === 'recording' ? t('devtools.vm.stop') : voiceState === 'processing' ? t('web.aura.chat.voice.listening') : t('web.aura.chat.voice.talk')}
      </Button>
      {pending ? <Button type="button" variant="outline" onClick={stop} aria-label={t('web.aura.chat.stop.aria')}><Square aria-hidden="true"/> {t('devtools.vm.stop')}</Button>
        : <Button type="submit" className="send-button" aria-label={t('web.aura.chat.send.aria')} disabled={!available || !scoped || !prompt.trim()}><Send aria-hidden="true"/></Button>}
    </form>
    {scoped && result.state === 'unavailable' && <p className="desktop-unconnected aura-feedback" role="status">{t('web.aura.chat.feedback.unavailable')}</p>}
    {scoped && result.state === 'error' && <p className="desktop-unconnected aura-feedback" role="alert">{t('web.aura.chat.feedback.error')}</p>}
    {scoped && result.state === 'timeout' && <p className="desktop-unconnected aura-feedback" role="alert">{t('web.aura.chat.feedback.timeout')}</p>}
    {voiceState === 'error' && <p className="desktop-unconnected aura-feedback" role="alert">{t('web.aura.chat.feedback.voice')}</p>}
    {scoped && result.state === 'stopped' && <p className="desktop-unconnected aura-feedback" role="status">{t('web.aura.chat.feedback.stopped')}</p>}
    {scoped && result.state === 'too-long' && <p className="desktop-unconnected aura-feedback" role="alert">{t('web.aura.chat.feedback.tooLong', { limit: new Intl.NumberFormat(locale).format(INTELLIGENCE_MAX_PROMPT_CHARS) })}</p>}
    <p className="aura-footnote">{t('web.aura.chat.footnote', { visible: AURA_MAX_VISIBLE_TURNS, context: AURA_MAX_CONTEXT_TURNS })}</p>
  </section>;
}
