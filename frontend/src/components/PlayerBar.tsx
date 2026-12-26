import {
  Captions,
  ListMusic,
  Pause,
  Play,
  Repeat1,
  SkipBack,
  SkipForward,
} from 'lucide-react';
import { useRef, useState } from 'react';
import {
  PLAYBACK_RATES,
  type PlaybackMode,
  type PlaybackRate,
  type SentenceItem,
  type SubtitleMode,
} from '../types/textbook';
import { formatTimeMs } from '../utils/subtitleParser';

interface PlayerBarProps {
  isPlaying: boolean;
  currentTimeMs: number;
  durationMs: number;
  playbackRate: PlaybackRate;
  playbackMode: PlaybackMode;
  subtitleMode: SubtitleMode;
  sentences: SentenceItem[];
  onTogglePlay: () => void;
  onPrevSentence: () => void;
  onNextSentence: () => void;
  onSeekToMs: (targetMs: number) => void;
  onChangePlaybackRate: (rate: PlaybackRate) => void;
  onChangePlaybackMode: (mode: PlaybackMode) => void;
  onChangeSubtitleMode: (mode: SubtitleMode) => void;
}

const SUBTITLE_OPTIONS: ReadonlyArray<{ value: SubtitleMode; label: string }> = [
  { value: 'bilingual', label: '中英双语' },
  { value: 'en', label: '仅英文' },
  { value: 'zh', label: '仅中文' },
  { value: 'hidden', label: '隐藏字幕' },
];

export function PlayerBar({
  isPlaying,
  currentTimeMs,
  durationMs,
  playbackRate,
  playbackMode,
  subtitleMode,
  sentences,
  onTogglePlay,
  onPrevSentence,
  onNextSentence,
  onSeekToMs,
  onChangePlaybackRate,
  onChangePlaybackMode,
  onChangeSubtitleMode,
}: PlayerBarProps) {
  const trackRef = useRef<HTMLDivElement>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [dragTimeMs, setDragTimeMs] = useState(0);

  const effectiveDuration = Math.max(durationMs, 1);
  const displayedMs = isDragging ? dragTimeMs : currentTimeMs;
  const progressPercent = Math.min(100, Math.max(0, (displayedMs / effectiveDuration) * 100));

  const calcMs = (clientX: number) => {
    const rect = trackRef.current?.getBoundingClientRect();
    if (!rect || rect.width <= 0) return 0;
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    return Math.round(ratio * effectiveDuration);
  };

  return (
    <footer className="pb-safe z-30 shrink-0 border-t border-[#e4e5f1] bg-white/95 px-4 py-3 shadow-[0_-4px_16px_rgba(15,23,42,0.04)] backdrop-blur sm:px-6 sm:py-3.5">
      <div className="mx-auto flex w-full max-w-[1140px] flex-col gap-2.5">
        {/* Progress scrubber */}
        <div className="flex items-center gap-3">
          <span className="w-13 shrink-0 text-right font-mono text-xs text-slate-500">
            {formatTimeMs(displayedMs)}
          </span>

          <div
            ref={trackRef}
            role="slider"
            tabIndex={0}
            aria-label="音频播放进度"
            aria-valuemin={0}
            aria-valuemax={effectiveDuration}
            aria-valuenow={Math.round(displayedMs)}
            data-testid="audio-scrubber"
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              setIsDragging(true);
              setDragTimeMs(calcMs(e.clientX));
            }}
            onPointerMove={(e) => {
              if (isDragging) setDragTimeMs(calcMs(e.clientX));
            }}
            onPointerUp={(e) => {
              const nextMs = calcMs(e.clientX);
              setIsDragging(false);
              onSeekToMs(nextMs);
            }}
            onPointerCancel={() => setIsDragging(false)}
            className="relative flex h-6 flex-1 cursor-pointer touch-none items-center select-none"
          >
            {/* Track, fill, and sentence boundary ticks */}
            <div className="pointer-events-none relative h-2 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                className="h-full rounded-full bg-[#5146cb]"
                style={{ width: `${progressPercent}%` }}
              />
              {sentences.map((sentence) => {
                const leftPct = Math.min(
                  100,
                  Math.max(0, (sentence.startMs / effectiveDuration) * 100),
                );
                return (
                  <span
                    key={sentence.id}
                    className="absolute top-0 bottom-0 w-px bg-white/70"
                    style={{ left: `${leftPct}%` }}
                  />
                );
              })}
            </div>

            {/* Unified thumb driven by the same progressPercent */}
            <span
              className={`pointer-events-none absolute top-1/2 h-4.5 w-4.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-[#5146cb] shadow-sm ${
                isDragging ? 'scale-115' : ''
              }`}
              style={{ left: `${progressPercent}%` }}
            />
          </div>

          <span className="w-13 shrink-0 font-mono text-xs text-slate-500">
            {formatTimeMs(durationMs)}
          </span>
        </div>

        {/* Transport, mode, speed, and subtitle controls */}
        <div className="listening-player-controls flex flex-wrap items-center justify-between gap-2.5">
          {/* Left: Playback mode toggle */}
          <div className="order-2 flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border border-[#e4e5f1] bg-[#f6f6fc] p-1 sm:order-1">
            <button
              type="button"
              data-testid="mode-continuous-btn"
              onClick={() => onChangePlaybackMode('continuous')}
              className={`inline-flex h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-medium transition ${
                playbackMode === 'continuous'
                  ? 'bg-white text-[#5146cb] shadow-2xs'
                  : 'text-[#5b617c] hover:text-[#212541]'
              }`}
            >
              <ListMusic className="h-4 w-4" />
              <span>连续播放</span>
            </button>
            <button
              type="button"
              data-testid="mode-single-loop-btn"
              onClick={() => onChangePlaybackMode('single_loop')}
              className={`inline-flex h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-medium transition ${
                playbackMode === 'single_loop'
                  ? 'bg-white text-amber-700 shadow-2xs'
                  : 'text-[#5b617c] hover:text-[#212541]'
              }`}
            >
              <Repeat1 className="h-4 w-4" />
              <span>单句复读</span>
            </button>
          </div>

          {/* Center: Prev / Play-Pause / Next */}
          <div className="order-1 flex w-full items-center justify-center gap-3 sm:order-2 sm:w-auto">
            <button
              type="button"
              onClick={onPrevSentence}
              aria-label="上一句"
              title="上一句"
              data-testid="prev-sentence-btn"
              className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-[#d9dbeb] bg-white text-[#212541] transition hover:bg-[#eeeeff] active:scale-95"
            >
              <SkipBack className="h-5 w-5" />
            </button>

            <button
              type="button"
              onClick={onTogglePlay}
              aria-label={isPlaying ? '暂停' : '播放'}
              title={isPlaying ? '暂停' : '播放'}
              data-testid="play-pause-btn"
              className="inline-flex h-11 min-w-28 items-center justify-center gap-1.5 rounded-xl bg-[#5146cb] px-5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#4338ad] active:scale-95"
            >
              {isPlaying ? (
                <>
                  <Pause className="h-5 w-5" />
                  <span>暂停</span>
                </>
              ) : (
                <>
                  <Play className="h-5 w-5" />
                  <span>播放</span>
                </>
              )}
            </button>

            <button
              type="button"
              onClick={onNextSentence}
              aria-label="下一句"
              title="下一句"
              data-testid="next-sentence-btn"
              className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-[#d9dbeb] bg-white text-[#212541] transition hover:bg-[#eeeeff] active:scale-95"
            >
              <SkipForward className="h-5 w-5" />
            </button>
          </div>

          {/* Right: Speed & Subtitle selectors */}
          <div className="order-3 flex flex-wrap items-center gap-2 whitespace-nowrap">
            {/* Speed selector */}
            <div
              className="flex items-center gap-0.5 rounded-xl border border-[#e4e5f1] bg-[#f6f6fc] p-1"
              role="group"
              aria-label="倍速切换"
            >
              {PLAYBACK_RATES.map((rate) => {
                const active = playbackRate === rate;
                return (
                  <button
                    key={rate}
                    type="button"
                    data-testid={`speed-btn-${rate}`}
                    onClick={() => onChangePlaybackRate(rate)}
                    className={`h-9 rounded-lg px-2.5 font-mono text-xs font-medium transition ${
                      active
                        ? 'bg-[#5146cb] text-white shadow-2xs'
                        : 'text-[#5b617c] hover:bg-white hover:text-[#212541]'
                    }`}
                  >
                    {rate}x
                  </button>
                );
              })}
            </div>

            {/* Subtitle selector */}
            <div
              className="flex items-center gap-0.5 rounded-xl border border-[#e4e5f1] bg-[#f6f6fc] p-1"
              role="group"
              aria-label="字幕模式切换"
            >
              <Captions className="mx-1.5 hidden h-4 w-4 text-slate-400 md:block" />
              {SUBTITLE_OPTIONS.map((opt) => {
                const active = subtitleMode === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    data-testid={`subtitle-btn-${opt.value}`}
                    onClick={() => onChangeSubtitleMode(opt.value)}
                    className={`h-9 rounded-lg px-2.5 text-xs font-medium transition ${
                      active
                        ? 'bg-white text-[#5146cb] shadow-2xs'
                        : 'text-[#5b617c] hover:text-[#212541]'
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </footer>
  );
}
