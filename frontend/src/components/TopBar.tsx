import {
  Activity,
  BookOpen,
  Bot,
  Database,
  KeyRound,
  Sparkles,
} from 'lucide-react';
import type { Lesson, RuntimeMode, Unit } from '../types/textbook';

export type WorkspaceViewMode = 'dynamic' | 'kb';

interface TopBarProps {
  activeUnit: Unit | null;
  activeLesson: Lesson | null;
  runtimeMode: RuntimeMode;
  viewMode: WorkspaceViewMode;
  backendOnline: boolean;
  hasApiKey: boolean;
  isTelemetryOpen: boolean;
  eventCount: number;
  onChangeViewMode: (mode: WorkspaceViewMode) => void;
  onOpenApiSettings: () => void;
  onToggleWukongMobile: () => void;
  onToggleTelemetry: () => void;
}

export function TopBar({
  activeUnit,
  activeLesson,
  runtimeMode,
  viewMode,
  backendOnline,
  hasApiKey,
  isTelemetryOpen,
  eventCount,
  onChangeViewMode,
  onOpenApiSettings,
  onToggleWukongMobile,
  onToggleTelemetry,
}: TopBarProps) {
  const modeLabel =
    runtimeMode === 'exam_locked'
      ? '模考锁'
      : runtimeMode === 'classroom'
        ? '课堂态'
        : '自习态';

  return (
    <header className="z-30 flex h-13 shrink-0 items-center justify-between border-b border-slate-200/70 bg-white/90 px-4 backdrop-blur-md sm:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <div className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-xs sm:flex">
          <BookOpen className="h-4 w-4" />
        </div>
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="truncate text-sm font-semibold text-slate-900">
            悟空伴学
          </span>
          <span className="hidden text-xs text-slate-300 sm:inline">|</span>
          <span className="hidden truncate text-xs text-slate-500 sm:inline">
            {activeUnit ? `${activeUnit.code} · ${activeUnit.title}` : 'Unit 1'}
            {activeLesson ? ` · ${activeLesson.title.split('·')[0].trim()}` : ''}
          </span>
          <span
            className={`hidden rounded-full px-2 py-0.5 text-[11px] font-medium md:inline-block ${
              runtimeMode === 'exam_locked'
                ? 'bg-rose-50 text-rose-700'
                : runtimeMode === 'classroom'
                  ? 'bg-amber-50 text-amber-700'
                  : 'bg-indigo-50 text-indigo-700'
            }`}
          >
            {modeLabel}
          </span>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
        <div className="flex items-center rounded-xl bg-slate-100/90 p-0.5">
          <button
            type="button"
            data-testid="view-mode-dynamic-btn"
            onClick={() => onChangeViewMode('dynamic')}
            className={`inline-flex h-7.5 items-center gap-1 rounded-lg px-2.5 text-xs font-semibold transition ${
              viewMode === 'dynamic'
                ? 'bg-white text-indigo-700 shadow-2xs'
                : 'text-slate-500 hover:text-slate-900'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>动态舞台</span>
          </button>
          <button
            type="button"
            data-testid="view-mode-kb-btn"
            onClick={() => onChangeViewMode('kb')}
            title="查看教材知识库结构"
            className={`inline-flex h-7.5 items-center gap-1 rounded-lg px-2.5 text-xs font-medium transition ${
              viewMode === 'kb'
                ? 'bg-white text-indigo-700 shadow-2xs'
                : 'text-slate-500 hover:text-slate-900'
            }`}
          >
            <Database className="h-3.5 w-3.5" />
            <span>知识库</span>
          </button>
        </div>

        <button
          type="button"
          onClick={onToggleWukongMobile}
          data-testid="toggle-wukong-mobile-btn"
          className="inline-flex h-8.5 items-center gap-1 rounded-xl bg-indigo-50 px-2.5 text-xs font-semibold text-indigo-700 lg:hidden"
        >
          <Bot className="h-3.5 w-3.5" />
          <span>悟空</span>
        </button>

        <button
          type="button"
          onClick={onOpenApiSettings}
          data-testid="open-api-settings-btn"
          title={backendOnline ? '后端在线 · 点击配置大模型' : '后端离线 · 点击配置大模型'}
          className="inline-flex h-8.5 items-center gap-1.5 rounded-xl px-2.5 text-xs font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
        >
          <KeyRound className="h-3.5 w-3.5 text-indigo-600" />
          <span className="hidden sm:inline">
            {hasApiKey ? '模型已配置' : '模型配置'}
          </span>
        </button>

        <button
          type="button"
          onClick={onToggleTelemetry}
          data-testid="toggle-telemetry-btn"
          className={`inline-flex h-8.5 items-center gap-1.5 rounded-xl px-2.5 text-xs font-medium transition ${
            isTelemetryOpen
              ? 'bg-indigo-600 text-white shadow-xs'
              : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
          }`}
        >
          <Activity className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">遥测</span>
          <span
            className={`rounded-full px-1.5 py-0.5 text-[10px] leading-none font-semibold ${
              isTelemetryOpen
                ? 'bg-white/20 text-white'
                : 'bg-slate-200/80 text-slate-700'
            }`}
          >
            {eventCount}
          </span>
        </button>
      </div>
    </header>
  );
}
