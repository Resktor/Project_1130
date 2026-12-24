import { BookOpenCheck, CheckCircle2, Eye, RotateCcw, Volume2, XCircle } from 'lucide-react';
import { useState } from 'react';
import { memoryStore } from '../agent/memoryStore';
import { proactiveEngine } from '../agent/proactiveEngine';
import { revealQuizAnswerOnServer, toFriendlyMessage } from '../api/backendClient';
import { telemetryTracker, track } from '../telemetry/tracker';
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
  const [isRevealing, setIsRevealing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [revealedAnswer, setRevealedAnswer] = useState<{
    answerDisplayZh: string;
    explanationZh: string;
  } | null>(null);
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

    setActionError(null);
    setIsGrading(true);
    let graded: ServerGradeOutcome;
    try {
      graded = await onServerGrade(studentResponse);
    } catch (err) {
      const msg = toFriendlyMessage(err);
      if (msg) {
        setActionError(msg);
      }
      return;
    } finally {
      setIsGrading(false);
    }

    const { isCorrect, explanationZh, errorDiagnosisZh } = graded;

    setRevealedAnswer(null);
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
    setRevealedAnswer(null);
    setActionError(null);
  };

  const handleRevealAnswer = async () => {
    if (isRevealing || revealedAnswer) return;
    setActionError(null);
    setIsRevealing(true);
    try {
      const res = await revealQuizAnswerOnServer({
        questionId: question.id,
        studentId: memoryStore.getSnapshot().individualNotes.studentId,
        sessionId: telemetryTracker.getSessionId(),
        runtimeMode: proactiveEngine.getStatus().mode,
      });
      setRevealedAnswer({
        answerDisplayZh: res.answerDisplayZh,
        explanationZh: res.explanationZh,
      });
    } catch (err) {
      const msg = toFriendlyMessage(err);
      if (msg) {
        setActionError(msg);
      }
    } finally {
      setIsRevealing(false);
    }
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
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1.5">
          {showEn && (
            <p className="text-[19px] font-semibold leading-snug text-[#1b3741]">{question.promptEn}</p>
          )}
          {showZh && (
            <p className="text-[15px] leading-relaxed text-[#627476]">{question.promptZh}</p>
          )}
          {subtitleMode === 'hidden' && (
            <p className="text-[15px] italic text-slate-500">
              字幕隐藏模式：{question.promptZh}
            </p>
          )}
        </div>

        <div className="flex items-center gap-2">
          {question.audioText && (
            <button
              type="button"
              onClick={() => speakEnglish(question.audioText!, playbackRate)}
              className="inline-flex h-9.5 items-center gap-1.5 rounded-xl border border-[#116859]/25 bg-[#e1f1e9] px-3.5 text-xs font-medium text-[#116859] hover:bg-[#d2eadf]"
            >
              <Volume2 className="h-4 w-4" />
              朗读题音 ({playbackRate}x)
            </button>
          )}
          {question.relatedSentenceId && onLocateSentence && (
            <button
              type="button"
              onClick={() => onLocateSentence(question.relatedSentenceId!)}
              className="inline-flex h-9.5 items-center gap-1.5 rounded-xl border border-[#dcdbd2] bg-white px-3.5 text-xs font-medium text-[#35525a] hover:bg-[#f6f5ef]"
            >
              <BookOpenCheck className="h-4 w-4" />
              原句线索
            </button>
          )}
        </div>
      </div>

      {/* Question Inputs */}
      <div className="mt-4">
        {(question.type === 'single_choice' || question.type === 'true_false') &&
          question.options && (
            <div className="grid gap-3 sm:grid-cols-2">
              {question.options.map((opt) => {
                const picked = selectedSingle === opt.id;
                let style = 'border-[#e5e4dd] bg-[#faf9f5] hover:border-[#116859]/50';
                if (submittedResult) {
                  if (picked && submittedResult.correct) {
                    style = 'border-emerald-500 bg-emerald-50 text-emerald-900';
                  } else if (picked && !submittedResult.correct) {
                    style = 'border-rose-500 bg-rose-50 text-rose-900';
                  }
                } else if (picked) {
                  style = 'border-[#116859] bg-[#e1f1e9] text-[#116859] ring-1 ring-[#116859]/20';
                }

                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      setSelectedSingle(opt.id);
                      setSubmittedResult(null);
                      setActionError(null);
                    }}
                    className={`flex items-center gap-3 rounded-xl border px-4 py-3.5 text-left text-[15px] font-medium transition ${style}`}
                  >
                    <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-white font-mono text-xs font-bold text-[#1b3741] shadow-2xs">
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
                    setActionError(null);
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
                  setActionError(null);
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
                      setActionError(null);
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
                    setActionError(null);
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
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            disabled={!canSubmit || isGrading || Boolean(submittedResult?.correct)}
            data-testid={`quiz-submit-${question.id}`}
            onClick={() => void handleSubmit()}
            className="inline-flex h-10 items-center rounded-xl bg-[#116859] px-5 text-sm font-semibold text-white transition hover:bg-[#0e584b] disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
          >
            {isGrading ? '判分中...' : submittedResult?.correct ? '已通过' : '提交判分'}
          </button>
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex h-10 items-center gap-1.5 rounded-xl border border-[#dcdbd2] bg-white px-4 text-sm text-[#35525a] hover:bg-[#f6f5ef]"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            重做
          </button>
        </div>

        {submittedResult && (
          <div
            className={`flex flex-wrap items-center gap-2 text-xs font-semibold ${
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
                    : '答案有误（请结合错因方向排查后再重试）'}
                </span>
                {!revealedAnswer && proactiveEngine.getStatus().mode !== 'exam_locked' && (
                  <button
                    type="button"
                    data-testid={`quiz-reveal-${question.id}`}
                    disabled={isRevealing}
                    onClick={() => void handleRevealAnswer()}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-rose-200 bg-rose-50/70 px-2.5 text-[11px] font-medium text-rose-700 transition hover:bg-rose-100 disabled:opacity-50"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    {isRevealing ? '获取中...' : '揭晓标准答案'}
                  </button>
                )}
              </>
            )}
          </div>
        )}
      </div>

      {actionError && (
        <p
          role="alert"
          data-testid={`quiz-error-${question.id}`}
          className="mt-2.5 rounded-xl border border-rose-200 bg-rose-50/80 px-3.5 py-2 text-xs font-medium text-rose-800"
        >
          {actionError}
        </p>
      )}

      {revealedAnswer && (
        <div
          data-testid={`quiz-revealed-answer-${question.id}`}
          className="mt-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 px-3.5 py-2.5 text-xs leading-relaxed text-emerald-950"
        >
          <p className="font-semibold text-emerald-800">
            标准答案：{revealedAnswer.answerDisplayZh}
          </p>
          {revealedAnswer.explanationZh && (
            <p className="mt-1 text-emerald-900/85">解析：{revealedAnswer.explanationZh}</p>
          )}
        </div>
      )}
    </div>
  );
}
