import type { Lesson } from './api';

// Synchronous writes also cover an immediate reload. A confirmed account and
// the exact server-issued lesson and task IDs are needed to open any draft.
const prefix = 'wk.classroom.draft.';
const key = (lesson: Lesson) => prefix + lesson.id + '.' + lesson.task;
export const editable = (lesson: Lesson) =>
  lesson.track === 'writing' &&
  !lesson.graded &&
  (lesson.status === 'running' || lesson.status === 'paused');

export function readDraft(lesson: Lesson) {
  const fallback = lesson.exercise.response === 'essay' ? (lesson.exercise.draft ?? '') : '';
  if (!editable(lesson)) return fallback;
  try {
    const record = JSON.parse(sessionStorage.getItem(key(lesson)) ?? 'null');
    if (record?.expires > Date.now() && typeof record.value === 'string' && record.value.length <= 3000)
      return record.value as string;
  } catch {
    // Storage may be disabled. Submitted drafts still come from the server.
  }
  return fallback;
}

export function saveDraft(lesson: Lesson, value: string) {
  if (!editable(lesson)) return true;
  try {
    sessionStorage.setItem(key(lesson), JSON.stringify({ value, expires: Date.now() + 12 * 3600_000 }));
    return true;
  } catch {
    return false;
  }
}

// A form clue must survive a reload. Only this task's opaque key and a
// boolean are stored. Logout and task completion share the draft cleanup.
export function audioClue(lesson: Lesson, mark = false) {
  if (!lesson.exercise.answer_audio || lesson.graded) return false;
  try {
    if (mark) sessionStorage.setItem(key(lesson), 'played');
    return sessionStorage.getItem(key(lesson)) === 'played';
  } catch {
    return false;
  }
}

export function clearDrafts(lesson?: Lesson) {
  try {
    if (lesson) sessionStorage.removeItem(key(lesson));
    else for (const k of Object.keys(sessionStorage)) if (k.startsWith(prefix)) sessionStorage.removeItem(k);
  } catch {
    // Browser storage is unavailable.
  }
}
