import {
  BookOpenCheck,
  Camera,
  CheckCircle2,
  Compass,
  Eye,
  EyeOff,
  Hand,
  Layers,
  Lock,
  Radio,
  ShieldCheck,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Volume2,
  VolumeX,
  Wand2,
  XCircle,
} from 'lucide-react';
import type { EngineStatus } from '../agent/proactiveEngine';
import type {
  RobotCapabilitiesState,
  RobotExpression,
  RobotProxyState,
} from '../agent/robotProxy';
import type { InterventionCommand, RuntimeMode } from '../types/textbook';

interface WukongCardProps {
  robot: RobotProxyState;
  engine: EngineStatus;
  onChangeMode: (mode: RuntimeMode) => void;
  onToggleVoice: (enabled: boolean) => void;
  onHeadPat: () => void;
  onFeedback: (fb: 'accept' | 'ignore' | 'interrupt') => void;
  onExecuteCommand: (cmd: InterventionCommand) => void;
  onLocateSentence?: (sentenceId: string) => void;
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
    desc: '强交互伴学 · 支持多部件协同与分级脚手架',
    icon: Sparkles,
  },
  {
    id: 'classroom',
    label: '课堂态',
    desc: '课堂静默不喧哗 · 主动提示收敛为无声微暗示',
    icon: EyeOff,
  },
  {
    id: 'exam_locked',
    label: '模考锁',
    desc: '禁止知识提示 · 取消待执行动作并静默待命',
    icon: Lock,
  },
];

export function WukongDigitalMirrorSvg({
  face,
  gesture,
  expression,
  capabilities,
}: {
  face?: string;
  gesture?: string;
  expression: RobotExpression;
  capabilities: RobotCapabilitiesState;
}) {
  const isHappy = expression === 'happy' || capabilities.eye.state === 'happy';
  const isSilent = expression === 'silent' || capabilities.eye.state === 'silent';
  const isListen = capabilities.eye.state === 'listen';
  const isFocus = capabilities.eye.state === 'focus';
  const isThinking = expression === 'thinking' || expression === 'curious';

  const lookingAtPad = capabilities.head.state === 'look_at_pad';
  const pointingToPad = capabilities.arm.state === 'point_to_pad';
  const invitingSpeak = capabilities.arm.state === 'invite_speak';

  const glowColor = isSilent
    ? '#64748b'
    : isHappy
      ? '#382cdb'
      : isFocus
        ? '#f43f5e'
        : isListen
          ? '#38bdf8'
          : isThinking
            ? '#38bdf8'
            : '#818cf8';

  // Shift head subtly toward left (Pad canvas) when looking at Pad
  const headTransform = lookingAtPad ? 'translate(-6, 0) rotate(-3 88 46)' : '';

  return (
    <svg
      viewBox="0 0 184 96"
      className="h-24 w-44 drop-shadow-[0_4px_12px_rgba(30,41,59,0.2)]"
      aria-label={`悟空数字镜像：${capabilities.head.labelZh} / ${capabilities.arm.labelZh}`}
    >
      {/* Left Arm Indicator (pointing left toward Pad when active) */}
      {pointingToPad && (
        <g>
          <path
            d="M22 54 L6 48"
            stroke="#4f46e5"
            strokeWidth="7"
            strokeLinecap="round"
          />
          <circle cx="5" cy="48" r="4.5" fill="#f43f5e" />
        </g>
      )}

      {/* Right Arm Indicator (raised hand inviting student to speak) */}
      {(gesture === 'both_cheer' || gesture === 'left_invite') && (
        <g className="lesson-left-arm">
          <path d="M23 56 L8 29" stroke="#2b20bc" strokeWidth="7" strokeLinecap="round" />
          <circle cx="8" cy="27" r="5" fill="#382cdb" />
        </g>
      )}
      {invitingSpeak && gesture !== 'left_invite' && (
        <g>
          <path
            d="M162 56 L176 34"
            stroke="#2b20bc"
            strokeWidth="7"
            strokeLinecap="round"
          />
          <circle cx="177" cy="31" r="4.5" fill="#382cdb" />
        </g>
      )}

      <g transform={headTransform}>
        <rect
          x="22"
          y="10"
          width="140"
          height="74"
          rx="28"
          fill="#f8fafc"
          stroke={lookingAtPad ? '#6366f1' : '#cbd5e1'}
          strokeWidth="3"
        />
        <path
          d="M64 12 Q92 2 120 12"
          fill="none"
          stroke="#f59e0b"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <rect x="14" y="32" width="10" height="28" rx="5" fill="#6366f1" />
        <rect x="160" y="32" width="10" height="28" rx="5" fill="#6366f1" />
        <rect x="36" y="22" width="112" height="48" rx="18" fill="#0f172a" />

        {/* On-demand Camera LED Dot */}
        <circle
          cx="92"
          cy="27"
          r="2.6"
          fill={capabilities.camera.active ? '#f59e0b' : '#334155'}
        />

        {face === 'heart' ? (
          <g fill="#ff879d">{[66,118].map(x => <path key={x} transform={`translate(${x},46)`}
            d="M0 13 C-28 -6 -8 -20 0 -8 C8 -20 28 -6 0 13Z"/>)}</g>
        ) : face === 'surprise' ? (
          <g fill="none" stroke="#ffbf65" strokeWidth="5"><circle cx="66" cy="46" r="12"/><circle cx="118" cy="46" r="12"/></g>
        ) : face === 'cool' ? (
          <path fill="#58d9ff" d="M46 37 H138 L131 54 Q113 66 100 49 L96 43 H88 L84 49 Q70 66 53 54Z"/>
        ) : face === 'energized' ? (
          <g fill="#ffd466">{[66,118].map(x => <path key={x} transform={`translate(${x},46)`}
            d="M0 -16 L5 -5 L16 0 L5 5 L0 16 L-5 5 L-16 0 L-5 -5Z"/>)}</g>
        ) : face === 'proofread' || face === 'reader_glasses' ? (
          <g stroke="#78dfff" strokeWidth="3.5" fill="none">
            <rect x="47" y="33" width="36" height="26" rx="9"/><rect x="101" y="33" width="36" height="26" rx="9"/>
            <path d="M83 42 Q92 36 101 42"/><path d={face === 'proofread' ? 'M55 46 H74 M108 46 H128' : 'M66 42 V50 M118 42 V50'} strokeLinecap="round" strokeWidth="5"/>
          </g>
        ) : isSilent ? (
          <>
            <line
              x1="56"
              y1="46"
              x2="78"
              y2="46"
              stroke={glowColor}
              strokeWidth="4"
              strokeLinecap="round"
            />
            <line
              x1="106"
              y1="46"
              x2="128"
              y2="46"
              stroke={glowColor}
              strokeWidth="4"
              strokeLinecap="round"
            />
          </>
        ) : isHappy ? (
          <>
            <path
              d="M56 50 Q67 34 78 50"
              fill="none"
              stroke={glowColor}
              strokeWidth="4.5"
              strokeLinecap="round"
            />
            <path
              d="M106 50 Q117 34 128 50"
              fill="none"
              stroke={glowColor}
              strokeWidth="4.5"
              strokeLinecap="round"
            />
          </>
        ) : isListen ? (
          <g>
            {/* Listening wave icon in eyes */}
            <rect x="54" y="42" width="5" height="10" rx="2.5" fill={glowColor} />
            <rect x="63" y="36" width="5" height="22" rx="2.5" fill={glowColor} />
            <rect x="72" y="40" width="5" height="14" rx="2.5" fill={glowColor} />
            <rect x="107" y="40" width="5" height="14" rx="2.5" fill={glowColor} />
            <rect x="116" y="36" width="5" height="22" rx="2.5" fill={glowColor} />
            <rect x="125" y="42" width="5" height="10" rx="2.5" fill={glowColor} />
          </g>
        ) : isFocus ? (
          <g>
            <circle cx="66" cy="46" r="10" fill="none" stroke={glowColor} strokeWidth="3.5" />
            <circle cx="66" cy="46" r="4" fill={glowColor} />
            <circle cx="118" cy="46" r="10" fill="none" stroke={glowColor} strokeWidth="3.5" />
            <circle cx="118" cy="46" r="4" fill={glowColor} />
          </g>
        ) : (
          <g className="wukong-eye-blink">
            <rect
              x={lookingAtPad ? 52 : 57}
              y={isThinking ? 36 : 35}
              width="20"
              height={isThinking ? 18 : 22}
              rx="9"
              fill={glowColor}
            />
            <rect
              x={lookingAtPad ? 102 : 107}
              y={isThinking ? 33 : 35}
              width="20"
              height={isThinking ? 23 : 22}
              rx="9"
              fill={glowColor}
            />
            <circle cx={lookingAtPad ? 58 : 63} cy="41" r="3" fill="#ffffff" opacity="0.85" />
            <circle cx={lookingAtPad ? 108 : 113} cy="41" r="3" fill="#ffffff" opacity="0.85" />
          </g>
        )}
      </g>
    </svg>
  );
}

export function WukongMirrorWidget({
  robot,
  subtitle = '复用后端 teaching_response 编排 · 零硬件依赖',
}: {
  robot: RobotProxyState;
  subtitle?: string;
}) {
  const caps = robot.capabilities;
  const actionClass =
    robot.action === 'nod'
      ? 'wukong-act-nod'
      : robot.action === 'tilt_head' || robot.action === 'posture_remind'
        ? 'wukong-act-tilt_head'
        : robot.action === 'cheer' || robot.action === 'wave'
          ? 'wukong-act-cheer'
          : '';
  const rows = [
    { key: 'head', title: '头部', icon: Compass, data: caps.head },
    { key: 'arm', title: '手势', icon: Hand, data: caps.arm },
    { key: 'eye', title: '眼屏', icon: Eye, data: caps.eye },
    { key: 'speaker', title: '语音', icon: Volume2, data: caps.speaker },
  ];
  const activeCount = rows.filter((r) => r.data.active).length;

  return (
    <div
      data-testid="writing-wukong-mirror"
      className="mb-4 rounded-2xl border border-slate-200 bg-white p-3.5 text-slate-800 shadow-xs"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <div>
          <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
            <span className="inline-flex h-2 w-2 rounded-full bg-emerald-500" />
            悟空本地数字镜像
          </div>
          <div className="text-[11px] text-slate-500">{subtitle}</div>
        </div>
        {activeCount > 0 && (
          <span className="shrink-0 rounded-md bg-indigo-100 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">
            {activeCount} 部件协同
          </span>
        )}
      </div>

      <div className="flex flex-col items-center rounded-xl bg-gradient-to-b from-slate-50 to-indigo-50/40 p-2.5 ring-1 ring-slate-200/60">
        <div className={actionClass}>
          <WukongDigitalMirrorSvg expression={robot.expression} capabilities={caps} />
        </div>
        <div className="mt-1.5 w-full truncate rounded-md bg-white px-2 py-0.5 text-center text-[11px] font-semibold text-slate-700 shadow-2xs">
          {robot.activePlan?.intentLabelZh || robot.actionLabel}
        </div>
        <div className="mt-2 grid w-full grid-cols-1 gap-1 text-[11px]">
          {rows.map(({ key, title, icon: Icon, data }) => (
            <div
              key={key}
              className={`flex items-center justify-between gap-2 rounded-lg px-2 py-1 transition ${
                data.active
                  ? 'bg-indigo-600 text-white shadow-2xs'
                  : 'bg-white/85 text-slate-600 ring-1 ring-slate-200/60'
              }`}
            >
              <span className="inline-flex shrink-0 items-center gap-1 font-semibold">
                <Icon className={`h-3 w-3 ${data.active ? 'text-amber-300' : 'text-slate-400'}`} />
                {title}
              </span>
              <span className={`truncate text-right font-medium ${data.active ? 'text-indigo-50' : 'text-slate-500'}`}>
                {data.labelZh}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function WukongCard({
  robot,
  engine,
  onChangeMode,
  onToggleVoice,
  onHeadPat,
  onFeedback,
  onExecuteCommand,
  onLocateSentence,
}: WukongCardProps) {
  const activeModeMeta =
    MODE_OPTIONS.find((item) => item.id === robot.mode) ?? MODE_OPTIONS[0];
  const bubble = robot.bubble;
  const caps = robot.capabilities;

  const actionClass =
    robot.action === 'nod'
      ? 'wukong-act-nod'
      : robot.action === 'tilt_head' || robot.action === 'posture_remind'
        ? 'wukong-act-tilt_head'
        : robot.action === 'cheer' || robot.action === 'wave'
          ? 'wukong-act-cheer'
          : '';

  const capabilityRows = [
    { key: 'head', title: '头部朝向', icon: Compass, data: caps.head },
    { key: 'arm', title: '手势状态', icon: Hand, data: caps.arm },
    { key: 'eye', title: '眼屏图标', icon: Eye, data: caps.eye },
    { key: 'speaker', title: '音箱播报', icon: Volume2, data: caps.speaker },
    { key: 'camera', title: '摄像头按需', icon: Camera, data: caps.camera },
  ];

  const activePartCount = capabilityRows.filter((r) => r.data.active).length;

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
            <h2 className="text-sm font-bold text-slate-900">
              {robot.hardwareConnected ? '悟空真机协同' : '悟空数字镜像'}
            </h2>
            <p className="text-[11px] text-slate-500">
              {robot.hardwareConnected
                ? `已连真机 (${robot.hardwareTransport}) · 语音走悟空喇叭`
                : '机器人 + Pad 多部件协同'}
            </p>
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

      {/* 3 Runtime Modes */}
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

      {/* Wukong Mirror Avatar + Atomic Capabilities */}
      <div className="rounded-2xl bg-gradient-to-b from-slate-50 to-indigo-50/40 p-3 ring-1 ring-slate-200/60">
        <div className="flex flex-col items-center">
          <button
            type="button"
            onClick={onHeadPat}
            data-testid="wukong-head-pat-btn"
            title="点击摸头与悟空互动"
            className={`group relative flex flex-col items-center rounded-2xl p-1 transition hover:scale-[1.03] active:scale-95 ${actionClass}`}
          >
            <WukongDigitalMirrorSvg expression={robot.expression} capabilities={caps} />
            <span className="mt-1 inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[10px] font-medium text-amber-800 shadow-2xs transition group-hover:bg-amber-100">
              摸头互动 ({robot.headPatCount})
            </span>
          </button>

          <div className="mt-2 flex w-full items-center justify-between gap-2 text-[11px]">
            <span className="truncate rounded-md bg-white px-2 py-0.5 font-semibold text-slate-700 shadow-2xs">
              {robot.actionLabel}
            </span>
            {activePartCount > 0 ? (
              <span className="shrink-0 rounded-md bg-indigo-100 px-2 py-0.5 font-semibold text-indigo-700">
                {activePartCount} 部件协同中
              </span>
            ) : engine.isTaskBusy ? (
              <span className="shrink-0 rounded-md bg-amber-100 px-2 py-0.5 font-semibold text-amber-800">
                聆听/示范中
              </span>
            ) : null}
          </div>
        </div>

        {/* 5 Atomic Capabilities Live Matrix */}
        <div
          data-testid="robot-capabilities-panel"
          className="mt-2.5 grid grid-cols-1 gap-1.5 text-[11px]"
        >
          {capabilityRows.map(({ key, title, icon: Icon, data }) => (
            <div
              key={key}
              className={`flex items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 transition ${
                data.active
                  ? 'bg-indigo-600 text-white shadow-2xs'
                  : 'bg-white/85 text-slate-600 ring-1 ring-slate-200/60'
              }`}
            >
              <span className="inline-flex shrink-0 items-center gap-1.5 font-semibold">
                <Icon
                  className={`h-3.5 w-3.5 ${
                    data.active ? 'text-amber-300' : 'text-slate-400'
                  }`}
                />
                {title}
              </span>
              <span
                className={`truncate text-right font-medium ${
                  data.active ? 'text-indigo-50' : 'text-slate-500'
                }`}
              >
                {data.labelZh}
              </span>
            </div>
          ))}

          {caps.pad.value && (
            <div className="flex items-center justify-between gap-2 rounded-xl bg-rose-50 px-2.5 py-1.5 text-rose-800 ring-1 ring-rose-200">
              <span className="inline-flex items-center gap-1.5 font-semibold">
                <Layers className="h-3.5 w-3.5 text-rose-600" />
                Pad 同步高亮
              </span>
              <span className="rounded bg-rose-600 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                {caps.pad.value}
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Structured robotPlan Multi-Part Execution Timeline */}
      {robot.activePlan && (
        <div
          data-testid="robot-plan-timeline"
          className="rounded-2xl border border-indigo-100 bg-indigo-50/40 p-3 text-[11px]"
        >
          <div className="mb-2 flex items-center justify-between gap-1.5">
            <span className="inline-flex items-center gap-1 font-bold text-indigo-900">
              <Radio
                className={`h-3.5 w-3.5 ${
                  robot.activePlan.status === 'running'
                    ? 'animate-pulse text-indigo-600'
                    : 'text-emerald-600'
                }`}
              />
              {robot.activePlan.intentLabelZh}
            </span>
            <span className="font-mono text-[10px] text-slate-400">
              {robot.activePlan.status === 'running' ? '演出中' : '已完成'}
            </span>
          </div>

          <div className="space-y-1.5">
            {robot.activePlan.steps.map((step, idx) => {
              const isDone =
                robot.activePlan!.status === 'completed' ||
                idx < robot.activePlan!.currentStepIndex;
              const isCurrent =
                robot.activePlan!.status === 'running' &&
                idx === robot.activePlan!.currentStepIndex;

              return (
                <div
                  key={`${robot.activePlan!.commandId}_${step.stepIndex}`}
                  className={`rounded-xl px-2.5 py-1.5 transition ${
                    isCurrent
                      ? 'bg-white text-indigo-900 shadow-2xs ring-2 ring-indigo-500/30'
                      : isDone
                        ? 'bg-white/70 text-slate-600'
                        : 'bg-white/40 text-slate-400'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-semibold">
                      {idx + 1}. {step.labelZh}
                    </span>
                    <span
                      className={`shrink-0 rounded px-1 py-0.5 font-mono text-[9px] font-bold ${
                        step.mode === 'parallel'
                          ? 'bg-violet-100 text-violet-700'
                          : 'bg-slate-100 text-slate-600'
                      }`}
                    >
                      {step.mode === 'parallel' ? '并行' : '顺序'}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Speech Bubble */}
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
                  {bubble.level}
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
    </aside>
  );
}
