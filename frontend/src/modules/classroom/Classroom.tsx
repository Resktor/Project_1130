import { MemoryPanel } from './MemoryPanel';
import { clearDrafts } from './drafts';
import { SESSION_EXPIRED, notifyAccountChange } from './account';
import { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  BookOpen,
  ChevronRight,
  GraduationCap,
  Loader2,
  RefreshCw,
  LibraryBig,
  Bookmark,
} from 'lucide-react';
import { BackendError, toFriendlyMessage } from '../../api/backendClient';
import type { UnitSummary } from '../../types/agentUi';
import { Cover, Companion } from './Artwork';
import { LessonRoom } from './LessonRoom';
import {
  getCourses,
  getLesson,
  startLesson,
  submitTurn,
  type Book,
  type Course,
  type Lesson,
  type Preferences,
  tabletOutput,
  whoAmI,
  signOut,
} from './api';
import { SignIn } from './SignIn';
import { SpeakerPanel } from './SpeakerPanel';
import './classroom.css';

import { CourseSettings, CourseCard } from './Chapter';

type Props = {
  onSelect: (id: string) => void;
  records: boolean;
  usingModel: boolean;
  units: UnitSummary[];
  student: string | null;
  setStudent: (alias: string | null) => void;
};

function Volume({ book, choose, study }: { book: Book; choose: () => void; study: (c: Course) => void }) {
  const ongoing =
    book.chapters.find((c) => c.session?.status === 'running') ?? book.chapters.find((c) => c.session);
  const started = book.chapters.filter((c) => c.memory.attempts > 0 || c.session).length;
  return (
    <article className="library-volume" data-testid={'book-' + book.id}>
      <div className="book-sleeve">
        <div className="bound-book">
          <span>{book.edition}</span>
          <strong>{book.title}</strong>
          <small>{book.subtitle}</small>
          <Cover track={book.chapters.find((c) => c.track === 'speaking')?.track ?? book.chapters[0].track} />
        </div>
      </div>
      <div className="volume-copy">
        <span className="class-eyebrow">
          <Bookmark size={15} />
          {book.edition}　·　{book.chapters.length} 个章节
        </span>
        <h2>{book.title}</h2>
        <p>{book.chapters.map((c) => c.title).join('　/　')}</p>
        <div className="book-progress">
          {book.chapters.map((c) => (
            <i key={c.unit} className={c.memory.attempts || c.session ? 'started' : ''} />
          ))}
        </div>
        <p className="volume-started">
          {started ? '已学习 ' + started + ' / ' + book.chapters.length + ' 章' : '还没开始，任选一章试试吧'}
        </p>
        <div className="book-actions">
          <button type="button" className={ongoing ? 'class-secondary' : 'class-primary'} onClick={choose}>
            查看章节
            <ArrowRight size={17} />
          </button>
          {ongoing && (
            <button type="button" className="class-primary" onClick={() => study(ongoing)}>
              继续 {ongoing.code}
              <ArrowRight size={17} />
            </button>
          )}
        </div>
      </div>
    </article>
  );
}

function scrollUp() {
  document.querySelector('.course-module-canvas')?.scrollTo({ top: 0 });
}

export default function Classroom({ onSelect, records, usingModel, units, student, setStudent }: Props) {
  const [books, setBooks] = useState<Book[]>([]);
  const [notices, setNotices] = useState<string[]>([]);
  const [bookId, setBookId] = useState(() => new URLSearchParams(location.search).get('book'));
  const [selected, setSelected] = useState<Course>();
  const [history, setHistory] = useState<Course>();
  const [current, setCurrent] = useState<Lesson>();
  const [prepareOnEntry, setPrepareOnEntry] = useState(false);
  const [listenOnEntry, setListenOnEntry] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [checking, setChecking] = useState(true);
  const live = useRef(false);
  const logoutDialog = useRef<HTMLDialogElement>(null);
  const pending = useRef(false);

  function enter(lesson: Lesson, prepareVoice = false, autoListen = false) {
    if (!live.current) return;
    setSelected(undefined);
    setPrepareOnEntry(prepareVoice);
    setListenOnEntry(autoListen);
    setCurrent(lesson);
    window.history.replaceState(null, '', (records ? '/?unit=records&lesson=' : '/?lesson=') + lesson.id);
    scrollUp();
  }
  function chooseBook(id: string | null) {
    window.history.replaceState(null, '', id ? '/?book=' + encodeURIComponent(id) : '/');
    setBookId(id);
    setError('');
    scrollUp();
  }
  function home() {
    if (records && current) return onSelect('records');
    if (!records) chooseBook(current?.course.book || bookId || null);
    setCurrent(undefined);
    setSelected(undefined);
    setRefresh((n) => n + 1);
  }
  useEffect(() => {
    const expired = () => {
      clearDrafts();
      setBooks([]);
      setNotices([]);
      setHistory(undefined);
      setStudent(null);
      setCurrent(undefined);
      setSelected(undefined);
      onSelect('catalog');
    };
    const logout = () => logoutDialog.current?.showModal();
    window.addEventListener(SESSION_EXPIRED, expired);
    window.addEventListener('classroom.logout', logout);
    return () => {
      window.removeEventListener(SESSION_EXPIRED, expired);
      window.removeEventListener('classroom.logout', logout);
    };
  }, [onSelect, setStudent]);

  useEffect(() => {
    live.current = true;
    scrollUp();
    const abort = new AbortController();
    const load = async () => {
      setBusy(true);
      setError('');
      try {
        const { alias } = await whoAmI(abort.signal);
        if (abort.signal.aborted) return;
        setStudent(alias);
        setChecking(false);
        if (!alias) {
          clearDrafts();
          return;
        }
        const id = new URLSearchParams(location.search).get('lesson');
        if (id) {
          try {
            const item = await getLesson(id, abort.signal);
            if (item.status !== 'stopped' && item.exercise) {
              enter(item);
              return;
            }
          } catch (err) {
            if (!(err instanceof BackendError && err.status === 404)) throw err;
            setError('这节课无法打开，请从书架选择自己的课程。');
          }
          window.history.replaceState(null, '', records ? '/?unit=records' : '/');
        }
        const data = await getCourses(abort.signal);
        if (!abort.signal.aborted) {
          setBooks(data.books);
          setNotices(data.notices ?? []);
        }
      } catch (err) {
        if (!abort.signal.aborted) setError(toFriendlyMessage(err));
      } finally {
        if (!abort.signal.aborted) {
          setChecking(false);
          setBusy(false);
        }
      }
    };
    void load();
    return () => {
      live.current = false;
      abort.abort();
    };
  }, [refresh, records, setStudent]);

  async function logout() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    try {
      await signOut();
      notifyAccountChange();
      setHistory(undefined);
      setStudent(null);
      window.history.replaceState(null, '', '/');
      onSelect('catalog');
    } catch (err) {
      setError('未确认退出，请检查网络后重试。' + toFriendlyMessage(err));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  async function review(id: string) {
    if (busy || pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      const item = await getLesson(id);
      if (item.status !== 'completed') throw Error('这节课暂时没有小结。');
      enter(item);
    } catch (err) {
      setError(toFriendlyMessage(err));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function open(
    course: Course,
    prefs?: Preferences,
    model = false,
    prepareVoice = false,
    autoListen = false,
  ) {
    if (busy || pending.current) return;
    if (!course.session && !prefs) {
      setSelected(course);
      setError('');
      return;
    }
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      const lesson = course.session
        ? await getLesson(course.session.id)
        : await startLesson(course.book, course.unit, prefs!, model);
      if (!lesson.exercise) throw Error('课堂还在准备中，请稍后刷新。');
      const resumed = lesson.status === 'paused' ? await submitTurn(lesson, 'resume') : lesson;
      if (resumed.status === 'stopped') return home();
      enter(resumed, prepareVoice, autoListen);
    } catch (err) {
      if (err instanceof BackendError && err.status === 409) {
        setSelected(undefined);
        try {
          setBooks((await getCourses()).books);
          setError('这门课的进度已更新，请点击继续学习。');
        } catch (err) {
          setError(toFriendlyMessage(err));
        }
      } else setError(toFriendlyMessage(err));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  function openOriginal(unit?: string) {
    if (tabletOutput) {
      // Hand off to the installed app without passing account or course data.
      window.location.assign('/open-original-classroom');
      return;
    }
    onSelect(unit || units.find((u) => u.isDefault)?.unitId || 'unit-3');
  }
  const original = () => openOriginal();
  if (checking)
    return (
      <div className="class-loading" role="status">
        <Loader2 className="animate-spin" size={20} />
        正在打开书架…
      </div>
    );
  if (!student)
    return error ? (
      <div className="class-loading" role="alert">
        {error}
        <button className="class-link" onClick={() => setRefresh((n) => n + 1)}>
          重新连接
        </button>
        <button className="class-link" onClick={original}>
          打开原版课堂
        </button>
      </div>
    ) : (
      <SignIn
        original={original}
        onSignedIn={(alias) => {
          setStudent(alias);
          setRefresh((n) => n + 1);
        }}
      />
    );
  const all = books.flatMap((b) => b.chapters);
  const book = records ? undefined : books.find((b) => b.id === bookId);
  const done = all.reduce((n, c) => n + c.memory.attempts, 0);
  const priorities = all.flatMap((c) => c.memory.priorities).length;

  return (
    <>
      <dialog className="course-setup" aria-label="退出学习账号" ref={logoutDialog}>
        <h2>退出学习账号？</h2>
        <p>已提交的练习都会保留。下次登录后可以继续，未提交的文字不会保存。</p>
        {error && (
          <p className="class-alert" role="alert">
            {error}
          </p>
        )}
        <div className="book-actions">
          <button className="class-secondary" disabled={busy} onClick={() => logoutDialog.current?.close()}>
            取消
          </button>
          <button className="class-primary" disabled={busy} onClick={() => void logout()}>
            确认退出
          </button>
        </div>
      </dialog>
      {current ? (
        <LessonRoom
          key={current.id}
          lesson={current}
          update={setCurrent}
          home={home}
          records={records}
          prepareOnEntry={prepareOnEntry}
          listenOnEntry={listenOnEntry}
        />
      ) : (
        <main className="student-space">
          <div className="class-hero">
            <div className="class-intro">
              {book ? (
                <div className="class-breadcrumb">
                  <button type="button" onClick={() => chooseBook(null)}>
                    我的书架
                  </button>
                  <ChevronRight size={14} />
                  {book.edition}
                </div>
              ) : (
                <span className="class-eyebrow">
                  <span className="dash" />
                  {records ? 'LEARNING JOURNAL' : 'MY LIBRARY'}
                </span>
              )}
              <h1>{records ? '我的学习记录' : book ? book.title : '我的书架'}</h1>
              <p>
                {records
                  ? '只统计实际作答的练习。独立完成和受助完成分开记录。'
                  : book
                    ? '选一章，悟空会结合教材和你的学习记录，安排这节课的练习。'
                    : '选择要学的教材，或回到上次的课堂。'}
              </p>
              {tabletOutput && !records && (
                <div className="speaker-buttons">
                  <SpeakerPanel busy={busy} />
                  {!book && (
                    <button type="button" className="class-link" disabled={busy} onClick={original}>
                      打开原版课堂
                    </button>
                  )}
                </div>
              )}
            </div>
            <div className="hero-robot">
              <Companion face={done ? 'grin' : 'smile'} />
              <div>
                <strong>{done ? '已练习 ' + done + ' 题' : '你好，我是悟空！'}</strong>
                <p>{priorities ? priorities + ' 个知识点需要复练' : '随时可以向我求助'}</p>
              </div>
            </div>
          </div>
          {error && !selected && (
            <div className="class-alert" role="alert">
              {error}
              <button className="class-link" onClick={home}>
                <RefreshCw size={15} />
                刷新目录
              </button>
            </div>
          )}
          {notices.length > 0 && (
            <p className="class-alert" role="status">
              {notices.join(' ')}
            </p>
          )}
          {busy && !books.length && (
            <div className="class-loading" role="status">
              <Loader2 className="animate-spin" size={20} />
              正在读取教材和学习记录…
            </div>
          )}
          {!busy && !books.length && !error && <p>还没有上架的教材，请联系老师。</p>}
          {!records && !book && books.length > 0 && (
            <>
              <div className="course-section-title">
                <h2>
                  <LibraryBig size={21} />
                  可选教材
                </h2>
                <span>共 {books.length} 册</span>
              </div>
              <div className="library-shelf">
                {books.map((item) => (
                  <Volume
                    key={item.id}
                    book={item}
                    choose={() => chooseBook(item.id)}
                    study={(course) => void open(course)}
                  />
                ))}
              </div>
            </>
          )}
          {(records ? books : book ? [book] : []).map((item) => (
            <section key={item.id}>
              <div className="course-section-title">
                <h2>
                  <BookOpen size={21} />
                  {records ? item.title : '章节目录'}
                </h2>
                <span>共 {item.chapters.length} 章</span>
              </div>
              <div className="course-grid">
                {item.chapters.map((course) => (
                  <CourseCard
                    key={course.unit}
                    course={course}
                    records={records}
                    busy={busy}
                    select={(session) => void open({ ...course, session })}
                    open={() => openOriginal(course.unit)}
                    review={(id) => void review(id)}
                    memoryDetails={() => setHistory(course)}
                  />
                ))}
              </div>
            </section>
          ))}
          <footer className="catalog-footer">
            <GraduationCap size={18} />
            {records
              ? '未掌握的重点会保留到后续课堂，换题后独立完成可逐步解除重点。'
              : book
                ? '定制课程按账号保存进度。原版课堂沿用本机原有记录。'
                : '定制课程自动保存进度。下次登录，可以从上次的位置继续。'}
          </footer>
          {history && (
            <MemoryPanel
              course={history}
              close={(changed) => {
                setHistory(undefined);
                if (changed) {
                  // Do not offer stale summaries while reloading after a mutation.
                  setBooks([]);
                  setBusy(true);
                  setRefresh((v) => v + 1);
                }
              }}
            />
          )}
          {selected && (
            <CourseSettings
              course={selected}
              usingModel={usingModel}
              busy={busy}
              error={error}
              close={() => {
                setSelected(undefined);
                setError('');
              }}
              start={(prefs, model, prepareVoice, autoListen) =>
                void open(selected, prefs, model, prepareVoice, autoListen)
              }
            />
          )}
        </main>
      )}
    </>
  );
}
