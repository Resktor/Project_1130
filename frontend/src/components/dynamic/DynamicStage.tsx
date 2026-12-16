import { ArrowRight, CheckCircle2, Loader2, Sparkles } from 'lucide-react';
import type { ServerGradeOutcome } from '../QuizQuestionCard';
import type {
  DiagnosticChoice,
  DynamicStep,
  KnowledgeProgressItem,
  ListeningWidgetProps,
  RecordingWidgetProps,
  RemedialWidgetProps,
  RoleplayWidgetProps,
  ShadowingWidgetProps,
  SilenceVisualState,
  SpeechDemoScenario,
  StepHistoryEntry,
  StressQuizWidgetProps,
  VocabWidgetProps,
  WidgetType,
} from '../../types/agentUi';
import type { PlaybackRate, QuizQuestion, SubtitleMode } from '../../types/textbook';
import { KnowledgeProgressBar } from './KnowledgeProgressBar';
import { ListeningAtomicCard } from './widgets/ListeningAtomicCard';
import { RecordingAtomicCard } from './widgets/RecordingAtomicCard';
import { RemedialAtomicCard } from './widgets/RemedialAtomicCard';
import { RoleplayAtomicCard } from './widgets/RoleplayAtomicCard';
import { ShadowingAtomicCard } from './widgets/ShadowingAtomicCard';
import { StressQuizAtomicCard } from './widgets/StressQuizAtomicCard';
import { VocabAtomicCard } from './widgets/VocabAtomicCard';

const WIDGET_LABELS: Record<WidgetType, string> = {
  writing_card: '议论文写作',
  listening_card: '原声精听',
  vocab_card: '核心词汇',
  shadowing_card: '影子跟读',
  quiz_card: '重音测验',
  remedial_card: '动态补练',
  roleplay_card: '情景对话',
  recording_card: '作品录制',
};

const SCAFFOLD_META: Record<
  DynamicStep['scaffoldLevel'],
  { label: string; textClass: string }
> = {
  high: { label: '高支架拆解', textClass: 'text-amber-700' },
  standard: { label: '标准伴学', textClass: 'text-slate-500' },
  faded: { label: '撤支架进阶', textClass: 'text-emerald-700' },
};

interface DynamicStageProps {
  currentStep: DynamicStep | null;
  studentId: string;
  knowledgeProgress: KnowledgeProgressItem[];
  stepHistory: StepHistoryEntry[];
  isLoadingStep: boolean;
  backendOnline: boolean;
  backendError: string | null;
  pendingAdvanceBanner: {
    isCorrect: boolean;
    messageZh: string;
    questionId?: string;
    targetKnowledgeIds: string[];
  } | null;
  activeSentenceId: string | null;
  isPlaying: boolean;
  playbackRate: PlaybackRate;
  subtitleMode: SubtitleMode;
  highlightedAnchor: string | null;
  silenceVisualState: SilenceVisualState;
  speechDemoScenario: SpeechDemoScenario;
  onSelectSentence: (sentenceId: string) => void;
  onChangePlaybackRate: (rate: PlaybackRate) => void;
  onBusyChange: (busy: boolean) => void;
  onKnowledgeProgressChange: (progress: KnowledgeProgressItem[]) => void;
  onSyncMemoryFromServer: () => void;
  onServerGrade: (
    questionId: string,
    studentResponse: string | string[],
  ) => Promise<ServerGradeOutcome>;
  onQuizGraded: (
    question: QuizQuestion,
    result: ServerGradeOutcome & { studentResponse: string | string[] },
  ) => void;
  onAdvanceFromBanner: (diagnosticChoice?: DiagnosticChoice) => void;
  onSelectKp: (kpId: string) => void;
  onManualNext: () => void;
  onShadowingComplete: (score: number, chunkId: string) => void;
  onRoleplayComplete: () => void;
  onRecordingComplete: () => void;
  onRestartDynamicFlow: () => void;
}

import {WritingAtomicCard, type WritingCardProps} from './widgets/WritingAtomicCard';

export function DynamicStage(props: DynamicStageProps | WritingCardProps) {
  if ('writing' in props) {
    if (props.currentStep.widgetType !== 'writing_card') return <p>教学卡片类型不匹配</p>;
    return <WritingAtomicCard {...props} />;
  }
  return <ListeningStage {...props} />;
}

function ListeningStage({
  currentStep,
  studentId,
  knowledgeProgress,
  stepHistory,
  isLoadingStep,
  backendOnline,
  backendError,
  pendingAdvanceBanner,
  activeSentenceId,
  isPlaying,
  playbackRate,
  subtitleMode,
  highlightedAnchor,
  silenceVisualState,
  speechDemoScenario,
  onSelectSentence,
  onChangePlaybackRate,
  onBusyChange,
  onKnowledgeProgressChange,
  onSyncMemoryFromServer,
  onServerGrade,
  onQuizGraded,
  onAdvanceFromBanner,
  onSelectKp,
  onManualNext,
  onShadowingComplete,
  onRoleplayComplete,
  onRecordingComplete,
  onRestartDynamicFlow,
}: DynamicStageProps) {
  const scaffoldMeta = currentStep
    ? SCAFFOLD_META[currentStep.scaffoldLevel]
    : SCAFFOLD_META.standard;

  return (
    <div
      data-testid="dynamic-stage"
      className="mx-auto flex w-full max-w-5xl flex-col gap-4 pb-20"
    >
      <KnowledgeProgressBar
        items={knowledgeProgress}
        activeKpIds={currentStep?.targetKnowledgeIds ?? []}
        backendOnline={backendOnline}
        engineSource={currentStep?.metrics.source}
        isLoadingStep={isLoadingStep}
        onSelectKp={onSelectKp}
        onManualNext={onManualNext}
        onRestart={onRestartDynamicFlow}
      />

      {backendError && (
        <div className="rounded-2xl bg-rose-50 px-4 py-3 text-xs text-rose-800 ring-1 ring-rose-200/70">
          后端连接异常：{backendError}。请确认 FastAPI 服务已启动（默认 <code>http://127.0.0.1:8000</code>），也可切到右上角「知识库」查看静态结构。
        </div>
      )}

      {/* Single Clean Main Learning Sheet */}
      {isLoadingStep && !currentStep ? (
        <div className="flex h-64 flex-col items-center justify-center gap-2 rounded-3xl bg-white text-xs text-slate-500 shadow-[0_4px_24px_rgba(15,23,42,0.05)] ring-1 ring-slate-200/70">
          <Loader2 className="h-6 w-6 animate-spin text-indigo-600" />
          <span>Agent 正在检索 Unit 1 知识库并生成学习卡片...</span>
        </div>
      ) : currentStep ? (
        <section
          key={currentStep.stepId}
          data-testid={`dynamic-widget-${currentStep.widgetType}`}
          className="overflow-hidden rounded-3xl bg-white shadow-[0_4px_24px_rgba(15,23,42,0.05)] ring-1 ring-slate-200/70"
        >
          {/* Quiet Typographic Rationale Header */}
          <div className="border-b border-slate-100 bg-slate-50/60 px-5 py-3.5 sm:px-6">
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="inline-flex items-center gap-1 font-semibold text-indigo-600">
                  <Sparkles className="h-3.5 w-3.5" />
                  Agent 决策
                </span>
                <span className="text-slate-300">·</span>
                <span className="font-medium text-slate-700">
                  {WIDGET_LABELS[currentStep.widgetType]}
                </span>
                <span className="text-slate-300">·</span>
                <span className={`font-medium ${scaffoldMeta.textClass}`}>
                  {scaffoldMeta.label}
                </span>
              </div>

              <div className="flex items-center gap-2 font-mono text-[11px] text-slate-400">
                <span>
                  {currentStep.metrics.decisionMs.toFixed(1)} ms
                  {currentStep.metrics.llmMs > 0
                    ? ` · LLM ${currentStep.metrics.llmMs.toFixed(0)} ms`
                    : ''}
                </span>
                {isLoadingStep && (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-600" />
                )}
              </div>
            </div>

            <p
              data-testid="agent-rationale-text"
              className="mt-1.5 text-[13px] leading-relaxed text-slate-700"
            >
              {currentStep.rationaleZh}
            </p>
          </div>

          {/* Atomic Component Canvas */}
          <div className="p-5 sm:p-6">
            {currentStep.widgetType === 'listening_card' && (
              <ListeningAtomicCard
                propsData={currentStep.widgetProps as unknown as ListeningWidgetProps}
                activeSentenceId={activeSentenceId}
                isPlaying={isPlaying}
                playbackRate={playbackRate}
                subtitleMode={subtitleMode}
                highlightedAnchor={highlightedAnchor}
                onSelectSentence={onSelectSentence}
                onChangePlaybackRate={onChangePlaybackRate}
                onServerGrade={onServerGrade}
                onQuizGraded={onQuizGraded}
              />
            )}

            {currentStep.widgetType === 'vocab_card' && (
              <VocabAtomicCard
                propsData={currentStep.widgetProps as unknown as VocabWidgetProps}
                playbackRate={playbackRate}
                subtitleMode={subtitleMode}
                highlightedAnchor={highlightedAnchor}
                onServerGrade={onServerGrade}
                onQuizGraded={onQuizGraded}
                onManualNext={onManualNext}
              />
            )}

            {currentStep.widgetType === 'shadowing_card' && (
              <ShadowingAtomicCard
                propsData={currentStep.widgetProps as unknown as ShadowingWidgetProps}
                studentId={studentId}
                stepId={currentStep.stepId}
                playbackRate={playbackRate}
                subtitleMode={subtitleMode}
                silenceVisualState={silenceVisualState}
                speechDemoScenario={speechDemoScenario}
                onBusyChange={onBusyChange}
                onKnowledgeProgressChange={onKnowledgeProgressChange}
                onSyncMemoryFromServer={onSyncMemoryFromServer}
                onComplete={onShadowingComplete}
                onSkip={onManualNext}
              />
            )}

            {currentStep.widgetType === 'quiz_card' && (
              <StressQuizAtomicCard
                propsData={currentStep.widgetProps as unknown as StressQuizWidgetProps}
                playbackRate={playbackRate}
                subtitleMode={subtitleMode}
                highlightedAnchor={highlightedAnchor}
                onServerGrade={onServerGrade}
                onQuizGraded={onQuizGraded}
              />
            )}

            {currentStep.widgetType === 'remedial_card' && (
              <RemedialAtomicCard
                propsData={currentStep.widgetProps as unknown as RemedialWidgetProps}
                playbackRate={playbackRate}
                subtitleMode={subtitleMode}
                highlightedAnchor={highlightedAnchor}
                onLocateSentence={onSelectSentence}
                onServerGrade={onServerGrade}
                onQuizGraded={onQuizGraded}
              />
            )}

            {currentStep.widgetType === 'roleplay_card' && (
              <RoleplayAtomicCard
                propsData={currentStep.widgetProps as unknown as RoleplayWidgetProps}
                playbackRate={playbackRate}
                subtitleMode={subtitleMode}
                onComplete={onRoleplayComplete}
              />
            )}

            {currentStep.widgetType === 'recording_card' && (
              <RecordingAtomicCard
                propsData={currentStep.widgetProps as unknown as RecordingWidgetProps}
                playbackRate={playbackRate}
                onBusyChange={onBusyChange}
                onComplete={onRecordingComplete}
              />
            )}

            {pendingAdvanceBanner && (
              <div
                data-testid="dynamic-next-banner"
                className={`mt-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3 text-xs ${
                  pendingAdvanceBanner.isCorrect
                    ? 'bg-emerald-50/90 text-emerald-900'
                    : 'bg-amber-50/90 text-amber-950'
                }`}
              >
                <div className="flex items-center gap-2 font-medium">
                  <CheckCircle2
                    className={`h-4 w-4 shrink-0 ${
                      pendingAdvanceBanner.isCorrect ? 'text-emerald-600' : 'text-amber-600'
                    }`}
                  />
                  <span>{pendingAdvanceBanner.messageZh}</span>
                </div>
                {pendingAdvanceBanner.isCorrect ? (
                  <button
                    type="button"
                    data-testid="dynamic-advance-btn"
                    disabled={isLoadingStep}
                    onClick={() => onAdvanceFromBanner()}
                    className="inline-flex h-8.5 items-center gap-1.5 rounded-xl bg-emerald-600 px-4 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-50"
                  >
                    {isLoadingStep ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        生成中...
                      </>
                    ) : (
                      <>
                        进入下一张进阶卡
                        <ArrowRight className="h-3.5 w-3.5" />
                      </>
                    )}
                  </button>
                ) : (
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      data-testid="diagnostic-choice-speed"
                      disabled={isLoadingStep}
                      onClick={() => onAdvanceFromBanner('speed_words')}
                      className="inline-flex h-8.5 items-center gap-1.5 rounded-xl bg-sky-600 px-3.5 text-xs font-semibold text-white transition hover:bg-sky-700 disabled:opacity-50"
                    >
                      {isLoadingStep ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
                      语速太快，没听清词
                    </button>
                    <button
                      type="button"
                      data-testid="diagnostic-choice-meaning"
                      disabled={isLoadingStep}
                      onClick={() => onAdvanceFromBanner('meaning_logic')}
                      className="inline-flex h-8.5 items-center gap-1.5 rounded-xl bg-violet-600 px-3.5 text-xs font-semibold text-white transition hover:bg-violet-700 disabled:opacity-50"
                    >
                      {isLoadingStep ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
                      听到了词，没理清句意
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </section>
      ) : null}

      {/* Minimal Borderless Step Breadcrumb */}
      {stepHistory.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-1 text-[11px] text-slate-400">
          <span>学习轨迹:</span>
          {stepHistory.map((item, idx) => (
            <span key={item.stepId} className="inline-flex items-center gap-1">
              <span className={idx === stepHistory.length - 1 ? 'font-medium text-indigo-600' : ''}>
                {idx + 1}. {WIDGET_LABELS[item.widgetType]}
              </span>
              {idx < stepHistory.length - 1 && <span className="text-slate-300">→</span>}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
