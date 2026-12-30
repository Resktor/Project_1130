import { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Check,
  Clock3,
  Headphones,
  Loader2,
  MapPin,
  PenLine,
  RotateCcw,
  Sparkles,
  X,
} from 'lucide-react';
import { Cover } from './Artwork';
import { ListenNotice } from './VoiceAnswer';
import { supportsRobotMic } from './lessonMicrophone';
import { tabletOutput, type Course, type Preferences } from './api';

const tracks: Record<string, { icon: typeof BookOpen; label: string }> = {
  listening: { icon: Headphones, label: '听说' },
  speaking: { icon: MapPin, label: '口语' },
  writing: { icon: PenLine, label: '写作' },
};
function courseDetails(course: Course) {
  const visual = Object.hasOwn(tracks, course.track) ? tracks[course.track] : undefined;
  return { icon: visual?.icon ?? BookOpen, label: course.track_label || visual?.label || '拓展' };
}

const interests = { campus: '校园生活', sports: '运动', arts: '艺术', technology: '科技' };
export function CourseSettings({
  course,
  usingModel,
  busy,
  error,
  close,
  start,
}: {
  course: Course;
  usingModel: boolean;
  busy: boolean;
  error: string;
  close: () => void;
  start: (prefs: Preferences, useModel: boolean, prepareVoice: boolean, autoListen: boolean) => void;
}) {
  const [prefs, setPrefs] = useState<Preferences>({
    interest: 'campus',
    minutes: 45,
    quiet: false,
    proactive: false,
    ...course.preferences,
  });
  const [model, setModel] = useState(false);
  const [prepareVoice, setPrepareVoice] = useState(false);
  const [autoListen, setAutoListen] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const details = courseDetails(course);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog
      className="course-setup"
      aria-labelledby="setup-title"
      ref={dialog}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) close();
      }}
    >
      <div className="class-row">
        <span className="class-eyebrow">
          {course.code}　/　{details.label}课
        </span>
        <button className="class-icon" disabled={busy} aria-label="关闭设置" onClick={close}>
          <X size={19} />
        </button>
      </div>
      <h2 id="setup-title">{course.title}</h2>
      <p>
        {course.memory.priorities.length
          ? '本章保留全部教材任务，并针对「' + course.memory.priorities[0] + '」安排复练。'
          : '按教材顺序学习。遇到难点，悟空会在原题之外加练。'}
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          start(prefs, model && usingModel, prepareVoice && !prefs.quiet, autoListen && !prefs.quiet);
        }}
      >
        <div className="fixed-syllabus">
          <span>
            教材必做 <strong>{course.required_count}</strong> 项
          </span>
          <span>按掌握情况追加练习</span>
        </div>
        <label className="class-time">
          本次可用时间
          <select
            value={prefs.minutes}
            onChange={(e) => setPrefs({ ...prefs, minutes: Number(e.target.value) })}
            disabled={busy}
          >
            {[15, 25, 45, 60].map((minutes) => (
              <option key={minutes} value={minutes}>
                {minutes} 分钟
              </option>
            ))}
          </select>
          <small>到时暂停，下次从原题继续</small>
        </label>
        <fieldset disabled={busy}>
          <legend>喜欢的练习情境</legend>
          <div className="choice-grid">
            {(Object.keys(interests) as (keyof typeof interests)[]).map((key) => (
              <button
                key={key}
                type="button"
                aria-pressed={prefs.interest === key}
                onClick={() => setPrefs({ ...prefs, interest: key })}
              >
                {interests[key]}
              </button>
            ))}
          </div>
        </fieldset>
        <label className="class-toggle">
          <input
            type="checkbox"
            checked={prefs.quiet}
            disabled={busy}
            onChange={(e) => {
              if (e.target.checked) {
                setPrepareVoice(false);
                setAutoListen(false);
              }
              setPrefs({ ...prefs, quiet: e.target.checked });
            }}
          />
          安静学习，关闭主动提醒和悟空互动
        </label>
        <label className="class-toggle">
          <input
            type="checkbox"
            checked={prefs.proactive && !prefs.quiet}
            disabled={busy || prefs.quiet}
            onChange={(e) => setPrefs({ ...prefs, proactive: e.target.checked })}
          />
          停顿时，让悟空问我是否需要提示
        </label>
        {tabletOutput && !prefs.quiet && (
          <p className="class-note">
            本机已备好教材录音。课中点「悟空与音色」可试听、朗读或连接悟空。使用文字作答。
          </p>
        )}
        {!tabletOutput && course.track === 'speaking' && (
          <>
            <label className="class-toggle">
              <input
                type="checkbox"
                checked={autoListen}
                disabled={busy || prefs.quiet || !supportsRobotMic}
                onChange={(e) => setAutoListen(e.target.checked)}
              />
              同意本课由悟空自动收音，听清后自动提交
            </label>
            {autoListen && <ListenNotice />}
            {!supportsRobotMic && <p className="class-note">当前浏览器不支持悟空收音，可以打字作答。</p>}
          </>
        )}
        {!tabletOutput && course.track === 'speaking' && (
          <label className="class-toggle">
            <input
              type="checkbox"
              checked={prepareVoice}
              disabled={busy || prefs.quiet}
              onChange={(e) => setPrepareVoice(e.target.checked)}
            />
            同意让 Ava 在线提前合成本课必做对话
          </label>
        )}
        {prepareVoice && (
          <p className="class-note">
            开课后按进度提前准备最多 4 句教材英文，保存在本机。不会自动播放，也不发送你的回答。
          </p>
        )}
        {usingModel ? (
          <label className="class-toggle">
            <input
              type="checkbox"
              checked={model}
              disabled={busy}
              onChange={(e) => setModel(e.target.checked)}
            />
            用已配置模型生成补充情境和提示
          </label>
        ) : null}
        <p className="class-note">
          {usingModel && model
            ? '将向已配置的模型发送本题教材片段、所选偏好与近期答题结果类别，不发送作答原文。'
            : '用本地教材加练，偏好和进度会自动保存。'}
        </p>
        {error && (
          <p role="alert" className="class-alert">
            {error}
          </p>
        )}
        <button className="class-primary wide" disabled={busy} type="submit">
          {busy ? (
            <>
              <Loader2 className="animate-spin" size={18} />
              正在准备本节课…
            </>
          ) : (
            <>
              <Sparkles size={18} />
              开始本章学习
            </>
          )}
        </button>
      </form>
    </dialog>
  );
}

export function CourseCard({
  course,
  records,
  busy,
  select,
  open,
  review,
  memoryDetails,
}: {
  course: Course;
  records: boolean;
  busy: boolean;
  select: (lesson: Course['session']) => void;
  open: () => void;
  review: (id: string) => void;
  memoryDetails: () => void;
}) {
  const details = courseDetails(course),
    { memory, session } = course;
  const Icon = details.icon;
  return (
    <article className="course-book" data-testid={'course-' + course.unit}>
      <div className="book-picture">
        <Cover track={course.track} />
        <span className="book-code">{course.code.toUpperCase()}</span>
      </div>
      <div className="book-info">
        <div className="class-row">
          <span className="class-category">
            <Icon size={16} />
            {details.label}课　·　{session?.mandatory_total ?? course.required_count} 项必做
          </span>
          {session ? (
            <span className="class-pending">
              <Clock3 size={14} />
              教材已完成 {session.mandatory_done ?? 0} 项
            </span>
          ) : memory.attempts > 0 ? (
            <span className="class-count">已练 {memory.attempts} 题</span>
          ) : null}
        </div>
        <h2>{course.title}</h2>
        {!records && <p>{course.description}</p>}
        {records && (
          <dl className="course-stats">
            <div>
              <dt>已练习</dt>
              <dd>{memory.attempts}</dd>
            </div>
            <div>
              <dt>独立完成</dt>
              <dd>{memory.independent}</dd>
            </div>
            <div>
              <dt>已掌握</dt>
              <dd>{memory.mastered.length}</dd>
            </div>
          </dl>
        )}
        <div className="course-plan">
          {memory.priorities.length > 0 ? (
            <span>
              <RotateCcw size={15} />
              重点复练　{memory.priorities.join('、')}
            </span>
          ) : memory.due?.length ? (
            <span>
              <Clock3 size={15} />
              到期复测　{memory.due.join('、')}
            </span>
          ) : records && memory.mastered.length ? (
            <span>
              <Check size={16} />
              已掌握　{memory.mastered.join('、')}
            </span>
          ) : (
            <span>
              <Sparkles size={15} />
              {memory.attempts ? '保留教材原题，结合记录加练' : '从第一项教材任务开始'}
            </span>
          )}
        </div>
        {records && (
          <button className="class-link memory-trigger" type="button" disabled={busy} onClick={memoryDetails}>
            <BookOpen size={16} />
            查看与管理记忆
          </button>
        )}
        {session && !!course.other_sessions?.length && (
          <details className="memory-results">
            <summary>本章另有 {course.other_sessions.length} 节未完成课堂</summary>
            {session.status === 'running' && <p>请先暂停当前课堂，再切换到其他进度。</p>}
            {course.other_sessions.map((other, index) => (
              <button
                key={other.id}
                className="class-link"
                disabled={busy || session.status === 'running'}
                onClick={() => select(other)}
              >
                继续课堂 {index + 2} · 已完成 {other.mandatory_done ?? 0} /{' '}
                {other.mandatory_total ?? course.required_count} 项
              </button>
            ))}
          </details>
        )}
        <div className="book-actions">
          <button className="class-primary" disabled={busy} onClick={() => select(session)}>
            {session ? '继续学习' : '开始学习'}
            <ArrowRight size={17} />
          </button>
          {records && course.review_id ? (
            <button className="class-link" disabled={busy} onClick={() => review(course.review_id!)}>
              查看上次小结
              <ArrowRight size={16} />
            </button>
          ) : (
            course.legacy_entry !== false && (
              <button className="class-link" disabled={busy} onClick={open}>
                原版课堂
                <ArrowUpRight size={16} />
              </button>
            )
          )}
        </div>
      </div>
    </article>
  );
}
