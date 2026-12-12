import { EyeOff, Volume2 } from 'lucide-react';
import type { Ref } from 'react';
import type { SentenceItem, SubtitleMode } from '../types/textbook';
import { formatTimePreciseMs } from '../utils/subtitleParser';

interface SentenceCardProps {
  sentence: SentenceItem;
  isActive: boolean;
  isPlaying: boolean;
  isHighlighted?: boolean;
  subtitleMode: SubtitleMode;
  cardRef?: Ref<HTMLButtonElement>;
  onSelect: (sentenceId: string) => void;
}

export function SentenceCard({
  sentence,
  isActive,
  isPlaying,
  isHighlighted = false,
  subtitleMode,
  cardRef,
  onSelect,
}: SentenceCardProps) {
  const showEnglish = subtitleMode === 'bilingual' || subtitleMode === 'en';
  const showChinese = subtitleMode === 'bilingual' || subtitleMode === 'zh';

  return (
    <button
      ref={cardRef}
      type="button"
      onClick={() => onSelect(sentence.id)}
      data-testid={`sentence-card-${sentence.index}`}
      data-active={isActive ? 'true' : 'false'}
      className={`group relative w-full rounded-2xl px-4 py-3 text-left transition-all duration-150 ${
        isHighlighted
          ? 'anchor-highlight bg-amber-50/80 ring-1 ring-amber-300'
          : isActive
            ? 'bg-indigo-50/80 ring-1 ring-indigo-200'
            : 'bg-slate-50/80 hover:bg-indigo-50/40'
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span
            className={`inline-flex h-7 min-w-7 items-center justify-center rounded-lg px-2 text-xs font-semibold ${
              isActive
                ? 'bg-indigo-600 text-white'
                : 'bg-slate-100 text-slate-600 group-hover:bg-indigo-100 group-hover:text-indigo-700'
            }`}
          >
            {String(sentence.index).padStart(2, '0')}
          </span>

          {sentence.speaker && (
            <span
              className={`rounded-md px-2 py-0.5 text-xs font-medium ${
                isActive
                  ? 'bg-indigo-100 text-indigo-800'
                  : 'bg-slate-100 text-slate-600'
              }`}
            >
              {sentence.speaker}
            </span>
          )}

          {isActive && isPlaying && (
            <span className="inline-flex items-center gap-1 rounded-full bg-indigo-600/10 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
              <Volume2 className="h-3.5 w-3.5 animate-pulse" />
              朗读中
            </span>
          )}
        </div>

        <span className="font-mono text-xs text-slate-400">
          {formatTimePreciseMs(sentence.startMs)} – {formatTimePreciseMs(sentence.endMs)}
        </span>
      </div>

      {subtitleMode === 'hidden' ? (
        <div className="mt-3 flex items-center gap-2 rounded-xl border border-dashed border-slate-200 bg-slate-50/80 px-3.5 py-3 text-sm text-slate-500">
          <EyeOff className="h-4 w-4 shrink-0 text-slate-400" />
          <span>字幕已隐藏 · 点击本句卡片即可盲听点读</span>
        </div>
      ) : (
        <div className="mt-2 space-y-1">
          {showEnglish && (
            <p
              className={`text-sm leading-relaxed font-medium sm:text-[15px] ${
                isActive ? 'text-slate-950' : 'text-slate-800'
              }`}
            >
              {sentence.textEn}
            </p>
          )}

          {showChinese && (
            <p
              className={`text-xs leading-relaxed ${
                isActive ? 'text-indigo-800/85' : 'text-slate-500'
              }`}
            >
              {sentence.textZh}
            </p>
          )}
        </div>
      )}
    </button>
  );
}
