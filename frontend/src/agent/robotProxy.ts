import type {
  FeedbackOrigin,
  ForegroundMode,
  InterventionCommand,
  RuntimeMode,
  StudentState,
  TriggerLevel,
} from '../types/textbook';
import { speakChinese } from '../utils/speechPlayer';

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
}

export interface RobotProxy {
  setMode(mode: RuntimeMode): void;
  setVoiceEnabled(enabled: boolean): void;
  setExpression(expression: RobotExpression): void;
  performAction(action: RobotAction, label?: string): void;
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

export class VirtualWukongProxy implements RobotProxy {
  private state: RobotProxyState = {
    mode: 'self_study',
    expression: 'neutral',
    action: 'idle',
    actionLabel: ACTION_LABELS.idle,
    bubble: null,
    headPatCount: 0,
    voiceEnabled: false,
  };

  private readonly listeners = new Set<(state: RobotProxyState) => void>();
  private resetTimer: number | null = null;

  getState(): RobotProxyState {
    return { ...this.state };
  }

  subscribe(listener: (state: RobotProxyState) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  setMode(mode: RuntimeMode): void {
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
    this.state = { ...this.state, expression };
    this.notify();
  }

  performAction(action: RobotAction, label?: string): void {
    this.state = {
      ...this.state,
      action,
      actionLabel: label ?? ACTION_LABELS[action],
    };
    this.notify();
    if (action !== 'idle' && action !== 'locked_standby') {
      this.scheduleIdleReset(2600);
    }
  }

  presentBubble(bubble: RobotSpeechBubble, speak = true): void {
    this.state = {
      ...this.state,
      bubble,
    };
    this.notify();

    if (speak && this.state.voiceEnabled && this.state.mode === 'self_study') {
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

  async sendToDevice(event: string, output:"bluetooth"|"robot",volume:number,standalone=false,spoken?:string,opening?:{choice:"stand"|"skip";token:string},feedback?:string) {
    if (this.state.mode === 'exam_locked') throw Error('静默模式');
    const params=new URLSearchParams({output,volume:String(volume),standalone:String(standalone)})
    const res = await fetch('/api/social/robot/' + encodeURIComponent(event)+'?'+params, {
      method: 'POST', headers: { 'X-Classroom': 'social', 'Content-Type': 'application/json',
        ...(feedback ? {'X-Writing-Feedback':feedback} : {}),
        ...(opening ? {'X-Opening-Choice':opening.choice,'X-Opening-Token':opening.token} : {}) },
      body: spoken && sessionStorage.getItem('writing.onlineVoice') === '1'
        ? JSON.stringify({text:spoken.slice(0,160), onlineVoice:true}) : undefined,
    });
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
      this.state = {
        ...this.state,
        expression: this.state.mode === 'classroom' ? 'neutral' : 'curious',
        action: 'idle',
        actionLabel:
          this.state.mode === 'classroom' ? '课堂静默监听' : ACTION_LABELS.idle,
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
