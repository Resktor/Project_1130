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
}

export interface ShadowingWidgetProps {
  titleZh: string;
  subtitleZh: string;
  chunk: ChunkItem;
  recommendedRate: number;
  stepDownTip?: string | null;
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

export interface RemedialWidgetProps {
  titleZh: string;
  diagnosisZh: string;
  feedbackLabelZh?: string;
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
