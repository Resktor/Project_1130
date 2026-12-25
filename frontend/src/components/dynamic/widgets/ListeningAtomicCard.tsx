import type { ServerGradeOutcome } from '../../QuizQuestionCard';
import { QuizQuestionCard } from '../../QuizQuestionCard';
import { SentenceCard } from '../../SentenceCard';
import type { ListeningWidgetProps } from '../../../types/agentUi';
import type { PlaybackRate, QuizQuestion, SubtitleMode } from '../../../types/textbook';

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
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-xl font-bold text-[#212541]">{propsData.titleZh}</h3>
          <p className="mt-1 text-sm text-[#626981]">{propsData.subtitleZh}</p>
        </div>

        <div className="flex items-center gap-1 rounded-xl bg-[#eeeff8] p-1 text-xs">
          {([0.75, 1.0] as PlaybackRate[]).map((rate) => (
            <button
              key={rate}
              type="button"
              onClick={() => onChangePlaybackRate(rate)}
              className={`rounded-lg px-3 py-1.5 font-mono text-xs font-semibold transition ${
                playbackRate === rate
                  ? 'bg-white text-[#5146cb] shadow-2xs'
                  : 'text-[#5b617c] hover:text-[#212541]'
              }`}
            >
              {rate}x
            </button>
          ))}
        </div>
      </div>

      {propsData.sentences.length > 0 && (
        <div className="space-y-3">
          {propsData.sentences.map((sentence) => (
            <SentenceCard
              key={sentence.id}
              sentence={sentence}
              isActive={activeSentenceId === sentence.id}
              isPlaying={isPlaying && activeSentenceId === sentence.id}
              isHighlighted={highlightedAnchor === sentence.id}
              subtitleMode={subtitleMode}
              onSelect={(id) => onSelectSentence(id)}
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
