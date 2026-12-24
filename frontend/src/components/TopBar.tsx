import {
  BookOpen,
  LayoutGrid,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react';
import type { Lesson, Unit } from '../types/textbook';

export type WorkspaceViewMode = 'dynamic' | 'catalog';

interface TopBarProps {
  activeUnit: Unit | null;
  activeLesson: Lesson | null;
  viewMode: WorkspaceViewMode;
  isDevDrawerOpen: boolean;
  onChangeViewMode: (mode: WorkspaceViewMode) => void;
  onToggleDevDrawer: () => void;
}

export function TopBar({
  activeUnit,
  activeLesson,
  viewMode,
  isDevDrawerOpen,
  onChangeViewMode,
  onToggleDevDrawer,
}: TopBarProps) {
  return (
    <header className="z-30 flex min-h-16 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[#e5e4dd] bg-white/95 px-4 py-2.5 backdrop-blur-md sm:px-6">
      <div className="flex min-w-0 grow basis-[19rem] items-center gap-3">
        <div className="hidden h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#116859] text-white shadow-xs sm:flex">
          <BookOpen className="h-4.5 w-4.5" />
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          <span className="whitespace-nowrap text-[20px] font-bold text-[#116859]">
            悟空伴学 · 英语听说
          </span>
          <span className="hidden text-sm text-[#d6dcd8] sm:inline">|</span>
          <span className="hidden min-w-0 break-words text-xs text-[#627476] sm:inline">
            {activeUnit ? `${activeUnit.code} · ${activeUnit.title}` : 'Unit 1'}
            {activeLesson ? ` · ${activeLesson.title.split('·')[0].trim()}` : ''}
          </span>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 sm:gap-2.5">
        {/* Clean Dual-Path Student Entry */}
        <div className="flex shrink-0 items-center rounded-xl bg-[#f0efe8] p-1">
          <button
            type="button"
            data-testid="view-mode-dynamic-btn"
            onClick={() => onChangeViewMode('dynamic')}
            className={`inline-flex h-9 items-center gap-1.5 rounded-lg px-3.5 text-xs font-semibold transition ${
              viewMode === 'dynamic'
                ? 'bg-white text-[#116859] shadow-2xs'
                : 'text-[#516667] hover:text-[#1b3741]'
            }`}
          >
            <Sparkles className="h-4 w-4" />
            <span>智能伴学</span>
          </button>
          <button
            type="button"
            data-testid="view-mode-catalog-btn"
            onClick={() => onChangeViewMode('catalog')}
            className={`inline-flex h-9 items-center gap-1.5 rounded-lg px-3.5 text-xs font-semibold transition ${
              viewMode === 'catalog'
                ? 'bg-white text-[#116859] shadow-2xs'
                : 'text-[#516667] hover:text-[#1b3741]'
            }`}
          >
            <LayoutGrid className="h-4 w-4" />
            <span>教材目录</span>
          </button>
        </div>

        {/* Single Collapsible Developer / Demo Drawer Entry (default closed) */}
        <button
          type="button"
          onClick={onToggleDevDrawer}
          data-testid="toggle-dev-drawer-btn"
          title="展开/收起开发者与演示控制抽屉"
          className={`inline-flex h-9.5 items-center gap-1.5 rounded-xl px-3.5 text-xs font-medium transition ${
            isDevDrawerOpen
              ? 'bg-[#116859] text-white shadow-xs'
              : 'text-[#516667] hover:bg-[#e1f1e9] hover:text-[#116859]'
          }`}
        >
          <SlidersHorizontal className="h-4 w-4" />
          <span className="hidden sm:inline">开发者/演示</span>
        </button>
      </div>
    </header>
  );
}
