import { useEffect, useRef, useState } from 'react';
import { BookOpenCheck, X } from 'lucide-react';
import { BackendError, toFriendlyMessage } from '../../api/backendClient';
import {
  clearMemory,
  excludeGrade,
  getEvidence,
  evidenceLabels,
  type ChapterHistory,
  type Course,
  type Evidence,
  type Exclusion,
} from './api';

const reasons: Record<Exclusion, string> = {
  grading: '判定有误',
  recognition: '识别有误',
  device: '设备中断',
  accidental: '误操作',
};

function position(row: Evidence) {
  if (row.number === null) return '历史题次';
  return (row.required_id ? '教材' : '加练') + '第 ' + row.number + ' 题';
}

export function MemoryPanel({ course, close }: { course: Course; close: (changed: boolean) => void }) {
  const [data, setData] = useState<ChapterHistory>();
  const [chosen, setChosen] = useState<Evidence>();
  const [reason, setReason] = useState<Exclusion>('grading');
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [erase, setErase] = useState(false);
  const [all, setAll] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const changed = useRef(false);
  const lock = useRef(false);
  const { unit } = course;
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    const abort = new AbortController();
    getEvidence(unit, undefined, abort.signal)
      .then((value) => {
        if (!abort.signal.aborted) setData(value);
      })
      .catch((err) => {
        if (!abort.signal.aborted) setError(toFriendlyMessage(err));
      })
      .finally(() => {
        if (!abort.signal.aborted) setBusy(false);
      });
    return () => {
      abort.abort();
      node.close();
    };
  }, [unit]);

  function reset() {
    setChosen(undefined);
    setErase(false);
    setAll(false);
    setReason('grading');
    setError('');
    setMessage('');
    dialog.current?.scrollTo({ top: 0 });
  }

  async function perform(change?: () => Promise<unknown>, more = false) {
    if (lock.current) return;
    let acknowledged = false;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      if (change) {
        await change();
        acknowledged = true;
        // The old revision is invalid even if the following read fails.
        setData(undefined);
        changed.current = true;
        reset();
        setMessage(erase ? '所选范围已清除。' : '已排除本题判定，后续学习记录已重新计算。');
      }
      const next = await getEvidence(unit, more ? (data?.next ?? undefined) : undefined);
      if (more && data && data.revision !== next.revision) {
        setData(await getEvidence(unit));
        setMessage('学习记录有更新，已重新加载。');
      } else {
        setData(more && data ? { ...next, records: data.records.concat(next.records) } : next);
      }
    } catch (err) {
      if (err instanceof BackendError && err.status === 409) {
        setData(undefined);
        changed.current = true;
        reset();
        setError('记录有更新，或缺少重算所需的历史。请刷新记录后核对。');
      } else if (err instanceof BackendError && err.status === 403) {
        setError('本次操作未授权，请核对密码或重新登录。');
      } else if (change && !acknowledged) {
        setData(undefined);
        changed.current = true;
        reset();
        setError('未能确认操作结果，请刷新记录后核对。');
      } else setError(toFriendlyMessage(err));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  return (
    <dialog
      ref={dialog}
      aria-labelledby="memory-title"
      className="course-setup memory-panel"
      onCancel={(event) => {
        event.preventDefault();
        if (!lock.current) close(changed.current);
      }}
    >
      <div className="class-row">
        <span className="class-eyebrow">
          <BookOpenCheck size={16} />
          {course.title}
        </span>
        <button
          className="class-icon"
          aria-label="关闭学习记忆"
          onClick={() => close(changed.current)}
          disabled={busy && lock.current}
        >
          <X size={18} />
        </button>
      </div>
      <h2 id="memory-title">{chosen ? '排除这次判定？' : erase ? '清除本章记录' : '本章学习记忆'}</h2>
      {message && <p role="status">{message}</p>}
      {error && (
        <div className="class-alert" role="alert">
          {error}
          <button
            className="class-link"
            onClick={() => {
              reset();
              void perform();
            }}
          >
            刷新记录
          </button>
        </div>
      )}
      {busy && !data && <p role="status">正在读取本章记忆…</p>}
      {data &&
        (chosen ? (
          <section>
            <p>
              {chosen.label}　·　{position(chosen)}　·　{evidenceLabels[chosen.outcome]}
            </p>
            <p>这题的所有尝试都将退出复习计算。原判定和排除原因会保留，教材进度不变。操作无法撤回。</p>
            <label>
              排除原因
              <select disabled={busy} value={reason} onChange={(e) => setReason(e.target.value as Exclusion)}>
                {Object.entries(reasons).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            <div className="book-actions">
              <button className="class-secondary" onClick={reset} disabled={busy}>
                取消
              </button>
              <button
                className="class-primary"
                disabled={busy}
                onClick={() => void perform(() => excludeGrade(unit, data.revision, chosen, reason))}
              >
                确认排除
              </button>
            </div>
          </section>
        ) : erase ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const field = e.currentTarget.elements.namedItem('password') as HTMLInputElement;
              const password = field.value;
              field.value = '';
              void perform(() => clearMemory(unit, data.revision, password, all));
            }}
          >
            <p>
              清除本章的偏好、逐题证据和复习状态。默认保留已完成的小结与作文，其他章节不受影响。操作无法撤回。
            </p>
            <label className="class-toggle">
              <input
                type="checkbox"
                checked={all}
                disabled={busy}
                onChange={(e) => setAll(e.target.checked)}
              />
              同时删除本章全部课堂、小结和作文
            </label>
            <label>
              输入登录密码确认
              <input
                required
                type="password"
                autoComplete="current-password"
                name="password"
                minLength={8}
                maxLength={128}
                disabled={busy}
              />
            </label>
            <div className="book-actions">
              <button type="button" className="class-secondary" onClick={reset} disabled={busy}>
                取消
              </button>
              <button type="submit" className="class-primary" disabled={busy}>
                {all ? '删除本章全部记录' : '仅清除学习记忆'}
              </button>
            </div>
          </form>
        ) : (
          <>
            <p>
              已练 {data.learning.attempts} 题，独立完成 {data.learning.independent} 题。以下为最近 90
              天的判定，未掌握的重点会跨课保留。
            </p>
            {data.records.some((row) => row.outcome === 'miss') && (
              <p>未完成题的首次错答会影响复习，不计入完成题数。结束、跳过和换题本身不记错。</p>
            )}
            <details className="memory-results">
              <summary>复测与主动提醒</summary>
              {data.review.targets ? (
                <p>
                  近 90 天，有 {data.review.targets} 个知识点答错过或需要帮助。其中 {data.review.reviewed}{' '}
                  个已换题复测，{data.review.independent} 个在首次换题时独立完成。
                </p>
              ) : (
                <p>近 90 天还没有需要换题复测的记录。</p>
              )}
              <p>
                近 90 天，已掌握后再次出错 {data.review.relapses} 次，主动查看提示 {data.review.help_requests}{' '}
                次。
              </p>
              <p>
                本章累计发出提示邀请 {data.invitations.offered} 次，你选择了 {data.invitations.dismissed}{' '}
                次「自己试试」。邀请本身不算求助。
              </p>
            </details>
            <ol>
              {data.records.map((row) => (
                <li key={row.seq}>
                  <div>
                    <strong>{row.label}</strong>
                    <span>
                      {position(row)} · {evidenceLabels[row.outcome]}
                    </span>
                    <time>{new Date(row.created * 1000).toLocaleString('zh-CN')}</time>
                  </div>
                  {row.excluded_at ? (
                    <span>已排除 · {row.reason && reasons[row.reason]}</span>
                  ) : (
                    <button
                      className="class-link"
                      disabled={busy}
                      onClick={() => {
                        reset();
                        setChosen(row);
                      }}
                    >
                      排除判定
                    </button>
                  )}
                </li>
              ))}
            </ol>
            {!data.records.length && <p>暂无可查看的逐题判定。</p>}
            {data.next && (
              <button
                className="class-secondary wide"
                disabled={busy}
                onClick={() => void perform(undefined, true)}
              >
                查看更早的记录
              </button>
            )}
            {course.session ? (
              <p>结束本章课堂后可清除记录。</p>
            ) : (
              <button
                className="class-link muted"
                disabled={busy}
                onClick={() => {
                  reset();
                  setErase(true);
                }}
              >
                清除本章记录
              </button>
            )}
          </>
        ))}
    </dialog>
  );
}
