import { useEffect, useRef, useState } from 'react';
import { prepareVoice, type Lesson } from './api';

// Consent belongs to this open lesson only. Nothing goes into preferences,
// local storage, the model configuration or the robot command queue.
export function useLessonVoice(lesson: Lesson, initial: boolean, conflict: boolean) {
  const [enabled, setEnabled] = useState(initial);
  const [failed, setFailed] = useState(false);
  const [note, setNote] = useState('');
  const { id, mandatory_done: done } = lesson;
  const version = useRef(lesson.version);
  version.current = lesson.version;
  const available =
    lesson.track === 'speaking' &&
    lesson.status === 'running' &&
    !lesson.quiet &&
    !conflict &&
    done < lesson.mandatory_total;

  function toggle(on: boolean) {
    setNote('');
    setFailed(false);
    setEnabled(on);
  }

  useEffect(() => {
    if (!available) {
      toggle(false);
      return;
    }
    if (!enabled || failed) return;
    const controller = new AbortController();
    const { signal } = controller;
    setNote('正在准备教材语音…');
    const timer = window.setTimeout(async () => {
      try {
        const result = await prepareVoice(id, version.current, signal);
        if (signal.aborted) return;
        if (result.stopped) {
          toggle(false);
        } else if (result.total && result.ready === result.total) {
          setNote('已备好 ' + result.ready + ' 句教材语音');
        } else {
          setNote('部分语音暂未备好，仍可继续答题。');
          setFailed(true);
        }
      } catch {
        if (signal.aborted) return;
        setNote('语音准备中断，仍可继续答题。');
        setFailed(true);
      }
    }, 0);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
    // Help, corrections and supplementary exercises do not move the window.
  }, [id, done, available, enabled, failed]);

  return { available, enabled, note, failed, toggle };
}

export type VoicePreparation = ReturnType<typeof useLessonVoice>;
