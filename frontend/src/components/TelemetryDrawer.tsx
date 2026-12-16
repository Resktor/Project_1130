import {
  Activity,
  AlertCircle,
  Brain,
  Camera,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Download,
  Eye,
  Gauge,
  KeyRound,
  Mic,
  Repeat,
  RotateCcw,
  SlidersHorizontal,
  Trash2,
  UserCheck,
  Users,
  X,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import type { DualLayerMemorySnapshot } from '../agent/memoryStore';
import type { EngineStatus } from '../agent/proactiveEngine';
import type { BackendHealth, LivePerceptionState } from '../api/backendClient';
import { latencyMetrics } from '../telemetry/latencyMetrics';
import {
  telemetryTracker,
  track,
  type TelemetryEvent,
} from '../telemetry/tracker';
import type {
  LatencyDashboardSnapshot,
  SilenceVisualState,
  SpeechDemoScenario,
} from '../types/agentUi';
import type { ForegroundMode, StudentState } from '../types/textbook';

interface TelemetryDrawerProps {
  isOpen: boolean;
  events: readonly TelemetryEvent[];
  memory: DualLayerMemorySnapshot;
  engineStatus: EngineStatus;
  latencySnapshot: LatencyDashboardSnapshot;
  activeSentenceId: string | null;
  backendOnline: boolean;
  backendHealth: BackendHealth | null;
  hasApiKey: boolean;
  livePerception: LivePerceptionState;
  silenceVisualState: SilenceVisualState;
  speechDemoScenario: SpeechDemoScenario;
  onChangeSilenceVisualState: (state: SilenceVisualState) => void;
  onChangeSpeechDemoScenario: (scenario: SpeechDemoScenario) => void;
  onSelectForegroundMode: (mode: ForegroundMode) => void;
  onSimulateThinking: () => void;
  onSimulateWrongStreak: () => void;
  onSimulateDistracted: () => void;
  onSimulatePosture: () => void;
  onSimulateImitationOrRepeat: () => void;
  onResetCooldown: () => void;
  onPassCurrentCard?: () => void;
  onOpenApiSettings: () => void;
  onClose: () => void;
  onClearTelemetry: () => void;
  onResetIndividualMemory: () => void;
}

const SILENCE_VISUAL_OPTIONS: Array<{
  id: SilenceVisualState;
  label: string;
  desc: string;
}> = [
  { id: 'look_at_pad', label: 'look_at_pad · 看 Pad 思考', desc: '继续柔和等待，不打断' },
  { id: 'face_robot', label: 'face_robot · 看向悟空求助', desc: '主动询问是否 0.75x 慢速重示范' },
  { id: 'look_away', label: 'look_away · 视线偏离', desc: '轻提醒拉回注意力并引导重听' },
  { id: 'uncertain', label: 'uncertain · 状态不确定', desc: '保守等待 + 轻量可选帮助' },
];

const SPEECH_SCENARIO_OPTIONS: Array<{
  id: SpeechDemoScenario;
  label: string;
  desc: string;
}> = [
  {
    id: 'guided_omission_loop',
    label: '三遍纠错闭环（默认）',
    desc: '第1遍漏读目标词(82) → 第2遍补读(86) → 第3遍撤提示独立(84)',
  },
  {
    id: 'first_try_pass',
    label: '首遍完整达标',
    desc: '首遍即全词对齐(88)，证明不人为制造错因',
  },
  {
    id: 'unusable_audio',
    label: '音频不可评（静音/拒识）',
    desc: '本次不计分不扣分，提示检查设备并重录',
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

const STUDENT_STATE_LABELS: Record<StudentState, string> = {
  normal: '正常学习',
  thinking: '专注思考(L0)',
  stuck: '学习卡壳',
  distracted: '疑似走神',
  posture_alert: '坐姿偏近',
  declined: '已拒绝帮助',
};

export function TelemetryDrawer({
  isOpen,
  events,
  memory,
  engineStatus,
  latencySnapshot,
  activeSentenceId,
  backendOnline,
  backendHealth,
  hasApiKey,
  livePerception,
  silenceVisualState,
  speechDemoScenario,
  onChangeSilenceVisualState,
  onChangeSpeechDemoScenario,
  onSelectForegroundMode,
  onSimulateThinking,
  onSimulateWrongStreak,
  onSimulateDistracted,
  onSimulatePosture,
  onSimulateImitationOrRepeat,
  onResetCooldown,
  onPassCurrentCard,
  onOpenApiSettings,
  onClose,
  onClearTelemetry,
  onResetIndividualMemory,
}: TelemetryDrawerProps) {
  const [activeTab, setActiveTab] = useState<'demo' | 'memory' | 'telemetry'>('demo');
  const [copied, setCopied] = useState(false);

  const reversedEvents = useMemo(() => [...events].reverse(), [events]);

  if (!isOpen) {
    return null;
  }

  const exportPayload = {
    dualLayerMemory: memory,
    engineStatus,
    latencyMetrics: latencySnapshot,
  };

  const handleDownload = () => {
    track('telemetry_export', { format: 'json_file', eventCount: events.length });
    telemetryTracker.downloadJson(exportPayload);
  };

  const handleCopyJson = async () => {
    track('telemetry_export', { format: 'clipboard', eventCount: events.length });
    const json = telemetryTracker.exportJson(exportPayload);
    try {
      await navigator.clipboard.writeText(json);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <aside
      data-testid="telemetry-drawer"
      className="fixed inset-y-0 right-0 z-40 flex w-[27rem] max-w-[95vw] flex-col border-l border-slate-200 bg-white shadow-2xl"
    >
      {/* Header */}
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-bold text-slate-900">
            开发者 / 演示控制抽屉
          </h2>
          <p className="font-mono text-[11px] text-slate-500">
            {backendOnline ? '后端在线' : '后端离线'} ·{' '}
            {backendHealth?.speechEvaluator?.modeLabel ?? '[本地评测模拟模式]'}
          </p>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label="关闭抽屉"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* 3-Tab Switcher */}
      <div className="border-b border-slate-100 bg-slate-50 px-4 py-2.5">
        <div className="grid grid-cols-3 gap-1 rounded-xl border border-slate-200 bg-white p-1">
          <button
            type="button"
            data-testid="drawer-tab-demo"
            onClick={() => setActiveTab('demo')}
            className={`inline-flex h-8 items-center justify-center gap-1 rounded-lg text-xs font-semibold transition ${
              activeTab === 'demo'
                ? 'bg-indigo-600 text-white shadow-2xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            演示模拟
          </button>
          <button
            type="button"
            data-testid="drawer-tab-memory"
            onClick={() => setActiveTab('memory')}
            className={`inline-flex h-8 items-center justify-center gap-1 rounded-lg text-xs font-semibold transition ${
              activeTab === 'memory'
                ? 'bg-indigo-600 text-white shadow-2xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Brain className="h-3.5 w-3.5" />
            双层记忆
          </button>
          <button
            type="button"
            data-testid="drawer-tab-telemetry"
            onClick={() => setActiveTab('telemetry')}
            className={`inline-flex h-8 items-center justify-center gap-1 rounded-lg text-xs font-semibold transition ${
              activeTab === 'telemetry'
                ? 'bg-indigo-600 text-white shadow-2xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            遥测 ({events.length})
          </button>
        </div>
      </div>

      {/* Body */}
      <div className="thin-scrollbar flex-1 space-y-3 overflow-y-auto p-3.5 text-xs">
        {activeTab === 'demo' && (
          <>
            {/* Adapter & Model Status */}
            <section className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/90 p-3">
              <div className="flex items-center justify-between">
                <span className="font-bold text-slate-900">本地适配器与模型状态</span>
                <button
                  type="button"
                  data-testid="open-api-settings-btn"
                  onClick={onOpenApiSettings}
                  className="inline-flex h-7 items-center gap-1 rounded-lg border border-indigo-200 bg-white px-2.5 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-50"
                >
                  <KeyRound className="h-3 w-3" />
                  {hasApiKey ? '模型已配置' : '配置 LLM'}
                </button>
              </div>
              <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                <div className="rounded-xl bg-white px-2.5 py-2 ring-1 ring-slate-200/70">
                  <p className="text-[10px] text-slate-400">语音评测适配器</p>
                  <p className="mt-0.5 font-semibold text-indigo-700">
                    {backendHealth?.speechEvaluator?.modeLabel ?? '[本地评测模拟模式]'}
                  </p>
                </div>
                <div className="rounded-xl bg-white px-2.5 py-2 ring-1 ring-slate-200/70">
                  <p className="text-[10px] text-slate-400">硬件网关适配器</p>
                  <p className="mt-0.5 font-semibold text-slate-700">
                    {backendHealth?.robotGateway?.adapter ?? 'virtual_digital_mirror'}
                  </p>
                </div>
              </div>
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span>
                  感知流：{livePerception.connected ? 'SSE 在线' : '待连接'} · 视线：
                  {livePerception.gazeState}
                </span>
                <span className="font-mono">
                  {engineStatus.lastDecisionLevel} ·{' '}
                  {engineStatus.cooldownRemainingSec > 0
                    ? `冷却 ${engineStatus.cooldownRemainingSec}s`
                    : '就绪'}
                </span>
              </div>
            </section>

            {/* 5s Silence On-demand Visual State Simulator */}
            <section className="space-y-2 rounded-2xl border border-indigo-200 bg-indigo-50/40 p-3">
              <div className="flex items-center gap-1.5 font-bold text-indigo-950">
                <Camera className="h-3.5 w-3.5 text-indigo-600" />
                5 秒沉默卡壳 · 按需视觉状态模拟
              </div>
              <p className="text-[11px] text-slate-600">
                跟读交棒后 5 秒未检测到人声时，检查麦克风后将按下方状态触发分支：
              </p>
              <div className="space-y-1.5">
                {SILENCE_VISUAL_OPTIONS.map((opt) => {
                  const active = silenceVisualState === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      data-testid={`silence-visual-${opt.id}`}
                      onClick={() => onChangeSilenceVisualState(opt.id)}
                      className={`flex w-full flex-col rounded-xl border px-3 py-2 text-left transition ${
                        active
                          ? 'border-indigo-500 bg-white ring-2 ring-indigo-500/15'
                          : 'border-slate-200 bg-white/75 hover:border-indigo-300'
                      }`}
                    >
                      <span className="font-semibold text-slate-900">{opt.label}</span>
                      <span className="text-[10px] text-slate-500">{opt.desc}</span>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Speech Evaluator Demo Scenario */}
            <section className="space-y-2 rounded-2xl border border-emerald-200 bg-emerald-50/40 p-3">
              <div className="flex items-center gap-1.5 font-bold text-emerald-950">
                <Mic className="h-3.5 w-3.5 text-emerald-600" />
                本地语音评测模式剧本（后端返回）
              </div>
              <div className="space-y-1.5">
                {SPEECH_SCENARIO_OPTIONS.map((opt) => {
                  const active = speechDemoScenario === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      data-testid={`speech-scenario-${opt.id}`}
                      onClick={() => onChangeSpeechDemoScenario(opt.id)}
                      className={`flex w-full flex-col rounded-xl border px-3 py-2 text-left transition ${
                        active
                          ? 'border-emerald-500 bg-white ring-2 ring-emerald-500/15'
                          : 'border-slate-200 bg-white/75 hover:border-emerald-300'
                      }`}
                    >
                      <span className="font-semibold text-slate-900">{opt.label}</span>
                      <span className="text-[10px] text-slate-500">{opt.desc}</span>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Sensor Simulator & Mode Router */}
            <section className="space-y-2.5 rounded-2xl border border-slate-200 bg-white p-3">
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-bold text-slate-800">传感器模拟 & 前台状态机</span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                  {STUDENT_STATE_LABELS[engineStatus.studentState]}
                </span>
              </div>

              <div className="grid grid-cols-3 gap-1">
                {FOREGROUND_MODE_OPTIONS.map((item) => {
                  const active = engineStatus.foregroundMode === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => onSelectForegroundMode(item.id)}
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

              <div className="flex items-center justify-between rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3 w-3 text-slate-400" />
                  冷却：
                  <strong className="font-mono text-slate-900">
                    {engineStatus.cooldownRemainingSec > 0
                      ? `${engineStatus.cooldownRemainingSec}s`
                      : '就绪'}
                  </strong>
                </span>
                <span>
                  连拒/忽：
                  <strong
                    className={`font-mono ${
                      engineStatus.isDowngraded ? 'text-rose-600' : 'text-slate-900'
                    }`}
                  >
                    {engineStatus.consecutiveIgnores}/2{' '}
                    {engineStatus.isDowngraded ? '(已降频)' : ''}
                  </strong>
                </span>
              </div>

              <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                <button
                  type="button"
                  data-testid="demo-trigger-thinking"
                  onClick={onSimulateThinking}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 hover:border-sky-300 hover:bg-sky-50"
                >
                  <Brain className="h-3.5 w-3.5 text-sky-600" />
                  专注思考(L0)
                </button>
                <button
                  type="button"
                  data-testid="demo-trigger-wrong"
                  onClick={onSimulateWrongStreak}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 hover:border-indigo-300 hover:bg-indigo-50"
                >
                  <AlertCircle className="h-3.5 w-3.5 text-indigo-600" />
                  学习卡壳(L2/3)
                </button>
                <button
                  type="button"
                  data-testid="demo-trigger-distracted"
                  onClick={onSimulateDistracted}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 hover:border-violet-300 hover:bg-violet-50"
                >
                  <Eye className="h-3.5 w-3.5 text-violet-600" />
                  疑似走神(L1)
                </button>
                <button
                  type="button"
                  data-testid="demo-trigger-posture"
                  onClick={onSimulatePosture}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 hover:border-orange-300 hover:bg-orange-50"
                >
                  <UserCheck className="h-3.5 w-3.5 text-orange-600" />
                  坐姿提醒(L1)
                </button>
                <button
                  type="button"
                  data-testid="demo-trigger-repeat"
                  onClick={onSimulateImitationOrRepeat}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-700 hover:border-amber-300 hover:bg-amber-50"
                >
                  <Repeat className="h-3.5 w-3.5 text-amber-600" />
                  重听/跟读受阻
                </button>
                <button
                  type="button"
                  data-testid="demo-reset-cooldown"
                  onClick={onResetCooldown}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-medium text-slate-600 hover:bg-slate-100"
                >
                  <RotateCcw className="h-3.5 w-3.5 text-slate-500" />
                  重置冷却
                </button>
              </div>

              {onPassCurrentCard && (
                <button
                  type="button"
                  data-testid="demo-pass-current-card"
                  onClick={onPassCurrentCard}
                  className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50/70 px-2.5 py-1.5 text-[11px] font-medium text-emerald-700 hover:bg-emerald-100"
                >
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                  快速通过本卡
                </button>
              )}
            </section>
          </>
        )}

        {activeTab === 'memory' && (
          <>
            <div className="flex items-center justify-between">
              <span className="font-mono text-[11px] text-slate-500">
                studentId: {memory.individualNotes.studentId}
              </span>
              <button
                type="button"
                onClick={onResetIndividualMemory}
                className="inline-flex h-7 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 text-[11px] text-slate-600 hover:bg-amber-50 hover:text-amber-700"
              >
                <RotateCcw className="h-3 w-3" />
                重置个体记忆
              </button>
            </div>

            <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-1 font-semibold text-indigo-900">
                <span>最新个体笔记变更</span>
                <span className="rounded bg-white/80 px-1.5 py-0.5 font-mono text-[10px] text-indigo-700">
                  {engineStatus.foregroundMode} · {engineStatus.studentState}
                </span>
              </div>
              <p className="mt-1 text-indigo-800">
                {memory.individualNotes.lastUpdateSummary}
              </p>
              <p className="mt-1 font-mono text-[10px] text-indigo-600">
                语速偏好：{memory.individualNotes.pacePreference}
              </p>
            </div>

            <section className="space-y-2 rounded-2xl border border-slate-200 bg-white p-3">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-900">
                  <UserCheck className="h-4 w-4 text-indigo-600" />
                  层 1：个体笔记（薄弱点 & 独立掌握）
                </span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                  弱项 {memory.individualNotes.weakPoints.length}
                </span>
              </div>

              {memory.individualNotes.weakPoints.length === 0 ? (
                <p className="rounded-lg bg-slate-50 px-2.5 py-2 text-[11px] text-slate-400">
                  暂无薄弱点记录（答错或跟读漏词后自动记入 SQLite）
                </p>
              ) : (
                memory.individualNotes.weakPoints.map((wp) => (
                  <div
                    key={wp.id}
                    className="flex items-start justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 px-2.5 py-2 text-[11px]"
                  >
                    <div>
                      <p className="font-semibold text-slate-800">{wp.label}</p>
                      <p className="text-slate-500">
                        {wp.reason} · 锚点 {wp.anchor}
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                        wp.status === 'mastered'
                          ? 'bg-emerald-100 text-emerald-800'
                          : wp.status === 'improving'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-rose-100 text-rose-800'
                      }`}
                    >
                      {wp.status === 'mastered'
                        ? '已攻克'
                        : wp.status === 'improving'
                          ? '巩固中'
                          : `待巩固×${wp.missCount}`}
                    </span>
                  </div>
                ))
              )}

              {memory.individualNotes.independentWins.length > 0 && (
                <div className="space-y-1 pt-1">
                  <p className="text-[11px] font-semibold text-slate-600">独立掌握项</p>
                  <div className="flex flex-wrap gap-1">
                    {memory.individualNotes.independentWins.map((win) => (
                      <span
                        key={win}
                        className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700"
                      >
                        <CheckCircle2 className="h-3 w-3" />
                        {win}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </section>

            <section className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/70 p-3">
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                <Users className="h-4 w-4 text-sky-600" />
                层 2：共享课堂上下文
              </div>
              <p className="text-[11px] font-medium text-slate-700">
                {memory.sharedContext.unitTitle}
              </p>
              <ul className="space-y-1 text-[11px] text-slate-600">
                {memory.sharedContext.taughtConcepts.map((c) => (
                  <li key={c} className="rounded-lg bg-white px-2.5 py-1.5">
                    • {c}
                  </li>
                ))}
              </ul>
            </section>
          </>
        )}

        {activeTab === 'telemetry' && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-mono text-[11px] text-slate-600">
                当前句：<span className="font-semibold text-indigo-700">{activeSentenceId ?? '-'}</span>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={handleDownload}
                  data-testid="export-json-btn"
                  className="inline-flex h-7.5 items-center gap-1 rounded-lg bg-indigo-600 px-2.5 text-[11px] font-medium text-white hover:bg-indigo-700"
                >
                  <Download className="h-3 w-3" />
                  导出
                </button>
                <button
                  type="button"
                  onClick={() => void handleCopyJson()}
                  data-testid="copy-json-btn"
                  className="inline-flex h-7.5 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                >
                  {copied ? (
                    <>
                      <Check className="h-3 w-3 text-emerald-600" />
                      已复制
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3" />
                      复制
                    </>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    latencyMetrics.clear();
                    onClearTelemetry();
                  }}
                  title="清空遥测日志"
                  className="inline-flex h-7.5 w-7.5 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            <section
              data-testid="latency-metrics-panel"
              className="rounded-2xl border border-slate-200 bg-slate-50/90 p-3 text-[11px]"
            >
              <div className="mb-2 flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 font-bold text-slate-900">
                  <Gauge className="h-3.5 w-3.5 text-indigo-600" />
                  实时耗时量化监控 (ms)
                </span>
                <span className="font-mono text-[10px] text-slate-500">p50 / p95</span>
              </div>
              <div className="grid grid-cols-2 gap-1.5 font-mono">
                {[
                  { label: '端侧规则耗时', stat: latencySnapshot.edgeRuleMs },
                  { label: '语音识别耗时 (ASR)', stat: latencySnapshot.perceptionAsrMs },
                  { label: 'Agent/评测耗时', stat: latencySnapshot.agentDecisionMs },
                  { label: 'LLM 生成耗时', stat: latencySnapshot.llmGenerateMs },
                  { label: '端到端卡片耗时', stat: latencySnapshot.endToEndStepMs },
                ].map((row) => (
                  <div
                    key={row.label}
                    className="rounded-xl border border-slate-200/80 bg-white px-2.5 py-1.5"
                  >
                    <div className="flex items-center justify-between text-[10px] text-slate-500">
                      <span>{row.label}</span>
                      <span>n={row.stat.count}</span>
                    </div>
                    <div className="mt-0.5 text-xs font-bold text-indigo-700">
                      {row.stat.latest} ms
                    </div>
                    <div className="text-[10px] text-slate-500">
                      p50 {row.stat.p50} · p95 {row.stat.p95}
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {reversedEvents.length === 0 ? (
              <div className="py-10 text-center text-xs text-slate-400">暂无埋点事件记录</div>
            ) : (
              reversedEvents.slice(0, 80).map((evt) => (
                <div
                  key={evt.eventId}
                  className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded bg-indigo-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-indigo-800">
                      {evt.eventName}
                    </span>
                    <span className="font-mono text-[10px] text-slate-400">
                      {evt.timestampMs}
                    </span>
                  </div>
                  {Object.keys(evt.payload).length > 0 && (
                    <pre className="mt-1.5 overflow-x-auto rounded-lg bg-white p-2 font-mono text-[10px] leading-relaxed text-slate-700">
                      {JSON.stringify(evt.payload, null, 2)}
                    </pre>
                  )}
                </div>
              ))
            )}
          </>
        )}
      </div>
    </aside>
  );
}
