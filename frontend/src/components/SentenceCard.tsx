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
      className={`group relative w-full rounded-2xl px-5 py-4 text-left transition-all duration-150 ${
        isHighlighted
          ? 'anchor-highlight bg-amber-50/80 ring-1 ring-amber-300'
          : isActive
            ? 'bg-[#eeeeff]/80 ring-1 ring-[#5146cb]/35'
            : 'bg-[#f8f7f3] hover:bg-[#eeeeff]/45'
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span
            className={`inline-flex h-8 min-w-8 items-center justify-center rounded-lg px-2.5 text-xs font-semibold ${
              isActive
                ? 'bg-[#5146cb] text-white'
                : 'bg-white text-[#5b617c] ring-1 ring-[#e4e5f1] group-hover:bg-[#eeeeff] group-hover:text-[#5146cb]'
            }`}
          >
            {String(sentence.index).padStart(2, '0')}
          </span>

          {sentence.speaker && (
            <span
              className={`rounded-md px-2.5 py-0.5 text-xs font-medium ${
                isActive
                  ? 'bg-[#5146cb]/15 text-[#5146cb]'
                  : 'bg-white text-[#5b617c] ring-1 ring-[#e4e5f1]'
              }`}
            >
              {sentence.speaker}
            </span>
          )}

          {isActive && isPlaying && (
            <span className="inline-flex items-center gap-1 rounded-full bg-[#5146cb]/12 px-2.5 py-0.5 text-xs font-medium text-[#5146cb]">
              <Volume2 className="h-4 w-4 animate-pulse" />
              朗读中
            </span>
          )}
        </div>

        <span className="font-mono text-xs text-slate-400">
          {formatTimePreciseMs(sentence.startMs)} – {formatTimePreciseMs(sentence.endMs)}
        </span>
      </div>

      {subtitleMode === 'hidden' ? (
        <div className="mt-3 flex items-center gap-2 rounded-xl border border-dashed border-slate-200 bg-white/80 px-4 py-3.5 text-sm text-slate-500">
          <EyeOff className="h-4.5 w-4.5 shrink-0 text-slate-400" />
          <span>字幕已隐藏 · 点击本句卡片即可盲听点读</span>
        </div>
      ) : (
        <div className="mt-3 space-y-1.5">
          {showEnglish && (
            <p
              className={`text-[19px] leading-relaxed font-medium ${
                isActive ? 'text-[#102830]' : 'text-[#212541]'
              }`}
            >
              {sentence.textEn}
            </p>
          )}

          {showChinese && (
            <p
              className={`text-[15px] leading-relaxed ${
                isActive ? 'text-[#5146cb]' : 'text-[#626981]'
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
