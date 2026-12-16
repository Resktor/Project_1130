import { ArrowRight, CheckCircle2, Mic, Square, Volume2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { track } from '../../../telemetry/tracker';
import type { RecordingWidgetProps } from '../../../types/agentUi';
import type { PlaybackRate } from '../../../types/textbook';
import { speakEnglish } from '../../../utils/speechPlayer';

interface RecordingAtomicCardProps {
  propsData: RecordingWidgetProps;
  playbackRate: PlaybackRate;
  onBusyChange?: (busy: boolean) => void;
  onComplete: () => void;
}

export function RecordingAtomicCard({
  propsData,
  playbackRate,
  onBusyChange,
  onComplete,
}: RecordingAtomicCardProps) {
  const [isRecording, setIsRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [recordedAudioUrl, setRecordedAudioUrl] = useState<string | null>(null);
  const [recordingModeLabel, setRecordingModeLabel] = useState('');
  const [score, setScore] = useState<{
    overall: number;
    fluency: number;
    pronunciation: number;
    vocabulary: number;
    feedbackZh: string;
  } | null>(null);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const mountedRef = useRef(true);
  const recordSessionIdRef = useRef(0);
  const chunksRef = useRef<BlobPart[]>([]);
  const timerRef = useRef<number | null>(null);
  const onBusyChangeRef = useRef(onBusyChange);
  onBusyChangeRef.current = onBusyChange;

  useEffect(() => {
    onBusyChangeRef.current?.(isRecording);
  }, [isRecording]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      recordSessionIdRef.current += 1;
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.stop();
      }
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
      }
      onBusyChangeRef.current?.(false);
    };
  }, []);

  useEffect(() => {
    return () => {
      if (recordedAudioUrl?.startsWith('blob:')) {
        URL.revokeObjectURL(recordedAudioUrl);
      }
    };
  }, [recordedAudioUrl]);

  const startRecording = async () => {
    const sessionId = ++recordSessionIdRef.current;
    setScore(null);
    setRecordedAudioUrl(null);
    setRecordSeconds(0);
    setIsRecording(true);
    if (timerRef.current !== null) window.clearInterval(timerRef.current);
    timerRef.current = window.setInterval(() => setRecordSeconds((s) => s + 1), 1000);

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mountedRef.current || recordSessionIdRef.current !== sessionId) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      streamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        if (streamRef.current === stream) {
          streamRef.current = null;
        }
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' });
        setRecordedAudioUrl(URL.createObjectURL(blob));
        setRecordingModeLabel('真实麦克风录音');
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
    } catch {
      mediaRecorderRef.current = null;
      setRecordingModeLabel('演示模式模拟音频（无麦克风回退）');
    }
  };

  const stopRecording = () => {
    recordSessionIdRef.current += 1;
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    setIsRecording(false);
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop();
    } else {
      setRecordedAudioUrl('/audio/unit1-lesson2.wav');
      setRecordingModeLabel('离线示范作品回放（无麦克风回退）');
    }
    const result = {
      overall: 92,
      fluency: 91,
      pronunciation: 90,
      vocabulary: 95,
      feedbackZh: '完整覆盖了社团时间、地点与核心词汇，语速自然且自信！',
    };
    setScore(result);
    track('recording_complete', {
      durationSeconds: recordSeconds,
      overall: result.overall,
      dynamicStage: true,
    });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
            独立表达迁移 · 口语作品录制
          </span>
          <h3 className="mt-1.5 text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
          <p className="mt-0.5 text-xs text-slate-600">{propsData.taskPromptZh}</p>
        </div>

        {!isRecording ? (
          <button
            type="button"
            onClick={() => void startRecording()}
            className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            <Mic className="h-4 w-4" />
            开始录制作品
          </button>
        ) : (
          <button
            type="button"
            onClick={stopRecording}
            className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 text-xs font-semibold text-white hover:bg-rose-700"
          >
            <Square className="h-4 w-4" />
            停止并评分 ({recordSeconds}s)
          </button>
        )}
      </div>

      {propsData.checklistItems.length > 0 && (
        <ul className="space-y-1.5 rounded-2xl bg-slate-50/85 p-3.5 text-xs text-slate-700">
          {propsData.checklistItems.map((item) => (
            <li key={item} className="flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
              <span>{item}</span>
            </li>
          ))}
        </ul>
      )}

      {propsData.starterPrompt && (
        <div className="rounded-2xl bg-emerald-50/60 px-3.5 py-2.5 text-xs text-emerald-900">
          ✨ 表达起手句：{propsData.starterPrompt}
          <button
            type="button"
            onClick={() => speakEnglish(propsData.starterPrompt!, playbackRate)}
            className="ml-2 inline-flex items-center gap-1 rounded-lg bg-white px-2 py-0.5 text-[11px] font-semibold text-emerald-800 shadow-2xs"
          >
            <Volume2 className="h-3 w-3" />
            示范
          </button>
        </div>
      )}

      {recordedAudioUrl && !isRecording && (
        <div className="space-y-3 rounded-2xl bg-slate-50/85 p-4">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-800">{recordingModeLabel}</span>
            <span className="font-mono text-slate-500">{recordSeconds}s</span>
          </div>
          <audio controls src={recordedAudioUrl} className="w-full" />
          {score && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-white p-3 shadow-2xs">
              <div>
                <p className="text-xs font-bold text-emerald-800">
                  模拟作品评分 {score.overall} / 100（流利 {score.fluency} · 发音 {score.pronunciation} · 词汇 {score.vocabulary}）
                </p>
                <p className="mt-0.5 text-[11px] text-slate-600">{score.feedbackZh}</p>
              </div>
              <button
                type="button"
                onClick={onComplete}
                className="inline-flex h-8 items-center gap-1 rounded-lg bg-emerald-600 px-3 text-xs font-semibold text-white hover:bg-emerald-700"
              >
                完成单元闭环
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
