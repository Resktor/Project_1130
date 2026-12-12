import {
  Activity,
  Brain,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Gauge,
  RotateCcw,
  Trash2,
  UserCheck,
  Users,
  X,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import type { DualLayerMemorySnapshot } from '../agent/memoryStore';
import type { EngineStatus } from '../agent/proactiveEngine';
import { latencyMetrics } from '../telemetry/latencyMetrics';
import {
  telemetryTracker,
  track,
  type TelemetryEvent,
} from '../telemetry/tracker';
import type { LatencyDashboardSnapshot } from '../types/agentUi';

interface TelemetryDrawerProps {
  isOpen: boolean;
  events: readonly TelemetryEvent[];
  memory: DualLayerMemorySnapshot;
  engineStatus: EngineStatus;
  latencySnapshot: LatencyDashboardSnapshot;
  activeSentenceId: string | null;
  onClose: () => void;
  onClearTelemetry: () => void;
  onResetIndividualMemory: () => void;
}

export function TelemetryDrawer({
  isOpen,
  events,
  memory,
  engineStatus,
  latencySnapshot,
  activeSentenceId,
  onClose,
  onClearTelemetry,
  onResetIndividualMemory,
}: TelemetryDrawerProps) {
  const [activeTab, setActiveTab] = useState<'memory' | 'telemetry'>('memory');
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
      className="fixed inset-y-0 right-0 z-40 flex w-[26rem] max-w-[94vw] flex-col border-l border-slate-200 bg-white shadow-2xl"
    >
      {/* Header */}
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-bold text-slate-900">
            轻量双层记忆与遥测抽屉
          </h2>
          <p className="font-mono text-[11px] text-slate-500">
            studentId: {memory.individualNotes.studentId} · session:{' '}
            {telemetryTracker.getSessionId().slice(-8)}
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

      {/* Tab Switcher + Export Actions */}
      <div className="space-y-2 border-b border-slate-100 bg-slate-50 px-4 py-2.5">
        <div className="grid grid-cols-2 gap-1 rounded-xl border border-slate-200 bg-white p-1">
          <button
            type="button"
            data-testid="drawer-tab-memory"
            onClick={() => setActiveTab('memory')}
            className={`inline-flex h-8 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition ${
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
            className={`inline-flex h-8 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition ${
              activeTab === 'telemetry'
                ? 'bg-indigo-600 text-white shadow-2xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            遥测事件 ({events.length})
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-mono text-[11px] text-slate-600">
            当前句：<span className="font-semibold text-indigo-700">{activeSentenceId ?? '-'}</span>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={handleDownload}
              data-testid="export-json-btn"
              className="inline-flex h-8 items-center gap-1 rounded-lg bg-indigo-600 px-2.5 text-xs font-medium text-white hover:bg-indigo-700"
            >
              <Download className="h-3.5 w-3.5" />
              导出 JSON
            </button>

            <button
              type="button"
              onClick={() => void handleCopyJson()}
              data-testid="copy-json-btn"
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-600" />
                  已复制
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  复制
                </>
              )}
            </button>

            {activeTab === 'telemetry' ? (
              <button
                type="button"
                onClick={() => {
                  latencyMetrics.clear();
                  onClearTelemetry();
                }}
                title="清空遥测日志"
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 hover:bg-rose-50 hover:text-rose-600"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            ) : (
              <button
                type="button"
                onClick={onResetIndividualMemory}
                title="重置个体笔记"
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 hover:bg-amber-50 hover:text-amber-700"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Body */}
      <div className="thin-scrollbar flex-1 space-y-3 overflow-y-auto p-3.5">
        {/* Real-time Quantitative Latency Dashboard (p50 / p95 ms) */}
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
              { label: 'Agent 决策耗时', stat: latencySnapshot.agentDecisionMs },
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

        {activeTab === 'memory' ? (
          <>
            {/* Latest memory delta banner */}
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
                语速偏好：{memory.individualNotes.pacePreference} · 最近决策：
                {engineStatus.lastDecisionLevel} ({engineStatus.lastFeedbackOrigin})
              </p>
            </div>

            {/* Layer 1: Individual Notes */}
            <section className="space-y-2 rounded-2xl border border-slate-200 bg-white p-3">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-900">
                  <UserCheck className="h-4 w-4 text-indigo-600" />
                  层 1：个体笔记（私有学习画像）
                </span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                  弱项 {memory.individualNotes.weakPoints.length} · 提示{' '}
                  {memory.individualNotes.hintHistory.length}
                </span>
              </div>

              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold text-slate-600">薄弱点追踪</p>
                {memory.individualNotes.weakPoints.length === 0 ? (
                  <p className="rounded-lg bg-slate-50 px-2.5 py-2 text-[11px] text-slate-400">
                    暂无薄弱点记录（答错或高频重听后自动记入）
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
                            : 'bg-rose-100 text-rose-800'
                        }`}
                      >
                        {wp.status === 'mastered' ? '已攻克' : `待巩固×${wp.missCount}`}
                      </span>
                    </div>
                  ))
                )}
              </div>

              <div className="space-y-1.5 pt-1">
                <p className="text-[11px] font-semibold text-slate-600">主动提示历史</p>
                {memory.individualNotes.hintHistory.length === 0 ? (
                  <p className="rounded-lg bg-slate-50 px-2.5 py-2 text-[11px] text-slate-400">
                    暂无 L1/L2 介入历史
                  </p>
                ) : (
                  memory.individualNotes.hintHistory.map((h) => (
                    <div
                      key={h.id}
                      className="rounded-xl border border-slate-100 bg-slate-50 px-2.5 py-2 text-[11px]"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-bold text-indigo-700">
                          {h.level} · {h.anchor}
                        </span>
                        <span className="rounded bg-white px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                          {h.outcome === 'pending'
                            ? '待反馈'
                            : h.outcome === 'accept'
                              ? '已采纳'
                              : h.outcome === 'ignore'
                                ? '已忽略'
                                : '已打断'}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-600">{h.summary}</p>
                    </div>
                  ))
                )}
              </div>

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

            {/* Layer 2: Shared Classroom Context */}
            <section className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/70 p-3">
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                <Users className="h-4 w-4 text-sky-600" />
                层 2：共享课堂上下文（隔离层）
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
              <p className="text-[10px] text-slate-400">
                已访问板块：{memory.sharedContext.visitedSections.join(' → ')}
              </p>
            </section>
          </>
        ) : reversedEvents.length === 0 ? (
          <div className="py-12 text-center text-xs text-slate-400">
            暂无埋点事件记录
          </div>
        ) : (
          reversedEvents.map((evt) => (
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

              <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[11px] text-slate-600">
                <span>lesson: {evt.lessonId ?? '-'}</span>
                <span>sentence: {evt.sentenceId ?? '-'}</span>
              </div>

              {Object.keys(evt.payload).length > 0 && (
                <pre className="mt-1.5 overflow-x-auto rounded-lg bg-white p-2 font-mono text-[10px] leading-relaxed text-slate-700">
                  {JSON.stringify(evt.payload, null, 2)}
                </pre>
              )}
            </div>
          ))
        )}
      </div>
    </aside>
  );
}
