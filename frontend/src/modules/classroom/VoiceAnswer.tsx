import { Mic, Square, X } from 'lucide-react';
import { useLayoutEffect, useRef, useState } from 'react';
import { openLessonMic } from '../speaking/robotMic';
import { randomId, type Lesson, type Point } from './api';

type Recognizer = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start(track: MediaStreamTrack): void;
  abort(): void;
  onstart: () => void;
  onresult: (event: { results: SpeechRecognitionResultList }) => void;
  onerror: () => void;
  onend: () => void;
};
type RecognizerConstructor = new () => Recognizer;
const browser = window as Window & {
  SpeechRecognition?: RecognizerConstructor;
  webkitSpeechRecognition?: RecognizerConstructor;
};
const Recognition = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;

// One physical input per click. Recognition can only create an editable preview.
// Audio never falls back to another microphone and no answer is sent automatically.
export function VoiceAnswer({
  lesson,
  point,
  disabled,
  replacing,
  useText,
}: {
  lesson: Lesson;
  point?: Point;
  disabled: boolean;
  replacing: boolean;
  useText: (text: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const cancel = useRef<(() => void) | null>(null);
  const [active, setActive] = useState(false);
  const [message, setMessage] = useState('');
  const [preview, setPreview] = useState<string>();
  const supported =
    !!Recognition &&
    !!window.AudioContext &&
    Number(navigator.userAgent.match(/Chrome\/(\d+)/)?.[1] || 0) >= 140;

  function close() {
    cancel.current?.();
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

  async function begin() {
    if (!supported || !Recognition || disabled || cancel.current || document.hidden || !document.hasFocus())
      return;
    const controller = new AbortController();
    let recognition: Recognizer | undefined;
    let deadline: number;
    const valid = () => !controller.signal.aborted && !!dialog.current?.open;
    const stop = () => {
      if (controller.signal.aborted) return;
      controller.abort();
      clearTimeout(deadline);
      cancel.current = null;
      setActive(false);
      recognition?.abort();
    };
    const fail = (note: string) => {
      if (!valid()) return;
      stop();
      setMessage(note);
    };
    cancel.current = stop;
    setActive(true);
    setMessage('正在连接悟空麦克风…');
    setPreview(undefined);
    deadline = window.setTimeout(() => fail('连接超时。请检查悟空，或改用文字回答。'), 9000);
    try {
      const stream = await openLessonMic(
        lesson.id,
        {
          version: lesson.version,
          task: lesson.task,
          event_id: randomId(),
          consent: true,
          pointing: point,
        },
        controller.signal,
        () => fail('悟空收音已中断。当前题目已保留。'),
      );
      if (!valid()) return;
      const track = stream.getAudioTracks()[0];
      if (!track || track.readyState !== 'live') return fail('悟空麦克风未就绪。');
      recognition = new Recognition();
      recognition.lang = 'en-US';
      recognition.interimResults = false;
      recognition.continuous = false;
      recognition.onstart = () => {
        if (!valid()) return;
        clearTimeout(deadline);
        deadline = window.setTimeout(() => fail('本次收音已结束，可以再试一次。'), 32000);
        setMessage('悟空正在听，请用英语回答。');
      };
      recognition.onresult = ({ results }) => {
        if (!valid() || document.hidden || !document.hasFocus()) return;
        const parts = Array.from(results);
        if (!parts.length || !parts.every((p) => p.isFinal && p[0])) return;
        const text = parts
          .map((p) => p[0].transcript.trim())
          .join(' ')
          .trim();
        if (!text || text.length > 3000) return fail('没有得到完整的短句，请再试一次。');
        const uncertain = parts.some((p) => !(p[0].confidence >= 0.7));
        stop();
        setPreview(text);
        setMessage(
          uncertain ? '识别不确定，请先修改或重新收音。本次未评分。' : '请核对英文。填入后仍需手动提交。',
        );
      };
      recognition.onerror = () => fail('识别失败，请检查浏览器权限和网络。本次未评分。');
      recognition.onend = () => fail('没有听清，请重试或改用文字回答。');
      recognition.start(track);
    } catch {
      fail('未能使用悟空麦克风。请检查设备与当前话轮，或改用文字回答。');
    }
  }

  return (
    <>
      <button
        type="button"
        className="class-link"
        disabled={disabled}
        onClick={() => dialog.current?.showModal()}
        aria-label="用悟空语音作答"
      >
        <Mic size={16} />
        语音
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
          <h2 id="voice-title">用悟空语音作答</h2>
          <button type="button" className="class-icon" aria-label="关闭语音" onClick={close}>
            <X size={18} />
          </button>
        </div>
        <p>
          只用实体悟空的麦克风。每次最多收音 35
          秒，浏览器可能将语音发送至在线识别服务。课堂不保存录音。切到其他窗口会停止收音。
        </p>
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
              disabled={!supported || disabled}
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
