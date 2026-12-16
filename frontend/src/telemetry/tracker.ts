import type { LatencyDashboardSnapshot } from '../types/agentUi';
import { latencyMetrics } from './latencyMetrics';

export type TelemetryEventName =
  | 'session_start'
  | 'lesson_select'
  | 'section_change'
  | 'mode_change'
  | 'foreground_mode_change'
  | 'sentence_click'
  | 'sentence_change'
  | 'sentence_loop_repeat'
  | 'audio_play'
  | 'audio_pause'
  | 'audio_seek'
  | 'audio_ended'
  | 'prev_sentence'
  | 'next_sentence'
  | 'speed_change'
  | 'playback_mode_change'
  | 'subtitle_mode_change'
  | 'quiz_submit'
  | 'shadowing_start'
  | 'shadowing_round_start'
  | 'shadowing_silence_5s'
  | 'speech_attempt_evaluated'
  | 'shadowing_complete'
  | 'speaking_turn'
  | 'recording_complete'
  | 'learning_signal'
  | 'agent_decision'
  | 'dynamic_step_generated'
  | 'server_quiz_graded'
  | 'external_event_ingested'
  | 'intervention_deferred'
  | 'strategy_executed'
  | 'user_feedback'
  | 'robot_head_pat'
  | 'memory_update'
  | 'media_import'
  | 'media_reset'
  | 'telemetry_export';

export interface TelemetryContext {
  unitId: string | null;
  lessonId: string | null;
  sentenceId: string | null;
}

export interface TelemetryEvent {
  eventId: string;
  sessionId: string;
  timestampMs: number;
  isoTime: string;
  eventName: TelemetryEventName;
  unitId: string | null;
  lessonId: string | null;
  sentenceId: string | null;
  payload: Record<string, unknown>;
}

export interface TelemetryExportEnvelope {
  schemaVersion: 'embodied.prototype.v2';
  exportedAtIso: string;
  sessionId: string;
  eventCount: number;
  context: TelemetryContext;
  latencySummary: LatencyDashboardSnapshot;
  events: TelemetryEvent[];
  extraSnapshot?: Record<string, unknown>;
}

type TelemetryListener = (events: readonly TelemetryEvent[]) => void;

function createSessionId(): string {
  const rand = Math.random().toString(36).slice(2, 8);
  return `sess_${Date.now()}_${rand}`;
}

export class TelemetryTracker {
  private readonly sessionId: string;
  private readonly maxEvents: number;
  private readonly events: TelemetryEvent[] = [];
  private readonly listeners = new Set<TelemetryListener>();
  private sequence = 0;

  private context: TelemetryContext = {
    unitId: null,
    lessonId: null,
    sentenceId: null,
  };

  constructor(maxEvents = 2000) {
    this.sessionId = createSessionId();
    this.maxEvents = maxEvents;
  }

  getSessionId(): string {
    return this.sessionId;
  }

  getContext(): TelemetryContext {
    return { ...this.context };
  }

  setContext(partial: Partial<TelemetryContext>): void {
    this.context = {
      ...this.context,
      ...partial,
    };
  }

  track(
    eventName: TelemetryEventName,
    payload: Record<string, unknown> = {},
  ): TelemetryEvent {
    const now = Date.now();
    this.sequence += 1;

    const event: TelemetryEvent = {
      eventId: `evt_${now}_${this.sequence}`,
      sessionId: this.sessionId,
      timestampMs: now,
      isoTime: new Date(now).toISOString(),
      eventName,
      unitId: this.context.unitId,
      lessonId: this.context.lessonId,
      sentenceId: this.context.sentenceId,
      payload,
    };

    this.events.push(event);
    if (this.events.length > this.maxEvents) {
      this.events.shift();
    }

    this.notify();
    return event;
  }

  getEvents(): readonly TelemetryEvent[] {
    return [...this.events];
  }

  subscribe(listener: TelemetryListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  clear(): void {
    this.events.length = 0;
    this.notify();
  }

  buildExportEnvelope(extraSnapshot?: Record<string, unknown>): TelemetryExportEnvelope {
    return {
      schemaVersion: 'embodied.prototype.v2',
      exportedAtIso: new Date().toISOString(),
      sessionId: this.sessionId,
      eventCount: this.events.length,
      context: this.getContext(),
      latencySummary: latencyMetrics.getSnapshot(),
      events: [...this.events],
      ...(extraSnapshot ? { extraSnapshot } : {}),
    };
  }

  exportJson(extraSnapshot?: Record<string, unknown>): string {
    return JSON.stringify(this.buildExportEnvelope(extraSnapshot), null, 2);
  }

  downloadJson(extraSnapshot?: Record<string, unknown>): string {
    const json = this.exportJson(extraSnapshot);
    const blob = new Blob([json], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const filename = `telemetry-${this.sessionId}.json`;

    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);

    return filename;
  }

  private notify(): void {
    const snapshot = this.getEvents();
    for (const listener of this.listeners) {
      listener(snapshot);
    }
  }
}

export const telemetryTracker = new TelemetryTracker();

export function track(
  eventName: TelemetryEventName,
  payload: Record<string, unknown> = {},
): TelemetryEvent {
  return telemetryTracker.track(eventName, payload);
}
