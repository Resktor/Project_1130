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

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => '');
    throw new Error(`HTTP ${res.status}${detail ? `: ${detail}` : ''}`);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<BackendHealth> {
  return requestJson<BackendHealth>('/api/health');
}

export async function fetchUnits(): Promise<{
  units: UnitSummary[];
  defaultUnitId: string;
}> {
  return requestJson('/api/units');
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

export async function fetchUnitKb(): Promise<UnitKnowledgeBase> {
  return requestJson<UnitKnowledgeBase>('/api/kb/unit1');
}

export async function requestNextStep(payload: NextStepPayload): Promise<DynamicStep> {
  const started = performance.now();
  const data = await requestJson<DynamicStep>('/api/agent/next-step', {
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
