import { useEffect, useRef, useState } from 'react';
import { BackendError } from '../../api/backendClient';
import { readReceipt, sendMedia, type Lesson, type TabletReceipt } from './api';

function describe(value?: TabletReceipt) {
  if (!value) return '正在核对本轮回执…';
  if (value.status === 'idle') return '连接后可以朗读并同步表情，或只发送表情。';
  if (value.status === 'claimed') return '悟空正在处理，可以关闭面板继续答题。';
  if (value.status === 'completed') {
    return value.channel === 'voice' ? '上次朗读和表情已完成。' : '上次表情已完成。';
  }
  if (value.face === 'not_sent' && value.voice !== 'completed')
    return '本次未发出。请检查连接，或用平板读本题。';
  if (value.voice === 'completed') return '朗读已完成，表情未确认。可以单独发送表情。';
  if (value.face === 'completed') return '表情已完成，朗读未确认。请等悟空停止后再读。';
  return '执行结果未知，未自动重发。待悟空停止后可手动重试，或用平板读本题。';
}

type Props = {
  lesson: Lesson;
  voice?: string;
  disabled: boolean;
  ready: boolean;
  stopLocal: () => void;
  playingLocal: boolean;
  onVoices: (voices: string[]) => void;
};

export function MediaControls({ lesson, voice, disabled, ready, stopLocal, playingLocal, onVoices }: Props) {
  const [receipt, setReceipt] = useState<TabletReceipt>();
  const [note, setNote] = useState('');
  const [working, setWorking] = useState(false);
  const [readErrors, setReadErrors] = useState(0);
  const sequence = useRef(0);
  const pending = useRef(false);
  const processing = working || receipt?.status === 'claimed';
  const blocked = disabled || processing || !receipt;

  async function refresh() {
    const id = ++sequence.current;
    try {
      const result = await readReceipt(lesson);
      if (id !== sequence.current) return;
      if (result.voices) onVoices(result.voices);
      setReceipt(result);
      setReadErrors(0);
      setNote('');
    } catch {
      if (id === sequence.current) {
        setReadErrors(count => count + 1);
        setNote('回执暂时无法读取，可继续作答或重新查询。');
      }
    }
  }

  useEffect(() => {
    void refresh();
    return () => { sequence.current++; };
  }, [ready, lesson.version]);

  useEffect(() => {
    // A dropped receipt must not freeze the panel. Never resend a device operation.
    if (working || readErrors > 2 || (receipt && receipt.status !== 'claimed')) return;
    if (!receipt && !readErrors) return;
    const timer = window.setTimeout(() => void refresh(), readErrors ? 900 * readErrors : 1800);
    return () => window.clearTimeout(timer);
  }, [receipt, working, readErrors]);

  async function run(kind: 'voice' | 'face') {
    if (pending.current || blocked || !receipt) return;
    const selected = kind === 'voice' ? voice : null;
    if (selected === undefined) return;
    if (selected) stopLocal();
    pending.current = true;
    setWorking(true);
    setNote('');
    const id = ++sequence.current;
    try {
      const result = await sendMedia(lesson, receipt.seq, selected);
      if (id === sequence.current) setReceipt(result);
    } catch (err) {
      if (id !== sequence.current) return;
      const code = err instanceof BackendError ? err.status : null;
      await refresh();
      if (code === 404) setNote('这道题没有对应的本机录音。');
      else if (code === 409) setNote('已核对本轮状态。若题目或连接有变化，请重新打开课堂互动。');
      else setNote('本次请求未获得明确答复，请核对回执。关闭面板可继续答题。');
    } finally {
      pending.current = false;
      setWorking(false);
    }
  }

  return (
    <>
      <div className="speaker-buttons speaker-send">
        <button type="button" className="class-primary" disabled={blocked || !voice}
          onClick={() => void run('voice')}>
          {!voice ? '本音色暂无录音' : !ready ? '连接后可朗读' : receipt?.channel === 'voice' ? '再读一次并同步表情' : '悟空朗读并同步表情'}
        </button>
        <button type="button" className="class-secondary" disabled={blocked || playingLocal}
          onClick={() => void run('face')}>只同步表情</button>
      </div>
      <p className="device-receipt" role="status">
        {working ? '正在等待悟空，可关闭面板继续答题。' :
          ready && disabled ? '课堂状态更新中，请稍候。' :
          ready && playingLocal && !blocked && voice ? '点击悟空朗读会先停止平板播放。' :
          !receipt && readErrors ? '' : describe(receipt)}
        {note && ' ' + note}
        {(note || receipt?.status === 'unconfirmed') && (
          <button type="button" className="class-link" disabled={working} onClick={() => void refresh()}>
            查询回执
          </button>
        )}
      </p>
    </>
  );
}
