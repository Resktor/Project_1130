import { useEffect, useRef, useState } from 'react';
import { audioClue } from './drafts';
import { BackendError, toFriendlyMessage } from '../../api/backendClient';
import {
  dispatch,
  getLesson,
  submitTurn,
  type Action,
  type Lesson,
  type Point,
  type RecognizedAnswer,
} from './api';

type Intent = { action: Action; text: string; point?: Point; consult: boolean; playedTask?: string };

export function useLessonTurns(
  lesson: Lesson,
  point: Point | undefined,
  hasDraft: boolean,
  show: (next: Lesson, automatic?: boolean) => void,
  retry: () => void,
) {
  const [busy, setBusy] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState('');
  const [deviceUnconfirmed, setDeviceUnconfirmed] = useState(false);
  const [conflict, setConflict] = useState<Lesson>();
  const [playedTask, setPlayedTask] = useState<string>();
  const played = playedTask === lesson.task || audioClue(lesson);
  const locked = useRef<'invite' | 'user' | null>(null);
  const queued = useRef<Intent | null>(null);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
      queued.current = null;
    };
  }, []);
  useEffect(() => {
    setReceipt('');
    setDeviceUnconfirmed(false);
  }, [lesson.version]);

  function synchronize(next: Lesson, silent: boolean) {
    if (!live.current) return;
    // Do not clear or move a draft to a different question behind the learner's back.
    if (
      !lesson.graded &&
      (lesson.status === 'running' || (lesson.status === 'paused' && hasDraft)) &&
      (next.task !== lesson.task || next.graded || next.status === 'stopped')
    ) {
      setConflict(next);
      setError('课堂已在其他页面更新。请先复制需要保留的内容，再同步进度。');
      return;
    }
    show(next);
    if (!silent)
      setError(
        next.version === lesson.version
          ? '本次操作未完成，请稍后重试。'
          : '已同步最新进度，输入已保留。请核对当前题目后继续。',
      );
  }

  async function act(action: Action, text = '', consult = false, speech?: RecognizedAnswer) {
    if (conflict || !live.current) return;
    // A spoken answer is valid for exactly one capture. Never queue it
    // behind a different version or bind it to a new map selection.
    if (speech && (locked.current || speech.task !== lesson.task || action !== 'answer')) return;
    let intent: Intent = {
      action,
      text,
      point: action === 'answer' ? point : undefined,
      consult,
      playedTask: action === 'answer' && played ? lesson.task : undefined,
    };
    if (locked.current) {
      // Idle offers keep the input enabled. Accept one explicit action while
      // the offer is outstanding and immediately disable duplicate submissions.
      if (locked.current === 'invite' && action !== 'invite' && !queued.current) {
        queued.current = intent;
        setBusy(true);
      }
      return;
    }
    const silent = action === 'invite';
    locked.current = silent ? 'invite' : 'user';
    if (silent) setInviting(true);
    else setBusy(true);
    setError('');
    let current = lesson;
    try {
      if (silent) {
        const offer = await submitTurn(lesson, 'invite');
        if (!live.current) return;
        if (
          offer.id !== lesson.id ||
          offer.task !== lesson.task ||
          offer.version !== lesson.version + 1 ||
          !offer.invitation ||
          offer.status !== 'running' ||
          offer.graded
        ) {
          synchronize(offer, !queued.current);
          return;
        }
        show(offer);
        if (!queued.current) return;
        current = offer;
        intent = queued.current;
        locked.current = 'user';
      }
      const next = await submitTurn(
        current,
        intent.action,
        intent.text,
        intent.point,
        intent.consult,
        speech,
        intent.playedTask,
      );
      if (!live.current) return;
      show(next, !!speech);
      if (!speech && next.status === 'running' && intent.action === 'answer' && !next.graded) retry();
    } catch (err) {
      if (!live.current) return;
      if (err instanceof BackendError && err.status === 409) {
        try {
          const fresh = await getLesson(lesson.id);
          synchronize(fresh, silent && !queued.current);
        } catch (refreshError) {
          if (live.current) setError(toFriendlyMessage(refreshError));
        }
      } else if (!silent || queued.current) setError(toFriendlyMessage(err));
    } finally {
      queued.current = null;
      locked.current = null;
      if (live.current) {
        setBusy(false);
        setInviting(false);
      }
    }
  }

  async function interact(voice: boolean) {
    // Physical commands must always come from a fresh explicit click.
    if (locked.current || conflict || receipt || lesson.quiet) return;
    locked.current = 'user';
    setBusy(true);
    setReceipt('正在等待悟空回执…');
    try {
      const result = await dispatch(lesson, voice);
      setDeviceUnconfirmed(result.status !== 'completed');
      setReceipt(
        result.status === 'completed' ? '悟空已完成。' : '未确认执行结果，请检查设备。你可以继续答题。',
      );
    } catch {
      setDeviceUnconfirmed(true);
      setReceipt('未收到真机确认。本轮不会重发，当前进度已保留。');
    } finally {
      locked.current = null;
      setBusy(false);
    }
  }

  function acceptUpdate() {
    if (!conflict) return;
    setConflict(undefined);
    setError('');
    show(conflict);
  }

  return {
    busy: busy || !!conflict,
    inviting,
    error,
    receipt,
    deviceUnconfirmed,
    conflict,
    acceptUpdate,
    played,
    markPlayed: () => {
      setPlayedTask(lesson.task);
      audioClue(lesson, true);
    },
    act,
    interact,
  };
}
