import { ArrowRight, CheckCircle2, Mic, Play, Square, Volume2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { track } from '../../../telemetry/tracker';
import type { ShadowingWidgetProps } from '../../../types/agentUi';
import type { PlaybackRate, SubtitleMode } from '../../../types/textbook';
import {
  estimateSpeechDurationMs,
  speakEnglish,
  stopSpeech,
} from '../../../utils/speechPlayer';

interface ShadowingAtomicCardProps {
  propsData: ShadowingWidgetProps;
  playbackRate: PlaybackRate;
  subtitleMode: SubtitleMode;
  onBusyChange?: (busy: boolean) => void;
  onComplete: (score: number) => void;
  onSkip: () => void;
  onLowScore: (chunkId: string, label: string) => void;
}

type ShadowPhase = 'idle' | 'listening_model' | 'pause_500ms' | 'user_shadowing' | 'completed';

function renderHighlightedSentence(text: string, stressedWords: string[]) {
  const stressSet = new Set(stressedWords.map((w) => w.toLowerCase()));
  return text.split(/(\s+)/).map((part, idx) => {
    const clean = part.replace(/[^a-zA-Z0-9]/g, '').toLowerCase();
    if (clean && stressSet.has(clean)) {
      return (
        <span
          key={idx}
          className="rounded bg-amber-100/90 px-1 font-bold text-amber-900 underline decoration-amber-400 decoration-2 underline-offset-2"
        >
          {part}
        </span>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export function ShadowingAtomicCard({
  propsData,
  playbackRate,
  subtitleMode,
  onBusyChange,
  onComplete,
  onSkip,
  onLowScore,
}: ShadowingAtomicCardProps) {
  const { chunk, stepDownTip, recommendedRate } = propsData;
  const effectiveRate = (recommendedRate || playbackRate) as PlaybackRate;
  const [phase, setPhase] = useState<ShadowPhase>('idle');
  const [round, setRound] = useState(0);
  const [countdownMs, setCountdownMs] = useState(500);
  const [waveBars, setWaveBars] = useState<number[]>([24, 42, 30, 50, 28, 36, 22, 44]);
  const [score, setScore] = useState<number | null>(null);

  const cancelledRef = useRef(false);
  const timersRef = useRef<number[]>([]);
  const onBusyChangeRef = useRef(onBusyChange);
  onBusyChangeRef.current = onBusyChange;

  const clearTimers = () => {
    for (const t of timersRef.current) {
      window.clearTimeout(t);
      window.clearInterval(t);
    }
    timersRef.current = [];
  };

  useEffect(() => {
    onBusyChangeRef.current?.(
      phase === 'listening_model' || phase === 'pause_500ms' || phase === 'user_shadowing',
    );
  }, [phase]);

  useEffect(() => {
    return () => {
      cancelledRef.current = true;
      clearTimers();
      stopSpeech();
      onBusyChangeRef.current?.(false);
    };
  }, []);

  useEffect(() => {
    if (phase !== 'user_shadowing') return;
    const id = window.setInterval(() => {
      setWaveBars(Array.from({ length: 12 }, () => Math.round(20 + Math.random() * 75)));
    }, 120);
    return () => window.clearInterval(id);
  }, [phase]);

  const stopShadowing = () => {
    cancelledRef.current = true;
    clearTimers();
    stopSpeech();
    setPhase('idle');
    setRound(0);
    setCountdownMs(500);
  };

  const runRound = (targetRound: number) => {
    if (cancelledRef.current) return;
    if (targetRound > 3) {
      setPhase('completed');
      const finalScore = Math.round(87 + Math.random() * 9);
      setScore(finalScore);
      track('shadowing_complete', {
        chunkId: chunk.id,
        rounds: 3,
        pauseMs: 500,
        overall: finalScore,
      });
      return;
    }

    setRound(targetRound);
    setPhase('listening_model');
    speakEnglish(chunk.exampleEn, effectiveRate, () => {
      if (cancelledRef.current) return;
      setPhase('pause_500ms');
      setCountdownMs(500);
      const started = Date.now();
      const cdTimer = window.setInterval(() => {
        setCountdownMs(Math.max(0, 500 - (Date.now() - started)));
      }, 50);
      timersRef.current.push(cdTimer);

      const pauseTimer = window.setTimeout(() => {
        window.clearInterval(cdTimer);
        if (cancelledRef.current) return;
        setPhase('user_shadowing');
        const speakMs = Math.min(
          3400,
          Math.max(1700, estimateSpeechDurationMs(chunk.exampleEn, effectiveRate)),
        );
        const nextTimer = window.setTimeout(() => runRound(targetRound + 1), speakMs);
        timersRef.current.push(nextTimer);
      }, 500);
      timersRef.current.push(pauseTimer);
    });
  };

  const handleStart = () => {
    stopShadowing();
    cancelledRef.current = false;
    setScore(null);
    track('shadowing_start', {
      chunkId: chunk.id,
      playbackRate: effectiveRate,
      pauseMs: 500,
      rounds: 3,
    });
    runRound(1);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{propsData.subtitleZh}</p>
        </div>
        <span className="rounded-lg bg-slate-100 px-2.5 py-1 font-mono text-[11px] font-medium text-slate-600">
          语速 {effectiveRate}x
        </span>
      </div>

      <div className="rounded-2xl bg-gradient-to-br from-indigo-50/60 via-slate-50/70 to-sky-50/60 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-semibold text-indigo-700">{chunk.chunkEn}</p>
            <p className="mt-1 text-base font-bold text-slate-900">
              {renderHighlightedSentence(chunk.exampleEn, chunk.stressedWords)}
            </p>
            {subtitleMode !== 'en' && subtitleMode !== 'hidden' && (
              <p className="mt-0.5 text-xs text-slate-500">{chunk.exampleZh}</p>
            )}
          </div>
          <button
            type="button"
            onClick={() => speakEnglish(chunk.exampleEn, effectiveRate)}
            className="inline-flex h-9 items-center gap-1 rounded-xl border border-indigo-200 bg-white px-3 text-xs font-semibold text-indigo-700 hover:bg-indigo-50"
          >
            <Volume2 className="h-4 w-4" />
            示范朗读
          </button>
        </div>

        {stepDownTip && (
          <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            <p className="font-semibold">🎯 降难拆分策略（0.5x）：{stepDownTip}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {chunk.stressedWords.map((word) => (
                <button
                  key={word}
                  type="button"
                  onClick={() => speakEnglish(word, 0.5)}
                  className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-white px-2.5 py-1 text-xs font-bold text-amber-900 hover:bg-amber-100"
                >
                  <Volume2 className="h-3 w-3" />
                  {word} (0.5x)
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="mt-4 grid grid-cols-3 gap-2">
          {[1, 2, 3].map((r) => {
            const done = phase === 'completed' || round > r;
            const active = phase !== 'idle' && phase !== 'completed' && round === r;
            return (
              <div
                key={r}
                className={`rounded-xl px-3 py-2 text-xs transition ${
                  active
                    ? 'bg-white ring-2 ring-indigo-500/25'
                    : done
                      ? 'bg-emerald-50 text-emerald-800'
                      : 'bg-white/75 text-slate-500'
                }`}
              >
                <div className="flex items-center justify-between font-semibold">
                  <span>第 {r} 遍</span>
                  {done && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />}
                </div>
                <p className="mt-0.5 text-[11px]">
                  {active
                    ? phase === 'listening_model'
                      ? '🎧 示范中...'
                      : phase === 'pause_500ms'
                        ? `⏳ 蓄力 (${countdownMs}ms)`
                        : '🎙️ 请跟读!'
                    : done
                      ? '已完成'
                      : '待开始'}
                </p>
              </div>
            );
          })}
        </div>

        {phase === 'user_shadowing' && (
          <div className="mt-3 flex items-center justify-between rounded-xl border border-indigo-100 bg-white px-3 py-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-700">
              <Mic className="h-4 w-4 animate-pulse text-rose-500" />
              第 {round} 遍影子跟读声波采集...
            </span>
            <div className="flex h-6 items-end gap-1">
              {waveBars.map((h, i) => (
                <span
                  key={i}
                  className="w-1.5 rounded-full bg-indigo-500 transition-all duration-100"
                  style={{ height: `${h}%` }}
                />
              ))}
            </div>
          </div>
        )}

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            {phase === 'idle' || phase === 'completed' ? (
              <>
                <button
                  type="button"
                  onClick={handleStart}
                  className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  <Play className="h-3.5 w-3.5" />
                  开始 500ms × 3 遍跟读
                </button>
                <button
                  type="button"
                  onClick={() => onLowScore(chunk.id, chunk.chunkEn)}
                  className="inline-flex h-9 items-center rounded-xl border border-amber-300 bg-amber-50 px-3 text-xs font-semibold text-amber-800 hover:bg-amber-100"
                >
                  模拟跟读受阻 (64分)
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={stopShadowing}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 text-xs font-semibold text-white hover:bg-rose-700"
              >
                <Square className="h-3.5 w-3.5" />
                停止跟读
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => (score !== null ? onComplete(score) : onSkip())}
            className="inline-flex h-9 items-center gap-1 rounded-xl border border-emerald-300 bg-emerald-50 px-3 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
          >
            {score !== null ? `跟读模拟评分 (${score}分) · 下一步` : '跳过跟读 · 下一步'}
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
