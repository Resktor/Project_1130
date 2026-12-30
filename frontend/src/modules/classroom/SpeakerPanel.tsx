import { useEffect, useRef, useState } from 'react';
import { Check, Headphones, Loader2, Radio, Square, Volume2, X } from 'lucide-react';
import { checkSpeaker, localClip, type Lesson, type SpeakerState } from './api';
import { MediaControls } from './MediaControls';
import './speaker.css';

const voices = {
  zh: [['xiaoyu', '小雨', '温柔女声']],
  en: [['heart', 'Heart', '美式女声'], ['emma', 'Emma', '英式女声']],
};
type Language = keyof typeof voices;
const status = {
  idle: '已配对，尚未连接',
  ready: '悟空已连接',
  busy: '悟空正在忙，请等当前操作结束后再检测',
  unpaired: '尚未配对，请先导入本机的悟空普通配对记录',
  certificate: '设备证书与配对记录不符，已停止连接',
  rejected: '悟空拒绝连接，请核对配对记录',
  unknown: '无法确认悟空状态，请检查机身桥接',
  offline: '暂未连上。请确认平板与悟空在同一局域网，且机身桥接已开启',
};

function preference(lang: Language) {
  try {
    const id = localStorage.getItem('wk.reader.' + lang);
    if (id && voices[lang].some(([key]) => key === id)) return id;
  } catch { /* The current selection still works without storage. */ }
  return voices[lang][0][0];
}

type Props = {
  lesson?: Lesson;
  busy: boolean;
  blocked?: boolean;
};

export function SpeakerPanel({ lesson, busy, blocked }: Props) {
  const [open, setOpen] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const [lang, setLang] = useState<Language>(lesson?.track === 'speaking' ? 'en' : 'zh');
  const [choice, setChoice] = useState(() => ({ en: preference('en'), zh: preference('zh') }));
  const [device, setDevice] = useState<SpeakerState>();
  const [checking, setChecking] = useState(false);
  const [message, setMessage] = useState('');
  const [playing, setPlaying] = useState<'sample' | 'question'>();
  const lookup = useRef<AbortController | null>(null);
  const playback = useRef<AbortController | null>(null);
  const selected = choice[lang];
  const ready = device?.state === 'ready';
  const [bank, setBank] = useState<{ version: number; voices: string[] }>();
  const available = lesson && bank?.version === lesson.version ? bank.voices : undefined;
  const readable = !!lesson && (!available || available.includes(selected));
  const locked = busy || checking;
  const cannotSend = !ready || locked || blocked;

  function stop() {
    playback.current?.abort();
    playback.current = null;
    setPlaying(undefined);
  }

  useEffect(() => {
    const hide = () => { if (document.hidden) stop(); };
    document.addEventListener('visibilitychange', hide);
    return () => {
      document.removeEventListener('visibilitychange', hide);
      playback.current?.abort();
      lookup.current?.abort();
    };
  }, []);

  async function check(action: 'status' | 'connect' | 'disconnect') {
    lookup.current?.abort();
    const controller = new AbortController();
    lookup.current = controller;
    setChecking(true);
    setMessage('');
    try {
      const info = await checkSpeaker(action, controller.signal);
      if (!controller.signal.aborted) setDevice(info);
    } catch {
      if (!controller.signal.aborted) setDevice({ state: 'offline' });
    } finally {
      if (!controller.signal.aborted) setChecking(false);
    }
  }

  async function listen(kind: 'sample' | 'question') {
    stop();
    if (playing === kind) return;
    const job = new AbortController();
    playback.current = job;
    setPlaying(kind);
    setMessage('');
    try {
      const blob = await localClip(selected, job.signal, kind === 'question' ? lesson : undefined);
      if (job.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      job.signal.addEventListener('abort', () => {
        audio.pause();
        audio.removeAttribute('src');
        URL.revokeObjectURL(url);
      }, { once: true });
      audio.onended = () => { if (!job.signal.aborted) stop(); };
      audio.onerror = () => {
        if (!job.signal.aborted) { setMessage('录音无法播放，请重试。'); stop(); }
      };
      await audio.play();
    } catch {
      if (!job.signal.aborted) {
        setMessage('此处无可用录音或播放失败，请重试。');
        stop();
      }
    }
  }

  return (
    <>
      <button type="button" className="class-secondary speaker-open" disabled={busy} onClick={() => {
        dialog.current?.showModal();
        setOpen(true);
        void check('status');
      }}>
        <Volume2 size={18} />悟空与音色
      </button>
      <dialog ref={dialog} className="course-setup speaker-dialog" aria-label="悟空与音色" onClose={() => {
        setOpen(false);
        stop();
        lookup.current?.abort();
        setChecking(false);
        setMessage('');
      }}>
        <div className="class-row">
          <h2>悟空与音色</h2>
          <button type="button" className="class-icon" aria-label="关闭音色设置" onClick={() => dialog.current?.close()}>
            <X size={20} />
          </button>
        </div>
        <div className="speaker-device">
          <div className="speaker-info" role="status">
            {checking ? <Loader2 size={19} className="animate-spin" /> : <Radio size={19} />}
            <span>{checking ? '正在检查…' : device && status[device.state]}
              {ready && device.battery != null && ' · 电量 ' + device.battery + '%'}
            </span>
          </div>
          <div className="speaker-buttons">
            <button type="button" className="class-secondary" disabled={locked} onClick={() => void check('connect')}>
              {ready ? '重新检测' : '连接悟空'}
            </button>
            {ready && <button type="button" className="class-link" disabled={locked} onClick={() => void check('disconnect')}>断开</button>}
          </div>
        </div>
        <p className="speaker-note">连接只检查状态，不会自动播放声音或表情。请勿同时用其他应用控制悟空。</p>
        <div className="speaker-tabs" role="group" aria-label="朗读语言">
          {(['zh', 'en'] as const).map((locale) => (
            <button key={locale} type="button" aria-pressed={lang === locale}
              disabled={busy} onClick={() => {stop(); setLang(locale); setMessage('');}}>
              {locale === 'zh' ? '中文题目' : lesson && lesson.track !== 'speaking' ? '英文题目' : '英文对话'}
            </button>
          ))}
        </div>
        <div className="speaker-choices" role="group" aria-label="选择音色">
          {voices[lang].map(([id, label, kind]) => (
            <button key={id} type="button" aria-pressed={selected === id} disabled={busy} onClick={() => {
              stop();
              setMessage('');
              setChoice({ ...choice, [lang]: id });
              try { localStorage.setItem('wk.reader.' + lang, id); }
              catch { setMessage('已切换。浏览器未允许保存设置。'); }
            }}>
              {selected === id && <Check size={15} aria-hidden="true" />}
              <strong>{label}</strong><small>{kind}</small>
            </button>
          ))}
        </div>
        <div className="speaker-buttons">
          <button className="class-secondary" type="button" disabled={busy} onClick={() => void listen('sample')}>
            {playing === 'sample' ? <Square size={17} /> : <Headphones size={17} />}
            {playing === 'sample' ? '停止试听' : '平板试听'}
          </button>
          {readable && <button className="class-secondary" type="button" disabled={busy} onClick={() => void listen('question')}>
            {playing === 'question' ? '停止朗读' : '平板读本题'}
          </button>}
        </div>
        <p className="speaker-note">
          {lesson && !readable ? (available?.length ? '本题缺少该音色，请切换到有录音的音色。' : '本题没有匹配的教材录音，仍可作答或同步表情。') :
            lesson?.track === 'listening' ? '朗读只读题干。听辨请用题目中的播放按钮听教材原音。' :
            '中英文分别记住音色。使用本地合成的教材录音，听辨练习保留原音。'}
        </p>
        {lesson && open && (
          <MediaControls key={lesson.version} lesson={lesson} disabled={!!cannotSend}
            ready={ready} voice={readable ? selected : undefined} stopLocal={stop} playingLocal={!!playing}
            onVoices={voices => setBank({ version: lesson.version, voices })} />
        )}
        {message && <p role="status" className="speaker-note">{message}</p>}
      </dialog>
    </>
  );
}
