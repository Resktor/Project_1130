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
  onerror: (event?: { error: string }) => void;
  onend: () => void;
};
type RecognizerConstructor = new () => Recognizer;
const browser = window as Window & {
  SpeechRecognition?: RecognizerConstructor;
  webkitSpeechRecognition?: RecognizerConstructor;
};
const Recognition = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
export const supportsRobotMic =
  !!Recognition &&
  !!window.AudioContext &&
  Number(navigator.userAgent.match(/Chrome\/(\d+)/)?.[1] || 0) >= 140;

export type Transcript = { text: string; confidence: number; eventId: string };
type Options = {
  lesson: Lesson;
  point?: Point;
  automatic: boolean;
  ready: () => void;
  result: (transcript: Transcript) => void;
  fail: (message: string) => void;
  unclear?: () => void;
};

// Always start recognition with the remote track, never the tablet's microphone.
export function listenOnce({ lesson, point, automatic, ready, result, fail, unclear }: Options) {
  const controller = new AbortController();
  const eventId = randomId();
  let recognition: Recognizer | undefined;
  const live = () => !controller.signal.aborted;
  let timeout = window.setTimeout(() => reject('连接超时。请检查悟空，或改用文字回答。'), 9000);

  function stop() {
    if (!live()) return;
    controller.abort();
    window.clearTimeout(timeout);
    recognition?.abort();
  }
  function reject(note: string) {
    if (!live()) return;
    stop();
    fail(note);
  }
  function askAgain() {
    if (!live()) return;
    stop();
    if (unclear) unclear();
    else fail('没有听清，请重试或改用文字回答。');
  }
  async function connect() {
    if (!Recognition || !supportsRobotMic || document.hidden || !document.hasFocus())
      return reject('请保持课堂在前台，并使用支持悟空收音的浏览器。');
    const stream = await openLessonMic(
      lesson.id,
      {
        version: lesson.version,
        task: lesson.task,
        event_id: eventId,
        consent: true,
        ...(automatic ? { auto_submit: true } : {}),
        pointing: point,
      },
      controller.signal,
      () => reject('悟空收音已中断。当前题目已保留。'),
    );
    if (!live()) return;
    const track = stream.getAudioTracks()[0];
    if (!track || track.readyState !== 'live') return reject('悟空麦克风未就绪。');
    recognition = new Recognition();
    recognition.lang = 'en-US';
    recognition.interimResults = false;
    recognition.continuous = false;
    recognition.onstart = () => {
      if (!live()) return;
      window.clearTimeout(timeout);
      timeout = window.setTimeout(askAgain, 32000);
      ready();
    };
    recognition.onresult = ({ results }) => {
      if (!live()) return;
      if (document.hidden || !document.hasFocus() || track.readyState !== 'live')
        return reject('收音已停止，当前题目已保留。');
      const parts = Array.from(results);
      if (!parts.length || !parts.every((p) => p.isFinal && p[0])) return;
      const phrases = parts.map((p) => p[0].transcript?.trim());
      const text = phrases.join(' ').trim();
      if (phrases.some((phrase) => !phrase) || text.length > 3000) return askAgain();
      // One unreliable segment makes the whole utterance a preview.
      const confidence = parts.reduce((score, part) => {
        const n = part[0].confidence;
        return Number.isFinite(n) && n >= 0 && n <= 1 ? Math.min(score, n) : 0;
      }, 1);
      stop();
      result({ text, confidence, eventId });
    };
    recognition.onerror = (event) =>
      event?.error === 'no-speech' ? askAgain() : reject('识别失败，请检查浏览器权限和网络。本次未评分。');
    recognition.onend = askAgain;
    recognition.start(track);
  }
  void connect().catch(() => reject('未能使用悟空麦克风。请检查设备与当前话轮，或改用文字回答。'));
  return stop;
}
