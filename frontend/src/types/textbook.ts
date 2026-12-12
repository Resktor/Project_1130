export type SubtitleMode = 'bilingual' | 'en' | 'zh' | 'hidden';

export type PlaybackMode = 'continuous' | 'single_loop';

export type PlaybackRate = 0.5 | 0.75 | 1.0 | 1.25;

export const PLAYBACK_RATES: readonly PlaybackRate[] = [0.5, 0.75, 1.0, 1.25] as const;

export type SectionId =
  | 'opening_video'
  | 'warm_up'
  | 'vocabulary'
  | 'chunks'
  | 'pronunciation'
  | 'listening'
  | 'speaking';

export type RuntimeMode = 'self_study' | 'classroom' | 'exam_locked';

export type QuestionType =
  | 'single_choice'
  | 'true_false'
  | 'fill_blank'
  | 'image_choice'
  | 'sequence_order'
  | 'stress_mark';

export interface QuizOption {
  id: string;
  label: string;
  sublabel?: string;
  badge?: string;
}

export interface QuizQuestion {
  id: string;
  sectionId: SectionId;
  type: QuestionType;
  promptEn: string;
  promptZh: string;
  targetAnchor: string;
  relatedSentenceId?: string;
  audioText?: string;
  options?: QuizOption[];
  words?: string[];
  safeHintContext: string;
  forbiddenTokens?: string[];
  explanationZh?: string;
}

export interface VocabItem {
  id: string;
  targetAnchor: string;
  word: string;
  stressedDisplay: string;
  phonetic: string;
  partOfSpeech: string;
  meaningZh: string;
  exampleEn: string;
  exampleZh: string;
  emoji: string;
}

export interface ChunkItem {
  id: string;
  targetAnchor: string;
  chunkEn: string;
  chunkZh: string;
  stressedWords: string[];
  exampleEn: string;
  exampleZh: string;
  usageTipZh: string;
}

export interface PronunciationRule {
  id: string;
  targetAnchor: string;
  titleZh: string;
  ruleZh: string;
  sampleEn: string;
  sampleZh: string;
  stressedWords: string[];
}

export interface SpeakingTurn {
  id: string;
  round: number;
  aiPromptEn: string;
  aiPromptZh: string;
  quickReplies: string[];
  coachTipZh: string;
}

export interface SentenceItem {
  id: string;
  index: number;
  startMs: number;
  endMs: number;
  speaker?: string;
  textEn: string;
  textZh: string;
}

export type LessonSource = 'builtin' | 'local_import' | 'remote';

export interface Lesson {
  id: string;
  unitId: string;
  title: string;
  subtitle?: string;
  audioUrl: string;
  durationMs: number;
  sentences: SentenceItem[];
  source: LessonSource;
}

export interface Unit {
  id: string;
  code: string;
  title: string;
  description?: string;
  lessons: Lesson[];
}

export type TriggerLevel = 'L0' | 'L1' | 'L2' | 'L3';

export type ForegroundMode =
  | 'idle'
  | 'instruction'
  | 'imitation'
  | 'quiz'
  | 'expression'
  | 'dialogue';

export type StudentState =
  | 'normal'
  | 'thinking'
  | 'stuck'
  | 'distracted'
  | 'posture_alert'
  | 'declined';

export type TriggerSource =
  | 'textbook_task'
  | 'student_request'
  | 'supervisor_proactive';

export type FeedbackOrigin = 'in_mode_normal' | 'supervisor_proactive';

export type InterventionCommandType =
  | 'slow_down_075'
  | 'step_down_imitation'
  | 'switch_to_chunks'
  | 'locate_sentence'
  | 'insert_starter'
  | 'simplify_dialogue';

export interface InterventionCommand {
  type: InterventionCommandType;
  label: string;
  payload?: string;
}
