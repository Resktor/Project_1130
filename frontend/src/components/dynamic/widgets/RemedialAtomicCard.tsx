import { Volume2 } from 'lucide-react';
import type { ServerGradeOutcome } from '../../QuizQuestionCard';
import { QuizQuestionCard } from '../../QuizQuestionCard';
import type { RemedialWidgetProps } from '../../../types/agentUi';
import type { PlaybackRate, QuizQuestion, SubtitleMode } from '../../../types/textbook';
import { speakEnglish } from '../../../utils/speechPlayer';

interface RemedialAtomicCardProps {
  propsData: RemedialWidgetProps;
  playbackRate: PlaybackRate;
  subtitleMode: SubtitleMode;
  highlightedAnchor: string | null;
  onLocateSentence?: (sentenceId: string) => void;
  onServerGrade: (
    questionId: string,
    studentResponse: string | string[],
  ) => Promise<ServerGradeOutcome>;
  onQuizGraded: (
    question: QuizQuestion,
    result: ServerGradeOutcome & { studentResponse: string | string[] },
  ) => void;
}

export function RemedialAtomicCard({
  propsData,
  playbackRate,
  subtitleMode,
  highlightedAnchor,
  onLocateSentence,
  onServerGrade,
  onQuizGraded,
}: RemedialAtomicCardProps) {
  const slowRate = (propsData.recommendedRate || 0.75) as PlaybackRate;
  const sourceSentence = propsData.relatedSentences[0];
  const isListeningBreakdown = propsData.remedialMode === 'listening_breakdown';
  const isMeaningContrast = propsData.remedialMode === 'meaning_contrast';
  const focusKeywords = propsData.focusKeywords ?? [];

  return (
    <div
      data-testid="remedial-atomic-card"
      data-remedial-mode={propsData.remedialMode ?? 'default'}
      className="space-y-5"
    >
      {/* Unified Diagnosis + Source Sentence Callout */}
      <div
        className={`rounded-2xl border-l-4 px-4 py-3.5 ${
          isListeningBreakdown
            ? 'border-sky-500 bg-sky-50/60'
            : isMeaningContrast
              ? 'border-violet-500 bg-violet-50/50'
              : 'border-amber-400 bg-amber-50/50'
        }`}
      >
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex items-baseline gap-2">
            <h3 className="text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
            <span
              className={`text-[11px] font-medium ${
                isListeningBreakdown
                  ? 'text-sky-800'
                  : isMeaningContrast
                    ? 'text-violet-800'
                    : 'text-amber-800'
              }`}
            >
              · {propsData.feedbackLabelZh ?? '练习建议'}
            </span>
          </div>
          {sourceSentence && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => speakEnglish(sourceSentence.textEn, slowRate)}
                className="inline-flex h-7 items-center gap-1 rounded-lg bg-white px-2.5 text-[11px] font-medium text-indigo-700 shadow-[0_1px_2px_rgba(15,23,42,0.06)] hover:bg-indigo-50"
              >
                <Volume2 className="h-3.5 w-3.5" />
                {isListeningBreakdown
                  ? `0.75x 慢听第 ${sourceSentence.index} 句`
                  : `朗读第 ${sourceSentence.index} 句 (${slowRate}x)`}
              </button>
              {isListeningBreakdown && (
                <button
                  type="button"
                  onClick={() => speakEnglish(sourceSentence.textEn, 0.5)}
                  className="inline-flex h-7 items-center gap-1 rounded-lg bg-white px-2 text-[11px] font-medium text-sky-700 shadow-[0_1px_2px_rgba(15,23,42,0.06)] hover:bg-sky-50"
                >
                  0.5x 极慢
                </button>
              )}
            </div>
          )}
        </div>

        <p
          data-testid="remedial-feedback"
          className={`mt-1 text-xs leading-relaxed ${
            isListeningBreakdown
              ? 'text-sky-950/90'
              : isMeaningContrast
                ? 'text-violet-950/90'
                : 'text-amber-950/90'
          }`}
        >
          {propsData.diagnosisZh}
        </p>

        {sourceSentence && (
          <div className="mt-2 space-y-1 text-xs">
            <p className="font-medium text-slate-700">
              原句：<span className="text-slate-900">{sourceSentence.textEn}</span>
            </p>
            {isMeaningContrast && sourceSentence.textZh && (
              <p className="text-violet-900/85">
                句意：<span className="font-medium">{sourceSentence.textZh}</span>
              </p>
            )}
          </div>
        )}
      </div>

      {/* Clickable Slow-Pronunciation Focus Keywords (Listening Breakdown Mode) */}
      {isListeningBreakdown && focusKeywords.length > 0 && (
        <div className="space-y-2">
          <p className="text-[11px] font-semibold text-sky-800">
            先点击听清这些关键实词（0.75x 慢速点读）：
          </p>
          <div className="grid gap-2.5 sm:grid-cols-3">
            {focusKeywords.map((kw) => (
              <button
                key={kw.word}
                type="button"
                onClick={() => speakEnglish(kw.word, slowRate)}
                className="flex flex-col items-start rounded-2xl bg-sky-50/70 px-3.5 py-2.5 text-left transition hover:bg-sky-100/70"
              >
                <div className="flex w-full items-center justify-between gap-1">
                  <span className="text-xs font-bold text-slate-900">{kw.stressedDisplay}</span>
                  <Volume2 className="h-3.5 w-3.5 shrink-0 text-sky-600" />
                </div>
                <span className="mt-0.5 font-mono text-[10px] text-slate-500">{kw.phonetic}</span>
                <span className="mt-1 text-[11px] text-slate-700">{kw.meaningZh}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Lightweight Frameless Contrastive Strips */}
      <div className="grid gap-3 sm:grid-cols-2">
        {propsData.contrastItems.map((item) => (
          <div
            key={item.labelZh}
            className={`flex flex-col justify-between rounded-2xl p-3.5 ${
              isMeaningContrast ? 'bg-violet-50/45 ring-1 ring-violet-100' : 'bg-slate-50/85'
            }`}
          >
            <div>
              <div className="flex items-center justify-between gap-2">
                <span
                  className={`text-[11px] font-semibold ${
                    isMeaningContrast ? 'text-violet-700' : 'text-indigo-700'
                  }`}
                >
                  {item.labelZh}
                </span>
                <button
                  type="button"
                  onClick={() => speakEnglish(item.audioText, slowRate)}
                  className="inline-flex h-6.5 items-center gap-1 rounded-lg bg-white px-2 text-[11px] font-medium text-indigo-700 shadow-[0_1px_2px_rgba(15,23,42,0.05)] hover:bg-indigo-50"
                >
                  <Volume2 className="h-3 w-3" />
                  {slowRate}x
                </button>
              </div>
              <p className="mt-1.5 text-xs font-semibold text-slate-900">{item.textEn}</p>
            </div>
            <p
              className={`mt-2 text-[11px] ${
                isMeaningContrast
                  ? 'rounded-lg bg-white/80 px-2.5 py-1.5 font-medium text-violet-900'
                  : 'text-slate-500'
              }`}
            >
              {item.highlightNoteZh}
            </p>
          </div>
        ))}
      </div>

      {/* Inline Steps Tip */}
      {propsData.stepsZh.length > 0 && (
        <p className="text-[11px] leading-relaxed text-slate-500">
          拆解建议：{propsData.stepsZh.join(' → ')}
        </p>
      )}

      {/* Frameless Micro-Drill */}
      <QuizQuestionCard
        frameless
        question={propsData.microDrill}
        playbackRate={playbackRate}
        subtitleMode={subtitleMode}
        isHighlighted={highlightedAnchor === propsData.microDrill.targetAnchor}
        onLocateSentence={onLocateSentence}
        onServerGrade={(resp) => onServerGrade(propsData.microDrill.id, resp)}
        onGraded={(res) => onQuizGraded(propsData.microDrill, res)}
        onCorrectAnswer={() => {}}
        onWrongAnswer={() => {}}
      />
    </div>
  );
}
