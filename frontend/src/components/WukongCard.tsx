import {
  AlertCircle,
  BookOpenCheck,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Eye,
  EyeOff,
  Lock,
  Repeat,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  UserCheck,
  Volume2,
  VolumeX,
  Wand2,
  XCircle,
} from 'lucide-react';
import { useState } from 'react';
import type { LivePerceptionState } from '../api/backendClient';
import type { EngineStatus } from '../agent/proactiveEngine';
import type { RobotExpression, RobotProxyState } from '../agent/robotProxy';
import type {
  ForegroundMode,
  InterventionCommand,
  RuntimeMode,
  StudentState,
} from '../types/textbook';

interface WukongCardProps {
  robot: RobotProxyState;
  engine: EngineStatus;
  livePerception?: LivePerceptionState;
  onChangeMode: (mode: RuntimeMode) => void;
  onSelectForegroundMode?: (mode: ForegroundMode) => void;
  onToggleVoice: (enabled: boolean) => void;
  onHeadPat: () => void;
  onFeedback: (fb: 'accept' | 'ignore' | 'interrupt') => void;
  onExecuteCommand: (cmd: InterventionCommand) => void;
  onLocateSentence?: (sentenceId: string) => void;
  onSimulateThinking: () => void;
  onSimulateWrongStreak: () => void;
  onSimulateDistracted: () => void;
  onSimulatePosture: () => void;
  onSimulateImitationOrRepeat: () => void;
  onResetCooldown: () => void;
}

const MODE_OPTIONS: Array<{
  id: RuntimeMode;
  label: string;
  desc: string;
  icon: typeof Sparkles;
}> = [
  {
    id: 'self_study',
    label: '自习态',
    desc: '强交互伴学 · 支持 L0–L3 分级脚手架与策略调度',
    icon: Sparkles,
  },
  {
    id: 'classroom',
    label: '课堂态',
    desc: '课堂静默不喧哗 · L2/L3 自动收敛为无声 L1 微暗示',
    icon: EyeOff,
  },
  {
    id: 'exam_locked',
    label: '模考锁',
    desc: '禁止知识提示 · 所有主动介入严格降为 L0',
    icon: Lock,
  },
];

const FOREGROUND_MODE_OPTIONS: Array<{ id: ForegroundMode; label: string }> = [
  { id: 'idle', label: 'Idle 待机' },
  { id: 'instruction', label: '示范讲解' },
  { id: 'imitation', label: '跟读训练' },
  { id: 'quiz', label: '测验交互' },
  { id: 'expression', label: '引导表达' },
  { id: 'dialogue', label: '对话陪练' },
];

const STUDENT_STATE_META: Record<
  StudentState,
  { label: string; badgeClass: string }
> = {
  normal: { label: '正常学习', badgeClass: 'bg-emerald-50 text-emerald-700' },
  thinking: { label: '专注思考(L0)', badgeClass: 'bg-sky-50 text-sky-700' },
  stuck: { label: '学习卡壳', badgeClass: 'bg-amber-50 text-amber-800' },
  distracted: { label: '疑似走神', badgeClass: 'bg-violet-50 text-violet-700' },
  posture_alert: { label: '坐姿偏近', badgeClass: 'bg-orange-50 text-orange-700' },
  declined: { label: '已拒绝帮助', badgeClass: 'bg-rose-50 text-rose-700' },
};

function WukongEyesSvg({ expression }: { expression: RobotExpression }) {
  const isHappy = expression === 'happy' || expression === 'encouraging';
  const isSilent = expression === 'silent';
  const isThinking = expression === 'thinking' || expression === 'curious';

  const glowColor = isSilent
    ? '#64748b'
    : isHappy
      ? '#34d399'
      : isThinking
        ? '#38bdf8'
        : '#818cf8';

  return (
    <svg
      viewBox="0 0 160 88"
      className="h-20 w-36 drop-shadow-[0_4px_12px_rgba(30,41,59,0.22)]"
      aria-label={`悟空双目表情：${expression}`}
    >
      <rect
        x="10"
        y="8"
        width="140"
        height="74"
        rx="28"
        fill="#f8fafc"
        stroke="#cbd5e1"
        strokeWidth="3"
      />
      <path
        d="M52 10 Q80 0 108 10"
        fill="none"
        stroke="#f59e0b"
        strokeWidth="4"
        strokeLinecap="round"
      />
      <rect x="2" y="30" width="10" height="28" rx="5" fill="#6366f1" />
      <rect x="148" y="30" width="10" height="28" rx="5" fill="#6366f1" />
      <rect x="24" y="20" width="112" height="48" rx="18" fill="#0f172a" />

      {isSilent ? (
        <>
          <line
            x1="44"
            y1="44"
            x2="66"
            y2="44"
            stroke={glowColor}
            strokeWidth="4"
            strokeLinecap="round"
          />
          <line
            x1="94"
            y1="44"
            x2="116"
            y2="44"
            stroke={glowColor}
            strokeWidth="4"
            strokeLinecap="round"
          />
        </>
      ) : isHappy ? (
        <>
          <path
            d="M44 48 Q55 32 66 48"
            fill="none"
            stroke={glowColor}
            strokeWidth="4.5"
            strokeLinecap="round"
          />
          <path
            d="M94 48 Q105 32 116 48"
            fill="none"
            stroke={glowColor}
            strokeWidth="4.5"
            strokeLinecap="round"
          />
        </>
      ) : (
        <g className="wukong-eye-blink">
          <rect
            x="45"
            y={isThinking ? 34 : 33}
            width="20"
            height={isThinking ? 18 : 22}
            rx="9"
            fill={glowColor}
          />
          <rect
            x="95"
            y={isThinking ? 31 : 33}
            width="20"
            height={isThinking ? 23 : 22}
            rx="9"
            fill={glowColor}
          />
          <circle cx="51" cy="39" r="3" fill="#ffffff" opacity="0.85" />
          <circle cx="101" cy="39" r="3" fill="#ffffff" opacity="0.85" />
        </g>
      )}
    </svg>
  );
}

export function WukongCard({
  robot,
  engine,
  livePerception,
  onChangeMode,
  onSelectForegroundMode,
  onToggleVoice,
  onHeadPat,
  onFeedback,
  onExecuteCommand,
  onLocateSentence,
  onSimulateThinking,
  onSimulateWrongStreak,
  onSimulateDistracted,
  onSimulatePosture,
  onSimulateImitationOrRepeat,
  onResetCooldown,
}: WukongCardProps) {
  const [isDebugExpanded, setIsDebugExpanded] = useState(false);

  const activeModeMeta =
    MODE_OPTIONS.find((item) => item.id === robot.mode) ?? MODE_OPTIONS[0];
  const bubble = robot.bubble;
  const studentStateMeta = STUDENT_STATE_META[engine.studentState];

  const actionClass =
    robot.action === 'nod'
      ? 'wukong-act-nod'
      : robot.action === 'tilt_head' || robot.action === 'posture_remind'
        ? 'wukong-act-tilt_head'
        : robot.action === 'cheer' || robot.action === 'wave'
          ? 'wukong-act-cheer'
          : '';

  return (
    <aside
      data-testid="wukong-companion-card"
      className="flex flex-col gap-3 rounded-3xl bg-white p-4 shadow-[0_2px_16px_rgba(15,23,42,0.04)] ring-1 ring-slate-200/70"
    >
      {/* Clean Student Header */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="inline-flex h-2.5 w-2.5 rounded-full bg-emerald-500" />
          <div>
            <h2 className="text-sm font-bold text-slate-900">悟空伴学</h2>
            <p className="text-[11px] text-slate-500">虚拟具身学习伙伴</p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => onToggleVoice(!robot.voiceEnabled)}
          title={robot.voiceEnabled ? '关闭悟空语音播报' : '开启悟空语音播报'}
          className={`inline-flex h-8 shrink-0 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition ${
            robot.voiceEnabled
              ? 'border-indigo-200 bg-indigo-50 text-indigo-700'
              : 'border-slate-200 bg-slate-50 text-slate-500 hover:text-slate-800'
          }`}
        >
          {robot.voiceEnabled ? (
            <Volume2 className="h-3.5 w-3.5" />
          ) : (
            <VolumeX className="h-3.5 w-3.5" />
          )}
          <span className="whitespace-nowrap">{robot.voiceEnabled ? '语音开' : '静音'}</span>
        </button>
      </div>

      {/* 3 Runtime Modes (Single-line, never wraps) */}
      <div className="rounded-2xl bg-slate-100/80 p-1">
        <div className="grid grid-cols-3 gap-1">
          {MODE_OPTIONS.map((opt) => {
            const Icon = opt.icon;
            const active = robot.mode === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                data-testid={`mode-switch-${opt.id}`}
                onClick={() => onChangeMode(opt.id)}
                className={`flex items-center justify-center gap-1 rounded-lg px-1.5 py-1.5 text-xs font-semibold whitespace-nowrap transition ${
                  active
                    ? opt.id === 'exam_locked'
                      ? 'bg-rose-600 text-white shadow-2xs'
                      : opt.id === 'classroom'
                        ? 'bg-amber-600 text-white shadow-2xs'
                        : 'bg-indigo-600 text-white shadow-2xs'
                    : 'text-slate-600 hover:bg-white hover:text-slate-900'
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" />
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>
        <p className="mt-1 px-1.5 text-[11px] leading-snug text-slate-500">
          {activeModeMeta.desc}
        </p>
      </div>

      {/* Wukong Avatar + Head Pat */}
      <div className="flex flex-col items-center rounded-2xl bg-gradient-to-b from-slate-50 to-indigo-50/40 px-3 py-3">
        <button
          type="button"
          onClick={onHeadPat}
          data-testid="wukong-head-pat-btn"
          title="点击摸头与悟空互动（可解除忽略降频）"
          className={`group relative flex flex-col items-center rounded-2xl p-1 transition hover:scale-[1.03] active:scale-95 ${actionClass}`}
        >
          <WukongEyesSvg expression={robot.expression} />
          <span className="mt-1.5 inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800 shadow-2xs transition group-hover:bg-amber-100">
            摸头互动 ({robot.headPatCount})
          </span>
        </button>

        <div className="mt-2 flex w-full items-center justify-between gap-2 text-[11px]">
          <span className="truncate rounded-md bg-white px-2 py-0.5 font-medium text-slate-600 shadow-2xs">
            {robot.actionLabel}
          </span>
          {engine.isTaskBusy && (
            <span className="shrink-0 rounded-md bg-amber-100 px-2 py-0.5 font-semibold text-amber-800">
              {livePerception?.isSpeaking
                ? '感知到说话中'
                : engine.deferredCount > 0
                  ? '播完后提醒'
                  : '聆听中'}
            </span>
          )}
        </div>

        {livePerception && (
          <div className="mt-1.5 flex w-full flex-wrap items-center justify-between gap-1.5 text-[10px] text-slate-500">
            <div className="flex items-center gap-1.5">
              <span
                className={`inline-block h-1.5 w-1.5 rounded-full ${
                  livePerception.connected ? 'bg-emerald-500' : 'bg-slate-300'
                }`}
              />
              <span>{livePerception.connected ? '感知流在线' : '感知流待连'}</span>
              <span>·</span>
              <span
                className={
                  livePerception.gazeState === 'away'
                    ? 'font-semibold text-violet-700'
                    : livePerception.gazeState === 'camera'
                      ? 'text-emerald-700'
                      : ''
                }
              >
                {livePerception.gazeState === 'away'
                  ? '视线偏离'
                  : livePerception.gazeState === 'camera'
                    ? '注视屏幕'
                    : '视线待检'}
              </span>
            </div>
            {livePerception.lastAsrText && (
              <span className="max-w-full truncate font-mono text-slate-600">
                ASR: &ldquo;{livePerception.lastAsrText}&rdquo;
                {livePerception.lastAsrMs !== null ? ` · ${livePerception.lastAsrMs}ms` : ''}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Spacious, Unsquished Speech Bubble */}
      <div>
        {bubble ? (
          <div
            data-testid="wukong-speech-bubble"
            className={`rounded-2xl border p-3.5 text-xs leading-relaxed shadow-2xs ${
              bubble.level === 'L3'
                ? 'border-rose-200 bg-rose-50/80 text-slate-800'
                : bubble.level === 'L2'
                  ? 'border-indigo-200 bg-indigo-50/80 text-slate-800'
                  : 'border-sky-200 bg-sky-50/80 text-slate-800'
            }`}
          >
            <div className="mb-2 flex flex-wrap items-center justify-between gap-1.5">
              <div className="flex flex-wrap items-center gap-1">
                <span
                  className={`rounded-md px-1.5 py-0.5 font-mono text-[10px] font-bold text-white ${
                    bubble.level === 'L3'
                      ? 'bg-rose-600'
                      : bubble.level === 'L2'
                        ? 'bg-indigo-600'
                        : 'bg-sky-600'
                  }`}
                >
                  {bubble.level}{' '}
                  {bubble.level === 'L3'
                    ? '深度拆解'
                    : bubble.level === 'L2'
                      ? '启发引导'
                      : '轻量提示'}
                </span>
                {bubble.antiSpoilerVerified && (
                  <span className="inline-flex items-center gap-0.5 rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-medium text-emerald-800">
                    <ShieldCheck className="h-3 w-3" />
                    防泄题
                  </span>
                )}
              </div>
              <span className="text-[10px] text-slate-400">{bubble.sourceLabel}</span>
            </div>

            <p className="text-[13px] leading-relaxed text-slate-800">{bubble.text}</p>

            {(bubble.command || (bubble.relatedSentenceId && onLocateSentence)) && (
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {bubble.command && (
                  <button
                    type="button"
                    data-testid="execute-strategy-btn"
                    onClick={() => onExecuteCommand(bubble.command!)}
                    className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1.5 text-[11px] font-semibold text-white shadow-2xs hover:bg-indigo-700"
                  >
                    <Wand2 className="h-3.5 w-3.5" />
                    {bubble.command.label}
                  </button>
                )}

                {bubble.relatedSentenceId &&
                  bubble.command?.type !== 'locate_sentence' &&
                  onLocateSentence && (
                    <button
                      type="button"
                      onClick={() => onLocateSentence(bubble.relatedSentenceId!)}
                      className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-50"
                    >
                      <BookOpenCheck className="h-3.5 w-3.5" />
                      定位原句回放
                    </button>
                  )}
              </div>
            )}

            <div className="mt-3 flex items-center justify-between gap-1.5 border-t border-slate-200/70 pt-2.5">
              {bubble.feedback ? (
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  已反馈：
                  {bubble.feedback === 'accept'
                    ? '采纳'
                    : bubble.feedback === 'ignore'
                      ? '忽略'
                      : '打断'}
                </span>
              ) : (
                <>
                  <span className="text-[11px] text-slate-500">有帮助吗？</span>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      data-testid="feedback-accept-btn"
                      onClick={() => onFeedback('accept')}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-emerald-700"
                    >
                      <ThumbsUp className="h-3 w-3" />
                      采纳
                    </button>
                    <button
                      type="button"
                      data-testid="feedback-ignore-btn"
                      onClick={() => onFeedback('ignore')}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100"
                    >
                      <ThumbsDown className="h-3 w-3" />
                      忽略
                    </button>
                    <button
                      type="button"
                      data-testid="feedback-interrupt-btn"
                      onClick={() => onFeedback('interrupt')}
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
                    >
                      <XCircle className="h-3 w-3" />
                      打断
                    </button>
                  </div>
                </>
              )}
            </div>
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-3 text-xs text-slate-500">
            <p className="font-medium text-slate-700">悟空安静陪伴学习中</p>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
              {engine.lastDecisionReason}
            </p>
          </div>
        )}
      </div>

      {/* Collapsible Demo & Debug Panel (hidden by default for clean student view) */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-50/80">
        <button
          type="button"
          data-testid="toggle-wukong-debug-btn"
          onClick={() => setIsDebugExpanded((prev) => !prev)}
          className="flex w-full items-center justify-between px-3 py-2 text-left text-[11px] font-semibold text-slate-700 transition hover:bg-slate-100/80"
        >
          <span className="inline-flex items-center gap-1.5">
            <SlidersHorizontal className="h-3.5 w-3.5 text-indigo-600" />
            演示与调试面板
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono text-[10px] text-slate-500">
            <span>{engine.lastDecisionLevel}</span>
            <span>·</span>
            <span>
              {engine.cooldownRemainingSec > 0
                ? `${engine.cooldownRemainingSec}s`
                : '就绪'}
            </span>
            {isDebugExpanded ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </span>
        </button>

        {isDebugExpanded && (
          <div className="space-y-2.5 border-t border-slate-200 bg-white/80 p-2.5 text-[11px]">
            {/* Mode Router (5 + 1 Foreground Modes) */}
            <div>
              <div className="mb-1 flex items-center justify-between text-[10px] text-slate-500">
                <span className="font-semibold text-slate-700">
                  前台交互模式 (Mode Router · 5+1态)
                </span>
                <span
                  className={`rounded px-1.5 py-0.5 font-semibold ${studentStateMeta.badgeClass}`}
                >
                  {studentStateMeta.label}
                </span>
              </div>
              <div className="grid grid-cols-3 gap-1">
                {FOREGROUND_MODE_OPTIONS.map((item) => {
                  const active = engine.foregroundMode === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => onSelectForegroundMode?.(item.id)}
                      className={`rounded-lg border px-1.5 py-1 text-[10px] font-medium transition ${
                        active
                          ? 'border-indigo-500 bg-indigo-50 font-semibold text-indigo-700'
                          : 'border-slate-200 bg-white text-slate-600 hover:border-indigo-200'
                      }`}
                    >
                      {item.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Cooldown & Downgrade Counters */}
            <div className="flex flex-wrap items-center justify-between gap-1 rounded-lg bg-slate-50 px-2.5 py-1.5 text-slate-600">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3 w-3 text-slate-400" />
                冷却：
                <strong className="font-mono text-slate-900">
                  {engine.cooldownRemainingSec > 0
                    ? `${engine.cooldownRemainingSec}s`
                    : '就绪'}
                </strong>
              </span>
              <span>
                连拒/忽：
                <strong
                  className={`font-mono ${
                    engine.isDowngraded ? 'text-rose-600' : 'text-slate-900'
                  }`}
                >
                  {engine.consecutiveIgnores}/2 {engine.isDowngraded ? '(已降频)' : ''}
                </strong>
              </span>
            </div>

            {/* 6 Sensor Simulator Triggers */}
            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                data-testid="demo-trigger-thinking"
                onClick={onSimulateThinking}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 transition hover:border-sky-300 hover:bg-sky-50"
              >
                <Brain className="h-3.5 w-3.5 text-sky-600" />
                专注思考(L0)
              </button>
              <button
                type="button"
                data-testid="demo-trigger-wrong"
                onClick={onSimulateWrongStreak}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 transition hover:border-indigo-300 hover:bg-indigo-50"
              >
                <AlertCircle className="h-3.5 w-3.5 text-indigo-600" />
                学习卡壳(L2/3)
              </button>
              <button
                type="button"
                data-testid="demo-trigger-distracted"
                onClick={onSimulateDistracted}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 transition hover:border-violet-300 hover:bg-violet-50"
              >
                <Eye className="h-3.5 w-3.5 text-violet-600" />
                疑似走神(L1)
              </button>
              <button
                type="button"
                data-testid="demo-trigger-posture"
                onClick={onSimulatePosture}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 transition hover:border-orange-300 hover:bg-orange-50"
              >
                <UserCheck className="h-3.5 w-3.5 text-orange-600" />
                坐姿提醒(L1)
              </button>
              <button
                type="button"
                data-testid="demo-trigger-repeat"
                onClick={onSimulateImitationOrRepeat}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 transition hover:border-amber-300 hover:bg-amber-50"
              >
                <Repeat className="h-3.5 w-3.5 text-amber-600" />
                重听/跟读受阻
              </button>
              <button
                type="button"
                data-testid="demo-reset-cooldown"
                onClick={onResetCooldown}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-600 transition hover:bg-slate-100"
              >
                <RotateCcw className="h-3.5 w-3.5 text-slate-500" />
                重置状态
              </button>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
