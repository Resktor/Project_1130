import { useEffect, useRef, useState } from 'react';
import { buildLlmOverride, isGlobalLlmEnabled, loadLlmConfig } from '../../agent/llmClient';
import { isAbortLikeError, loadInitialResource, toFriendlyMessage } from '../../api/backendClient';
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
  expression: string;
  feedback?: {kind: string; note: string};
  agent?: {model?: string; action: string; ms?: number; goal?: string};
  gesture: 'arm_hello' | 'nod' | 'tilt' | 'arm_invite' | 'arm_praise' | 'left_invite' | 'both_cheer' | 'shake' | 'rest';
  device?: { voiceSource?: string; synthesisMs?: number; preparedOnline?: boolean; synthesisWaitMs?: number; voiceStartMs?: number; faceStartMs?: number; motionStartMs?: number;
    bodyMaxDelta?: number; shoulders?: Record<string, {home:number;peak:number;returned:number}>; shoulderDegrees?: {home:number; peak:number; returned:number}; motion?: string; motionIssue?: string; directiveId: string; transport?: string; voice?: string; face?: string; expression?: string; error?: string };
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
    { performance: 'independent' | 'assisted' | 'unsampled'; revised?: boolean; quotes: string[] }
  >;
  scaffoldExposure: number;
  scaffoldUsage: number;
  nextPractice: string;
  corrected: boolean;
  completedAt?: string;
}

export function evidenceLabel(e: RecordSummary['learningEvidence'][string]) {
  if (e.performance === 'independent' && e.revised) return '修正后完成';
  return {independent: '独立完成', assisted: '支架辅助', unsampled: '本轮未触发'}[e.performance];
}

interface PracticePlan {
  scenarioId: string;
  scene: number;
  title: string;
  focusKey: string;
  checkZh: string;
  reasonZh: string;
  supportZh: string;
}

export interface Session extends RecordSummary {
  preview?: boolean;
  previousSessionId?: string;
  practicePlan?: PracticePlan;
  reflection?: {
    highlights: {quoteEn: string; reasonZh: string}[];
    optimizations: {originalEn: string; improvedEn: string; reasonZh: string}[];
    weaknesses: string[];
    nextSessionPlan: PracticePlan;
    verificationZh: string;
  };
  speaking?: boolean;
  workshop?: {
    focus?: {
      feedback?: string;
      pendingVerification?: string[];
      card?: {label:string; prompt:string; choices:string[]; streak:number; errors:number};
    };
    quiet?: boolean;
    offer?: {note:string; trigger:string}; offeredFor?: string; attempts?: number;
    demo?: boolean; example?: string; agent?: 'deepseek'; bonus?: string; memory?: string[];
    practice?: {task:string; text:string; note:string}[];
    title: string; index: number; total: number; scene: number; minutes: number; goal: string;
    line: string; key: string; mapNote?: {match: boolean; note:string}; pointRequired: boolean; closed?: Route;
    repairs: number; assistance?: string; answers: {goal: string; text: string; assisted: boolean; revised?: boolean; note?: string}[];
  };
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
  trigger?: import('./observation').Trigger;
  type: 'focus_answer' | 'offer_help' | 'accept_help' | 'dismiss_help' | 'quiet_on' | 'quiet_off' | 'ready' | 'point' | 'speech_start' | 'pause' | 'asr_final' | 'receipt';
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
  let response: Response;
  try {
    response = await fetch('/api/speaking/' + path, {
      signal,
      ...(body
        ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Classroom': 'speaking' }, body: JSON.stringify(body) }
        : {}),
    });
  } catch (err) {
    if (isAbortLikeError(err) || signal.aborted) {
      throw err;
    }
    throw new Error('口语服务未连接，请检查后端后重试。');
  }
  if (!response.ok && [400,401,402,429,503].includes(response.status)) {
    const detail = (await response.json().catch(()=>({}))).detail;
    if (typeof detail==='string' && detail.includes('DeepSeek')) throw new ApiError(response.status,detail);
  }
  if (!response.ok)
    throw new ApiError(
      response.status,
      response.status === 409 ? '会话已更新，请刷新本轮状态。' : '口语服务请求失败，请检查连接后重试。',
    );
  try {
    return (await response.json()) as T;
  } catch (err) {
    if (isAbortLikeError(err) || signal.aborted) {
      throw err;
    }
    throw new Error('口语服务返回了无法识别的数据，请稍后重试。');
  }
}

function learner() {
  const key = 'welcome.student';
  const id = localStorage.getItem(key) || 'pad_' + crypto.randomUUID();
  localStorage.setItem(key, id);
  return id;
}

// Per tab only. Never persist credentials, student replies, audio or permission to move.
const bookmark = 'speaking.activeWorkshop';
type Bookmark = { id: string; awaitingVersion?: number };

function remember(value?: Bookmark) {
  try {
    if (value) sessionStorage.setItem(bookmark, JSON.stringify(value));
    else sessionStorage.removeItem(bookmark);
  } catch { /* Private browsing may disable session storage. */ }
}

function readBookmark(): Bookmark | undefined {
  try {
    const value = JSON.parse(sessionStorage.getItem(bookmark) || 'null');
    if (typeof value?.id === 'string' && /^spk_[a-zA-Z0-9_-]+$/.test(value.id)) return value;
  } catch { /* No usable bookmark. */ }
}

export function useWelcome() {
  const [studentId] = useState(learner);
  const [s, setSession] = useState<Session>();
  const [map, setMap] = useState<Materials>();
  const [history, setHistory] = useState<RecordSummary[]>([]);
  const [mapError, setMapError] = useState('');
  const [historyError, setHistoryError] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [audioError, setAudioError] = useState('');
  const [audioPlaying, setAudioPlaying] = useState(false);
  const [audioMode, setAudioModeState] = useState<AudioMode>(() => {
    try {
      if (new URLSearchParams(location.search).get('output') === 'robot') {
        sessionStorage.setItem('speaking.audioMode', 'robot');
        return 'robot';
      }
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
  const [showScript, setShowScript] = useState(false);
  const [longLesson, setLongLesson] = useState(() => new URLSearchParams(location.search).get('output') === 'robot');
  const lessonKey = useRef('');
  const lessonModel = useRef('deepseek-flash');
  const [connection,setConnection] = useState('');
  const [checking,setChecking] = useState(false);
  const connected = useRef(false);
  const deepseek = (apiKey:string) => ({apiKey,apiBaseUrl:'https://api.deepseek.com/v1',model:lessonModel.current});
  async function connect(key='') {
    setChecking(true);
    setConnection('');
    const activeSignal = controller.current.signal;
    try {
      const info=await api<{model:string}>('agent/check',activeSignal,deepseek(key.trim()));
      lessonKey.current=key.trim();
      setConnection('已验证 · '+info.model);
      lessonModel.current=info.model;
      connected.current=true;
      return true;
    } catch (e) {
      if (!isAbortLikeError(e) && !activeSignal.aborted) {
        setConnection(e instanceof ApiError ? e.message : toFriendlyMessage(e));
      }
      connected.current=false;
      return false;
    } finally {
      setChecking(false);
    }
  }
  const [restore, setRestore] = useState(() => audioMode === 'robot' ? readBookmark() : undefined);
  const [unplayed, setUnplayed] = useState('');
  const [motion, setMotion] = useState(false);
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
    if (mode === audioMode || (audioMode === 'robot' && locked.current)) return;
    const current = latestSessionRef.current;
    // Finish a line already playing on the computer. The new output starts on the next ID.
    if (!activePlaybackRef.current) {
      if (mode === 'robot' && current && ['sent', 'running'].includes(current.currentDirective.status)) {
        send(receipt(current, 'cancelled'));
      }
      cancelActivePlayback();
      handledDirectiveRef.current = null;
    }
    setAudioError('');
    setMotion(false);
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
    remember();
    setRestore(undefined);
    setUnplayed('');
    setMotion(false);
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

  const fail = (e: unknown) => {
    if (isAbortLikeError(e)) return;
    const msg = e instanceof ApiError ? e.message : toFriendlyMessage(e);
    if (msg) {
      setError(msg);
      setQueue(null);
    }
  };

  useEffect(() => {
    controller.current = new AbortController();
    return () => {
      stopSpeakingAudio();
      controller.current.abort();
    };
  }, []);

  // Reconnecting may reload missing read-only data, never a turn, receipt or playback.
  useEffect(() => {
    if (map) return;
    return loadInitialResource(
      (signal) => api<Materials>('map', signal),
      setMap,
      (err) => setMapError(toFriendlyMessage(err)),
    );
  }, [map]);

  useEffect(() => {
    if (!restore) return;
    const c = new AbortController();
    let timer: number;
    const started = Date.now();
    async function recover(saved: Bookmark) {
      try {
        const current = await api<Session>('sessions/' + saved.id + query, c.signal);
        if (c.signal.aborted) return;
        if (!current.workshop?.agent || current.studentId !== studentId || current.phase === 'align') {
          remember();
          setRestore(undefined);
          return;
        }
        const d = current.currentDirective;
        // Switching windows can abort fetch while the server is still deciding or playing.
        // Read the original receipt only. Never POST a second answer or robot command.
        const waiting = d.status === 'running' || d.status === 'sent';
        if (waiting || (current.sessionVersion === saved.awaitingVersion && Date.now()-started < 22000)) {
          if (Date.now()-started > 65000) throw new Error('悟空尚未确认完成，请核对设备状态后刷新。');
          timer = window.setTimeout(() => void recover(saved), 500);
          return;
        }
        if (d.status === 'generated') setUnplayed(d.directiveId);
        setSession(current);
        setRestore(undefined);
      } catch (err) {
        if (c.signal.aborted) return;
        if (err instanceof ApiError && err.status === 404) remember();
        else fail(err as Error);
        setRestore(undefined);
      }
    }
    void recover(restore);
    return () => { c.abort(); window.clearTimeout(timer); };
  }, [restore, query, studentId]);

  useEffect(() => {
    if (!s?.workshop?.agent || s.phase === 'align') return;
    if (done || audioMode !== 'robot') remember();
    else remember({id:s.sessionId});
  }, [sid, done, audioMode, s?.phase, s?.workshop?.agent]);

  useEffect(() => {
    return loadInitialResource(
      (signal) => api<RecordSummary[]>('history' + query, signal),
      (records) => {
        setHistory(records);
        setHistoryError('');
      },
      (err) => setHistoryError(toFriendlyMessage(err)),
    );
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
    if ((event.type !== 'asr_final' && event.type !== 'accept_help') || event.llmOverride !== undefined) return event;
    const lesson = latestSessionRef.current?.workshop;
    if (lesson) return lesson.agent ? {...event,llmOverride:deepseek(lessonKey.current)} : event;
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
      if (options?.autoReady && next.phase === 'align') {
        next = await postEvent(next, { type: 'ready' }, signal);
        if (signal.aborted) return;
      }
      if (path === 'sessions') setSession(next);
      else update(next);
      latestSessionRef.current = next;
      if (options?.demo !== undefined) {
        setQueue(examples(options.demo, next.scenarioId === 'B'));
      }
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status===401) connected.current=false;
      fail(e as Error);
      return false;
    } finally {
      if (!signal.aborted) {
        locked.current = false;
        setBusy(false);
      }
    }
  }

  async function start(config = scenario, demo?: boolean, autoReady = true, gestures = false, guided = longLesson, script = showScript) {
    if (guided && demo === undefined && !connected.current && (checking || !(await connect()))) return;
    reset();
    setMotion(gestures && audioMode === 'robot' && demo === undefined);
    void run('sessions', { studentId, scenarioId: config || null, demo: guided && demo === undefined && script, agent: guided && demo === undefined ? 'deepseek' : undefined, lesson: guided && demo === undefined ? 'workshop' : 'quick' }, { demo, autoReady });
  }

  async function practice(previousSessionId?: string, gestures = false) {
    if (locked.current || checking) return;
    if (previousSessionId && s?.workshop?.agent && !connected.current && !(await connect())) return;
    // Keep the review available if creating the follow-up fails.
    remember();
    cancelActivePlayback();
    setMotion(gestures && audioMode === 'robot');
    setQueue(null);
    setUnplayed('');
    const request = previousSessionId
      ? {lesson: 'followup', previousSessionId}
      : {lesson: 'preview', scenarioId: s?.scenarioId || scenario || null};
    await run('sessions', {studentId, ...request}, {autoReady: true});
  }

  function send(event: EventInput) {
    const cur = latestSessionRef.current;
    if (!cur) return;
    if (event.type === 'receipt' && (event.status === 'failed' || event.status === 'cancelled')) {
      cancelActivePlayback();
      handledDirectiveRef.current = null;
    }
    const enriched = withLlmOverride(event);
    const grading = (event.type === 'asr_final' || event.type === 'accept_help') && cur.workshop?.agent && audioMode === 'robot';
    if (grading) remember({id:cur.sessionId, awaitingVersion:cur.sessionVersion});
    const signal = controller.current.signal;
    return run('sessions/' + cur.sessionId + '/input', {
      studentId,
      version: cur.sessionVersion,
      ...enriched,
    }).finally(() => {
      if (grading && !signal.aborted) remember({id:cur.sessionId});
    });
  }

  // One versioned request per device directive. Even silent turns wait for the face response.
  useEffect(() => {
    if (!s || done || busy || audioMode !== 'robot' || s.phase === 'align') return;
    const d = s.currentDirective;
    if (d.status !== 'generated' || d.directiveId === unplayed || handledDirectiveRef.current === d.directiveId) return;
    handledDirectiveRef.current = d.directiveId;
    void run('sessions/' + s.sessionId + '/robot', {
      studentId, version: s.sessionVersion, directiveId: d.directiveId, motionConfirmed: motion, onlineVoice: true,
    });
  }, [s, done, busy, audioMode, motion, unplayed]);

  // Real audio-driven receipt pipeline for local trial mode (no fake 1600ms speech timer).
  // Supports resuming an unfinished sent/running directive after mode switching and handles 409 conflicts.
  useEffect(() => {
    if (!s || done || busy) return;
    if (audioMode !== 'local' || !autoReceipt || s.currentDirective.device) return;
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
    if (!cur || busy) return;
    const d = cur.currentDirective;
    if (d.status === 'failed' || d.status === 'cancelled') {
      handledDirectiveRef.current = null;
      setAudioError('');
      send(receipt(cur, 'retry'));
      return;
    }
    if (audioMode === 'robot') return;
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
    if ((audioMode === 'robot' || (autoReceipt && d.allowSpeech)) && d.status !== 'completed') {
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
    error: error || (!map && mapError) || historyError,
    audioError: audioError || s?.currentDirective.device?.error || '',
    audioPlaying: audioPlaying || (audioMode === 'robot' && busy && !!s?.currentDirective.allowSpeech),
    audioMode,
    setAudioMode,
    autoReceipt,
    setAutoReceipt,
    replayAudio,
    scenario,
    select,
    start,
    practice,
    send,
    reset,
    longLesson, setLongLesson, showScript, setShowScript, motion, checking, connect, connection,
    restoring: !!restore,
    unplayed: audioMode === 'robot' && s?.currentDirective.status === 'generated' && unplayed === s.currentDirective.directiveId,
    continueSpeech: () => setUnplayed(''),
    pauseMotion: () => setMotion(false),
    motionIssue: s?.trace.find(d => d.device?.motionIssue)?.device?.motionIssue,
    playing: !!queue,
    stop: () => {
      cancelActivePlayback();
      setQueue(null);
    },
    refresh: () => (sid ? void run('sessions/' + sid + query) : window.location.reload()),
  };
}

export type Welcome = ReturnType<typeof useWelcome>;
