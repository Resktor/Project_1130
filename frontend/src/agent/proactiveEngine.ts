import { latencyMetrics } from '../telemetry/latencyMetrics';
import { track } from '../telemetry/tracker';
import type {
  FeedbackOrigin,
  ForegroundMode,
  InterventionCommand,
  RuntimeMode,
  SectionId,
  StudentState,
  TriggerLevel,
  TriggerSource,
} from '../types/textbook';
import { generateScaffoldHint } from './llmClient';
import { memoryStore } from './memoryStore';
import { virtualWukongProxy } from './robotProxy';

export type SignalType =
  | 'pause'
  | 'thinking_pause'
  | 'distracted'
  | 'posture_alert'
  | 'wrong_answer'
  | 'repeat_listen'
  | 'imitation_low_score'
  | 'head_pat'
  | 'correct_answer';

export interface LearningSignalInput {
  type: SignalType;
  sectionId: SectionId;
  targetAnchor: string;
  label: string;
  safeHintContext: string;
  forbiddenTokens?: string[];
  relatedSentenceId?: string;
  isDemoSimulated?: boolean;
  source?: TriggerSource;
}

export interface EngineStatus {
  mode: RuntimeMode;
  foregroundMode: ForegroundMode;
  studentState: StudentState;
  isTaskBusy: boolean;
  deferredCount: number;
  lastTriggerSource: TriggerSource;
  lastFeedbackOrigin: FeedbackOrigin;
  contextSeq: number;
  cooldownUntilMs: number;
  cooldownRemainingSec: number;
  consecutiveIgnores: number;
  isDowngraded: boolean;
  highlightedAnchor: string | null;
  lastDecisionLevel: TriggerLevel;
  lastDecisionReason: string;
}

const BASE_COOLDOWN_MS = 15_000;
const DOWNGRADED_COOLDOWN_MS = 30_000;

function inferDefaultCommand(
  foregroundMode: ForegroundMode,
  signal: LearningSignalInput,
  level: 'L1' | 'L2' | 'L3',
): InterventionCommand | undefined {
  if (signal.type === 'posture_alert' || signal.type === 'distracted') {
    return undefined;
  }
  if (foregroundMode === 'imitation' || signal.type === 'imitation_low_score') {
    return {
      type: 'step_down_imitation',
      label: '采纳并降速 0.5x 拆分重读词',
    };
  }
  if (foregroundMode === 'expression') {
    return {
      type: 'insert_starter',
      label: '采纳并填入起手句式',
      payload:
        'Our English reading club starts at four thirty in Room 204, and I feel confident speaking with my friends!',
    };
  }
  if (foregroundMode === 'dialogue') {
    return {
      type: 'simplify_dialogue',
      label: '采纳并切至简化对话提示',
    };
  }
  if (foregroundMode === 'instruction' && signal.type === 'repeat_listen') {
    return {
      type: 'switch_to_chunks',
      label: '采纳并切至跟读训练',
    };
  }
  if (signal.relatedSentenceId) {
    return {
      type: 'locate_sentence',
      label: level === 'L3' ? '暂停本题 · 回听原句复习' : '定位原句慢速回放',
      payload: signal.relatedSentenceId,
    };
  }
  if (level === 'L2' || level === 'L3') {
    return {
      type: 'slow_down_075',
      label: '采纳并切换 0.75x 慢速',
    };
  }
  return undefined;
}

export class ProactiveAgentEngine {
  private mode: RuntimeMode = 'self_study';
  private foregroundMode: ForegroundMode = 'idle';
  private studentState: StudentState = 'normal';
  private isTaskBusy = false;
  private pendingSignal: LearningSignalInput | null = null;
  private lastTriggerSource: TriggerSource = 'textbook_task';
  private lastFeedbackOrigin: FeedbackOrigin = 'in_mode_normal';

  private contextSeq = 1;
  private cooldownUntilMs = 0;
  private consecutiveIgnores = 0;
  private isDowngraded = false;
  private highlightedAnchor: string | null = null;
  private lastDecisionLevel: TriggerLevel = 'L0';
  private lastDecisionReason = '系统就绪，后台监督持续监听中';
  private wrongStreakByAnchor = new Map<string, number>();
  private readonly listeners = new Set<(status: EngineStatus) => void>();

  getStatus(): EngineStatus {
    const remainingMs = Math.max(0, this.cooldownUntilMs - Date.now());
    return {
      mode: this.mode,
      foregroundMode: this.foregroundMode,
      studentState: this.studentState,
      isTaskBusy: this.isTaskBusy,
      deferredCount: this.pendingSignal ? 1 : 0,
      lastTriggerSource: this.lastTriggerSource,
      lastFeedbackOrigin: this.lastFeedbackOrigin,
      contextSeq: this.contextSeq,
      cooldownUntilMs: this.cooldownUntilMs,
      cooldownRemainingSec: Math.ceil(remainingMs / 1000),
      consecutiveIgnores: this.consecutiveIgnores,
      isDowngraded: this.isDowngraded,
      highlightedAnchor: this.highlightedAnchor,
      lastDecisionLevel: this.lastDecisionLevel,
      lastDecisionReason: this.lastDecisionReason,
    };
  }

  subscribe(listener: (status: EngineStatus) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  setForegroundMode(
    foregroundMode: ForegroundMode,
    source: TriggerSource = 'textbook_task',
    reason?: string,
  ): void {
    if (this.foregroundMode === foregroundMode && this.lastTriggerSource === source) {
      return;
    }
    this.foregroundMode = foregroundMode;
    this.lastTriggerSource = source;
    track('foreground_mode_change', {
      foregroundMode,
      source,
      reason: reason ?? 'mode_router_match',
    });
    this.notify();
  }

  presentStep(step: import('../types/agentUi').DynamicStep): boolean {
    if (this.mode === 'exam_locked') return false;
    const writing = step.widgetType === 'writing_card';
    const quiet = writing && (this.isTaskBusy || this.mode === 'classroom' || this.isDowngraded);
    if (writing) {
      this.studentState = step.scaffoldLevel === 'high' ? 'stuck' : 'normal';
      this.recordDecision(quiet ? 'L0' : step.robotAction.level, quiet ? '静默批注' : step.robotAction.actionLabel,
        step.targetKnowledgeIds[0], 'in_mode_normal');
    }
    virtualWukongProxy.setExpression(step.robotAction.expression);
    virtualWukongProxy.performAction(
      quiet ? 'idle' : step.robotAction.action,
      quiet ? '静默陪写' : step.robotAction.actionLabel,
    );
    if (step.robotAction.bubbleText) {
      virtualWukongProxy.presentBubble(
        {
          id: `dyn_bub_${step.stepId}`,
          level: step.robotAction.level,
          text: step.robotAction.bubbleText,
          targetAnchor: step.targetKnowledgeIds[0] ?? step.stepId,
          antiSpoilerVerified: true,
          sourceLabel:
            step.metrics.source === 'llm'
              ? 'DeepSeek 动态编排'
              : 'Agent 智能策略',
          foregroundMode: this.foregroundMode,
          studentState: this.studentState,
          feedbackOrigin: 'supervisor_proactive',
          createdAtMs: Date.now(),
        },
        false,
      );
    }
    return !quiet;
  }

  setTaskBusy(busy: boolean): void {
    if (this.isTaskBusy === busy) return;
    this.isTaskBusy = busy;
    this.notify();

    if (!busy && this.pendingSignal) {
      const queued = this.pendingSignal;
      this.pendingSignal = null;
      this.notify();
      if (this.mode !== 'exam_locked') {
        void this.emitSignal(queued);
      }
    }
  }

  setMode(mode: RuntimeMode): void {
    this.mode = mode;
    this.contextSeq += 1;
    this.highlightedAnchor = null;
    this.pendingSignal = null;
    virtualWukongProxy.setMode(mode);
    this.lastDecisionLevel = 'L0';
    this.lastFeedbackOrigin = 'in_mode_normal';
    this.lastDecisionReason =
      mode === 'exam_locked'
        ? '已开启模考锁：禁止知识提示，全部主动介入收敛为 L0'
        : mode === 'classroom'
          ? '已切至课堂静默态：优先无声 L1 微提示，避免打断教学'
          : '已切至自习伴学态：支持 L0–L3 分级具身辅导';
    track('mode_change', { mode, contextSeq: this.contextSeq });
    this.notify();
  }

  onSectionSwitch(
    sectionId: SectionId,
    nextForegroundMode: ForegroundMode = 'idle',
  ): void {
    this.contextSeq += 1;
    this.highlightedAnchor = null;
    this.pendingSignal = null;
    this.studentState = 'normal';
    this.foregroundMode = nextForegroundMode;
    this.lastTriggerSource = 'textbook_task';
    virtualWukongProxy.clearBubble();
    memoryStore.markSectionVisited(sectionId);
    track('foreground_mode_change', {
      foregroundMode: nextForegroundMode,
      source: 'textbook_task',
      reason: `switch_section_${sectionId}`,
    });
    this.notify();
  }

  clearCooldownOnly(): void {
    this.cooldownUntilMs = 0;
    this.notify();
  }

  markFocusRestored(): void {
    if (this.studentState === 'distracted') {
      this.studentState = 'normal';
      this.notify();
    }
  }

  resetCooldownForDemo(): void {
    this.cooldownUntilMs = 0;
    this.consecutiveIgnores = 0;
    this.isDowngraded = false;
    this.highlightedAnchor = null;
    this.pendingSignal = null;
    this.studentState = 'normal';
    this.lastDecisionLevel = 'L0';
    this.lastDecisionReason = '已重置冷却窗、降频与延迟队列，可立即演示触发';
    virtualWukongProxy.clearBubble();
    this.notify();
  }

  async emitSignal(signal: LearningSignalInput): Promise<void> {
    const ruleStartedAt = performance.now();
    const capturedSeq = this.contextSeq;
    const now = Date.now();
    this.lastTriggerSource = signal.source ?? 'supervisor_proactive';

    const recordEdgeRuleNow = () => {
      const elapsed = performance.now() - ruleStartedAt;
      latencyMetrics.recordEdgeRule(elapsed);
      return Math.round(elapsed * 10) / 10;
    };

    track('learning_signal', {
      signalType: signal.type,
      foregroundMode: this.foregroundMode,
      sectionId: signal.sectionId,
      targetAnchor: signal.targetAnchor,
      label: signal.label,
      isDemoSimulated: Boolean(signal.isDemoSimulated),
      contextSeq: capturedSeq,
    });

    // 1. Exam-locked hard guard: forbid hints -> L0
    if (this.mode === 'exam_locked') {
      if (signal.type === 'wrong_answer') {
        memoryStore.recordWeakPoint({
          anchor: signal.targetAnchor,
          label: signal.label,
          sectionId: signal.sectionId,
          reason: '模考错题静默记录',
        });
      }
      this.recordDecision('L0', 'exam_locked_guard', signal.targetAnchor, 'in_mode_normal', recordEdgeRuleNow());
      return;
    }

    // 2. Head-pat positive emotional loop (always immediate)
    if (signal.type === 'head_pat') {
      this.consecutiveIgnores = 0;
      this.isDowngraded = false;
      this.studentState = 'normal';
      virtualWukongProxy.triggerHeadPat();
      virtualWukongProxy.presentBubble(
        {
          id: `bub_${now}`,
          level: 'L1',
          text: '嘿嘿，收到你的摸头充电啦！刚才的忽略降频已解除，咱们继续一起加油～',
          targetAnchor: signal.targetAnchor,
          antiSpoilerVerified: true,
          sourceLabel: '具身情感反馈',
          foregroundMode: this.foregroundMode,
          studentState: this.studentState,
          feedbackOrigin: 'in_mode_normal',
          createdAtMs: now,
        },
        true,
      );
      track('robot_head_pat', {
        headPatCount: virtualWukongProxy.getState().headPatCount,
      });
      this.recordDecision('L1', 'head_pat_emotional_boost', signal.targetAnchor, 'in_mode_normal', recordEdgeRuleNow());
      return;
    }

    // 3. Independent correct answer -> mode-internal positive feedback
    if (signal.type === 'correct_answer') {
      this.wrongStreakByAnchor.set(signal.targetAnchor, 0);
      this.studentState = 'normal';
      if (this.highlightedAnchor === signal.targetAnchor) {
        this.highlightedAnchor = null;
      }
      memoryStore.recordIndependentWin(signal.targetAnchor, signal.label);
      virtualWukongProxy.setExpression('happy');
      virtualWukongProxy.performAction('nod', '模式内常规鼓励（点头点赞）');
      this.recordDecision('L0', 'in_mode_correct_praise', signal.targetAnchor, 'in_mode_normal', recordEdgeRuleNow());
      return;
    }

    // 4. Focused thinking (Section 4.3): observe without interrupting (L0)
    if (signal.type === 'thinking_pause') {
      this.studentState = 'thinking';
      virtualWukongProxy.setExpression('thinking');
      virtualWukongProxy.performAction('idle', '专注思考 · 克制不打扰');
      this.recordDecision('L0', 'focused_thinking_observe', signal.targetAnchor, 'supervisor_proactive', recordEdgeRuleNow());
      return;
    }

    // 5. Conflict scheduling (Section 3.3): defer extra supervision while audio/speech is active
    if (this.isTaskBusy) {
      this.pendingSignal = signal;
      this.lastDecisionReason = '当前音频播放或学生讲话中，已暂存监督请求待结束后确认';
      track('intervention_deferred', {
        signalType: signal.type,
        foregroundMode: this.foregroundMode,
        targetAnchor: signal.targetAnchor,
      });
      this.notify();
      return;
    }

    // 6. Classify student state & desired L1 / L2 / L3 level
    let desiredLevel: 'L1' | 'L2' | 'L3' = 'L1';
    let hintSignalType:
      | 'pause'
      | 'wrong_answer'
      | 'repeat_listen'
      | 'distracted'
      | 'posture_alert'
      | 'imitation_low_score' = 'pause';

    if (signal.type === 'posture_alert') {
      this.studentState = 'posture_alert';
      desiredLevel = 'L1';
      hintSignalType = 'posture_alert';
    } else if (signal.type === 'distracted') {
      this.studentState = 'distracted';
      desiredLevel = 'L1';
      hintSignalType = 'distracted';
    } else if (signal.type === 'imitation_low_score') {
      this.studentState = 'stuck';
      desiredLevel = 'L2';
      hintSignalType = 'imitation_low_score';
      memoryStore.recordWeakPoint({
        anchor: signal.targetAnchor,
        label: signal.label,
        sectionId: signal.sectionId,
        reason: '多轮跟读分数未提升（建议降难拆解）',
      });
    } else if (signal.type === 'wrong_answer') {
      const nextWrong = (this.wrongStreakByAnchor.get(signal.targetAnchor) ?? 0) + 1;
      this.wrongStreakByAnchor.set(signal.targetAnchor, nextWrong);
      this.studentState = nextWrong >= 2 ? 'stuck' : 'normal';
      memoryStore.recordWeakPoint({
        anchor: signal.targetAnchor,
        label: signal.label,
        sectionId: signal.sectionId,
        reason: nextWrong >= 2 ? `连续答错 ${nextWrong} 次` : '初次答错',
      });
      desiredLevel = nextWrong >= 3 ? 'L3' : nextWrong >= 2 ? 'L2' : 'L1';
      hintSignalType = 'wrong_answer';
    } else if (signal.type === 'repeat_listen') {
      this.studentState = 'stuck';
      memoryStore.recordWeakPoint({
        anchor: signal.targetAnchor,
        label: signal.label,
        sectionId: signal.sectionId,
        reason: '高频重听 >= 3 次',
      });
      desiredLevel = 'L2';
      hintSignalType = 'repeat_listen';
    } else {
      // 'pause'
      this.studentState =
        this.foregroundMode === 'expression' || this.foregroundMode === 'dialogue'
          ? 'stuck'
          : 'normal';
      desiredLevel =
        this.foregroundMode === 'expression' || this.foregroundMode === 'dialogue'
          ? 'L2'
          : 'L1';
      hintSignalType = 'pause';
    }

    // 7. Global cooldown window guard
    if (now < this.cooldownUntilMs) {
      this.recordDecision('L0', 'cooldown_active', signal.targetAnchor, 'supervisor_proactive', recordEdgeRuleNow());
      return;
    }

    // 8. Classroom mode or consecutive-ignore downgrade caps L2/L3 -> silent L1
    let finalLevel: 'L1' | 'L2' | 'L3' = desiredLevel;
    let reasonTag = `${signal.type}_${desiredLevel}`;
    if (this.mode === 'classroom' && finalLevel !== 'L1') {
      finalLevel = 'L1';
      reasonTag = 'classroom_silent_cap';
    } else if (this.isDowngraded && finalLevel !== 'L1') {
      finalLevel = 'L1';
      reasonTag = 'ignore_downgrade_cap';
    }

    const edgeRuleMs = recordEdgeRuleNow();

    // 9. Generate anti-spoiler scaffold hint
    const hint = await generateScaffoldHint({
      level: finalLevel,
      signalType: hintSignalType,
      foregroundMode: this.foregroundMode,
      studentState: this.studentState,
      sectionId: signal.sectionId,
      targetAnchor: signal.targetAnchor,
      label: signal.label,
      safeHintContext: signal.safeHintContext,
      forbiddenTokens: signal.forbiddenTokens ?? [],
    });

    if (
      capturedSeq !== this.contextSeq ||
      (this.mode as RuntimeMode) === 'exam_locked'
    ) {
      this.recordDecision('L0', 'stale_contextSeq_discarded', signal.targetAnchor, 'supervisor_proactive');
      return;
    }

    // 10. Apply cooldown, Pad highlight, RobotProxy expression/action, and memory
    const cooldownDuration = this.isDowngraded
      ? DOWNGRADED_COOLDOWN_MS
      : BASE_COOLDOWN_MS;
    this.cooldownUntilMs = Date.now() + cooldownDuration;
    this.highlightedAnchor = signal.targetAnchor;

    if (signal.type === 'posture_alert') {
      virtualWukongProxy.setExpression('curious');
      virtualWukongProxy.performAction('posture_remind', '抬手提醒坐姿与视距');
    } else if (finalLevel === 'L1') {
      virtualWukongProxy.setExpression('curious');
      virtualWukongProxy.performAction(
        this.mode === 'classroom' ? 'gentle_glow' : 'tilt_head',
        this.mode === 'classroom' ? '无声呼吸灯微暗示' : '歪头轻提示',
      );
    } else {
      virtualWukongProxy.setExpression('encouraging');
      virtualWukongProxy.performAction(
        'wave',
        finalLevel === 'L3' ? '招手建议暂停复习拆解' : '招手给出策略脚手架',
      );
    }

    const command = inferDefaultCommand(this.foregroundMode, signal, finalLevel);
    const bubbleId = `hint_${Date.now()}`;
    virtualWukongProxy.presentBubble(
      {
        id: bubbleId,
        level: finalLevel,
        text: hint.text,
        targetAnchor: signal.targetAnchor,
        relatedSentenceId: signal.relatedSentenceId,
        antiSpoilerVerified: hint.antiSpoilerVerified,
        sourceLabel: hint.sourceLabel,
        foregroundMode: this.foregroundMode,
        studentState: this.studentState,
        feedbackOrigin: 'supervisor_proactive',
        command,
        createdAtMs: Date.now(),
      },
      finalLevel !== 'L1' && this.mode === 'self_study',
    );

    memoryStore.addHintHistory({
      id: bubbleId,
      level: finalLevel,
      anchor: signal.targetAnchor,
      summary: `[${this.foregroundMode}] ${signal.label}：${hint.text.slice(0, 28)}...`,
    });

    this.recordDecision(finalLevel, reasonTag, signal.targetAnchor, 'supervisor_proactive', edgeRuleMs);
  }

  submitFeedback(feedback: 'accept' | 'ignore' | 'interrupt'): void {
    const bubble = virtualWukongProxy.getState().bubble;
    virtualWukongProxy.markBubbleFeedback(feedback);

    if (bubble) {
      memoryStore.recordHintOutcome(bubble.id, feedback);
    }

    if (feedback === 'accept') {
      this.consecutiveIgnores = 0;
      this.isDowngraded = false;
      this.studentState = 'normal';
      virtualWukongProxy.setExpression('happy');
      virtualWukongProxy.performAction('nod', '学生采纳 · 开心点头');
      this.lastDecisionReason = '学生采纳了监督建议，交互管理器批准执行';
    } else {
      this.consecutiveIgnores += 1;
      this.studentState = 'declined';
      if (this.consecutiveIgnores >= 2) {
        this.isDowngraded = true;
        this.cooldownUntilMs = Date.now() + DOWNGRADED_COOLDOWN_MS;
        this.lastDecisionReason =
          '连续拒绝/忽略达 2 次：触发降频护栏（冷却 30s，限流 L1）';
      } else {
        this.lastDecisionReason = `学生${feedback === 'ignore' ? '忽略' : '打断'}提示（累计 ${this.consecutiveIgnores}/2 次）`;
      }
      this.highlightedAnchor = null;
      virtualWukongProxy.setExpression('neutral');
      virtualWukongProxy.performAction('idle', '尊重意愿 · 退回静默观察');
      window.setTimeout(() => {
        virtualWukongProxy.clearBubble();
      }, 320);
    }

    track('user_feedback', {
      feedback,
      bubbleId: bubble?.id ?? null,
      studentState: this.studentState,
      consecutiveIgnores: this.consecutiveIgnores,
      isDowngraded: this.isDowngraded,
    });
    this.notify();
  }

  private recordDecision(
    level: TriggerLevel,
    reason: string,
    targetAnchor: string,
    origin: FeedbackOrigin,
    edgeRuleMs?: number,
  ): void {
    this.lastDecisionLevel = level;
    this.lastFeedbackOrigin = origin;
    this.lastDecisionReason = `${level} · ${reason}（锚点: ${targetAnchor}）`;
    track('agent_decision', {
      level,
      reason,
      targetAnchor,
      mode: this.mode,
      foregroundMode: this.foregroundMode,
      studentState: this.studentState,
      feedbackOrigin: origin,
      contextSeq: this.contextSeq,
      isDowngraded: this.isDowngraded,
      ...(edgeRuleMs !== undefined ? { edgeRuleMs } : {}),
    });
    this.notify();
  }

  private notify(): void {
    const snap = this.getStatus();
    for (const listener of this.listeners) {
      listener(snap);
    }
  }
}

export const proactiveEngine = new ProactiveAgentEngine();
