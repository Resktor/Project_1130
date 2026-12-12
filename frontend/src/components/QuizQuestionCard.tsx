import { BookOpenCheck, CheckCircle2, RotateCcw, Volume2, XCircle } from 'lucide-react';
import { useState } from 'react';
import { track } from '../telemetry/tracker';
import type { PlaybackRate, QuizQuestion, SubtitleMode } from '../types/textbook';
import { speakEnglish } from '../utils/speechPlayer';

export interface ServerGradeOutcome {
  isCorrect: boolean;
  explanationZh: string;
  errorDiagnosisZh?: string | null;
}

interface QuizQuestionCardProps {
  question: QuizQuestion;
  playbackRate: PlaybackRate;
  subtitleMode: SubtitleMode;
  isHighlighted: boolean;
  frameless?: boolean;
  onCorrectAnswer: (question: QuizQuestion) => void;
  onWrongAnswer: (question: QuizQuestion) => void;
  onLocateSentence?: (sentenceId: string) => void;
  onServerGrade: (
    studentResponse: string | string[],
  ) => Promise<ServerGradeOutcome>;
  onGraded?: (
    result: ServerGradeOutcome & { studentResponse: string | string[] },
  ) => void;
}

export function QuizQuestionCard({
  question,
  playbackRate,
  subtitleMode,
  isHighlighted,
  frameless = false,
  onCorrectAnswer,
  onWrongAnswer,
  onLocateSentence,
  onServerGrade,
  onGraded,
}: QuizQuestionCardProps) {
  const [selectedSingle, setSelectedSingle] = useState('');
  const [fillInput, setFillInput] = useState('');
  const [sequenceOrder, setSequenceOrder] = useState<string[]>([]);
  const [selectedStressWords, setSelectedStressWords] = useState<string[]>([]);
  const [isGrading, setIsGrading] = useState(false);
  const [submittedResult, setSubmittedResult] = useState<{
    correct: boolean;
    submittedAt: number;
    explanationZh?: string;
    errorDiagnosisZh?: string | null;
  } | null>(null);

  const canSubmit = (() => {
    if (question.type === 'fill_blank') return fillInput.trim().length > 0;
    if (question.type === 'sequence_order') {
      return sequenceOrder.length === (question.options?.length ?? 0);
    }
    if (question.type === 'stress_mark') return selectedStressWords.length > 0;
    return selectedSingle.length > 0;
  })();

  const handleSubmit = async () => {
    if (!canSubmit || isGrading || submittedResult?.correct) return;

    let studentResponse: string | string[] = selectedSingle;
    if (question.type === 'fill_blank') {
      studentResponse = fillInput.trim();
    } else if (question.type === 'sequence_order') {
      studentResponse = sequenceOrder;
    } else if (question.type === 'stress_mark') {
      studentResponse = selectedStressWords;
    }

    setIsGrading(true);
    let graded: ServerGradeOutcome;
    try {
      graded = await onServerGrade(studentResponse);
    } finally {
      setIsGrading(false);
    }

    const { isCorrect, explanationZh, errorDiagnosisZh } = graded;

    setSubmittedResult({
      correct: isCorrect,
      submittedAt: Date.now(),
      explanationZh,
      errorDiagnosisZh,
    });
    track('quiz_submit', {
      questionId: question.id,
      sectionId: question.sectionId,
      type: question.type,
      isCorrect,
      studentResponse,
      serverGraded: true,
    });

    onGraded?.({
      isCorrect,
      studentResponse,
      explanationZh,
      errorDiagnosisZh,
    });

    if (isCorrect) {
      onCorrectAnswer(question);
    } else {
      onWrongAnswer(question);
    }
  };

  const handleReset = () => {
    setSelectedSingle('');
    setFillInput('');
    setSequenceOrder([]);
    setSelectedStressWords([]);
    setSubmittedResult(null);
  };

  const showEn = subtitleMode !== 'zh' && subtitleMode !== 'hidden';
  const showZh = subtitleMode !== 'en' && subtitleMode !== 'hidden';

  return (
    <div
      data-testid={`quiz-card-${question.id}`}
      className={
        frameless
          ? `border-t border-slate-100 pt-5 transition-all ${
              isHighlighted ? 'anchor-highlight rounded-2xl bg-indigo-50/30 p-3' : ''
            }`
          : `rounded-2xl border p-4 transition-all ${
              isHighlighted
                ? 'anchor-highlight border-indigo-500 bg-indigo-50/40 ring-2 ring-indigo-500/20'
                : submittedResult
                  ? submittedResult.correct
                    ? 'border-emerald-300 bg-emerald-50/40'
                    : 'border-rose-300 bg-rose-50/40'
                  : 'border-slate-200/90 bg-white'
            }`
      }
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          {showEn && (
            <p className="text-sm font-semibold text-slate-900">{question.promptEn}</p>
          )}
          {showZh && (
            <p className="text-xs leading-relaxed text-slate-600">{question.promptZh}</p>
          )}
          {subtitleMode === 'hidden' && (
            <p className="text-xs italic text-slate-500">
              字幕隐藏模式：{question.promptZh}
            </p>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {question.audioText && (
            <button
              type="button"
              onClick={() => speakEnglish(question.audioText!, playbackRate)}
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 text-xs font-medium text-indigo-700 hover:bg-indigo-100"
            >
              <Volume2 className="h-3.5 w-3.5" />
              朗读题音 ({playbackRate}x)
            </button>
          )}
          {question.relatedSentenceId && onLocateSentence && (
            <button
              type="button"
              onClick={() => onLocateSentence(question.relatedSentenceId!)}
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              <BookOpenCheck className="h-3.5 w-3.5" />
              原句线索
            </button>
          )}
        </div>
      </div>

      {/* Question Inputs */}
      <div className="mt-3">
        {(question.type === 'single_choice' || question.type === 'true_false') &&
          question.options && (
            <div className="grid gap-2 sm:grid-cols-2">
              {question.options.map((opt) => {
                const picked = selectedSingle === opt.id;
                let style = 'border-slate-200 bg-slate-50/60 hover:border-indigo-300';
                if (submittedResult) {
                  if (picked && submittedResult.correct) {
                    style = 'border-emerald-500 bg-emerald-50 text-emerald-900';
                  } else if (picked && !submittedResult.correct) {
                    style = 'border-rose-500 bg-rose-50 text-rose-900';
                  }
                } else if (picked) {
                  style = 'border-indigo-500 bg-indigo-50 text-indigo-900 ring-1 ring-indigo-500/20';
                }

                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      setSelectedSingle(opt.id);
                      setSubmittedResult(null);
                    }}
                    className={`flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-xs font-medium transition ${style}`}
                  >
                    <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-white font-mono text-[11px] font-bold text-slate-700 shadow-2xs">
                      {opt.id}
                    </span>
                    <span>{opt.label}</span>
                  </button>
                );
              })}
            </div>
          )}

        {question.type === 'image_choice' && question.options && (
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            {question.options.map((opt) => {
              const picked = selectedSingle === opt.id;
              let style = 'border-slate-200 bg-white hover:border-indigo-300';
              if (submittedResult && picked) {
                style = submittedResult.correct
                  ? 'border-emerald-500 bg-emerald-50'
                  : 'border-rose-500 bg-rose-50';
              } else if (picked) {
                style = 'border-indigo-500 bg-indigo-50 ring-2 ring-indigo-500/15';
              }
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => {
                    setSelectedSingle(opt.id);
                    setSubmittedResult(null);
                  }}
                  className={`flex flex-col items-center rounded-xl border p-3 text-center transition ${style}`}
                >
                  <span className="text-2xl">{opt.badge}</span>
                  <span className="mt-1.5 text-xs font-bold text-slate-900">
                    {opt.id}. {opt.label}
                  </span>
                  {opt.sublabel && (
                    <span className="mt-0.5 text-[11px] text-slate-500">
                      {opt.sublabel}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        )}

        {question.type === 'fill_blank' && (
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={fillInput}
              onChange={(e) => {
                setFillInput(e.target.value);
                setSubmittedResult(null);
              }}
              placeholder="在此输入英文单词..."
              className={`w-full max-w-xs rounded-xl border px-3 py-2 text-sm font-medium outline-none transition ${
                submittedResult
                  ? submittedResult.correct
                    ? 'border-emerald-500 bg-emerald-50 text-emerald-900'
                    : 'border-rose-500 bg-rose-50 text-rose-900'
                  : 'border-slate-200 bg-white text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15'
              }`}
            />
          </div>
        )}

        {question.type === 'sequence_order' && question.options && (
          <div className="space-y-2">
            <div className="flex flex-wrap gap-2">
              {question.options.map((opt) => {
                const orderIndex = sequenceOrder.indexOf(opt.id);
                const chosen = orderIndex >= 0;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      setSubmittedResult(null);
                      if (chosen) {
                        setSequenceOrder((prev) => prev.filter((id) => id !== opt.id));
                      } else {
                        setSequenceOrder((prev) => [...prev, opt.id]);
                      }
                    }}
                    className={`inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-medium transition ${
                      chosen
                        ? 'border-indigo-500 bg-indigo-50 text-indigo-900'
                        : 'border-slate-200 bg-slate-50 text-slate-700 hover:border-indigo-300'
                    }`}
                  >
                    <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-white font-mono text-[11px] font-bold text-indigo-700 shadow-2xs">
                      {chosen ? orderIndex + 1 : '+'}
                    </span>
                    <span>{opt.label}</span>
                  </button>
                );
              })}
            </div>
            <p className="text-[11px] text-slate-500">
              已选顺序 ({sequenceOrder.length}/{question.options.length})：
              {sequenceOrder.length > 0 ? sequenceOrder.join(' → ') : '请按时间先后依次点击'}
            </p>
          </div>
        )}

        {question.type === 'stress_mark' && question.words && (
          <div className="flex flex-wrap gap-2">
            {question.words.map((word) => {
              const selected = selectedStressWords.includes(word);
              let style = 'border-slate-200 bg-slate-50 text-slate-800 hover:border-indigo-300';
              if (submittedResult) {
                if (selected && submittedResult.correct) {
                  style = 'border-emerald-500 bg-emerald-100 text-emerald-900';
                } else if (selected && !submittedResult.correct) {
                  style = 'border-rose-500 bg-rose-100 text-rose-900 line-through';
                }
              } else if (selected) {
                style = 'border-indigo-600 bg-indigo-600 text-white shadow-xs';
              }

              return (
                <button
                  key={word}
                  type="button"
                  onClick={() => {
                    setSubmittedResult(null);
                    setSelectedStressWords((prev) =>
                      prev.includes(word)
                        ? prev.filter((item) => item !== word)
                        : [...prev, word],
                    );
                  }}
                  className={`rounded-xl border px-3.5 py-2 text-sm font-semibold transition ${style}`}
                >
                  {word}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Action & Feedback Row */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={!canSubmit || isGrading || Boolean(submittedResult?.correct)}
            data-testid={`quiz-submit-${question.id}`}
            onClick={() => void handleSubmit()}
            className="inline-flex h-8 items-center rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
          >
            {isGrading ? '判分中...' : submittedResult?.correct ? '已通过' : '提交判分'}
          </button>
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-600 hover:bg-slate-50"
          >
            <RotateCcw className="h-3 w-3" />
            重做
          </button>
        </div>

        {submittedResult && (
          <div
            className={`flex items-center gap-1.5 text-xs font-semibold ${
              submittedResult.correct ? 'text-emerald-700' : 'text-rose-700'
            }`}
          >
            {submittedResult.correct ? (
              <>
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                <span>回答正确！{submittedResult.explanationZh ?? question.explanationZh}</span>
              </>
            ) : (
              <>
                <XCircle className="h-4 w-4 shrink-0" />
                <span>
                  {submittedResult.errorDiagnosisZh
                    ? submittedResult.errorDiagnosisZh
                    : '答案有误（已标红并触发伴学诊断，可先看悟空提示再重试）'}
                </span>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
