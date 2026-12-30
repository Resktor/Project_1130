import { SESSION_EXPIRED } from './account';
import type { Materials } from '../speaking/session';
import { buildLlmOverride, isGlobalLlmEnabled, loadLlmConfig } from '../../agent/llmClient';
import { BackendError, requestJson } from '../../api/backendClient';

// Server-registered course formats share the same answer controls.
export type Track = string;
export type Difficulty = 'easy' | 'normal' | 'hard';
export type Interest = 'campus' | 'sports' | 'arts' | 'technology';
export type Preferences = {
  interest: Interest;
  minutes: number;
  quiet: boolean;
  proactive: boolean;
};
export type Book = {
  id: string;
  title: string;
  edition: string;
  subtitle: string;
  chapters: Course[];
};
type OngoingLesson = {
  id: string;
  status: string;
  mandatory_done: number | null;
  mandatory_total: number | null;
  extra_total: number | null;
};
export type Course = {
  book: string;
  unit: string;
  track: Track;
  track_label?: string;
  legacy_entry?: boolean;
  code: string;
  title: string;
  description: string;
  required_count: number;
  revision: string;
  preferences: Partial<Preferences>;
  memory: {
    priorities: string[];
    mastered: string[];
    independent: number;
    attempts: number;
    due?: string[];
    upcoming?: { label: string; at: number }[];
  };
  session: OngoingLesson | null;
  other_sessions?: OngoingLesson[];
  review_id: string | null;
};
export type Outcome = 'independent' | 'revised' | 'assisted' | 'failed' | 'skipped' | 'withdrawn';
export type Point = 'T' | 'H' | 'R';
export type Exercise = {
  response: 'text' | 'select' | 'sequence' | 'stress' | 'roles' | 'fields' | 'essay';
  choices: { id: string; label: string; sublabel?: string; badge?: string }[];
  fields: string[];
  select_count?: number;
  draft?: string;
  prompt?: string;
  pointing: boolean;
  map?: Pick<Materials, 'nodes' | 'routes'>;
  closed?: Point;
  source: string;
  target: string;
  passage: string;
  question: string;
  instruction: string;
  original?: string;
  scene?: string;
  audio?: { url: string; start: number; end: number | null };
  listening_check?: boolean;
  answer_audio?: boolean;
  practice_conditions?: boolean;
  routes?: { id: Point; name: string; meters: number; seconds: number; side: string; stairs: boolean }[];
  origin: 'textbook' | 'model';
  notice: string;
  can_read: boolean;
  can_listen?: boolean;
  auto_submit_confidence?: number;
};
export type RecognizedAnswer = { eventId: string; confidence: number; task: string };
export type Lesson = {
  id: string;
  version: number;
  status: 'running' | 'paused' | 'completed' | 'stopped';
  title: string;
  task: string;
  book_title: string;
  course: Preferences & { book: string; unit: string };
  track: Track;
  quiet: boolean;
  use_model: boolean;
  book_revision: string;
  level: Difficulty;
  number: number;
  total: number;
  mandatory_done: number;
  mandatory_total: number;
  extra_total: number;
  required_id: string | null;
  essay?: string;
  essay_is_draft?: boolean;
  reason: string;
  target: string;
  exercise: Exercise;
  feedback: string;
  clarification?: string;
  invitation: boolean;
  invitation_text?: string;
  invite_after: number | null;
  graded: boolean;
  assisted: boolean;
  attempts: number;
  example?: string;
  outcome?: Outcome;
  robot: { mode: string; line?: string; expression: string; error?: string };
  learning: Course['memory'];
  rounds: { outcome: Outcome; label: string; required_id: string | null }[];
};

export type Action =
  | 'ask'
  | 'invite'
  | 'dismiss'
  | 'answer'
  | 'help'
  | 'next'
  | 'change'
  | 'skip'
  | 'repeat'
  | 'pause'
  | 'resume'
  | 'stop'
  | 'quiet_on'
  | 'quiet_off';

export function randomId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(32)), (v) => v.toString(16).padStart(2, '0')).join(
    '',
  );
}

export const tabletOutput =
  typeof document !== 'undefined' && !!document.querySelector('meta[name="wk-tablet-output"]');

export type SpeakerState = {
  state: 'idle' | 'unpaired' | 'ready' | 'busy' | 'unknown' | 'offline' | 'certificate' | 'rejected';
  battery?: number;
};

export const checkSpeaker = (action: 'status' | 'connect' | 'disconnect', signal?: AbortSignal) =>
  send<SpeakerState>('output/' + action, action === 'status' ? undefined : {}, signal);

export async function localClip(voice: string, signal: AbortSignal, lesson?: Lesson) {
  const params = lesson ? '?sid=' + encodeURIComponent(lesson.id) + '&version=' + lesson.version : '';
  const result = await fetch('/api/classroom/output/clip/' + encodeURIComponent(voice) + params, {
    signal, cache: 'no-store', credentials: 'same-origin', headers: { 'X-Classroom': 'learning' },
  });
  if (result.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED));
  if (!result.ok || !result.headers.get('Content-Type')?.startsWith('audio/wav')) {
    throw new Error('Local clip unavailable');
  }
  return result.blob();
}

async function send<T>(path: string, data?: object, signal?: AbortSignal) {
  try {
    return await requestJson<T>('/api/classroom/' + path, {
      method: data ? 'POST' : 'GET',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'X-Classroom': path.endsWith('/robot') ? 'speaking' : 'learning' },
      body: data ? JSON.stringify(data) : undefined,
      timeoutMs: path.endsWith('/prepare-voice') ? 100000 : /\/(robot|send)$/.test(path) ? 65000 : 20000,
      signal,
    });
  } catch (err) {
    if (err instanceof BackendError && err.status === 401 && path !== 'login') {
      window.dispatchEvent(new Event(SESSION_EXPIRED));
    }
    throw err;
  }
}

export const whoAmI = (signal?: AbortSignal) => send<{ alias: string | null }>('me', undefined, signal);
export const authenticate = (register: boolean, alias: string, password: string, remember: boolean) =>
  send<{ alias: string }>(register ? 'register' : 'login', { alias, password, remember });
export async function signOut() {
  try {
    await send('logout', {});
  } catch (err) {
    // An interrupted response may follow a successful revocation. Only
    // discard the local session once the server confirms it is gone.
    const session = await whoAmI();
    if (session.alias !== null) throw err;
  }
}

function generation(enabled: boolean) {
  if (!enabled || !isGlobalLlmEnabled()) return { use_model: false };
  return { use_model: true, connection: buildLlmOverride(loadLlmConfig()) };
}

export const getCourses = (signal?: AbortSignal) =>
  send<{ books: Book[]; notices?: string[] }>('courses', undefined, signal);
export const getLesson = (id: string, signal?: AbortSignal) => {
  if (!/^[0-9a-f]{32}$/.test(id)) throw Error('课堂链接无效');
  return send<Lesson>('lessons/' + id, undefined, signal);
};
export function startLesson(book: string, unit: string, prefs: Preferences, model: boolean) {
  return send<Lesson>('lessons', { course: { book, unit, ...prefs }, ...generation(model) });
}
export function submitTurn(
  lesson: Lesson,
  action: Action,
  answer = '',
  pointing?: Point,
  consult = false,
  speech?: RecognizedAnswer,
  playedTask?: string,
) {
  const generate = (['next', 'change'].includes(action) || (action === 'ask' && consult)) && lesson.use_model;
  return send<Lesson>('lessons/' + lesson.id + '/turns', {
    event_id: speech?.eventId ?? randomId(),
    recognition: speech && { task: speech.task, confidence: speech.confidence },
    played_task: playedTask,
    version: lesson.version,
    action,
    answer,
    pointing,
    ...generation(generate),
  });
}
export const prepareVoice = (id: string, version: number, signal: AbortSignal) =>
  send<{ ready: number; total: number; stopped: boolean }>(
    'lessons/' + id + '/prepare-voice',
    { version, online_voice: true },
    signal,
  );

export type TabletReceipt = {
  voices?: string[];
  status: 'idle' | 'claimed' | 'completed' | 'unconfirmed';
  seq: number;
  channel?: 'face' | 'voice';
  face?: 'completed' | 'not_sent' | 'unconfirmed';
  voice?: 'completed' | 'not_sent' | 'silent' | 'unconfirmed';
};
const outputPath = (lesson: Lesson) => 'output/lessons/' + lesson.id;
export const readReceipt = (lesson: Lesson) =>
  send<TabletReceipt>(outputPath(lesson) + '/receipt?version=' + lesson.version);
export const sendMedia = (lesson: Lesson, previous: number, voice: string | null) =>
  send<TabletReceipt>(outputPath(lesson) + '/send', { version: lesson.version, voice, previous });

export function dispatch(lesson: Lesson, voice: boolean) {
  return send<{ status: string }>('lessons/' + lesson.id + '/robot', {
    version: lesson.version,
    channel: voice ? 'voice' : 'face',
    online_voice: voice,
  });
}

export const outcomes: Record<Outcome, string> = {
  independent: '独立完成',
  revised: '自行修正',
  assisted: '受助完成',
  failed: '仍需练习',
  skipped: '已跳过',
  withdrawn: '判定已排除',
};
export const evidenceLabels = { ...outcomes, miss: '未完成 · 首次错答' };

export type Exclusion = 'grading' | 'recognition' | 'device' | 'accidental';
export type Evidence = {
  seq: number;
  sid: string;
  instance: string;
  number: number | null;
  required_id: string | null;
  label: string;
  outcome: Exclude<Outcome, 'skipped' | 'withdrawn'> | 'miss';
  created: number;
  excluded_at: number | null;
  reason: Exclusion | null;
};
export type ChapterHistory = {
  records: Evidence[];
  review: { targets: number; reviewed: number; independent: number; relapses: number; help_requests: number };
  invitations: { offered: number; dismissed: number };
  revision: number;
  learning: Course['memory'];
  next: number | null;
};
const memoryPath = (unit: string) => 'memory/' + encodeURIComponent(unit);
export const getEvidence = (unit: string, before?: number, signal?: AbortSignal) =>
  send<ChapterHistory>(memoryPath(unit) + (before ? '?before=' + before : ''), undefined, signal);
export const excludeGrade = (unit: string, revision: number, row: Evidence, reason: Exclusion) =>
  send(memoryPath(unit) + '/exclude', { revision, sid: row.sid, instance: row.instance, reason });
export const clearMemory = (unit: string, revision: number, password: string, includeWork: boolean) =>
  send(memoryPath(unit) + '/clear', { revision, password, scope: includeWork ? 'chapter' : 'learning' });
