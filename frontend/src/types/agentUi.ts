import type {
  ChunkItem,
  Lesson,
  PronunciationRule,
  QuizQuestion,
  SentenceItem,
  SpeakingTurn,
  VocabItem,
} from './textbook';
import type { RobotAction, RobotExpression } from '../agent/robotProxy';

export type WidgetType =
  | 'writing_card'
  | 'vocab_card'
  | 'quiz_card'
  | 'shadowing_card'
  | 'listening_card'
  | 'remedial_card'
  | 'roleplay_card'
  | 'recording_card';

export type ScaffoldLevel = 'high' | 'standard' | 'faded';

export type KnowledgeStatus = 'unseen' | 'needs_work' | 'improving' | 'mastered';

export interface KnowledgeProgressItem {
  kpId: string;
  titleZh: string;
  category: string;
  mastery: number;
  status: KnowledgeStatus;
  attempts: number;
  missCount: number;
  prerequisites: string[];
}

export interface RobotActionDirective {
  deviceCue?: string | null;
  expression: RobotExpression;
  action: RobotAction;
  actionLabel: string;
  bubbleText: string | null;
  level: 'L0' | 'L1' | 'L2' | 'L3';
}

export type RobotPart = 'head' | 'arm' | 'eye' | 'speaker' | 'camera' | 'pad';

export interface RobotAtomicOp {
  part: RobotPart;
  op: string;
  labelZh: string;
  value?: string | null;
  durationMs: number;
}

export interface RobotPlanStep {
  stepIndex: number;
  mode: 'sequential' | 'parallel';
  labelZh: string;
  durationMs: number;
  ops: RobotAtomicOp[];
}

export interface RobotPlan {
  commandId: string;
  stepId: string;
  intent: string;
  intentLabelZh: string;
  steps: RobotPlanStep[];
}

export type SilenceVisualState =
  | 'look_at_pad'
  | 'face_robot'
  | 'look_away'
  | 'uncertain';

export type SpeechDemoScenario =
  | 'guided_omission_loop'
  | 'first_try_pass'
  | 'unusable_audio';

export interface SpeechScoreDetail {
  total: number;
  accuracy: number | null;
  fluency: number | null;
  integrity: number | null;
  scale: number;
}

export interface SpeechWordEvidence {
  word: string;
  wordIndex: number;
  indexBase: number;
  status: 'ok' | 'omission' | 'corrected' | 'mispronounced' | 'insertion';
  issue?: string | null;
  dp_message: number;
}

export interface SpeechAttemptResponse {
  attemptId: string;
  taskId: string;
  chunkId: string;
  round: number;
  source: 'local_mock_evaluator' | 'xunfei_ise';
  modeLabel: string;
  audioQuality: 'usable' | 'unusable';
  unusableReasonZh: string | null;
  score: SpeechScoreDetail | null;
  previousScore: number | null;
  scoreDelta: number | null;
  evidence: SpeechWordEvidence[];
  decision:
    | 'retry_capture'
    | 'practice_target'
    | 'verify_independent'
    | 'completed_independent';
  targetWord: string | null;
  padHighlightWord: string | null;
  nextRecommendedRate: number;
  nextScaffoldActive: boolean;
  independentVerified: boolean;
  robotFeedbackZh: string;
  robotPlan: RobotPlan;
  updateMastery: boolean;
  evalLatencyMs: number;
  knowledgeProgress: KnowledgeProgressItem[];
}

export interface UnitSummary {
  unitId: string;
  code: string;
  title: string;
  description: string;
  moduleType: string;
  kpCount: number;
  isDefault?: boolean;
}

export interface StepMetrics {
  decisionMs: number;
  llmMs: number;
  source: 'llm' | 'smart_mock';
}

export type SafeQuizQuestion = Omit<QuizQuestion, 'answerKey'> & {
  knowledgeIds?: string[];
  errorDiagnosisZh?: string;
};

export interface RemedialContrastItem {
  labelZh: string;
  textEn: string;
  audioText: string;
  highlightNoteZh: string;
}

export interface VocabWidgetProps {
  titleZh: string;
  subtitleZh: string;
  items: VocabItem[];
  checkQuestion?: SafeQuizQuestion | null;
  isRefreshBreak?: boolean;
  returnKpId?: string;
}

export interface ShadowingWidgetProps {
  titleZh: string;
  subtitleZh: string;
  chunk: ChunkItem;
  availableChunks?: ChunkItem[];
  recommendedRate: number;
  stepDownTip?: string | null;
  isRefreshBreak?: boolean;
  returnKpId?: string;
}

export interface ListeningWidgetProps {
  titleZh: string;
  subtitleZh: string;
  lessonId: string;
  audioUrl: string;
  sentences: SentenceItem[];
  recommendedRate: number;
  question: SafeQuizQuestion;
}

export interface StressQuizWidgetProps {
  titleZh: string;
  subtitleZh: string;
  rules?: PronunciationRule[];
  question: SafeQuizQuestion;
}

export type DiagnosticChoice = 'speed_words' | 'meaning_logic';

export interface RemedialFocusKeyword {
  word: string;
  phonetic: string;
  meaningZh: string;
  stressedDisplay: string;
}

export interface RemedialWidgetProps {
  titleZh: string;
  diagnosisZh: string;
  feedbackLabelZh?: string;
  remedialMode?: 'listening_breakdown' | 'meaning_contrast' | 'default';
  focusKeywords?: RemedialFocusKeyword[];
  contrastItems: RemedialContrastItem[];
  stepsZh: string[];
  relatedSentences: SentenceItem[];
  recommendedRate: number;
  microDrill: SafeQuizQuestion;
}

export interface RoleplayWidgetProps {
  titleZh: string;
  scenarioDescZh: string;
  turns: SpeakingTurn[];
  scenarioFocus?: string;
  hideQuickRepliesByDefault?: boolean;
  isRefreshBreak?: boolean;
  returnKpId?: string;
}

export interface RecordingWidgetProps {
  titleZh: string;
  taskPromptZh: string;
  checklistItems: string[];
  starterPrompt?: string | null;
}

export interface DynamicStep {
  stepId: string;
  rationaleZh: string;
  targetKnowledgeIds: string[];
  widgetType: WidgetType;
  scaffoldLevel: ScaffoldLevel;
  widgetProps: Record<string, unknown>;
  robotAction: RobotActionDirective;
  robotPlan?: RobotPlan | null;
  metrics: StepMetrics;
  knowledgeProgress: KnowledgeProgressItem[];
}

export interface GradeQuizResponse {
  questionId: string;
  isCorrect: boolean;
  explanationZh: string;
  errorDiagnosisZh: string | null;
  targetKnowledgeIds: string[];
  masteryDelta: number;
  decisionMs: number;
  knowledgeProgress: KnowledgeProgressItem[];
}

export interface KnowledgeNodeKb {
  id: string;
  titleZh: string;
  titleEn: string;
  category: string;
  prerequisites: string[];
  difficulty: number;
  summaryZh: string;
  keyPoints: string[];
  relatedSentenceIds: string[];
  relatedVocabIds: string[];
  relatedChunkIds: string[];
  relatedQuizIds: string[];
}

export interface UnitKnowledgeBase {
  unitId: string;
  code: string;
  title: string;
  description: string;
  objectives: string[];
  sharedConcepts: string[];
  knowledgeGraph: KnowledgeNodeKb[];
  vocabulary: VocabItem[];
  chunks: ChunkItem[];
  pronunciationRules: PronunciationRule[];
  lessons: Lesson[];
  audioIndex: Record<string, string>;
  quizBank: SafeQuizQuestion[];
}

export interface LatencyBucketStats {
  count: number;
  latest: number;
  mean: number;
  p50: number;
  p95: number;
}

export interface LatencyDashboardSnapshot {
  edgeRuleMs: LatencyBucketStats;
  perceptionAsrMs: LatencyBucketStats;
  agentDecisionMs: LatencyBucketStats;
  llmGenerateMs: LatencyBucketStats;
  endToEndStepMs: LatencyBucketStats;
}

export interface StepHistoryEntry {
  stepId: string;
  widgetType: WidgetType;
  targetKnowledgeIds: string[];
  rationaleZh: string;
  outcomeLabel: string;
  decisionMs: number;
  llmMs: number;
}
