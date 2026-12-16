import { sendWukongCommand } from '../api/backendClient';
import type { RobotPlan } from '../types/agentUi';
import type {
  FeedbackOrigin,
  ForegroundMode,
  InterventionCommand,
  RuntimeMode,
  StudentState,
  TriggerLevel,
} from '../types/textbook';
import { setHardwareAudioRoute, speakChinese } from '../utils/speechPlayer';

export type RobotExpression =
  | 'neutral'
  | 'happy'
  | 'thinking'
  | 'encouraging'
  | 'curious'
  | 'silent';

export type RobotAction =
  | 'idle'
  | 'nod'
  | 'tilt_head'
  | 'raise_hand'
  | 'wave'
  | 'cheer'
  | 'gentle_glow'
  | 'posture_remind'
  | 'locked_standby';

export interface RobotPartStatus {
  state: string;
  labelZh: string;
  active: boolean;
  value?: string | null;
}

export interface RobotCapabilitiesState {
  head: RobotPartStatus;
  arm: RobotPartStatus;
  eye: RobotPartStatus;
  speaker: RobotPartStatus;
  camera: RobotPartStatus;
  pad: RobotPartStatus;
}

export interface ActivePlanPlayback {
  commandId: string;
  intent: string;
  intentLabelZh: string;
  steps: RobotPlan['steps'];
  currentStepIndex: number;
  status: 'running' | 'completed';
}

export interface RobotSpeechBubble {
  id: string;
  level: TriggerLevel;
  text: string;
  targetAnchor: string;
  relatedSentenceId?: string;
  antiSpoilerVerified: boolean;
  sourceLabel: string;
  foregroundMode?: ForegroundMode;
  studentState?: StudentState;
  feedbackOrigin?: FeedbackOrigin;
  command?: InterventionCommand;
  feedback?: 'accept' | 'ignore' | 'interrupt';
  createdAtMs: number;
}

export interface RobotProxyState {
  mode: RuntimeMode;
  expression: RobotExpression;
  action: RobotAction;
  actionLabel: string;
  bubble: RobotSpeechBubble | null;
  headPatCount: number;
  voiceEnabled: boolean;
  hardwareConnected: boolean;
  hardwareTransport: 'USB' | 'Wi-Fi' | 'virtual';
  capabilities: RobotCapabilitiesState;
  activePlan: ActivePlanPlayback | null;
}

export interface ExecutePlanOptions {
  speak?: boolean;
  onPadHighlight?: (word: string | null) => void;
}

export interface RobotProxy {
  setMode(mode: RuntimeMode): void;
  setVoiceEnabled(enabled: boolean): void;
  setHardwareConnection(connected: boolean, transport?: 'USB' | 'Wi-Fi' | 'virtual'): void;
  setExpression(expression: RobotExpression): void;
  performAction(action: RobotAction, label?: string): void;
  executePlan(plan: RobotPlan, options?: ExecutePlanOptions): void;
  cancelActivePlan(): void;
  presentBubble(bubble: RobotSpeechBubble, speak?: boolean): void;
  markBubbleFeedback(feedback: 'accept' | 'ignore' | 'interrupt'): void;
  clearBubble(): void;
  triggerHeadPat(): void;
  getState(): RobotProxyState;
  subscribe(listener: (state: RobotProxyState) => void): () => void;
}

const ACTION_LABELS: Record<RobotAction, string> = {
  idle: '待机陪伴',
  nod: '轻点头示意',
  tilt_head: '歪头倾听思考',
  raise_hand: '举手追问',
  wave: '招手打招呼',
  cheer: '欢呼眨眼鼓励',
  gentle_glow: '呼吸灯微提示',
  posture_remind: '抬手提醒坐姿',
  locked_standby: '模考锁静默待命',
};

function createIdleCapabilities(mode: RuntimeMode): RobotCapabilitiesState {
  if (mode === 'exam_locked') {
    return {
      head: { state: 'front', labelZh: '静默正面', active: false },
      arm: { state: 'rest', labelZh: '自然垂放', active: false },
      eye: { state: 'silent', labelZh: '模考静默', active: false },
      speaker: { state: 'muted', labelZh: '禁外放', active: false },
      camera: { state: 'sleep', labelZh: '休眠', active: false },
      pad: { state: 'idle', labelZh: '锁定状态', active: false, value: null },
    };
  }
  return {
    head: { state: 'look_at_student', labelZh: '面向学生', active: false },
    arm: { state: 'rest', labelZh: '自然垂放', active: false },
    eye: { state: 'curious', labelZh: '柔和待命', active: false },
    speaker: { state: 'idle', labelZh: '静音待机', active: false },
    camera: { state: 'sleep', labelZh: '休眠(按需唤醒)', active: false },
    pad: { state: 'idle', labelZh: '同步就绪', active: false, value: null },
  };
}

export class VirtualWukongProxy implements RobotProxy {
  private state: RobotProxyState = {
    mode: 'self_study',
    expression: 'neutral',
    action: 'idle',
    actionLabel: ACTION_LABELS.idle,
    bubble: null,
    headPatCount: 0,
    voiceEnabled: false,
    hardwareConnected: false,
    hardwareTransport: 'virtual',
    capabilities: createIdleCapabilities('self_study'),
    activePlan: null,
  };

  private readonly listeners = new Set<(state: RobotProxyState) => void>();
  private resetTimer: number | null = null;
  private planTimers: number[] = [];
  private activePlanRunId = 0;

  getState(): RobotProxyState {
    return {
      ...this.state,
      capabilities: {
        head: { ...this.state.capabilities.head },
        arm: { ...this.state.capabilities.arm },
        eye: { ...this.state.capabilities.eye },
        speaker: { ...this.state.capabilities.speaker },
        camera: { ...this.state.capabilities.camera },
        pad: { ...this.state.capabilities.pad },
      },
      activePlan: this.state.activePlan ? { ...this.state.activePlan } : null,
    };
  }

  subscribe(listener: (state: RobotProxyState) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  cancelActivePlan(): void {
    this.activePlanRunId += 1;
    for (const timer of this.planTimers) {
      window.clearTimeout(timer);
    }
    this.planTimers = [];
  }

  setHardwareConnection(
    connected: boolean,
    transport: 'USB' | 'Wi-Fi' | 'virtual' = connected ? 'Wi-Fi' : 'virtual',
  ): void {
    this.state = {
      ...this.state,
      hardwareConnected: connected,
      hardwareTransport: connected ? transport : 'virtual',
    };
    setHardwareAudioRoute(connected);
    this.notify();
  }

  setMode(mode: RuntimeMode): void {
    if (mode === 'exam_locked') {
      this.cancelActivePlan();
    }
    const nextExpression: RobotExpression =
      mode === 'exam_locked' ? 'silent' : mode === 'classroom' ? 'neutral' : 'curious';
    const nextAction: RobotAction =
      mode === 'exam_locked' ? 'locked_standby' : 'nod';

    this.state = {
      ...this.state,
      mode,
      expression: nextExpression,
      action: nextAction,
      actionLabel:
        mode === 'exam_locked'
          ? ACTION_LABELS.locked_standby
          : mode === 'classroom'
            ? '课堂静默监听'
            : '自习伴学就绪',
      bubble: mode === 'exam_locked' ? null : this.state.bubble,
      capabilities: createIdleCapabilities(mode),
      activePlan: mode === 'exam_locked' ? null : this.state.activePlan,
    };
    this.notify();
    if (mode !== 'exam_locked') {
      this.scheduleIdleReset(1800);
    }
  }

  setVoiceEnabled(enabled: boolean): void {
    this.state = { ...this.state, voiceEnabled: enabled };
    this.notify();
  }

  setExpression(expression: RobotExpression): void {
    this.state = {
      ...this.state,
      expression,
      capabilities: {
        ...this.state.capabilities,
        eye: {
          state: expression,
          labelZh:
            expression === 'happy'
              ? '微笑笑眼'
              : expression === 'encouraging'
                ? '鼓励聚焦'
                : expression === 'thinking'
                  ? '思考观察'
                  : expression === 'silent'
                    ? '静默待命'
                    : '柔和注视',
          active: expression !== 'neutral' && expression !== 'silent',
        },
      },
    };
    this.notify();
  }

  performAction(action: RobotAction, label?: string): void {
    const resolvedLabel = label ?? ACTION_LABELS[action];
    const nextCaps = { ...this.state.capabilities };
    if (action === 'nod') {
      nextCaps.head = { state: 'nod', labelZh: '轻点头肯定', active: true };
    } else if (action === 'tilt_head') {
      nextCaps.head = { state: 'tilt_head', labelZh: '歪头倾听', active: true };
    } else if (
      action === 'wave' ||
      action === 'cheer' ||
      action === 'posture_remind' ||
      action === 'raise_hand'
    ) {
      nextCaps.arm = { state: action, labelZh: resolvedLabel, active: true };
    }
    this.state = {
      ...this.state,
      action,
      actionLabel: resolvedLabel,
      capabilities: nextCaps,
    };
    this.notify();
    if (action !== 'idle' && action !== 'locked_standby') {
      this.scheduleIdleReset(2600);
    }
  }

  executePlan(plan: RobotPlan, options?: ExecutePlanOptions): void {
    if (this.state.mode === 'exam_locked') return;
    if (!plan.steps.length) return;

    this.cancelActivePlan();
    if (this.resetTimer !== null) {
      window.clearTimeout(this.resetTimer);
      this.resetTimer = null;
    }

    const runId = this.activePlanRunId;
    const steps = [...plan.steps].sort((a, b) => a.stepIndex - b.stepIndex);

    const runStep = (idx: number) => {
      if (runId !== this.activePlanRunId || this.state.mode === 'exam_locked') return;

      if (idx >= steps.length) {
        const settledCaps: RobotCapabilitiesState = {
          ...this.state.capabilities,
          head: { ...this.state.capabilities.head, active: false },
          arm: { ...this.state.capabilities.arm, active: false },
          eye: { ...this.state.capabilities.eye, active: false },
          speaker: { state: 'idle', labelZh: '播报完毕待机', active: false, value: null },
          camera: { state: 'sleep', labelZh: '休眠(按需唤醒)', active: false },
          pad: { ...this.state.capabilities.pad, active: false },
        };
        this.state = {
          ...this.state,
          action: 'idle',
          capabilities: settledCaps,
          activePlan: this.state.activePlan
            ? {
                ...this.state.activePlan,
                currentStepIndex: steps.length - 1,
                status: 'completed',
              }
            : null,
        };
        this.notify();
        return;
      }

      const step = steps[idx];
      const nextCaps: RobotCapabilitiesState = {
        head: { ...this.state.capabilities.head, active: false },
        arm: { ...this.state.capabilities.arm, active: false },
        eye: { ...this.state.capabilities.eye, active: false },
        speaker: { state: 'idle', labelZh: '静音待机', active: false, value: null },
        camera: { state: 'sleep', labelZh: '休眠(按需唤醒)', active: false },
        pad: { ...this.state.capabilities.pad, active: false },
      };

      let nextExpression: RobotExpression = this.state.expression;
      let nextAction: RobotAction = this.state.action;
      let hardwareHeadOp: string | undefined;
      let hardwareEyeOp: string | undefined;

      for (const atomic of step.ops) {
        if (atomic.part === 'head') {
          nextCaps.head = {
            state: atomic.op,
            labelZh: atomic.labelZh,
            active: true,
            value: atomic.value ?? null,
          };
          if (atomic.op === 'nod') {
            nextAction = 'nod';
            hardwareHeadOp = 'nod';
          } else if (atomic.op === 'tilt_head') {
            nextAction = 'tilt_head';
            hardwareHeadOp = 'tilt_head';
          }
        } else if (atomic.part === 'arm') {
          nextCaps.arm = {
            state: atomic.op,
            labelZh: atomic.labelZh,
            active: true,
            value: atomic.value ?? null,
          };
          if (atomic.op === 'cheer') nextAction = 'cheer';
          else if (atomic.op === 'posture_remind') nextAction = 'posture_remind';
          else if (atomic.op === 'point_to_pad' || atomic.op === 'invite_speak' || atomic.op === 'wave') {
            nextAction = 'wave';
          }
        } else if (atomic.part === 'eye') {
          nextCaps.eye = {
            state: atomic.op,
            labelZh: atomic.labelZh,
            active: true,
            value: atomic.value ?? null,
          };
          hardwareEyeOp = atomic.op;
          if (atomic.op === 'happy') nextExpression = 'happy';
          else if (atomic.op === 'focus' || atomic.op === 'encouraging') nextExpression = 'encouraging';
          else if (atomic.op === 'listen' || atomic.op === 'curious') nextExpression = 'curious';
          else if (atomic.op === 'thinking') nextExpression = 'thinking';
        } else if (atomic.part === 'speaker') {
          nextCaps.speaker = {
            state: atomic.op,
            labelZh: atomic.labelZh,
            active: true,
            value: atomic.value ?? null,
          };
          if (
            options?.speak &&
            (this.state.voiceEnabled || this.state.hardwareConnected) &&
            this.state.mode === 'self_study' &&
            atomic.value
          ) {
            speakChinese(atomic.value);
          }
        } else if (atomic.part === 'camera') {
          nextCaps.camera = {
            state: atomic.op,
            labelZh: atomic.labelZh,
            active: true,
            value: atomic.value ?? null,
          };
        } else if (atomic.part === 'pad') {
          nextCaps.pad = {
            state: atomic.op,
            labelZh: atomic.labelZh,
            active: true,
            value: atomic.value ?? null,
          };
          if (atomic.op === 'highlight_word') {
            options?.onPadHighlight?.(atomic.value ?? null);
          } else if (atomic.op === 'clear_highlight') {
            options?.onPadHighlight?.(null);
          }
        }
      }

      // Mirror safe head/expression cues onto real Wukong hardware when connected
      if (this.state.hardwareConnected && (hardwareHeadOp || hardwareEyeOp)) {
        void sendWukongCommand({
          action: hardwareHeadOp,
          expression: hardwareEyeOp,
        }).catch(() => {});
      }

      this.state = {
        ...this.state,
        expression: nextExpression,
        action: nextAction,
        actionLabel: step.labelZh,
        capabilities: nextCaps,
        activePlan: {
          commandId: plan.commandId,
          intent: plan.intent,
          intentLabelZh: plan.intentLabelZh,
          steps,
          currentStepIndex: idx,
          status: 'running',
        },
      };
      this.notify();

      const timerId = window.setTimeout(() => {
        runStep(idx + 1);
      }, Math.max(450, step.durationMs));
      this.planTimers.push(timerId);
    };

    runStep(0);
  }

  presentBubble(bubble: RobotSpeechBubble, speak = true): void {
    this.state = {
      ...this.state,
      bubble,
    };
    this.notify();

    if (
      speak &&
      (this.state.voiceEnabled || this.state.hardwareConnected) &&
      this.state.mode === 'self_study'
    ) {
      speakChinese(bubble.text);
    }
  }

  markBubbleFeedback(feedback: 'accept' | 'ignore' | 'interrupt'): void {
    if (!this.state.bubble) return;
    this.state = {
      ...this.state,
      bubble: {
        ...this.state.bubble,
        feedback,
      },
    };
    this.notify();
  }

  clearBubble(): void {
    if (!this.state.bubble) return;
    this.state = {
      ...this.state,
      bubble: null,
    };
    this.notify();
  }

  // Preserved intact for Writing classroom module (/api/social/robot/*)
  async sendToDevice(
    event: string,
    output: 'bluetooth' | 'robot',
    volume: number,
    standalone = false,
    spoken?: string,
    opening?: { choice: 'stand' | 'skip'; token: string },
    feedback?: string,
  ) {
    if (this.state.mode === 'exam_locked') throw Error('静默模式');
    const params = new URLSearchParams({
      output,
      volume: String(volume),
      standalone: String(standalone),
    });
    const res = await fetch(
      '/api/social/robot/' + encodeURIComponent(event) + '?' + params,
      {
        method: 'POST',
        headers: {
          'X-Classroom': 'social',
          'Content-Type': 'application/json',
          ...(feedback ? { 'X-Writing-Feedback': feedback } : {}),
          ...(opening
            ? { 'X-Opening-Choice': opening.choice, 'X-Opening-Token': opening.token }
            : {}),
        },
        body:
          spoken && sessionStorage.getItem('writing.onlineVoice') === '1'
            ? JSON.stringify({ text: spoken.slice(0, 160), onlineVoice: true })
            : undefined,
      },
    );
    if (!res.ok) throw Error('未获设备确认');
    return res.json();
  }

  triggerHeadPat(): void {
    const nextCount = this.state.headPatCount + 1;
    this.state = {
      ...this.state,
      headPatCount: nextCount,
      expression: 'happy',
      action: 'cheer',
      actionLabel: '被摸头开心眨眼',
      capabilities: {
        ...this.state.capabilities,
        head: { state: 'nod', labelZh: '开心晃头', active: true },
        eye: { state: 'happy', labelZh: '开心眨眼', active: true },
      },
    };
    this.notify();
    this.scheduleIdleReset(2400);
  }

  private scheduleIdleReset(delayMs: number): void {
    if (this.resetTimer !== null) {
      window.clearTimeout(this.resetTimer);
    }
    this.resetTimer = window.setTimeout(() => {
      this.resetTimer = null;
      if (this.state.mode === 'exam_locked') return;
      if (this.state.activePlan?.status === 'running') return;
      this.state = {
        ...this.state,
        expression: this.state.mode === 'classroom' ? 'neutral' : 'curious',
        action: 'idle',
        actionLabel:
          this.state.mode === 'classroom' ? '课堂静默监听' : ACTION_LABELS.idle,
        capabilities: {
          ...this.state.capabilities,
          head: { ...this.state.capabilities.head, active: false },
          arm: { ...this.state.capabilities.arm, active: false },
          eye: { ...this.state.capabilities.eye, active: false },
          speaker: { state: 'idle', labelZh: '静音待机', active: false, value: null },
        },
      };
      this.notify();
    }, delayMs);
  }

  private notify(): void {
    const snapshot = this.getState();
    for (const listener of this.listeners) {
      listener(snapshot);
    }
  }
}

export const virtualWukongProxy = new VirtualWukongProxy();
