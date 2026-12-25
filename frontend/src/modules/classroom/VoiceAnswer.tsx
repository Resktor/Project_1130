import { AudioLines, Mic, Square, X } from 'lucide-react';
import { useLayoutEffect, useRef, useState } from 'react';
import { listenOnce, supportsRobotMic } from './lessonMicrophone';
import type { Lesson, Point } from './api';
import type { LessonListening } from './useLessonListening';

function statusLabel(mic: LessonListening, hasDraft: boolean) {
  if (mic.review)
    return hasDraft ? '没听清，请核对下面的英文，或再说一次。' : '没听清，请再说一次或打字回答。';
  if (mic.posting) return '已听到你的回答，正在提交…';
  if (mic.textMode) return '正在使用文字回答。';
  if (mic.covered) return '收音已暂停，收起面板后继续。';
  if (mic.waitingForPoint) return '请先点选路线，选好后直接对悟空说。';
  return mic.listening ? '悟空正在听，请直接用英语回答。' : '正在准备收音…';
}

export function ListeningStatus({ mic, hasDraft }: { mic: LessonListening; hasDraft: boolean }) {
  if (!mic.speaking)
    return mic.issue ? (
      <p className="class-alert" role="status">
        {mic.issue}
      </p>
    ) : null;
  return (
    <div className="lesson-listening">
      <span role="status">
        <AudioLines size={19} />
        {statusLabel(mic, hasDraft)}
      </span>
      {mic.review && (
        <button type="button" className="class-link" onClick={mic.repeat}>
          再说一次
        </button>
      )}
      {!mic.review && mic.textMode && !hasDraft && (
        <button type="button" className="class-link" onClick={mic.repeat}>
          改用口语
        </button>
      )}
      <button type="button" className="class-link muted" onClick={() => mic.disable()}>
        关闭自动收音
      </button>
    </div>
  );
}

export function ListenNotice() {
  return (
    <p className="class-note">
      每轮只用悟空麦克风，最多 35 秒。浏览器可能将语音发送到在线识别服务。课堂不保存录音。
      自动收音时，听清的回答会直接提交，听不清会请你确认。离开课堂或切到后台即停止。
    </p>
  );
}

export function VoiceAnswer({
  lesson,
  point,
  disabled,
  replacing,
  useText,
  enable,
}: {
  lesson: Lesson;
  point?: Point;
  disabled: boolean;
  replacing: boolean;
  useText: (text: string) => void;
  enable: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const cancel = useRef<(() => void) | null>(null);
  const [active, setActive] = useState(false);
  const [message, setMessage] = useState('');
  const [preview, setPreview] = useState<string>();
  const supported = supportsRobotMic;

  function close() {
    cancel.current?.();
    cancel.current = null;
    setActive(false);
    dialog.current?.close();
    setPreview(undefined);
    setMessage('');
  }

  useLayoutEffect(() => {
    const hide = () => {
      if (document.hidden) close();
    };
    window.addEventListener('blur', close);
    window.addEventListener('pagehide', close);
    document.addEventListener('visibilitychange', hide);
    return () => {
      cancel.current?.();
      window.removeEventListener('blur', close);
      window.removeEventListener('pagehide', close);
      document.removeEventListener('visibilitychange', hide);
    };
  }, []);

  function begin() {
    if (!supported || disabled || cancel.current || document.hidden || !document.hasFocus()) return;
    setActive(true);
    setMessage('正在连接悟空麦克风…');
    setPreview(undefined);
    cancel.current = listenOnce({
      lesson,
      point,
      automatic: false,
      ready: () => setMessage('悟空正在听，请用英语回答。'),
      result: ({ text, confidence }) => {
        cancel.current = null;
        setActive(false);
        setPreview(text);
        setMessage(
          confidence < (lesson.exercise.auto_submit_confidence ?? 0.7)
            ? '识别不确定，请先修改或重新收音。本次未评分。'
            : '请核对英文。填入后仍需手动提交。',
        );
      },
      fail: (note) => {
        cancel.current = null;
        setActive(false);
        setMessage(note);
      },
    });
  }

  return (
    <>
      <button
        type="button"
        className="class-link"
        disabled={disabled}
        onClick={() => dialog.current?.showModal()}
        aria-label="悟空收音设置"
      >
        <Mic size={16} />
        悟空收音设置
      </button>
      <dialog
        ref={dialog}
        aria-labelledby="voice-title"
        className="course-setup lesson-voice"
        onCancel={(e) => {
          e.preventDefault();
          close();
        }}
      >
        <div className="class-row">
          <h2 id="voice-title">让悟空听我说</h2>
          <button type="button" className="class-icon" aria-label="关闭语音" onClick={close}>
            <X size={18} />
          </button>
        </div>
        <ListenNotice />
        {!active && preview === undefined && supported && lesson.exercise.auto_submit_confidence && (
          <button
            type="button"
            className="class-primary wide"
            disabled={disabled}
            onClick={() => {
              close();
              enable();
            }}
          >
            同意本课自动收音和提交
          </button>
        )}
        {!supported && <p role="status">当前浏览器不支持悟空收音，请用新版 Chrome 或打字回答。</p>}
        {message && <p role="status">{message}</p>}
        {preview !== undefined && (
          <label>
            核对识别结果
            <textarea
              value={preview}
              maxLength={3000}
              onChange={(e) => setPreview(e.target.value)}
              lang="en"
              rows={3}
            />
          </label>
        )}
        <div className="book-actions">
          {active ? (
            <button
              className="class-secondary"
              type="button"
              onClick={() => {
                cancel.current?.();
                cancel.current = null;
                setActive(false);
                setMessage('已停止收音。');
              }}
            >
              <Square size={16} />
              停止收音
            </button>
          ) : (
            <button
              type="button"
              className="class-secondary"
              disabled={!supported || disabled || (lesson.exercise.pointing && !point)}
              onClick={() => void begin()}
            >
              <Mic size={16} />
              同意并收音一次
            </button>
          )}
          {preview !== undefined && (
            <button
              type="button"
              className="class-primary"
              disabled={!preview.trim()}
              onClick={() => {
                const text = preview.trim();
                close();
                useText(text);
              }}
            >
              {replacing ? '替换当前回答' : '填入回答'}
            </button>
          )}
        </div>
      </dialog>
    </>
  );
}
