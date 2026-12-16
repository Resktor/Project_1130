import { ArrowRight, EyeOff, Volume2 } from 'lucide-react';
import type { ServerGradeOutcome } from '../../QuizQuestionCard';
import { QuizQuestionCard } from '../../QuizQuestionCard';
import type { VocabWidgetProps } from '../../../types/agentUi';
import type { PlaybackRate, QuizQuestion, SubtitleMode } from '../../../types/textbook';
import { speakEnglish } from '../../../utils/speechPlayer';

interface VocabAtomicCardProps {
  propsData: VocabWidgetProps;
  playbackRate: PlaybackRate;
  subtitleMode: SubtitleMode;
  highlightedAnchor: string | null;
  onServerGrade: (
    questionId: string,
    studentResponse: string | string[],
  ) => Promise<ServerGradeOutcome>;
  onQuizGraded: (
    question: QuizQuestion,
    result: ServerGradeOutcome & { studentResponse: string | string[] },
  ) => void;
  onManualNext: () => void;
}

export function VocabAtomicCard({
  propsData,
  playbackRate,
  subtitleMode,
  highlightedAnchor,
  onServerGrade,
  onQuizGraded,
  onManualNext,
}: VocabAtomicCardProps) {
  const showEn = subtitleMode === 'bilingual' || subtitleMode === 'en';
  const showZh = subtitleMode === 'bilingual' || subtitleMode === 'zh';

  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{propsData.subtitleZh}</p>
        </div>
        {!propsData.checkQuestion && (
          <button
            type="button"
            onClick={onManualNext}
            className="inline-flex h-8 items-center gap-1 rounded-xl bg-indigo-600 px-3 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            {propsData.isRefreshBreak ? '换脑完成 · 回到原卡' : '完成并继续'}
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        {propsData.items.map((item) => (
          <div
            key={item.id}
            className="flex flex-col justify-between rounded-2xl bg-slate-50/85 p-3.5"
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-base">{item.emoji}</span>
                    <span className="text-sm font-bold text-slate-900">{item.word}</span>
                  </div>
                  <p className="mt-0.5 font-mono text-[11px] text-indigo-600">
                    {item.stressedDisplay} · {item.phonetic}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => speakEnglish(item.word, playbackRate)}
                  title={`点读 ${item.word}`}
                  className="inline-flex h-7.5 w-7.5 shrink-0 items-center justify-center rounded-xl bg-white text-indigo-600 shadow-[0_1px_2px_rgba(15,23,42,0.06)] hover:bg-indigo-50"
                >
                  <Volume2 className="h-3.5 w-3.5" />
                </button>
              </div>
              <p className="mt-2 text-xs font-semibold text-slate-700">
                <span className="mr-1 text-slate-400">{item.partOfSpeech}</span>
                {subtitleMode === 'en' ? '（英文模式隐藏释义）' : item.meaningZh}
              </p>
              {subtitleMode === 'hidden' ? (
                <p className="mt-2 inline-flex items-center gap-1 text-[11px] text-slate-400">
                  <EyeOff className="h-3 w-3" />
                  例句已隐藏
                </p>
              ) : (
                <div className="mt-2 space-y-1 border-t border-slate-200/60 pt-2">
                  {showEn && <p className="text-xs text-slate-800">{item.exampleEn}</p>}
                  {showZh && <p className="text-[11px] text-slate-500">{item.exampleZh}</p>}
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={() => speakEnglish(item.exampleEn, playbackRate)}
              className="mt-2.5 inline-flex h-7 items-center justify-center gap-1 rounded-lg bg-white px-2 text-[11px] font-medium text-slate-600 shadow-[0_1px_2px_rgba(15,23,42,0.05)] hover:text-indigo-700"
            >
              <Volume2 className="h-3 w-3" />
              点读例句 ({playbackRate}x)
            </button>
          </div>
        ))}
      </div>

      {propsData.checkQuestion && (
        <QuizQuestionCard
          frameless
          question={propsData.checkQuestion}
          playbackRate={playbackRate}
          subtitleMode={subtitleMode}
          isHighlighted={highlightedAnchor === propsData.checkQuestion.targetAnchor}
          onServerGrade={(resp) =>
            onServerGrade(propsData.checkQuestion!.id, resp)
          }
          onGraded={(res) => onQuizGraded(propsData.checkQuestion!, res)}
          onCorrectAnswer={() => {}}
          onWrongAnswer={() => {}}
        />
      )}
    </div>
  );
}
