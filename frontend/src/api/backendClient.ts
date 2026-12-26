import { latencyMetrics } from '../telemetry/latencyMetrics';
import type {
  DiagnosticChoice,
  DynamicStep,
  GradeQuizResponse,
  KnowledgeProgressItem,
  SpeechAttemptResponse,
  SpeechDemoScenario,
  UnitKnowledgeBase,
  UnitSummary,
  WidgetType,
} from '../types/agentUi';

export interface LlmOverridePayload {
  apiBaseUrl?: string;
  apiKey?: string;
  model?: string;
}

export type StepTrigger =
  | 'writing_guide' | 'writing_review' | 'writing_confirm'
  | 'initial'
  | 'answer_correct'
  | 'answer_wrong'
  | 'repeat_listen'
  | 'pause'
  | 'distracted'
  | 'posture_alert'
  | 'shadowing_complete'
  | 'shadowing_low_score'
  | 'roleplay_complete'
  | 'recording_complete'
  | 'manual_next'
  | 'jump_kp';

export interface NextStepPayload {
  studentId?: string;
  sessionId?: string;
  unitId?: string;
  trigger: StepTrigger;
  writingAi?: boolean;
  writing?: {
    revision?: {previous:string;feedback:string;question:string;attempts:number};
    reading?: Record<"topic"|"people"|"scope"|"length", string>;
    phase: 'read' | 'story' | 'draft' | 'workshop'; section?:number; text?:string; previous?:string[]; guidedEffect?:string; marks: number[]; story: string; effect: string;
    stance: 'positive' | 'negative' | 'both' | null; sentence: string;
  };
  lastStepId?: string | null;
  focusKpId?: string | null;
  focusChunkId?: string | null;
  focusLessonId?: string | null;
  focusQuizId?: string | null;
  focusWidgetType?: WidgetType | null;
  lastOutcome?: {
    questionId?: string | null;
    isCorrect?: boolean | null;
    studentResponse?: string | string[];
    targetKnowledgeIds?: string[];
    score?: number | null;
    sentenceId?: string | null;
    chunkId?: string | null;
    repeatCount?: number;
    simulated?: boolean;
    diagnosticChoice?: DiagnosticChoice;
  };
  memorySnapshot?: unknown;
  llmOverride?: LlmOverridePayload;
}

export interface BackendHealth {
  ok: boolean;
  unitId: string;
  knowledgeNodeCount: number;
  llmConfigured: boolean;
  speechEvaluator?: {
    engine: string;
    modeLabel: string;
    isMock: boolean;
  };
  robotGateway?: {
    adapter: string;
    isVirtual: boolean;
  };
}

export interface SpeechAttemptPayload {
  studentId?: string;
  sessionId?: string;
  stepId?: string | null;
  taskId: string;
  chunkId: string;
  round: number;
  attemptNonce: string;
  scaffoldActive: boolean;
  playbackRate: number;
  durationMs: number;
  peakRms: number;
  speechDetected: boolean;
  audioMimeType?: string | null;
  audioBase64?: string | null;
  previousTotalScore?: number | null;
  demoScenario?: SpeechDemoScenario;
}

export interface WukongHardwareStatus {
  connected: boolean;
  transport: 'USB' | 'Wi-Fi' | 'virtual';
  reason?: string;
}

export type BackendErrorKind = 'network' | 'timeout' | 'http' | 'parse' | 'aborted';

export const BACKEND_RECONNECTED_EVENT = 'wukong:backend-reconnected';

// For initial course data only. Once loaded, never replay the request on reconnect.
export function loadInitialResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  onReady: (value: T) => void,
  onError: (error: unknown) => void,
) {
  let controller: AbortController;
  function start() {
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller;
    void load(signal).then(
      (value) => {
        if (signal.aborted) return;
        window.removeEventListener(BACKEND_RECONNECTED_EVENT, start);
        onReady(value);
      },
      (error) => {
        if (!signal.aborted) onError(error);
      },
    );
  }
  window.addEventListener(BACKEND_RECONNECTED_EVENT, start);
  start();
  return () => {
    window.removeEventListener(BACKEND_RECONNECTED_EVENT, start);
    controller.abort();
  };
}

function mapBackendFriendlyMessage(kind: BackendErrorKind, status: number | null): string {
  if (kind === 'aborted') return '';
  if (kind === 'network') return '后端未连接，请确认服务已启动后重试。';
  if (kind === 'timeout') return '请求超时，请检查网络或后端状态后重试。';
  if (kind === 'parse') return '后端返回了无法识别的数据，请稍后重试。';

  if (status === 404) return '请求的内容不存在，可能已被移动。';
  if (status === 409) return '内容已更新，请刷新后重试。';
  if (status === 422) return '提交内容不完整或格式不对，请检查后重试。';
  if (status === 429) return '请求太频繁，请稍等片刻再试。';
  if (status === 401 || status === 403) return '没有权限执行这个操作，请联系老师。';
  if (status !== null && status >= 500) return '后端暂时出错，请稍后重试。';
  if (status !== null && status >= 400 && status < 500) {
    return '请求未被接受，请检查后重试。';
  }
  return '操作未完成，请稍后重试。';
}

export class BackendError extends Error {
  readonly kind: BackendErrorKind;
  readonly status: number | null;
  readonly detailText: string;
  readonly friendlyMessage: string;

  constructor(params: {
    kind: BackendErrorKind;
    status?: number | null;
    detailText?: string;
    friendlyMessage?: string;
  }) {
    const status = params.status ?? null;
    const friendlyMessage =
      params.friendlyMessage ?? mapBackendFriendlyMessage(params.kind, status);
    super(friendlyMessage);
    this.name = 'BackendError';
    this.kind = params.kind;
    this.status = status;
    this.detailText = params.detailText ?? '';
    this.friendlyMessage = friendlyMessage;
    Object.setPrototypeOf(this, new.target.prototype);
  }
}

export function isAbortLikeError(err: unknown): boolean {
  return (
    (err instanceof Error && err.name === 'AbortError') ||
    (typeof DOMException !== 'undefined' &&
      err instanceof DOMException &&
      err.name === 'AbortError') ||
    (typeof err === 'object' &&
      err !== null &&
      'name' in err &&
      (err as { name?: unknown }).name === 'AbortError')
  );
}

export function isSafeChineseErrorMessage(message: string): boolean {
  const trimmed = message.trim();
  if (!trimmed || /[\r\n]/.test(trimmed)) return false;
  if (!/[\u4e00-\u9fff]/.test(trimmed)) return false;
  if (/\bat\s+\S+\s*\(|Traceback/i.test(trimmed)) return false;
  if (/https?:\/\/|wss?:\/\/|file:\/\//i.test(trimmed)) return false;
  if (
    /[A-Za-z]:\\|\\\\|\/(?:Users|home|var|tmp|etc|usr|opt|app|src|backend|frontend|node_modules|\.venv|venv)\/|\.(?:py|ts|tsx|js|jsx|json|sql|db|sqlite)\b/i.test(
      trimmed,
    )
  ) {
    return false;
  }
  if (
    /\b(?:Traceback|Exception|TypeError|SyntaxError|ReferenceError|RangeError|URIError|EvalError|DOMException|AbortError|TimeoutError|NetworkError|HTTPError|ValidationError|KeyError|ValueError|RuntimeError|PermissionError|SQLiteError|Error)\b|HTTP\s+\d{3}|Failed to fetch|Load failed|Unexpected token|JSON\.parse/i.test(
      trimmed,
    )
  ) {
    return false;
  }
  return true;
}

export function toFriendlyMessage(err: unknown): string {
  if (err instanceof BackendError) {
    return err.kind === 'aborted' ? '' : err.friendlyMessage;
  }
  if (isAbortLikeError(err)) {
    return '';
  }
  if (err instanceof Error && isSafeChineseErrorMessage(err.message)) {
    return err.message.trim();
  }
  return '操作未完成，请稍后重试。';
}

interface RequestJsonOptions extends RequestInit {
  timeoutMs?: number;
}

export async function requestJson<T>(url: string, init?: RequestJsonOptions): Promise<T> {
  const { timeoutMs, signal: externalSignal, headers: initHeaders, ...restInit } = init ?? {};

  if (externalSignal?.aborted) {
    throw new BackendError({ kind: 'aborted' });
  }

  const internalController = new AbortController();
  let timedOut = false;
  let externallyAborted = false;
  let timerId: number | undefined;
  let rejectControl: ((reason: BackendError) => void) | null = null;

  const controlPromise = new Promise<never>((_, reject) => {
    rejectControl = reject;
  });

  const onExternalAbort = () => {
    if (timedOut || externallyAborted) return;
    externallyAborted = true;
    internalController.abort();
    rejectControl?.(new BackendError({ kind: 'aborted' }));
  };

  if (externalSignal) {
    externalSignal.addEventListener('abort', onExternalAbort, { once: true });
  }

  if (typeof timeoutMs === 'number' && timeoutMs > 0) {
    timerId = window.setTimeout(() => {
      if (externallyAborted || timedOut) return;
      timedOut = true;
      internalController.abort();
      rejectControl?.(new BackendError({ kind: 'timeout' }));
    }, timeoutMs);
  }

  const workPromise = (async (): Promise<T> => {
    let res: Response;
    try {
      res = await fetch(url, {
        headers: { 'Content-Type': 'application/json', ...(initHeaders ?? {}) },
        ...restInit,
        signal: internalController.signal,
      });
    } catch (err) {
      if (externallyAborted || externalSignal?.aborted) {
        throw new BackendError({ kind: 'aborted' });
      }
      if (timedOut) {
        throw new BackendError({ kind: 'timeout' });
      }
      if (err instanceof BackendError) {
        throw err;
      }
      if (isAbortLikeError(err)) {
        throw new BackendError({ kind: 'aborted' });
      }
      throw new BackendError({ kind: 'network', status: null });
    }

    if (!res.ok) {
      let detailText = '';
      try {
        const rawErrorText = await res.text();
        if (rawErrorText.trim()) {
          const parsed: unknown = JSON.parse(rawErrorText);
          if (
            parsed &&
            typeof parsed === 'object' &&
            'detail' in parsed &&
            typeof (parsed as { detail: unknown }).detail === 'string'
          ) {
            detailText = (parsed as { detail: string }).detail;
          }
        }
      } catch (err) {
        if (externallyAborted || externalSignal?.aborted) {
          throw new BackendError({ kind: 'aborted' });
        }
        if (timedOut) {
          throw new BackendError({ kind: 'timeout' });
        }
        // Non-JSON error body: keep detailText empty and never store raw body
      }
      throw new BackendError({
        kind: 'http',
        status: res.status,
        detailText,
      });
    }

    if (res.status === 204) {
      return undefined as T;
    }

    let rawText: string;
    try {
      rawText = await res.text();
    } catch (err) {
      if (externallyAborted || externalSignal?.aborted) {
        throw new BackendError({ kind: 'aborted' });
      }
      if (timedOut) {
        throw new BackendError({ kind: 'timeout' });
      }
      if (isAbortLikeError(err)) {
        throw new BackendError({ kind: 'aborted' });
      }
      throw new BackendError({ kind: 'network', status: null });
    }

    if (!rawText.trim()) {
      return undefined as T;
    }

    try {
      return JSON.parse(rawText) as T;
    } catch {
      throw new BackendError({
        kind: 'parse',
        status: res.status,
      });
    }
  })();

  void workPromise.catch(() => {});

  try {
    return await Promise.race([workPromise, controlPromise]);
  } finally {
    rejectControl = null;
    if (timerId !== undefined) {
      window.clearTimeout(timerId);
    }
    if (externalSignal) {
      externalSignal.removeEventListener('abort', onExternalAbort);
    }
  }
}

export async function fetchHealth(signal?: AbortSignal): Promise<BackendHealth> {
  return requestJson<BackendHealth>('/api/health', { signal });
}

export async function fetchUnits(signal?: AbortSignal): Promise<{
  units: UnitSummary[];
  defaultUnitId: string;
}> {
  return requestJson('/api/units', { signal, timeoutMs: 5000 });
}

export async function fetchWukongHardwareStatus(): Promise<WukongHardwareStatus> {
  return requestJson<WukongHardwareStatus>('/api/wukong/status');
}

export async function playAudioOnWukong(params: {
  audioUrl?: string;
  text?: string;
  rate?: number;
  volume?: number;
}): Promise<{ ok: boolean; state: string; transport: string }> {
  return requestJson('/api/wukong/play-audio', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}

export async function sendWukongCommand(params: {
  action?: string;
  expression?: string;
}): Promise<{ ok: boolean; state: string; transport: string }> {
  return requestJson('/api/wukong/command', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}

export async function fetchUnitKb(signal?: AbortSignal): Promise<UnitKnowledgeBase> {
  return requestJson<UnitKnowledgeBase>('/api/kb/unit1', { signal });
}

export async function requestNextStep(payload: NextStepPayload, signal?: AbortSignal): Promise<DynamicStep> {
  const started = performance.now();
  const data = await requestJson<DynamicStep>('/api/agent/next-step', {
    signal,
    method: 'POST',
    body: JSON.stringify(payload),
  });
  const endToEndMs = performance.now() - started;
  latencyMetrics.recordAgentDecision(data.metrics.decisionMs);
  latencyMetrics.recordLlmGenerate(data.metrics.llmMs);
  latencyMetrics.recordEndToEndStep(endToEndMs);
  return data;
}

export async function gradeQuizOnServer(params: {
  questionId: string;
  studentId?: string;
  sessionId?: string;
  studentResponse: string | string[];
}): Promise<GradeQuizResponse> {
  const data = await requestJson<GradeQuizResponse>('/api/quiz/grade', {
    method: 'POST',
    body: JSON.stringify(params),
  });
  latencyMetrics.recordAgentDecision(data.decisionMs);
  return data;
}

export async function revealQuizAnswerOnServer(params: {
  questionId: string;
  studentId?: string;
  sessionId?: string;
  runtimeMode?: 'self_study' | 'classroom' | 'exam_locked';
}): Promise<{ questionId: string; answerDisplayZh: string; explanationZh: string }> {
  return requestJson('/api/quiz/reveal', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}

export async function submitSpeechAttempt(
  payload: SpeechAttemptPayload,
): Promise<SpeechAttemptResponse> {
  const started = performance.now();
  const data = await requestJson<SpeechAttemptResponse>('/api/speech/attempts', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  latencyMetrics.recordAgentDecision(data.evalLatencyMs || performance.now() - started);
  return data;
}

export async function postPerceptionEvent(params: {
  type:
    | 'gaze_change'
    | 'behavior_start'
    | 'behavior_end'
    | 'speech_start'
    | 'speech_end';
  source: 'video' | 'audio';
  confidence?: number;
  data: Record<string, unknown>;
  studentId?: string;
  sessionId?: string;
}): Promise<{ ok: boolean; eventId: string | null; mappedSignal: string | null }> {
  const nowSec = Date.now() / 1000;
  return requestJson('/api/events', {
    method: 'POST',
    body: JSON.stringify({
      type: params.type,
      t: nowSec,
      source: params.source,
      detected_t: nowSec,
      confidence: params.confidence ?? 0.92,
      data: params.data,
      studentId: params.studentId ?? 'stu_demo_01',
      sessionId: params.sessionId ?? 'default',
    }),
  });
}

export async function postExternalEvent(params: {
  sessionId: string;
  studentId?: string;
  source?: 'frontend' | 'perception_cv' | 'robot_hardware';
  eventType: string;
  payload?: Record<string, unknown>;
  clientLatencyMs?: number;
}): Promise<{ ok: boolean; eventId: string; receivedAtIso: string }> {
  return requestJson('/api/events', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}

export interface PerceptionStreamEvent {
  eventId: string;
  studentId: string;
  sessionId: string;
  source: 'video' | 'audio';
  type:
    | 'gaze_change'
    | 'behavior_start'
    | 'behavior_end'
    | 'speech_start'
    | 'speech_end'
    | 'asr_partial'
    | 'asr_final';
  mappedSignal:
    | 'distracted'
    | 'focus_restored'
    | 'distracted_end'
    | 'look_at_pad'
    | 'visual_uncertain'
    | 'speech_busy'
    | 'speech_idle'
    | 'asr_final'
    | 'asr_partial'
    | null;
  detectionDelayMs: number;
  clientLatencyMs: number | null;
  confidence: number;
  data: Record<string, unknown>;
  receivedAtIso: string;
}

export interface LivePerceptionState {
  connected: boolean;
  gazeState: 'camera' | 'away' | 'unknown';
  isSpeaking: boolean;
  lastAsrText: string | null;
  lastAsrMs: number | null;
  lastEventLabel: string | null;
  lastReceivedAtIso: string | null;
}

export function getPerceptionStreamUrl(studentId: string, sessionId: string): string {
  const qs = new URLSearchParams({ studentId, sessionId });
  return `/api/events/stream?${qs.toString()}`;
}

export async function fetchStudentMemory(studentId = 'stu_demo_01'): Promise<{
  studentId: string;
  sharedContext: Record<string, unknown>;
  individualNotes: Record<string, unknown>;
  knowledgeProgress: KnowledgeProgressItem[];
}> {
  return requestJson(`/api/memory/${encodeURIComponent(studentId)}`);
}

export async function syncStudentMemory(
  studentId: string,
  snapshot: { sharedContext: unknown; individualNotes: unknown },
): Promise<void> {
  await requestJson(`/api/memory/${encodeURIComponent(studentId)}`, {
    method: 'PUT',
    body: JSON.stringify(snapshot),
  });
}

export async function resetStudentMemory(studentId = 'stu_demo_01'): Promise<{
  knowledgeProgress: KnowledgeProgressItem[];
}> {
  return requestJson(`/api/memory/${encodeURIComponent(studentId)}/reset`, {
    method: 'POST',
  });
}

export async function proxyHint(
  body: Record<string, unknown>,
): Promise<{ text: string; sourceLabel: string; antiSpoilerVerified: boolean; llmMs: number }> {
  const res = await requestJson<{
    text: string;
    sourceLabel: string;
    antiSpoilerVerified: boolean;
    llmMs: number;
  }>('/api/llm/hint', {
    method: 'POST',
    body: JSON.stringify(body),
  });
  latencyMetrics.recordLlmGenerate(res.llmMs);
  return res;
}

export async function proxyRoleplay(body: Record<string, unknown>): Promise<{
  replyEn: string;
  replyZh: string;
  coachFeedbackZh: string;
  polishedSentenceEn: string;
  sourceLabel: string;
  llmMs: number;
}> {
  const res = await requestJson<{
    replyEn: string;
    replyZh: string;
    coachFeedbackZh: string;
    polishedSentenceEn: string;
    sourceLabel: string;
    llmMs: number;
  }>('/api/llm/roleplay', {
    method: 'POST',
    body: JSON.stringify(body),
  });
  latencyMetrics.recordLlmGenerate(res.llmMs);
  return res;
}

export async function testBackendLlm(
  llmOverride?: LlmOverridePayload,
): Promise<{ ok: boolean; latencyMs: number; message: string; model?: string }> {
  return requestJson('/api/llm/test', {
    method: 'POST',
    body: JSON.stringify({ llmOverride }),
  });
}
