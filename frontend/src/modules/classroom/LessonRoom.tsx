import { clearDrafts, editable, readDraft, saveDraft } from './drafts';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BookOpenCheck,
  CirclePause,
  CircleStop,
  Lightbulb,
  Loader2,
  Play,
  RefreshCw,
  Send,
  SkipForward,
  Sparkles,
  Trophy,
} from 'lucide-react';
import { useLessonTurns } from './useLessonTurns';
import { useLessonVoice } from './useLessonVoice';
import { outcomes, tabletOutput, type Lesson, type Outcome, type Point } from './api';
import { Companion } from './Artwork';
import { LessonMaterial } from './LessonMaterial';
import { LessonCoach } from './LessonCoach';
import { VoiceAnswer, ListeningStatus } from './VoiceAnswer';
import { useLessonListening } from './useLessonListening';
import { AnswerInput, completeInput } from './AnswerInput';

function Feedback({ lesson, clarify = false }: { lesson: Lesson; clarify?: boolean }) {
  if (!lesson.feedback) return null;
  const outcome = lesson.outcome;
  return (
    <div className={'lesson-feedback ' + (outcome || 'hint')} role="status">
      <strong>
        {outcome ? outcomes[outcome] : clarify ? '请再确认' : lesson.assisted ? '悟空提示' : '再想一想'}
      </strong>
      <p>{lesson.feedback}</p>
      {lesson.example && (
        <p className="lesson-example">
          示范回答　<span lang="en">{lesson.example}</span>
        </p>
      )}
    </div>
  );
}

function Summary({ lesson, home, records }: { lesson: Lesson; home: () => void; records: boolean }) {
  const count = (key: Outcome) => lesson.rounds.filter((r) => r.outcome === key).length;
  return (
    <main className="student-space">
      <section className="lesson-summary">
        <div className="class-row">
          <span className="class-eyebrow">
            <Trophy size={20} />
            LESSON REVIEW
          </span>
          <Companion face="grin" />
        </div>
        <h1>本次学习小结</h1>
        <p>
          {lesson.book_title}　/　{lesson.title}　·　教材 {lesson.mandatory_done} 项，另加练{' '}
          {lesson.extra_total} 项
        </p>
        {lesson.exercise.notice && (
          <p role="status" className="class-note">
            {lesson.exercise.notice}
          </p>
        )}
        {lesson.essay && (
          <details className="essay-review" open>
            <summary>{lesson.essay_is_draft ? '我的作文草稿 · 格式仍需修改' : '我的作文'}</summary>
            <p lang="en">{lesson.essay}</p>
            <a
              className="class-link"
              href={'data:text/plain;charset=utf-8,' + encodeURIComponent(lesson.essay)}
              download={lesson.essay_is_draft ? '英语作文草稿.txt' : '我的英语作文.txt'}
            >
              {lesson.essay_is_draft ? '导出草稿' : '导出全文'}
            </a>
          </details>
        )}
        <Feedback lesson={lesson} />
        <dl className="course-stats">
          {(Object.keys(outcomes) as Outcome[])
            .filter((key) => key !== 'withdrawn' || count(key))
            .map((key) => (
              <div key={key}>
                <dt>{outcomes[key]}</dt>
                <dd>{count(key)}</dd>
              </div>
            ))}
        </dl>
        <ol>
          {lesson.rounds.map((round, i) => (
            <li key={i}>
              <div>
                {i + 1}.　{!round.required_id && <small>加练　</small>}
                {round.label}
              </div>
              <span>{outcomes[round.outcome]}</span>
            </li>
          ))}
        </ol>
        <p className="review-note">
          {lesson.learning.priorities.length
            ? '下次优先练习「' +
              lesson.learning.priorities.join('、') +
              '」。不同课次换题后独立完成，就可以逐步解除重点。'
            : '本次练习已保存。悟空会根据你的学习记录安排下次任务。'}
        </p>
        {lesson.learning.upcoming?.length ? (
          <p className="review-note">
            下次复测建议　
            {lesson.learning.upcoming
              .map((item) => item.label + ' · ' + new Date(item.at * 1000).toLocaleDateString('zh-CN'))
              .join('，')}
          </p>
        ) : null}
        <button className="class-primary wide" onClick={home}>
          <BookOpenCheck size={19} />
          {records ? '返回学习记录' : '返回课程目录'}
        </button>
      </section>
    </main>
  );
}

type Props = {
  lesson: Lesson;
  update: (lesson: Lesson) => void;
  home: () => void;
  records: boolean;
  prepareOnEntry: boolean;
  listenOnEntry: boolean;
};

export function LessonRoom({ lesson, update, home, records, prepareOnEntry, listenOnEntry }: Props) {
  const [draft, setDraft] = useState(() => readDraft(lesson));
  const [localSave, setLocalSave] = useState<boolean>();
  const [point, setPoint] = useState<Point>();
  const [editing, setEditing] = useState(false);
  const [playing, setPlaying] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const advance = useRef<HTMLButtonElement>(null);
  const beforeEdit = useRef<{ task: string; width: number; height: number } | null>(null);
  const [submittedTask, setSubmittedTask] = useState<string>();
  const stop = useRef<HTMLDialogElement>(null);
  const { exercise, task, graded, status } = lesson;
  const required = !!lesson.required_id;
  const ready = completeInput(exercise, draft) && (!exercise.pointing || !!point);
  const coreIndex = lesson.mandatory_done + (required && !graded ? 1 : 0);
  const settling = submittedTask === task;

  // The keyboard and the answer response finish independently. Expose one
  // stable touch target, never a button which jumps as the viewport grows.
  useLayoutEffect(() => {
    if (!graded || !settling || status !== 'running') return;
    const prior = beforeEdit.current;
    const viewport = window.visualViewport;
    let frame = 0;
    const reveal = () => {
      advance.current?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      setSubmittedTask(undefined);
    };
    const resized = () => {
      cancelAnimationFrame(frame);
      if (
        prior?.task === task &&
        prior.width === window.innerWidth &&
        (viewport?.height ?? window.innerHeight) < prior.height - 1
      ) return;
      frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(reveal);
      });
    };
    resized();
    window.addEventListener('resize', resized);
    viewport?.addEventListener('resize', resized);
    // A split-screen resize may never restore the original height.
    const fallback = window.setTimeout(reveal, 600);
    return () => {
      window.clearTimeout(fallback);
      cancelAnimationFrame(frame);
      window.removeEventListener('resize', resized);
      viewport?.removeEventListener('resize', resized);
    };
  }, [graded, settling, status, task]);

  useEffect(() => {
    document.querySelector('.course-module-canvas')?.scrollTo({ top: 0 });
  }, [task, status]);

  function show(next: Lesson, automatic = false) {
    if (next.task !== task || next.graded || next.status === 'stopped') {
      clearDrafts(lesson);
      setLocalSave(undefined);
    }
    if (next.status === 'stopped') {
      home();
      return;
    }
    if (next.task !== task) {
      setDraft(readDraft(next));
      setPoint(undefined);
      setEditing(false);
    }
    // An understood transcript can still need clarification. Once the
    // server acknowledges it, show it with the feedback and yield the mic
    // again even when the teacher did not count an attempt.
    if (
      automatic &&
      next.status === 'running' &&
      !next.graded &&
      next.task === task &&
      next.version > lesson.version
    ) {
      setDraft('');
    }
    if (next.graded) setEditing(false);
    update(next);
  }

  const {
    busy,
    inviting,
    error,
    receipt,
    deviceUnconfirmed,
    conflict,
    acceptUpdate,
    act,
    interact,
    played,
    markPlayed,
  } = useLessonTurns(lesson, point, !!draft.trim(), show, () =>
    requestAnimationFrame(() => {
      field.current?.focus();
      field.current?.select();
    }),
  );

  const preparation = useLessonVoice(lesson, prepareOnEntry, !!conflict);
  const mic = useLessonListening({
    lesson,
    point,
    initial: listenOnEntry,
    busy: busy || inviting || playing,
    interrupted: !!conflict || deviceUnconfirmed,
    error,
    typing: editing,
    draft,
    fill: setDraft,
    submit: (text, speech) => void act('answer', text, false, speech),
  });
  const handsFree = mic.speaking && !mic.review && !mic.textMode;
  const actionRef = useRef(act);
  actionRef.current = act;
  useEffect(() => {
    // Only a visible, idle tablet may request a non-graded hint invitation.
    const after = lesson.invite_after;
    if (
      after == null ||
      mic.enabled ||
      busy ||
      editing ||
      playing ||
      draft ||
      point ||
      error ||
      lesson.quiet ||
      graded ||
      status !== 'running'
    )
      return;
    let timer = 0;
    const arm = () => {
      window.clearTimeout(timer);
      if (document.hidden) return;
      timer = window.setTimeout(
        () => {
          if (
            document.hidden ||
            document.querySelector(
              'dialog[open], input:focus, textarea:focus, .coach-ask[open], .robot-controls[open]',
            )
          )
            return;
          void actionRef.current('invite');
        },
        Math.max(after * 1000 + 250, lesson.learning.priorities.includes(lesson.target) ? 3000 : 20000),
      );
    };
    arm();
    const events = ['visibilitychange', 'pointerdown', 'keydown', 'focusout'];
    for (const name of events) document.addEventListener(name, arm);
    return () => {
      window.clearTimeout(timer);
      for (const name of events) document.removeEventListener(name, arm);
    };
  }, [lesson, editing, playing, busy, draft, point, error, graded, status, mic.enabled]);

  if (status === 'completed') return <Summary lesson={lesson} home={home} records={records} />;
  if (status === 'paused')
    return (
      <main className="student-space">
        <section className="lesson-summary paused">
          <Companion face="silent" />
          <h1>课堂已暂停</h1>
          <p>
            {lesson.title}　·　教材进度 {lesson.mandatory_done} / {lesson.mandatory_total}
          </p>
          {error && (
            <p role="alert" className="class-alert">
              {error}
            </p>
          )}
          {conflict && (
            <textarea
              className="w-full rounded-xl border p-3"
              aria-label="暂停前未提交的内容"
              readOnly
              rows={5}
              value={draft}
            />
          )}
          <div className="book-actions">
            <button className="class-secondary" disabled={busy} onClick={home}>
              {records ? '返回学习记录' : '返回课程目录'}
            </button>
            {conflict ? (
              <button className="class-primary" onClick={acceptUpdate}>
                同步进度
              </button>
            ) : (
              <button className="class-primary" disabled={busy} onClick={() => void act('resume')}>
                <Play size={18} />
                继续学习
              </button>
            )}
          </div>
        </section>
      </main>
    );
  return (
    <main className="student-space lesson-room">
      <header className="lesson-bar">
        <button className="class-link" onClick={home} disabled={busy}>
          <ArrowLeft size={18} />
          {records ? '返回学习记录' : '返回目录'}
        </button>
        <h1>{lesson.title}</h1>
        <div className="lesson-controls">
          <button
            type="button"
            className="class-link muted"
            disabled={busy}
            onClick={() => void act('pause')}
          >
            <CirclePause size={17} />
            暂停
          </button>
          <button
            type="button"
            className="class-link muted"
            disabled={busy}
            onClick={() => stop.current?.showModal()}
          >
            <CircleStop size={17} />
            结束
          </button>
        </div>
      </header>
      <div className="lesson-grid">
        <section
          className="exercise-card"
          aria-busy={busy}
          data-dismiss-keyboard={lesson.track === 'speaking' && (graded || (settling && busy)) ? '' : undefined}
        >
          <div className="lesson-progress">
            <strong>
              教材 {coreIndex} / {lesson.mandatory_total}
            </strong>
            <div
              role="progressbar"
              aria-label="已完成教材任务"
              aria-valuemin={0}
              aria-valuenow={lesson.mandatory_done}
              aria-valuemax={lesson.mandatory_total}
            >
              {Array.from({ length: lesson.mandatory_total }, (_, i) => (
                <i
                  key={i}
                  className={i < lesson.mandatory_done ? 'filled' : i < coreIndex ? 'current' : ''}
                />
              ))}
            </div>
            <span>{lesson.extra_total ? '另加练 ' + lesson.extra_total + ' 项' : '按教材学习'}</span>
          </div>
          <div className="exercise-title">
            <h2>
              {!required && <small>加练</small>}
              {lesson.target}
            </h2>
            <span>
              <Sparkles size={15} />
              {required
                ? exercise.origin === 'model'
                  ? '教材原题 · 模型引导'
                  : '教材必做'
                : exercise.origin === 'model'
                  ? '模型辅助加练'
                  : '变式练习'}
            </span>
          </div>
          {exercise.notice && (
            <p role="status" className="class-note">
              {exercise.notice}
            </p>
          )}
          <LessonMaterial
            key={task}
            item={exercise}
            playing={playing}
            setPlaying={setPlaying}
            played={played}
            markPlayed={graded ? undefined : markPlayed}
            disabled={busy}
            point={point}
            setPoint={(value) => {
              if (!graded) setPoint(value);
            }}
          />
          <div className="exercise-question">
            <h3 id="task-question">{exercise.question}</h3>
            <p id="task-instruction">{exercise.instruction}</p>
          </div>
          {mic.heard && lesson.feedback && (
            <p className="class-note heard-answer">
              悟空听到「<span lang="en">{mic.heard}</span>」
            </p>
          )}
          <Feedback lesson={lesson} clarify={!!mic.heard && !lesson.attempts} />
          {error && (
            <p className="class-alert" role="alert">
              {error}
              {conflict && (
                <button type="button" className="class-link" onClick={acceptUpdate}>
                  同步进度
                </button>
              )}
            </p>
          )}
          {graded ? (
            <div className="exercise-actions">
              {lesson.total > lesson.number &&
                lesson.rounds.at(-1)?.outcome !== 'independent' &&
                required && <span className="class-note">已保存本题结果，教材任务全部保留。</span>}
              <button
                ref={advance}
                className="class-primary lesson-next"
                style={settling ? { visibility: 'hidden' } : undefined}
                disabled={busy || playing || settling}
                onClick={() => void act('next')}
              >
                {busy ? <Loader2 className="animate-spin" size={18} /> : <ArrowRight size={18} />}下一题
              </button>
            </div>
          ) : (
            <form
              className={handsFree ? 'hands-free' : undefined}
              onSubmit={(event) => {
                event.preventDefault();
                if (!ready || busy || playing) return;
                if (lesson.track === 'speaking' && field.current) {
                  field.current.blur();
                  setSubmittedTask(task);
                }
                void act('answer', draft.trim());
              }}
              onFocus={(event) => {
                if (event.target.matches('textarea') && lesson.track === 'speaking') {
                  const last = beforeEdit.current;
                  const width = window.innerWidth;
                  const height = window.visualViewport?.height ?? window.innerHeight;
                  beforeEdit.current = {
                    task,
                    width,
                    height: last?.task === task && last.width === width ? Math.max(last.height, height) : height,
                  };
                }
                setEditing(!event.target.closest('button'));
              }}
              onBlur={() => setEditing(false)}
            >
              <ListeningStatus mic={mic} hasDraft={!!draft} />
              {!handsFree && !mic.posting && (
                <AnswerInput
                  item={exercise}
                  value={draft}
                  onChange={(value) => {
                    setDraft(value);
                    if (editable(lesson)) setLocalSave(saveDraft(lesson, value));
                  }}
                  field={field}
                  busy={busy}
                  writing={lesson.track === 'writing'}
                />
              )}
              {localSave !== undefined && (
                <p className="class-note" role="status">
                  {localSave
                    ? '未提交的编辑暂存在本标签页，退出登录时清除。'
                    : '浏览器无法暂存编辑，请先提交再刷新。'}
                </p>
              )}
              <div className="exercise-actions">
                <div className="action-tools">
                  <button
                    type="button"
                    className="class-link"
                    disabled={busy || playing}
                    onClick={() => void act('help')}
                  >
                    <Lightbulb size={17} />
                    提示
                  </button>
                  {!required && (
                    <>
                      <button
                        type="button"
                        className="class-link muted"
                        disabled={busy || playing}
                        onClick={() => void act('change')}
                      >
                        <RefreshCw size={16} />
                        换一题
                      </button>
                      <button
                        type="button"
                        className="class-link muted"
                        disabled={busy || playing}
                        onClick={() => void act('skip')}
                      >
                        <SkipForward size={17} />
                        跳过加练
                      </button>
                    </>
                  )}
                </div>
                {handsFree ? (
                  <button
                    type="button"
                    className="class-secondary"
                    disabled={busy}
                    onClick={() => {
                      mic.typeInstead();
                      requestAnimationFrame(() => field.current?.focus());
                    }}
                  >
                    改用文字
                  </button>
                ) : mic.posting ? null : (
                  <button className="class-primary" type="submit" disabled={busy || playing || !ready}>
                    {busy ? <Loader2 className="animate-spin" size={18} /> : <Send size={17} />}
                    {mic.review ? '确认提交' : lesson.attempts ? '再次提交' : '提交回答'}
                  </button>
                )}
              </div>
            </form>
          )}
        </section>
        <LessonCoach
          key={task}
          preparation={preparation}
          automatic={mic.enabled}
          microphone={
            tabletOutput ? null : mic.enabled && !mic.speaking ? (
              <button type="button" className="class-link" onClick={() => mic.disable()}>
                关闭自动收音
              </button>
            ) : (
              exercise.can_listen &&
              !mic.enabled && (
                <VoiceAnswer
                  key={lesson.version}
                  lesson={lesson}
                  point={point}
                  disabled={busy || inviting || playing || deviceUnconfirmed}
                  enable={mic.enable}
                  replacing={!!draft.trim()}
                  useText={(text) => {
                    setDraft(text);
                    requestAnimationFrame(() => field.current?.focus());
                  }}
                />
              )
            )
          }
          lesson={lesson}
          act={act}
          busy={busy}
          playing={playing}
          editing={editing}
          receipt={receipt}
          blocked={!!receipt || inviting}
          interact={(voice) => {
            if (!playing && !editing) void interact(voice);
          }}
        />
      </div>
      <dialog ref={stop} className="course-setup" aria-label="提前结束课程">
        <h2>提前结束本节课？</h2>
        <p>已提交的结果和重点会保留，本节剩余的题目将停止。想稍后继续，请选择暂停。</p>
        <div className="book-actions">
          <button className="class-secondary" onClick={() => stop.current?.close()}>
            取消
          </button>
          <button
            className="class-primary"
            onClick={() => {
              stop.current?.close();
              void act('stop');
            }}
          >
            结束本节课
          </button>
        </div>
      </dialog>
    </main>
  );
}
