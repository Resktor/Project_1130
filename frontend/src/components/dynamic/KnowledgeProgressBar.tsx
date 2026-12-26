import { CheckCircle2, RotateCcw, Wand2 } from 'lucide-react';
import type { KnowledgeProgressItem } from '../../types/agentUi';

const SHORT_KP_LABELS: Record<string, string> = {
  kp_time_place: '时间地点',
  kp_club_vocab: '核心词汇',
  kp_chunks_invite: '邀约词块',
  kp_content_stress: '实词重读',
  kp_listening_detail: '精听细节',
  kp_speaking_transfer: '口语迁移',
};

interface KnowledgeProgressBarProps {
  items: KnowledgeProgressItem[];
  activeKpIds: string[];
  backendOnline: boolean;
  engineSource?: 'llm' | 'smart_mock';
  isLoadingStep: boolean;
  onSelectKp?: (kpId: string) => void;
  writing?: boolean;
  onManualNext?: () => void;
  onRestart?: () => void;
}

export function KnowledgeProgressBar({
  writing,
  items,
  activeKpIds,
  backendOnline,
  engineSource,
  isLoadingStep,
  onSelectKp,
  onManualNext,
  onRestart,
}: KnowledgeProgressBarProps) {
  const masteredCount = items.filter((i) => i.status === 'mastered').length;
  const avgMastery =
    items.length > 0
      ? Math.round(
          (items.reduce((acc, item) => acc + item.mastery, 0) / items.length) * 100,
        )
      : 0;

  return (
    <section data-testid="knowledge-progress-bar" className="space-y-2.5">
      {/* Compact frameless top status & actions row */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-0.5">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-2">
          <div className="flex shrink-0 items-center gap-2 whitespace-nowrap text-xs">
            <span
              className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                backendOnline ? 'bg-emerald-500' : 'bg-rose-400'
              }`}
              title={backendOnline ? 'KB + Agent 后端在线' : '后端离线'}
            />
            <span className="font-semibold text-slate-800">{writing ? '写作检查' : 'Unit 1 掌握度'}</span>
            <span className={`font-mono text-slate-500 ${writing ? 'text-[11px]' : 'text-xs'}`}>
              {masteredCount}/{items.length || 6} {!writing && <>· {avgMastery}%</>}
            </span>
          </div>

          <div className="hidden h-2 w-36 min-w-12 shrink overflow-hidden rounded-full bg-slate-200/80 sm:block md:w-48">
            <div
              className="h-full rounded-full bg-gradient-to-r from-[#5146cb] to-emerald-500 transition-all duration-300"
              style={{ width: `${Math.max(4, avgMastery)}%` }}
            />
          </div>

          {engineSource && (
            <span className={`hidden text-slate-400 md:inline ${writing ? 'text-[11px]' : 'text-xs'}`}>
              {engineSource === 'llm' ? 'DeepSeek 编排' : '智能策略 (Mock)'}
            </span>
          )}
        </div>

        {!writing && <div className="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onManualNext}
            disabled={isLoadingStep}
            className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-white px-3.5 text-xs font-medium text-[#5146cb] shadow-[0_1px_2px_rgba(15,23,42,0.05)] ring-1 ring-slate-200/70 transition hover:bg-[#eeeeff]/60 disabled:opacity-50"
          >
            <Wand2 className="h-3.5 w-3.5" />
            换下一卡
          </button>
          <button
            type="button"
            onClick={onRestart}
            disabled={isLoadingStep}
            title="重置当前学生画像并从头体验"
            className="inline-flex h-9 items-center gap-1.5 rounded-xl px-3 text-xs text-slate-500 transition hover:bg-white hover:text-slate-800 disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            重置
          </button>
        </div>}
      </div>

      {/* Single-row 6-node strip */}
      {items.length > 0 && (
        <div className={writing ? "grid grid-cols-2 gap-2" : "grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6"}>
          {items.map((item) => {
            const isActive = activeKpIds.includes(item.kpId);
            const pct = Math.round(item.mastery * 100);
            const label = SHORT_KP_LABELS[item.kpId] ?? item.titleZh;

            let tone = 'bg-white/80 text-slate-700 hover:bg-white';
            if (isActive) {
              tone = 'bg-[#5146cb] text-white shadow-xs';
            } else if (item.status === 'mastered') {
              tone = 'bg-emerald-50/90 text-emerald-800 hover:bg-emerald-50';
            } else if (item.status === 'needs_work') {
              tone = 'bg-rose-50/90 text-rose-700 hover:bg-rose-50';
            } else if (item.status === 'improving') {
              tone = 'bg-amber-50/90 text-amber-800 hover:bg-amber-50';
            }

            return (
              <button
                key={item.kpId}
                type="button"
                onClick={() => onSelectKp?.(item.kpId)}
                disabled={!onSelectKp} title={writing ? `已检查 ${item.attempts} 次` : `${item.titleZh}（${pct}%）`}
                className={`flex items-center justify-between gap-1.5 rounded-xl font-medium transition ${
                  writing ? 'h-8 px-2.5 text-[11px]' : 'h-10 px-3 text-xs'
                } ${tone}`}
              >
                <span className="flex min-w-0 items-center gap-1">
                  {item.status === 'mastered' && !isActive && (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                  )}
                  <span className={writing ? "whitespace-nowrap shrink-0" : "truncate"}>{label}</span>
                </span>
                <span
                  className={`whitespace-nowrap shrink-0 font-mono ${
                    writing ? 'text-[10px]' : 'text-xs'
                  } ${
                    isActive ? 'text-emerald-100' : 'opacity-70'
                  }`}
                >
                  {writing ? (item.status === "mastered" ? "通过" : item.status==="improving" ? "带读" : item.attempts ? "待改" : "未查") : pct+"%"}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
