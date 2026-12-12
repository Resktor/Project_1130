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

  return (
    <div data-testid="remedial-atomic-card" className="space-y-5">
      {/* Unified Diagnosis + Source Sentence Callout */}
      <div className="rounded-2xl border-l-4 border-amber-400 bg-amber-50/50 px-4 py-3.5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex items-baseline gap-2">
            <h3 className="text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
            <span className="text-[11px] font-medium text-amber-800">
              · {propsData.feedbackLabelZh ?? '练习建议'}
            </span>
          </div>
          {sourceSentence && (
            <button
              type="button"
              onClick={() => speakEnglish(sourceSentence.textEn, slowRate)}
              className="inline-flex h-7 items-center gap-1 rounded-lg bg-white px-2.5 text-[11px] font-medium text-indigo-700 shadow-[0_1px_2px_rgba(15,23,42,0.06)] hover:bg-indigo-50"
            >
              <Volume2 className="h-3.5 w-3.5" />
              慢听第 {sourceSentence.index} 句 ({slowRate}x)
            </button>
          )}
        </div>

        <p data-testid="remedial-feedback" className="mt-1 text-xs leading-relaxed text-amber-950/90">
          {propsData.diagnosisZh}
        </p>

        {sourceSentence && (
          <p className="mt-2 text-xs font-medium text-slate-700">
            原句：<span className="text-slate-900">{sourceSentence.textEn}</span>
          </p>
        )}
      </div>

      {/* Lightweight Frameless Contrastive Strips */}
      <div className="grid gap-3 sm:grid-cols-2">
        {propsData.contrastItems.map((item) => (
          <div
            key={item.labelZh}
            className="flex flex-col justify-between rounded-2xl bg-slate-50/85 p-3.5"
          >
            <div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold text-indigo-700">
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
            <p className="mt-2 text-[11px] text-slate-500">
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
