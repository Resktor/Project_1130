import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { Lesson, Point, RecognizedAnswer } from './api';
import { listenOnce, supportsRobotMic } from './lessonMicrophone';

type Options = {
  lesson: Lesson;
  initial: boolean;
  point?: Point;
  busy: boolean;
  interrupted: boolean;
  error: string;
  typing: boolean;
  draft: string;
  fill: (text: string) => void;
  submit: (text: string, speech: RecognizedAnswer) => void;
};
type Notice =
  | { turn: string; phase: 'listening' | 'connecting' | 'posting' }
  | { task: string; phase: 'review' };
const overlays = 'dialog[open], [role="dialog"], .coach-ask[open], .robot-controls[open]';

// Only this mounted lesson owns permission. The browser keeps no reusable grant.
export function useLessonListening({
  lesson,
  initial,
  point,
  busy,
  interrupted,
  error,
  typing,
  draft,
  fill,
  submit,
}: Options) {
  const [enabled, setEnabled] = useState(initial && supportsRobotMic);
  const [notice, setNotice] = useState<Notice>();
  const [issue, setIssue] = useState('');
  const [heard, setHeard] = useState<{ task: string; version: number; text: string }>();
  const [covered, setCovered] = useState(false);
  const [textTask, setTextTask] = useState<string>();
  const [retry, setRetry] = useState(0);
  const cancel = useRef<(() => void) | undefined>(undefined);
  const latest = useRef({ fill, submit });
  latest.current = { fill, submit };
  const { task, version, exercise, status, quiet, graded } = lesson;
  const turn = task + '/' + version;
  const phase = notice && 'turn' in notice && notice.turn === turn ? notice.phase : undefined;
  const threshold = exercise.auto_submit_confidence;
  const available = lesson.track === 'speaking' && status === 'running' && !quiet && !interrupted;
  const waitingForPoint = exercise.pointing && !point;
  // Help advances the version, but only an explicit retry may reopen this task.
  const review = notice?.phase === 'review' && notice.task === task;
  const speaking = available && enabled && !!exercise.can_listen && !graded;
  const textMode = textTask === task || typing || !!draft;
  const eligible =
    speaking && !busy && !textMode && !review && phase !== 'posting' && !waitingForPoint && !covered;

  function disable(reason = '') {
    cancel.current?.();
    cancel.current = undefined;
    setEnabled(false);
    setNotice(undefined);
    setIssue(reason);
  }

  function enable() {
    if (!available || !supportsRobotMic || document.hidden || !document.hasFocus()) return;
    setIssue('');
    setNotice(undefined);
    setTextTask(undefined);
    setEnabled(true);
  }

  function typeInstead() {
    cancel.current?.();
    setTextTask(task);
    setHeard(undefined);
    setNotice(undefined);
  }

  function repeat() {
    latest.current.fill('');
    setTextTask(undefined);
    setHeard(undefined);
    setNotice(undefined);
    setRetry((old) => old + 1);
  }

  useLayoutEffect(() => {
    if (enabled && (!available || document.hidden || !document.hasFocus())) disable();
  }, [available, enabled]);

  useLayoutEffect(() => {
    if (error) disable();
  }, [error]);

  useLayoutEffect(() => {
    if (!enabled) return;
    function leave() {
      disable('课堂已失焦，自动收音已关闭。');
    }
    const hide = () => {
      if (document.hidden) leave();
    };
    const observe = () => {
      const dialog = document.querySelector('dialog[open], [role="dialog"]');
      if (dialog) return disable('已关闭自动收音。');
      setCovered(!!document.querySelector(overlays));
    };
    observe();
    const observer = new MutationObserver(observe);
    observer.observe(document.body, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ['open'],
    });
    window.addEventListener('blur', leave);
    window.addEventListener('pagehide', leave);
    document.addEventListener('visibilitychange', hide);
    return () => {
      observer.disconnect();
      window.removeEventListener('blur', leave);
      window.removeEventListener('pagehide', leave);
      document.removeEventListener('visibilitychange', hide);
    };
  }, [enabled]);

  useLayoutEffect(() => {
    if (!eligible) return;
    // A new route, a closed help panel or a new attempt needs a fresh stream.
    setNotice(undefined);
    if (!threshold || !Number.isFinite(threshold) || threshold <= 0 || threshold > 1) {
      disable('当前课堂不支持自动提交，请使用文字回答。');
      return;
    }
    let current = true;
    const visible = () =>
      current && !document.hidden && document.hasFocus() && !document.querySelector(overlays);
    const timer = window.setTimeout(
      () => {
        if (!visible()) return;
        setNotice({ turn, phase: 'connecting' });
        cancel.current = listenOnce({
          lesson,
          point,
          automatic: true,
          ready: () => {
            if (visible()) setNotice({ turn, phase: 'listening' });
          },
          fail: (note) => {
            if (current) disable(note + ' 自动收音已关闭。');
          },
          unclear: () => {
            if (!visible()) return;
            cancel.current = undefined;
            setNotice({ task, phase: 'review' });
          },
          result: ({ text, confidence, eventId }) => {
            if (!visible()) return;
            cancel.current = undefined;
            latest.current.fill(text);
            if (confidence < threshold) {
              setNotice({ task, phase: 'review' });
              return;
            }
            setNotice({ turn, phase: 'posting' });
            setHeard({ task, version: version + 1, text });
            latest.current.submit(text, { eventId, task, confidence });
          },
        });
      },
      lesson.feedback ? 1600 : 250,
    );
    return () => {
      current = false;
      window.clearTimeout(timer);
      cancel.current?.();
      cancel.current = undefined;
    };
  }, [eligible, turn, lesson, point, retry, task, version, threshold]);

  useEffect(() => {
    setIssue('');
    setHeard(undefined);
  }, [task]);

  return {
    enabled,
    speaking,
    typeInstead,
    textMode,
    enable,
    disable,
    issue,
    review,
    repeat,
    covered,
    waitingForPoint,
    heard: heard?.task === task && heard.version === version ? heard.text : '',
    listening: eligible && phase === 'listening',
    posting: phase === 'posting',
  };
}
export type LessonListening = ReturnType<typeof useLessonListening>;
