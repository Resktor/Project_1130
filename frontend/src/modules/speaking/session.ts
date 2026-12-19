import { useEffect, useRef, useState } from 'react';
import { buildLlmOverride, isGlobalLlmEnabled, loadLlmConfig } from '../../agent/llmClient';
import { playLocalEnglishUtterance, stopSpeakingAudio } from './audio';

export type Route = 'T' | 'R' | 'H';
export type NodeId = Route | 'G' | 'D' | 'P';
export type AudioMode = 'local' | 'robot';
export const routes: Route[] = ['T', 'R', 'H'];

export interface Materials {
  nodes: Record<NodeId, string>;
  routes: Record<
    Route,
    { path: NodeId[]; label: string; feature: string; stairs: boolean; meters: number; seconds: number }
  >;
  evidence: Record<string, string>;
  scenarios: Record<string, { label: string }>;
}

type Receipt = 'generated' | 'sent' | 'running' | 'completed' | 'cancelled' | 'failed';

export interface Directive {
  directiveId: string;
  stepCode: string;
  mechanisms: string[];
  services: string[];
  intent: string;
  attentionTarget: string;
  mapFocus: NodeId | null;
  allowSpeech: boolean;
  utteranceEn: string | null;
  speechRate?: number;
  reason: string;
  expectedNext: string[];
  status: Receipt;
  missing: string[];
  phase: string;
}

export interface RecordSummary {
  sessionId: string;
  scenarioId: string;
  confirmedRoute: Route | null;
  rounds: number;
  learningEvidence: Record<
    string,
    { performance: 'independent' | 'assisted' | 'unsampled'; quotes: string[] }
  >;
  scaffoldExposure: number;
  scaffoldUsage: number;
  nextPractice: string;
  corrected: boolean;
  completedAt?: string;
}

export interface Session extends RecordSummary {
  studentId: string;
  sessionVersion: number;
  phase: string;
  plan: string[];
  floorOwner: string;
  currentDirective: Directive;
  trace: Directive[];
  needsShown: number;
  scenario: { label: string };
  activePointing: Route | null;
  candidate: Route | null;
  chosenRoute: Route | null;
  recommendedRoute: Route | null;
  retellIndex: number;
  hint: string | null;
  engine: string;
  observation: string;
  issues: string[];
  dialogue: { role: string; text: string; id: string }[];
  expressedFacts: Record<
    string,
    { value: string | boolean | number; quote: string; correct: boolean; revision: boolean }
  >;
}

type EventInput = {
  type: 'ready' | 'point' | 'speech_start' | 'pause' | 'asr_final' | 'receipt';
  pointing?: Route | null;
  status?: Receipt | 'retry';
  directiveId?: string;
  text?: string;
  speechId?: string;
  confidence?: number;
  continuing?: boolean;
  llmOverride?: { apiBaseUrl: string; apiKey: string; model: string };
};

export const say = (text: string, continuing = false): EventInput => ({
  type: 'asr_final',
  text,
  speechId: crypto.randomUUID(),
  continuing,
});
export const point = (pointing: Route | null): EventInput => ({ type: 'point', pointing });
export const receipt = (s: Session, status: Receipt | 'retry'): EventInput => ({
  type: 'receipt',
  status,
  directiveId: s.currentDirective.directiveId,
});
export const advance = {
  generated: 'sent',
  sent: 'running',
  running: 'completed',
  failed: 'retry',
  cancelled: 'retry',
} as const;

export const full =
  "Go straight to Central Plaza. Library Terrace has stairs. Market Ramp and Glass Hall are step-free. Glass Hall is ten seconds quicker but forty meters farther than Market Ramp. I'd take Market Ramp.";
export const refer = "Of the two, I'd take this one.";

function examples(assisted: boolean, hurry: boolean) {
  const time = [
    ...(assisted ? [say('Can you help me?')] : []),
    say('Glass Hall is ten seconds quicker than Market Ramp.'),
  ];
  const distance = say(
    hurry ? 'Glass Hall is forty meters farther.' : 'Glass Hall is forty meters farther but a bit quicker.',
  );
  return [
    say("Hi! Let's look at the campus map together."),
    say('Go straight to Central Plaza. The left path has stairs.'),
    say('The middle path via Market Ramp is step-free.'),
    say('The right path through Glass Hall has no stairs either.'),
    point('R'),
    say(refer),
    say('Go ahead.'),
    say('Yes. Take the middle path via Market Ramp.'),
    ...(hurry ? [...time, distance] : [distance, ...time]),
    say("That's right."),
  ];
}

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function api<T>(path: string, signal: AbortSignal, body?: unknown): Promise<T> {
  const response = await fetch('/api/speaking/' + path, {
    signal,
    ...(body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
      : {}),
  });
  if (!response.ok)
    throw new ApiError(
      response.status,
      response.status === 409 ? '会话已更新，请刷新本轮状态。' : '口语服务请求失败，请检查连接后重试。',
    );
  return response.json();
}

function learner() {
  const key = 'welcome.student';
  const id = localStorage.getItem(key) || 'pad_' + crypto.randomUUID();
  localStorage.setItem(key, id);
  return id;
}

export function useWelcome() {
  const [studentId] = useState(learner);
  const [s, setSession] = useState<Session>();
  const [map, setMap] = useState<Materials>();
  const [history, setHistory] = useState<RecordSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [audioError, setAudioError] = useState('');
  const [audioPlaying, setAudioPlaying] = useState(false);
  const [audioMode, setAudioModeState] = useState<AudioMode>(() => {
    try {
      return sessionStorage.getItem('speaking.audioMode') === 'robot' ? 'robot' : 'local';
    } catch {
      return 'local';
    }
  });
  const [autoReceipt, setAutoReceiptState] = useState<boolean>(() => {
    try {
      return sessionStorage.getItem('speaking.autoReceipt') !== '0';
    } catch {
      return true;
    }
  });
  const [queue, setQueue] = useState<EventInput[] | null>(null);
  const [scenario, select] = useState('');

  const controller = useRef(new AbortController());
  const locked = useRef(false);
  const handledDirectiveRef = useRef<string | null>(null);
  const activePlaybackRef = useRef<{ directiveId: string; cancel: () => void } | null>(null);
  const latestSessionRef = useRef<Session | undefined>(undefined);
  latestSessionRef.current = s;

  const sid = s?.sessionId;
  const done = s?.phase === 'done';
  const query = '?studentId=' + encodeURIComponent(studentId);

  function cancelActivePlayback() {
    activePlaybackRef.current?.cancel();
    activePlaybackRef.current = null;
    stopSpeakingAudio();
    setAudioPlaying(false);
  }

  function setAudioMode(mode: AudioMode) {
    if (mode === audioMode) return;
    cancelActivePlayback();
    handledDirectiveRef.current = null;
    setAudioError('');
    setAudioModeState(mode);
    try {
      sessionStorage.setItem('speaking.audioMode', mode);
    } catch {}
  }

  function setAutoReceipt(enabled: boolean) {
    if (enabled === autoReceipt) return;
    if (!enabled) {
      cancelActivePlayback();
    }
    handledDirectiveRef.current = null;
    setAudioError('');
    setAutoReceiptState(enabled);
    try {
      sessionStorage.setItem('speaking.autoReceipt', enabled ? '1' : '0');
    } catch {}
  }

  function reset() {
    cancelActivePlayback();
    controller.current.abort();
    controller.current = new AbortController();
    locked.current = false;
    handledDirectiveRef.current = null;
    setBusy(false);
    setAudioError('');
    setError('');
    setQueue(null);
    setSession(undefined);
  }

  const fail = (e: Error) => {
    if (e.name !== 'AbortError') {
      setError(e.message);
      setQueue(null);
    }
  };

  useEffect(() => {
    const c = new AbortController();
    controller.current = c;
    api<Materials>('map', c.signal).then(setMap).catch(fail);
    return () => {
      stopSpeakingAudio();
      controller.current.abort();
    };
  }, []);

  useEffect(() => {
    const c = new AbortController();
    api<RecordSummary[]>('history' + query, c.signal)
      .then(setHistory)
      .catch(fail);
    return () => c.abort();
  }, [query, done]);

  function update(next: Session) {
    setSession((prev) =>
      prev && (prev.sessionId !== next.sessionId || prev.sessionVersion > next.sessionVersion) ? prev : next,
    );
  }

  useEffect(() => {
    if (!sid || done) return;
    const c = new AbortController();
    const stream = new EventSource('/api/events/stream' + query + '&sessionId=' + sid);
    const refresh = () => {
      void api<Session>('sessions/' + sid + query, c.signal)
        .then(update)
        .catch(fail);
    };
    stream.addEventListener('perception', refresh);
    stream.addEventListener('connected', refresh);
    return () => {
      stream.close();
      c.abort();
    };
  }, [sid, query, done]);

  function withLlmOverride(event: EventInput): EventInput {
    if (event.type !== 'asr_final' || event.llmOverride !== undefined) return event;
    if (!isGlobalLlmEnabled()) return event;
    const override = buildLlmOverride(loadLlmConfig());
    return override ? { ...event, llmOverride: override } : event;
  }

  async function postEvent(target: Session, event: EventInput, signal: AbortSignal): Promise<Session> {
    const enriched = withLlmOverride(event);
    const next = await api<Session>('sessions/' + target.sessionId + '/input', signal, {
      studentId,
      version: target.sessionVersion,
      ...enriched,
    });
    if (!signal.aborted) {
      update(next);
      latestSessionRef.current = next;
    }
    return next;
  }

  async function postReceiptWithRetry(
    directiveId: string,
    status: 'sent' | 'running' | 'completed' | 'failed',
    signal: AbortSignal,
  ): Promise<Session | undefined> {
    const order: Record<string, number> = { generated: 0, sent: 1, running: 2, completed: 3 };
    const submitOnce = async (target: Session): Promise<Session> => {
      if (target.currentDirective.directiveId !== directiveId) return target;
      const curStatus = target.currentDirective.status;
      if (curStatus === 'completed' || curStatus === 'failed' || curStatus === 'cancelled') return target;
      if (status !== 'failed' && (order[curStatus] ?? 0) >= (order[status] ?? 0)) return target;
      return postEvent(target, { type: 'receipt', directiveId, status }, signal);
    };

    const current = latestSessionRef.current;
    if (!current) return undefined;
    try {
      return await submitOnce(current);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && !signal.aborted) {
        const fresh = await api<Session>('sessions/' + current.sessionId + query, signal);
        if (signal.aborted) return undefined;
        update(fresh);
        latestSessionRef.current = fresh;
        return submitOnce(fresh);
      }
      throw e;
    }
  }

  async function run(path: string, body?: unknown, options?: { demo?: boolean; autoReady?: boolean }) {
    if (locked.current) return;
    locked.current = true;
    const signal = controller.current.signal;
    setBusy(true);
    setError('');
    setAudioError('');
    try {
      if (!map) setMap(await api<Materials>('map', signal));
      let next = await api<Session>(path, signal, body);
      if (signal.aborted) return;
      update(next);
      latestSessionRef.current = next;
      if (options?.autoReady && next.phase === 'align') {
        next = await postEvent(next, { type: 'ready' }, signal);
      }
      if (!signal.aborted && options?.demo !== undefined) {
        setQueue(examples(options.demo, next.scenarioId === 'B'));
      }
    } catch (e) {
      fail(e as Error);
    } finally {
      if (!signal.aborted) {
        locked.current = false;
        setBusy(false);
      }
    }
  }

  function start(config = scenario, demo?: boolean, autoReady = true) {
    reset();
    void run('sessions', { studentId, scenarioId: config || null }, { demo, autoReady });
  }

  function send(event: EventInput) {
    const cur = latestSessionRef.current;
    if (!cur) return;
    if (event.type === 'receipt' && (event.status === 'failed' || event.status === 'cancelled')) {
      cancelActivePlayback();
      handledDirectiveRef.current = null;
    }
    const enriched = withLlmOverride(event);
    void run('sessions/' + cur.sessionId + '/input', {
      studentId,
      version: cur.sessionVersion,
      ...enriched,
    });
  }

  // Real audio-driven receipt pipeline for local trial mode (no fake 1600ms speech timer).
  // Supports resuming an unfinished sent/running directive after mode switching and handles 409 conflicts.
  useEffect(() => {
    if (!s || done || busy) return;
    if (audioMode !== 'local' || !autoReceipt) return;
    const d = s.currentDirective;
    if (!d.allowSpeech || !d.utteranceEn) return;
    if (!['generated', 'sent', 'running'].includes(d.status)) return;
    if (handledDirectiveRef.current === d.directiveId) return;

    handledDirectiveRef.current = d.directiveId;
    const signal = controller.current.signal;
    const directiveId = d.directiveId;
    const utteranceText = d.utteranceEn;
    const speechRate = d.speechRate ?? 1.0;

    let cancelled = false;
    let stopAudioFn: (() => void) | null = null;
    const cancelThis = () => {
      cancelled = true;
      stopAudioFn?.();
      stopAudioFn = null;
    };
    activePlaybackRef.current = { directiveId, cancel: cancelThis };

    const isStillActive = () =>
      !cancelled && !signal.aborted && activePlaybackRef.current?.directiveId === directiveId;

    const executeRealPlayback = async () => {
      try {
        setAudioError('');
        await postReceiptWithRetry(directiveId, 'sent', signal);
        if (!isStillActive()) return;

        let runningSent = latestSessionRef.current?.currentDirective.status === 'running';
        const ensureRunning = async () => {
          if (runningSent || !isStillActive()) return;
          runningSent = true;
          setAudioPlaying(true);
          await postReceiptWithRetry(directiveId, 'running', signal);
        };

        await new Promise<void>((resolve) => {
          let runningPromise: Promise<void> = Promise.resolve();
          stopAudioFn = playLocalEnglishUtterance(utteranceText, speechRate, {
            onStart: () => {
              setAudioPlaying(true);
              runningPromise = ensureRunning().catch(() => {});
            },
            onEnd: () => {
              void runningPromise
                .then(async () => {
                  if (!isStillActive()) return;
                  if (!runningSent) await ensureRunning();
                  if (!isStillActive()) return;
                  setAudioPlaying(false);
                  await postReceiptWithRetry(directiveId, 'completed', signal);
                })
                .catch((e) => fail(e as Error))
                .finally(() => {
                  if (activePlaybackRef.current?.directiveId === directiveId) {
                    activePlaybackRef.current = null;
                  }
                  resolve();
                });
            },
            onError: (msg) => {
              void runningPromise
                .then(async () => {
                  if (!isStillActive()) return;
                  setAudioPlaying(false);
                  setAudioError(msg);
                  setQueue(null);
                  await postReceiptWithRetry(directiveId, 'failed', signal);
                })
                .catch(() => {})
                .finally(() => {
                  if (activePlaybackRef.current?.directiveId === directiveId) {
                    activePlaybackRef.current = null;
                  }
                  resolve();
                });
            },
          });
        });
      } catch (e) {
        if (isStillActive()) {
          setAudioPlaying(false);
          fail(e as Error);
        }
        if (activePlaybackRef.current?.directiveId === directiveId) {
          activePlaybackRef.current = null;
        }
      }
    };

    void executeRealPlayback();
  }, [s?.sessionId, s?.currentDirective.directiveId, s?.currentDirective.status, done, busy, audioMode, autoReceipt]);

  // Replay current spoken line (or retry failed/stalled directive) in local trial mode.
  function replayAudio() {
    const cur = latestSessionRef.current;
    if (!cur || audioMode !== 'local') return;
    const d = cur.currentDirective;
    if (d.status === 'failed' || d.status === 'cancelled') {
      handledDirectiveRef.current = null;
      setAudioError('');
      send(receipt(cur, 'retry'));
      return;
    }
    if (autoReceipt && d.allowSpeech && ['generated', 'sent', 'running'].includes(d.status) && !audioPlaying) {
      cancelActivePlayback();
      handledDirectiveRef.current = null;
      setAudioError('');
      setSession({ ...cur });
      return;
    }
    const line = d.utteranceEn || [...cur.dialogue].reverse().find((m) => m.role === 'robot')?.text;
    if (!line) return;
    setAudioError('');
    playLocalEnglishUtterance(line, d.speechRate ?? 1.0, {
      onStart: () => setAudioPlaying(true),
      onEnd: () => setAudioPlaying(false),
      onError: (msg) => {
        setAudioPlaying(false);
        setAudioError(msg);
      },
    });
  }

  // Scripted demo queue: waits for real playback completion in local auto mode; never fakes speech duration.
  useEffect(() => {
    if (!s || busy || !queue) return;
    if (done) {
      setQueue(null);
      return;
    }
    const d = s.currentDirective;
    if (d.status === 'failed' || d.status === 'cancelled') {
      setQueue(null);
      return;
    }

    // In local + autoReceipt mode, real audio playback handles all speech directives.
    if (audioMode === 'local' && autoReceipt && d.allowSpeech && d.status !== 'completed') {
      return;
    }

    const delay =
      d.status !== 'completed'
        ? d.status === 'running'
          ? 250
          : 120
        : s.hint
          ? 1200
          : 550;

    const timer = window.setTimeout(() => {
      if (d.status !== 'completed') {
        send(receipt(s, advance[d.status]));
      } else if (s.phase === 'align') {
        send({ type: 'ready' });
      } else if (queue.length) {
        send(queue[0]);
        setQueue(queue.slice(1));
      } else {
        setQueue(null);
      }
    }, delay);

    return () => window.clearTimeout(timer);
  }, [s, busy, queue, done, audioMode, autoReceipt]);

  return {
    s,
    map,
    history,
    busy,
    error,
    audioError,
    audioPlaying,
    audioMode,
    setAudioMode,
    autoReceipt,
    setAutoReceipt,
    replayAudio,
    scenario,
    select,
    start,
    send,
    reset,
    playing: !!queue,
    stop: () => {
      cancelActivePlayback();
      setQueue(null);
    },
    refresh: () => (sid ? void run('sessions/' + sid + query) : window.location.reload()),
  };
}

export type Welcome = ReturnType<typeof useWelcome>;
