import type { ServerGradeOutcome } from '../../QuizQuestionCard';
import { QuizQuestionCard } from '../../QuizQuestionCard';
import { SentenceCard } from '../../SentenceCard';
import type { ListeningWidgetProps } from '../../../types/agentUi';
import type { PlaybackRate, QuizQuestion, SubtitleMode } from '../../../types/textbook';
import { speakEnglish } from '../../../utils/speechPlayer';

interface ListeningAtomicCardProps {
  propsData: ListeningWidgetProps;
  activeSentenceId: string | null;
  isPlaying: boolean;
  playbackRate: PlaybackRate;
  subtitleMode: SubtitleMode;
  highlightedAnchor: string | null;
  onSelectSentence: (sentenceId: string) => void;
  onChangePlaybackRate: (rate: PlaybackRate) => void;
  onServerGrade: (
    questionId: string,
    studentResponse: string | string[],
  ) => Promise<ServerGradeOutcome>;
  onQuizGraded: (
    question: QuizQuestion,
    result: ServerGradeOutcome & { studentResponse: string | string[] },
  ) => void;
}

export function ListeningAtomicCard({
  propsData,
  activeSentenceId,
  isPlaying,
  playbackRate,
  subtitleMode,
  highlightedAnchor,
  onSelectSentence,
  onChangePlaybackRate,
  onServerGrade,
  onQuizGraded,
}: ListeningAtomicCardProps) {
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{propsData.subtitleZh}</p>
        </div>

        <div className="flex items-center gap-0.5 rounded-xl bg-slate-100 p-0.5 text-xs">
          {([0.75, 1.0] as PlaybackRate[]).map((rate) => (
            <button
              key={rate}
              type="button"
              onClick={() => onChangePlaybackRate(rate)}
              className={`rounded-lg px-2.5 py-1 font-mono text-[11px] font-semibold transition ${
                playbackRate === rate
                  ? 'bg-white text-indigo-700 shadow-2xs'
                  : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              {rate}x
            </button>
          ))}
        </div>
      </div>

      {propsData.sentences.length > 0 && (
        <div className="space-y-2">
          {propsData.sentences.map((sentence) => (
            <SentenceCard
              key={sentence.id}
              sentence={sentence}
              isActive={activeSentenceId === sentence.id}
              isPlaying={isPlaying && activeSentenceId === sentence.id}
              isHighlighted={highlightedAnchor === sentence.id}
              subtitleMode={subtitleMode}
              onSelect={(id) => {
                if (propsData.lessonId === 'u1-l1') {
                  onSelectSentence(id);
                } else {
                  speakEnglish(sentence.textEn, playbackRate);
                }
              }}
            />
          ))}
        </div>
      )}

      <QuizQuestionCard
        frameless
        question={propsData.question}
        playbackRate={playbackRate}
        subtitleMode={subtitleMode}
        isHighlighted={highlightedAnchor === propsData.question.targetAnchor}
        onLocateSentence={onSelectSentence}
        onServerGrade={(resp) => onServerGrade(propsData.question.id, resp)}
        onGraded={(res) => onQuizGraded(propsData.question, res)}
        onCorrectAnswer={() => {}}
        onWrongAnswer={() => {}}
      />
    </div>
  );
}
