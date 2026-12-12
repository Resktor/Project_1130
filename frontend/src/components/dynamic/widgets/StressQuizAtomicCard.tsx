import { Volume2 } from 'lucide-react';
import type { ServerGradeOutcome } from '../../QuizQuestionCard';
import { QuizQuestionCard } from '../../QuizQuestionCard';
import type { StressQuizWidgetProps } from '../../../types/agentUi';
import type { PlaybackRate, QuizQuestion, SubtitleMode } from '../../../types/textbook';
import { speakEnglish } from '../../../utils/speechPlayer';

interface StressQuizAtomicCardProps {
  propsData: StressQuizWidgetProps;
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
}

export function StressQuizAtomicCard({
  propsData,
  playbackRate,
  subtitleMode,
  highlightedAnchor,
  onServerGrade,
  onQuizGraded,
}: StressQuizAtomicCardProps) {
  return (
    <div className="space-y-5">
      <div>
        <h3 className="text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
        <p className="mt-0.5 text-xs text-slate-500">{propsData.subtitleZh}</p>
      </div>

      {propsData.rules && propsData.rules.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2">
          {propsData.rules.map((rule) => (
            <div
              key={rule.id}
              className="rounded-2xl bg-slate-50/85 p-3.5 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-slate-900">{rule.titleZh}</span>
                <button
                  type="button"
                  onClick={() => speakEnglish(rule.sampleEn, playbackRate)}
                  className="inline-flex h-6.5 items-center gap-1 rounded-lg bg-white px-2 text-[11px] font-medium text-indigo-700 shadow-[0_1px_2px_rgba(15,23,42,0.05)] hover:bg-indigo-50"
                >
                  <Volume2 className="h-3 w-3" />
                  示范
                </button>
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-slate-600">{rule.ruleZh}</p>
              <p className="mt-2 font-semibold text-indigo-900">{rule.sampleEn}</p>
            </div>
          ))}
        </div>
      )}

      <QuizQuestionCard
        frameless
        question={propsData.question}
        playbackRate={playbackRate}
        subtitleMode={subtitleMode}
        isHighlighted={highlightedAnchor === propsData.question.targetAnchor}
        onServerGrade={(resp) => onServerGrade(propsData.question.id, resp)}
        onGraded={(res) => onQuizGraded(propsData.question, res)}
        onCorrectAnswer={() => {}}
        onWrongAnswer={() => {}}
      />
    </div>
  );
}
