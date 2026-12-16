import {
  AlertTriangle,
  ArrowRight,
  Camera,
  CheckCircle2,
  Headphones,
  Loader2,
  Mic,
  MicOff,
  Play,
  RefreshCw,
  Square,
  Volume2,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { virtualWukongProxy } from '../../../agent/robotProxy';
import {
  postPerceptionEvent,
  submitSpeechAttempt,
} from '../../../api/backendClient';
import { telemetryTracker, track } from '../../../telemetry/tracker';
import type {
  KnowledgeProgressItem,
  RobotPlan,
  ShadowingWidgetProps,
  SilenceVisualState,
  SpeechAttemptResponse,
  SpeechDemoScenario,
} from '../../../types/agentUi';
import type { ChunkItem, PlaybackRate, SubtitleMode } from '../../../types/textbook';
import { speakEnglish, stopSpeech } from '../../../utils/speechPlayer';

interface ShadowingAtomicCardProps {
  propsData: ShadowingWidgetProps;
  studentId: string;
  stepId: string;
  playbackRate: PlaybackRate;
  subtitleMode: SubtitleMode;
  silenceVisualState: SilenceVisualState;
  speechDemoScenario: SpeechDemoScenario;
  onBusyChange?: (busy: boolean) => void;
  onKnowledgeProgressChange?: (progress: KnowledgeProgressItem[]) => void;
  onSyncMemoryFromServer?: () => void;
  onComplete: (score: number, chunkId: string) => void;
  onSkip: () => void;
}

type ShadowPhase =
  | 'idle'
  | 'listening_model'
  | 'pause_500ms'
  | 'user_shadowing'
  | 'evaluating'
  | 'round_feedback'
  | 'silence_stuck'
  | 'mic_error'
  | 'completed';

interface RoundRecord {
  round: number;
  recordingUrl: string | null;
  response: SpeechAttemptResponse;
}

const VAD_SPEECH_THRESHOLD = 0.02;
const VAD_SPEECH_MIN_MS = 160;
const VAD_TRAILING_SILENCE_MS = 1500;
const SILENCE_WAIT_TIMEOUT_MS = 5000;
const MAX_RECORD_MS = 15000;

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => {
      const result = typeof reader.result === 'string' ? reader.result : '';
      resolve(result.includes(',') ? result.split(',', 2)[1] : result);
    };
    reader.onerror = () => reject(reader.error ?? new Error('Failed to encode audio blob'));
    reader.readAsDataURL(blob);
  });
}

function buildLocalShadowPlan(
  stepId: string,
  intent: string,
  intentLabelZh: string,
  steps: RobotPlan['steps'],
): RobotPlan {
  return {
    commandId: `local_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    stepId,
    intent,
    intentLabelZh,
    steps,
  };
}

function renderChunkSentence(
  text: string,
  stressedWords: string[],
  highlightWord: string | null,
  scaffoldVisible: boolean,
  onClickWord?: (word: string) => void,
) {
  const stressSet = new Set(stressedWords.map((w) => w.toLowerCase()));
  const hlLower = highlightWord?.toLowerCase() ?? null;

  return text.split(/(\s+)/).map((part, idx) => {
    const clean = part.replace(/[^a-zA-Z0-9']/g, '');
    const lower = clean.toLowerCase();
    if (!clean) return <span key={idx}>{part}</span>;

    if (hlLower && lower === hlLower) {
      return (
        <button
          key={idx}
          type="button"
          onClick={() => onClickWord?.(clean)}
          title="点击慢听这个重点词"
          className="anchor-highlight mx-0.5 inline-flex items-center rounded-lg bg-rose-100 px-1.5 py-0.5 font-extrabold text-rose-800 underline decoration-rose-500 decoration-2 underline-offset-2 transition hover:bg-rose-200"
        >
          {part}
        </button>
      );
    }

    if (scaffoldVisible && stressSet.has(lower)) {
      return (
        <button
          key={idx}
          type="button"
          onClick={() => onClickWord?.(clean)}
          title="点击单听重读词"
          className="mx-0.5 inline-flex items-center rounded bg-amber-100/90 px-1 font-bold text-amber-900 underline decoration-amber-400 decoration-2 underline-offset-2 hover:bg-amber-200/80"
        >
          {part}
        </button>
      );
    }

    return <span key={idx}>{part}</span>;
  });
}

export function ShadowingAtomicCard({
  propsData,
  studentId,
  stepId,
  playbackRate,
  subtitleMode,
  silenceVisualState,
  speechDemoScenario,
  onBusyChange,
  onKnowledgeProgressChange,
  onSyncMemoryFromServer,
  onComplete,
  onSkip,
}: ShadowingAtomicCardProps) {
  const chunkOptions = useMemo<ChunkItem[]>(() => {
    if (propsData.availableChunks && propsData.availableChunks.length > 0) {
      return propsData.availableChunks;
    }
    return [propsData.chunk];
  }, [propsData.availableChunks, propsData.chunk]);

  const [activeChunk, setActiveChunk] = useState<ChunkItem>(propsData.chunk);
  const [phase, setPhase] = useState<ShadowPhase>('idle');
  const [round, setRound] = useState(1);
  const [activeRate, setActiveRate] = useState<PlaybackRate>(
    ((propsData.recommendedRate || playbackRate) as PlaybackRate) || 1.0,
  );
  const [countdownMs, setCountdownMs] = useState(500);
  const [silenceRemainingMs, setSilenceRemainingMs] = useState(SILENCE_WAIT_TIMEOUT_MS);
  const [speechDetected, setSpeechDetected] = useState(false);
  const [waveBars, setWaveBars] = useState<number[]>(() => Array(16).fill(8));
  const [rmsPercent, setRmsPercent] = useState(0);
  const [micErrorZh, setMicErrorZh] = useState<string | null>(null);
  const [silenceReport, setSilenceReport] = useState<{
    micStatusZh: string;
    micHealthy: boolean;
    visualState: SilenceVisualState;
    promptZh: string;
  } | null>(null);
  const [padHighlightWord, setPadHighlightWord] = useState<string | null>(null);
  const [scaffoldVisible, setScaffoldVisible] = useState(true);
  const [roundRecords, setRoundRecords] = useState<RoundRecord[]>([]);
  const [latestErrorZh, setLatestErrorZh] = useState<string | null>(null);
  const [playingComparison, setPlayingComparison] = useState<'none' | 'model' | 'mine'>('none');

  // Refs for cleanup and real audio/VAD loop
  const mountedRef = useRef(true);
  const cancelledRef = useRef(false);
  const timersRef = useRef<number[]>([]);
  const rafIdRef = useRef<number | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const recordedChunksRef = useRef<BlobPart[]>([]);
  const playbackAudioRef = useRef<HTMLAudioElement | null>(null);
  const createdUrlsRef = useRef<string[]>([]);
  const activeSpeechRef = useRef<{ chunkId: string; round: number; startedAt: number } | null>(null);

  const silenceVisualRef = useRef(silenceVisualState);
  const speechScenarioRef = useRef(speechDemoScenario);
  const roundRecordsRef = useRef(roundRecords);
  const activeChunkRef = useRef(activeChunk);
  const onBusyChangeRef = useRef(onBusyChange);

  silenceVisualRef.current = silenceVisualState;
  speechScenarioRef.current = speechDemoScenario;
  roundRecordsRef.current = roundRecords;
  activeChunkRef.current = activeChunk;
  onBusyChangeRef.current = onBusyChange;

  const latestRecord = roundRecords[roundRecords.length - 1] ?? null;

  const clearTimers = useCallback(() => {
    for (const id of timersRef.current) {
      window.clearTimeout(id);
      window.clearInterval(id);
    }
    timersRef.current = [];
    if (rafIdRef.current !== null) {
      cancelAnimationFrame(rafIdRef.current);
      rafIdRef.current = null;
    }
  }, []);

  const stopComparisonPlayback = useCallback(() => {
    stopSpeech();
    if (playbackAudioRef.current) {
      playbackAudioRef.current.onended = null;
      playbackAudioRef.current.pause();
      playbackAudioRef.current = null;
    }
    setPlayingComparison('none');
  }, []);

  const emitSpeechEndIfNeeded = useCallback(() => {
    const active = activeSpeechRef.current;
    if (!active) return;
    activeSpeechRef.current = null;
    void postPerceptionEvent({
      type: 'speech_end',
      source: 'audio',
      data: {
        chunkId: active.chunkId,
        round: active.round,
        durationMs: Math.max(0, Date.now() - active.startedAt),
      },
      studentId,
      sessionId: telemetryTracker.getSessionId(),
    }).catch(() => {});
  }, [studentId]);

  const releaseCaptureResources = useCallback(
    (closeStream: boolean) => {
      emitSpeechEndIfNeeded();
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = null;
      }
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.onstop = null;
        try {
          mediaRecorderRef.current.stop();
        } catch {
          // Already inactive
        }
      }
      mediaRecorderRef.current = null;

      if (audioCtxRef.current) {
        void audioCtxRef.current.close().catch(() => {});
        audioCtxRef.current = null;
      }
      if (closeStream && streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
      }
      setWaveBars(Array(16).fill(8));
      setRmsPercent(0);
    },
    [emitSpeechEndIfNeeded],
  );

  useEffect(() => {
    const busy =
      phase === 'listening_model' ||
      phase === 'pause_500ms' ||
      phase === 'user_shadowing' ||
      phase === 'evaluating';
    onBusyChangeRef.current?.(busy);
  }, [phase]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      cancelledRef.current = true;
      clearTimers();
      stopComparisonPlayback();
      releaseCaptureResources(true);
      for (const url of createdUrlsRef.current) {
        URL.revokeObjectURL(url);
      }
      createdUrlsRef.current = [];
      onBusyChangeRef.current?.(false);
    };
  }, [clearTimers, releaseCaptureResources, stopComparisonPlayback]);

  const ensureMicrophoneReady = useCallback(async (): Promise<MediaStream | null> => {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setMicErrorZh('当前浏览器环境不支持麦克风采集（请使用 Chrome / Edge 并通过 localhost 或 HTTPS 访问）。');
      setPhase('mic_error');
      return null;
    }

    const existing = streamRef.current;
    if (existing && existing.getAudioTracks().some((t) => t.readyState === 'live')) {
      setMicErrorZh(null);
      return existing;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      if (!mountedRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return null;
      }
      streamRef.current = stream;
      setMicErrorZh(null);
      return stream;
    } catch (err) {
      const name = err instanceof DOMException ? err.name : '';
      const message =
        name === 'NotAllowedError' || name === 'PermissionDeniedError'
          ? '麦克风权限被拒绝：请在浏览器地址栏左侧允许本页使用麦克风，然后点击下方重试。'
          : name === 'NotFoundError'
            ? '未检测到可用麦克风设备：请插入耳机或开启电脑内置麦克风后重试。'
            : `麦克风初始化失败：${err instanceof Error ? err.message : String(err)}`;
      setMicErrorZh(message);
      setPhase('mic_error');
      return null;
    }
  }, []);

  const triggerFiveSecondSilenceBranch = useCallback(
    (targetRound: number, maxObservedRms: number) => {
      const track0 = streamRef.current?.getAudioTracks()[0] ?? null;
      const micHealthy = Boolean(track0 && track0.readyState === 'live' && !track0.muted);
      const micStatusZh = !track0
        ? '未检测到有效麦克风音轨，请检查录音权限。'
        : track0.muted
          ? '检测到系统麦克风处于静音状态，请取消静音后重试。'
          : maxObservedRms < 0.002
            ? '麦克风已授权但输入电平几乎为 0，请确认所选输入设备正常。'
            : '麦克风状态正常（已授权、有环境底噪），5 秒内未检测到人声开口。';

      const visual = silenceVisualRef.current;
      const branchMeta: Record<
        SilenceVisualState,
        {
          promptZh: string;
          cameraLabel: string;
          headOp: string;
          headLabel: string;
          armOp: string;
          armLabel: string;
          eyeOp: string;
          eyeLabel: string;
        }
      > = {
        look_at_pad: {
          promptZh: '按需观察到你正在看 Pad 思考，悟空继续柔和等待，不打断你～准备好就可以直接开口，或随时点慢速重听。',
          cameraLabel: '按需观察：look_at_pad（注视 Pad）',
          headOp: 'look_at_student',
          headLabel: '保持温和面向学生',
          armOp: 'rest',
          armLabel: '克制等待不打扰',
          eyeOp: 'thinking',
          eyeLabel: '眼屏柔光静候',
        },
        face_robot: {
          promptZh: '按需观察到你抬头看向悟空求助！需要我把语速降到 0.75x 再示范一遍吗？',
          cameraLabel: '按需观察：face_robot（看向悟空）',
          headOp: 'nod',
          headLabel: '点头回应目光求助',
          armOp: 'point_to_pad',
          armLabel: '轻指向 Pad 准备慢速带读',
          eyeOp: 'encouraging',
          eyeLabel: '眼屏显示温和鼓励',
        },
        look_away: {
          promptZh: '按需观察到视线偏离屏幕啦～悟空轻轻提醒：咱们先把注意力拉回这一句，再听一遍示范跟着读吧！',
          cameraLabel: '按需观察：look_away（视线偏离）',
          headOp: 'tilt_head',
          headLabel: '轻歪头吸引注意',
          armOp: 'wave',
          armLabel: '温和招手轻提醒',
          eyeOp: 'curious',
          eyeLabel: '眼屏柔和蓝光微闪',
        },
        uncertain: {
          promptZh: '按需视觉状态不确定（未看清表情/朝向），系统采取保守等待策略，不判走神。准备好可以直接重录或开启 0.75x 示范。',
          cameraLabel: '按需观察：uncertain（保守不武断）',
          headOp: 'look_at_student',
          headLabel: '保持中性面向学生',
          armOp: 'rest',
          armLabel: '保守待命',
          eyeOp: 'curious',
          eyeLabel: '眼屏柔和待命',
        },
      };

      const meta = branchMeta[visual];
      setSilenceReport({
        micStatusZh,
        micHealthy,
        visualState: visual,
        promptZh: meta.promptZh,
      });
      setPhase('silence_stuck');

      void postPerceptionEvent({
        type: 'behavior_start',
        source: 'video',
        confidence: visual === 'uncertain' ? 0.42 : 0.91,
        data: {
          behavior: visual,
          on_demand_check: true,
          reason: 'shadowing_5s_silence',
          chunkId: activeChunkRef.current.id,
          round: targetRound,
          micHealthy,
        },
        studentId,
        sessionId: telemetryTracker.getSessionId(),
      }).catch(() => {});

      const plan = buildLocalShadowPlan(
        stepId,
        `silence_branch_${visual}`,
        `5秒沉默分支 · ${visual}`,
        [
          {
            stepIndex: 1,
            mode: 'parallel',
            labelZh: `先检麦克风 → ${meta.cameraLabel}`,
            durationMs: 950,
            ops: [
              { part: 'camera', op: visual, labelZh: meta.cameraLabel, durationMs: 950 },
              { part: 'head', op: meta.headOp, labelZh: meta.headLabel, durationMs: 950 },
              { part: 'arm', op: meta.armOp, labelZh: meta.armLabel, durationMs: 950 },
              { part: 'eye', op: meta.eyeOp, labelZh: meta.eyeLabel, durationMs: 950 },
            ],
          },
          {
            stepIndex: 2,
            mode: 'sequential',
            labelZh: '音箱按视觉分支给出温和回应',
            durationMs: 1100,
            ops: [
              {
                part: 'speaker',
                op: 'speak',
                labelZh: '播报卡壳应对提示',
                value: meta.promptZh,
                durationMs: 1100,
              },
            ],
          },
        ],
      );
      virtualWukongProxy.executePlan(plan, { speak: true });
      virtualWukongProxy.presentBubble(
        {
          id: `silence_${Date.now()}`,
          level: visual === 'look_at_pad' || visual === 'uncertain' ? 'L1' : 'L2',
          text: meta.promptZh,
          targetAnchor: activeChunkRef.current.id,
          antiSpoilerVerified: true,
          sourceLabel: `5s 沉默按需观察 (${visual})`,
          createdAtMs: Date.now(),
        },
        false,
      );

      track('shadowing_silence_5s', {
        chunkId: activeChunkRef.current.id,
        round: targetRound,
        micHealthy,
        visualState: visual,
      });
    },
    [stepId, studentId],
  );

  const finalizeAndEvaluateRound = useCallback(
    async (
      targetRound: number,
      rateUsed: PlaybackRate,
      scaffoldUsed: boolean,
      durationMs: number,
      peakRms: number,
      detectedSpeech: boolean,
      audioBlob: Blob | null,
    ) => {
      if (cancelledRef.current || !mountedRef.current) return;
      setPhase('evaluating');
      setLatestErrorZh(null);

      let recordingUrl: string | null = null;
      let audioBase64: string | null = null;
      if (audioBlob && audioBlob.size > 0) {
        recordingUrl = URL.createObjectURL(audioBlob);
        createdUrlsRef.current.push(recordingUrl);
        audioBase64 = await blobToBase64(audioBlob);
      }

      const prevScore =
        roundRecordsRef.current[roundRecordsRef.current.length - 1]?.response.score?.total ?? null;
      const attemptNonce = `${telemetryTracker.getSessionId()}_${activeChunkRef.current.id}_r${targetRound}_${Date.now()}`;

      try {
        const res = await submitSpeechAttempt({
          studentId,
          sessionId: telemetryTracker.getSessionId(),
          stepId,
          taskId: activeChunkRef.current.id,
          chunkId: activeChunkRef.current.id,
          round: targetRound,
          attemptNonce,
          scaffoldActive: scaffoldUsed,
          playbackRate: rateUsed,
          durationMs,
          peakRms: Number(peakRms.toFixed(4)),
          speechDetected: detectedSpeech,
          audioMimeType: audioBlob?.type || 'audio/webm',
          audioBase64,
          previousTotalScore: prevScore,
          demoScenario: speechScenarioRef.current,
        });

        if (cancelledRef.current || !mountedRef.current) return;

        onKnowledgeProgressChange?.(res.knowledgeProgress);
        onSyncMemoryFromServer?.();

        setRoundRecords((prev) => [...prev, { round: targetRound, recordingUrl, response: res }]);
        setPadHighlightWord(res.padHighlightWord);
        setActiveRate(res.nextRecommendedRate as PlaybackRate);
        setScaffoldVisible(res.nextScaffoldActive || res.decision === 'practice_target');

        // Drive Wukong multi-part robotPlan synchronized with Pad highlight
        virtualWukongProxy.executePlan(res.robotPlan, {
          speak: true,
          onPadHighlight: (word) => {
            if (mountedRef.current) {
              setPadHighlightWord(word);
            }
          },
        });
        virtualWukongProxy.presentBubble(
          {
            id: `speech_${res.attemptId}`,
            level: res.decision === 'practice_target' ? 'L2' : 'L1',
            text: res.robotFeedbackZh,
            targetAnchor: res.padHighlightWord
              ? `${res.chunkId}:${res.padHighlightWord}`
              : res.chunkId,
            antiSpoilerVerified: true,
            sourceLabel: `${res.modeLabel} · 第 ${res.round} 遍`,
            createdAtMs: Date.now(),
          },
          false,
        );

        track('speech_attempt_evaluated', {
          attemptId: res.attemptId,
          chunkId: res.chunkId,
          round: res.round,
          source: res.source,
          audioQuality: res.audioQuality,
          totalScore: res.score?.total ?? null,
          decision: res.decision,
          padHighlightWord: res.padHighlightWord,
          independentVerified: res.independentVerified,
        });

        if (res.decision === 'completed_independent') {
          setPhase('completed');
          releaseCaptureResources(true);
        } else {
          setPhase('round_feedback');
          if (res.audioQuality === 'usable') {
            setRound(targetRound + 1);
          }
        }
      } catch (err) {
        if (!mountedRef.current) return;
        setLatestErrorZh(
          `语音评测请求失败：${err instanceof Error ? err.message : String(err)}`,
        );
        setPhase('round_feedback');
      }
    },
    [onKnowledgeProgressChange, onSyncMemoryFromServer, releaseCaptureResources, stepId, studentId],
  );

  const manualStopRecorderRef = useRef<(() => void) | null>(null);

  const beginLiveVadCapture = useCallback(
    (targetRound: number, rateUsed: PlaybackRate, scaffoldUsed: boolean) => {
      const stream = streamRef.current;
      if (!stream || cancelledRef.current || !mountedRef.current) {
        setMicErrorZh('麦克风音频流已中断，请点击重试重新授权。');
        setPhase('mic_error');
        return;
      }

      setPhase('user_shadowing');
      setSpeechDetected(false);
      setSilenceReport(null);
      setSilenceRemainingMs(SILENCE_WAIT_TIMEOUT_MS);

      const AudioCtxCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const audioCtx = new AudioCtxCtor();
      audioCtxRef.current = audioCtx;
      if (audioCtx.state === 'suspended') {
        void audioCtx.resume().catch(() => {});
      }

      const sourceNode = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.65;
      sourceNode.connect(analyser);

      const timeData = new Uint8Array(analyser.fftSize);
      const freqData = new Uint8Array(analyser.frequencyBinCount);

      recordedChunksRef.current = [];
      const recorder = new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;

      const captureStartedAt = Date.now();
      let voiceAccumMs = 0;
      let lastFrameAt = captureStartedAt;
      let hasSpoken = false;
      let lastVoiceAt = captureStartedAt;
      let peakRms = 0;
      let finished = false;

      const finishCapture = (reason: 'vad_silence' | 'manual' | 'max_duration' | 'timeout_5s') => {
        if (finished) return;
        finished = true;
        manualStopRecorderRef.current = null;
        clearTimers();

        const durationMs = Date.now() - captureStartedAt;
        if (reason === 'timeout_5s') {
          releaseCaptureResources(false);
          triggerFiveSecondSilenceBranch(targetRound, peakRms);
          return;
        }

        const capturedHasSpoken = hasSpoken;
        emitSpeechEndIfNeeded();
        recorder.onstop = () => {
          const blob = new Blob(recordedChunksRef.current, {
            type: recorder.mimeType || 'audio/webm',
          });
          releaseCaptureResources(false);
          void finalizeAndEvaluateRound(
            targetRound,
            rateUsed,
            scaffoldUsed,
            durationMs,
            peakRms,
            capturedHasSpoken,
            blob,
          );
        };

        if (recorder.state !== 'inactive') {
          recorder.stop();
        } else {
          releaseCaptureResources(false);
          void finalizeAndEvaluateRound(
            targetRound,
            rateUsed,
            scaffoldUsed,
            durationMs,
            peakRms,
            capturedHasSpoken,
            null,
          );
        }
      };

      manualStopRecorderRef.current = () => finishCapture('manual');

      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) recordedChunksRef.current.push(ev.data);
      };
      recorder.start(120);

      const tick = () => {
        if (finished || cancelledRef.current || !mountedRef.current) return;
        const now = Date.now();
        const dt = Math.min(100, Math.max(0, now - lastFrameAt));
        lastFrameAt = now;

        analyser.getByteTimeDomainData(timeData);
        let sumSq = 0;
        for (let i = 0; i < timeData.length; i += 1) {
          const centered = (timeData[i] - 128) / 128;
          sumSq += centered * centered;
        }
        const rms = Math.sqrt(sumSq / timeData.length);
        if (rms > peakRms) peakRms = rms;
        setRmsPercent(Math.min(100, Math.round(rms * 320)));

        analyser.getByteFrequencyData(freqData);
        const bars: number[] = [];
        const bucketSize = Math.max(1, Math.floor(freqData.length / 16));
        for (let b = 0; b < 16; b += 1) {
          let avg = 0;
          for (let j = 0; j < bucketSize; j += 1) {
            avg += freqData[b * bucketSize + j] ?? 0;
          }
          avg /= bucketSize;
          bars.push(Math.max(8, Math.min(100, Math.round((avg / 180) * 100))));
        }
        setWaveBars(bars);

        if (rms >= VAD_SPEECH_THRESHOLD) {
          voiceAccumMs += dt;
          lastVoiceAt = now;
          if (!hasSpoken && voiceAccumMs >= VAD_SPEECH_MIN_MS) {
            hasSpoken = true;
            setSpeechDetected(true);
            activeSpeechRef.current = {
              chunkId: activeChunkRef.current.id,
              round: targetRound,
              startedAt: captureStartedAt,
            };
            void postPerceptionEvent({
              type: 'speech_start',
              source: 'audio',
              data: { chunkId: activeChunkRef.current.id, round: targetRound },
              studentId,
              sessionId: telemetryTracker.getSessionId(),
            }).catch(() => {});
          }
        }

        const elapsed = now - captureStartedAt;
        if (!hasSpoken) {
          const remaining = Math.max(0, SILENCE_WAIT_TIMEOUT_MS - elapsed);
          setSilenceRemainingMs(remaining);
          if (elapsed >= SILENCE_WAIT_TIMEOUT_MS) {
            finishCapture('timeout_5s');
            return;
          }
        } else {
          if (now - lastVoiceAt >= VAD_TRAILING_SILENCE_MS) {
            finishCapture('vad_silence');
            return;
          }
          if (elapsed >= MAX_RECORD_MS) {
            finishCapture('max_duration');
            return;
          }
        }

        rafIdRef.current = requestAnimationFrame(tick);
      };

      rafIdRef.current = requestAnimationFrame(tick);
    },
    [
      clearTimers,
      emitSpeechEndIfNeeded,
      finalizeAndEvaluateRound,
      releaseCaptureResources,
      studentId,
      triggerFiveSecondSilenceBranch,
    ],
  );

  const runRoundFlow = useCallback(
    async (
      targetRound: number,
      overrideRate?: PlaybackRate,
      overrideScaffold?: boolean,
      skipModelDemo = false,
    ) => {
      stopComparisonPlayback();
      clearTimers();
      releaseCaptureResources(false);
      cancelledRef.current = false;
      setLatestErrorZh(null);
      setSilenceReport(null);

      const stream = await ensureMicrophoneReady();
      if (!stream || cancelledRef.current || !mountedRef.current) return;

      const rateToUse = overrideRate ?? activeRate;
      const scaffoldToUse = overrideScaffold ?? scaffoldVisible;
      setActiveRate(rateToUse);
      setRound(targetRound);

      if (skipModelDemo) {
        beginLiveVadCapture(targetRound, rateToUse, scaffoldToUse);
        return;
      }

      setPhase('listening_model');
      const demoPlan = buildLocalShadowPlan(
        stepId,
        `demonstrate_r${targetRound}`,
        `第 ${targetRound} 遍示范 · 音箱与头部协同`,
        [
          {
            stepIndex: 1,
            mode: 'parallel',
            labelZh: `转头看 Pad + 音箱 ${rateToUse}x 播放教材原声`,
            durationMs: 1200,
            ops: [
              { part: 'head', op: 'look_at_pad', labelZh: '转头朝向 Pad 句卡', durationMs: 1200 },
              {
                part: 'speaker',
                op: 'play_audio',
                labelZh: `播放原声 (${rateToUse}x)`,
                durationMs: 1200,
              },
              { part: 'eye', op: 'focus', labelZh: '眼屏同步示范状态', durationMs: 1200 },
            ],
          },
        ],
      );
      virtualWukongProxy.executePlan(demoPlan, { speak: false });

      track('shadowing_round_start', {
        chunkId: activeChunkRef.current.id,
        round: targetRound,
        playbackRate: rateToUse,
        scaffoldVisible: scaffoldToUse,
      });

      speakEnglish(activeChunkRef.current.exampleEn, rateToUse, () => {
        if (cancelledRef.current || !mountedRef.current) return;

        setPhase('pause_500ms');
        setCountdownMs(500);

        const handoffPlan = buildLocalShadowPlan(
          stepId,
          `handoff_r${targetRound}`,
          '500ms 交棒 · 邀请学生开口',
          [
            {
              stepIndex: 1,
              mode: 'parallel',
              labelZh: '转头面向学生 + 抬手交棒 + 眼屏倾听',
              durationMs: 550,
              ops: [
                { part: 'head', op: 'look_at_student', labelZh: '转头面向学生', durationMs: 550 },
                { part: 'arm', op: 'invite_speak', labelZh: '抬手交棒示意开口', durationMs: 550 },
                { part: 'eye', op: 'listen', labelZh: '眼屏切换倾听波纹', durationMs: 550 },
              ],
            },
          ],
        );
        virtualWukongProxy.executePlan(handoffPlan, { speak: false });

        const pauseStart = Date.now();
        const cdTimer = window.setInterval(() => {
          setCountdownMs(Math.max(0, 500 - (Date.now() - pauseStart)));
        }, 50);
        timersRef.current.push(cdTimer);

        const pauseTimer = window.setTimeout(() => {
          window.clearInterval(cdTimer);
          if (cancelledRef.current || !mountedRef.current) return;
          beginLiveVadCapture(targetRound, rateToUse, scaffoldToUse);
        }, 500);
        timersRef.current.push(pauseTimer);
      }, (playErr) => {
        if (cancelledRef.current || !mountedRef.current) return;
        setLatestErrorZh(playErr);
        setPhase('idle');
      });
    },
    [
      activeRate,
      beginLiveVadCapture,
      clearTimers,
      ensureMicrophoneReady,
      releaseCaptureResources,
      scaffoldVisible,
      stepId,
      stopComparisonPlayback,
    ],
  );

  const handleStopAll = useCallback(() => {
    cancelledRef.current = true;
    manualStopRecorderRef.current = null;
    clearTimers();
    stopComparisonPlayback();
    releaseCaptureResources(true);
    setPhase(roundRecords.length > 0 ? 'round_feedback' : 'idle');
  }, [clearTimers, releaseCaptureResources, roundRecords.length, stopComparisonPlayback]);

  const handleSwitchChunk = (nextChunk: ChunkItem) => {
    if (nextChunk.id === activeChunk.id) return;
    cancelledRef.current = true;
    manualStopRecorderRef.current = null;
    clearTimers();
    stopComparisonPlayback();
    releaseCaptureResources(true);
    setActiveChunk(nextChunk);
    setPhase('idle');
    setRound(1);
    setActiveRate(1.0);
    setPadHighlightWord(null);
    setScaffoldVisible(true);
    setRoundRecords([]);
    setSilenceReport(null);
    setLatestErrorZh(null);
    setMicErrorZh(null);
  };

  const handlePlayModelComparison = () => {
    stopComparisonPlayback();
    setPlayingComparison('model');
    speakEnglish(activeChunk.exampleEn, activeRate, () => {
      if (mountedRef.current) setPlayingComparison('none');
    });
  };

  const handlePlayMyRecording = (url: string | null) => {
    if (!url) return;
    stopComparisonPlayback();
    const audio = new Audio(url);
    playbackAudioRef.current = audio;
    setPlayingComparison('mine');
    audio.onended = () => {
      playbackAudioRef.current = null;
      if (mountedRef.current) setPlayingComparison('none');
    };
    void audio.play().catch(() => {
      if (mountedRef.current) setPlayingComparison('none');
    });
  };

  const handlePronounceWord = (word: string) => {
    stopComparisonPlayback();
    speakEnglish(word, 0.75);
  };

  const completedIndependentScore =
    latestRecord?.response.independentVerified && latestRecord.response.score
      ? Math.round(latestRecord.response.score.total)
      : null;

  return (
    <div data-testid="shadowing-atomic-card" className="space-y-4">
      {/* Header + Chunk Switcher */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{propsData.subtitleZh}</p>
        </div>
        <div className="flex items-center gap-1.5">
          {([0.75, 1.0] as PlaybackRate[]).map((rate) => (
            <button
              key={rate}
              type="button"
              onClick={() => setActiveRate(rate)}
              className={`rounded-lg px-2 py-1 font-mono text-[11px] font-semibold transition ${
                activeRate === rate
                  ? 'bg-indigo-600 text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {rate}x
            </button>
          ))}
        </div>
      </div>

      {/* All Chunks in Unit 1 Group */}
      {chunkOptions.length > 1 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-slate-500">切换本组词块：</span>
          {chunkOptions.map((item) => {
            const active = item.id === activeChunk.id;
            return (
              <button
                key={item.id}
                type="button"
                data-testid={`switch-chunk-${item.id}`}
                onClick={() => handleSwitchChunk(item)}
                className={`rounded-xl px-2.5 py-1 text-[11px] font-semibold transition ${
                  active
                    ? 'bg-indigo-600 text-white shadow-2xs'
                    : 'bg-slate-100 text-slate-600 hover:bg-indigo-50 hover:text-indigo-700'
                }`}
              >
                {item.id}
                {item.id === 'chk-3' ? ' ★' : ''} · {item.chunkEn.split(' ').slice(0, 3).join(' ')}
              </button>
            );
          })}
        </div>
      )}

      {/* Main Sentence Card */}
      <div className="rounded-2xl bg-gradient-to-br from-indigo-50/60 via-slate-50/70 to-sky-50/60 p-4 ring-1 ring-indigo-100/80">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-indigo-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-indigo-700">
                {activeChunk.id}
              </span>
              <span className="text-xs font-semibold text-indigo-700">{activeChunk.chunkEn}</span>
              {!scaffoldVisible && (
                <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
                  已撤去词块高亮支架 · 独立验证
                </span>
              )}
            </div>

            <p className="mt-2 text-lg leading-relaxed font-bold text-slate-900">
              {renderChunkSentence(
                activeChunk.exampleEn,
                activeChunk.stressedWords,
                padHighlightWord,
                scaffoldVisible,
                handlePronounceWord,
              )}
            </p>
            {subtitleMode !== 'en' && subtitleMode !== 'hidden' && (
              <p className="mt-1 text-xs text-slate-500">{activeChunk.exampleZh}</p>
            )}
          </div>

          <button
            type="button"
            onClick={handlePlayModelComparison}
            className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl border border-indigo-200 bg-white px-3 text-xs font-semibold text-indigo-700 hover:bg-indigo-50"
          >
            <Volume2 className="h-4 w-4" />
            原声示范 ({activeRate}x)
          </button>
        </div>

        {/* Highlighted Target Word Quick Practice Strip */}
        {padHighlightWord && (
          <div
            data-testid="pad-highlight-word-banner"
            className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50/90 px-3 py-2 text-xs text-rose-900"
          >
            <div>
              <span className="font-bold">🎯 局部补练焦点词：{padHighlightWord}</span>
              <span className="ml-2 text-[11px] text-rose-700">
                点击右侧按钮可单听 0.75x 单词原声，再连回整句补读
              </span>
            </div>
            <button
              type="button"
              onClick={() => handlePronounceWord(padHighlightWord)}
              className="inline-flex h-7.5 items-center gap-1 rounded-lg bg-rose-600 px-2.5 text-[11px] font-semibold text-white hover:bg-rose-700"
            >
              <Volume2 className="h-3.5 w-3.5" />
              点听 {padHighlightWord} (0.75x)
            </button>
          </div>
        )}

        {/* 3-Round Progress Strip */}
        <div className="mt-4 grid grid-cols-3 gap-2">
          {[
            { num: 1, label: '第 1 遍 · 找困难' },
            { num: 2, label: '第 2 遍 · 带提示修正' },
            { num: 3, label: '第 3 遍 · 独立验证' },
          ].map((item) => {
            const rec = roundRecords.find(
              (r) => r.round === item.num && r.response.audioQuality === 'usable',
            );
            const isCurrent =
              phase !== 'completed' && round === item.num && !rec;
            return (
              <div
                key={item.num}
                className={`rounded-xl px-3 py-2 text-xs transition ${
                  rec
                    ? 'bg-emerald-50 text-emerald-900 ring-1 ring-emerald-200'
                    : isCurrent
                      ? 'bg-white text-indigo-900 ring-2 ring-indigo-500/30'
                      : 'bg-white/75 text-slate-500'
                }`}
              >
                <div className="flex items-center justify-between font-semibold">
                  <span>{item.label}</span>
                  {rec && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />}
                </div>
                <p className="mt-0.5 text-[11px]">
                  {rec && rec.response.score
                    ? `${Math.round(rec.response.score.total)} 分 · ${
                        rec.response.decision === 'practice_target'
                          ? `漏读 ${rec.response.targetWord}`
                          : rec.response.decision === 'verify_independent'
                            ? '已补读修正'
                            : '独立达标'
                      }`
                    : isCurrent
                      ? phase === 'listening_model'
                        ? '🎧 播放原声示范...'
                        : phase === 'pause_500ms'
                          ? `⏳ 交棒蓄力 (${countdownMs}ms)`
                          : phase === 'user_shadowing'
                            ? speechDetected
                              ? '🎙️ 正在收音（停顿 1.5s 自动结束）'
                              : `🎙️ 请开口跟读 (${(silenceRemainingMs / 1000).toFixed(1)}s)`
                            : phase === 'evaluating'
                              ? '⚙️ 后端评测中...'
                              : '准备开始'
                      : '待进行'}
                </p>
              </div>
            );
          })}
        </div>

        {/* Real-time Microphone Waveform & VAD Bar */}
        {phase === 'user_shadowing' && (
          <div
            data-testid="live-mic-waveform"
            className="mt-3 space-y-2 rounded-xl border border-indigo-200 bg-white p-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 font-semibold text-indigo-700">
                <Mic className="h-4 w-4 animate-pulse text-rose-500" />
                {speechDetected
                  ? `第 ${round} 遍真实收音中 · 检测到人声，说完静音 1.5s 自动判停`
                  : `第 ${round} 遍自动收音就绪 · 请直接开口（${(silenceRemainingMs / 1000).toFixed(1)}s 无声触发卡壳观察）`}
              </span>
              <span className="font-mono text-[11px] text-slate-500">
                实时音量 {rmsPercent}%
              </span>
            </div>

            <div className="flex h-10 items-end justify-between gap-1 rounded-lg bg-slate-50 px-3 py-1.5">
              {waveBars.map((height, i) => (
                <span
                  key={i}
                  className={`w-full rounded-full transition-all duration-75 ${
                    speechDetected ? 'bg-indigo-600' : 'bg-slate-400'
                  }`}
                  style={{ height: `${height}%` }}
                />
              ))}
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                data-testid="manual-finish-recording-btn"
                onClick={() => manualStopRecorderRef.current?.()}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-emerald-600 px-3 text-xs font-semibold text-white hover:bg-emerald-700"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                说完，提前结束并评测
              </button>
              <button
                type="button"
                onClick={handleStopAll}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                <Square className="h-3 w-3" />
                取消
              </button>
            </div>
          </div>
        )}

        {/* Evaluating Spinner */}
        {phase === 'evaluating' && (
          <div className="mt-3 flex items-center gap-2 rounded-xl border border-indigo-100 bg-white px-3.5 py-3 text-xs text-indigo-700">
            <Loader2 className="h-4 w-4 animate-spin" />
            <span>正在提交真实音频至后端语音评测接口（POST /api/speech/attempts）...</span>
          </div>
        )}

        {/* Mic Permission Denied / Error */}
        {phase === 'mic_error' && micErrorZh && (
          <div
            data-testid="mic-permission-error"
            className="mt-3 space-y-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900"
          >
            <div className="flex items-start gap-2">
              <MicOff className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <div>
                <p className="font-bold">无法启动浏览器麦克风</p>
                <p className="mt-0.5 text-rose-800">{micErrorZh}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => void runRoundFlow(round)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-rose-600 px-3 text-xs font-semibold text-white hover:bg-rose-700"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              重新请求麦克风权限并开始
            </button>
          </div>
        )}

        {/* 5-Second Silence Stuck Branch */}
        {phase === 'silence_stuck' && silenceReport && (
          <div
            data-testid="silence-stuck-panel"
            className="mt-3 space-y-2.5 rounded-xl border border-amber-300 bg-amber-50/90 p-3.5 text-xs text-amber-950"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-bold">
                <AlertTriangle className="h-4 w-4 text-amber-600" />
                5 秒未检测到人声 · 已完成麦克风自检与按需视觉观察
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-indigo-700">
                <Camera className="h-3 w-3" />
                {silenceReport.visualState}
              </span>
            </div>
            <p className="rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] text-slate-700">
              <strong>麦克风检查：</strong>
              {silenceReport.micStatusZh}
            </p>
            <p className="leading-relaxed text-amber-950">{silenceReport.promptZh}</p>
            <div className="flex flex-wrap gap-2">
              {silenceReport.visualState === 'face_robot' ? (
                <>
                  <button
                    type="button"
                    onClick={() => void runRoundFlow(round, 0.75, true, false)}
                    className="inline-flex h-8.5 items-center gap-1.5 rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white hover:bg-indigo-700"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                    需要！0.75x 慢速再示范一遍
                  </button>
                  <button
                    type="button"
                    onClick={() => void runRoundFlow(round, activeRate, scaffoldVisible, true)}
                    className="inline-flex h-8.5 items-center gap-1 rounded-lg border border-amber-300 bg-white px-3 text-xs font-semibold text-amber-900 hover:bg-amber-100"
                  >
                    直接重新开口跟读
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => void runRoundFlow(round, activeRate, scaffoldVisible, true)}
                    className="inline-flex h-8.5 items-center gap-1.5 rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white hover:bg-indigo-700"
                  >
                    <Mic className="h-3.5 w-3.5" />
                    继续等待并开口收音
                  </button>
                  <button
                    type="button"
                    onClick={() => void runRoundFlow(round, 0.75, true, false)}
                    className="inline-flex h-8.5 items-center gap-1 rounded-lg border border-amber-300 bg-white px-3 text-xs font-semibold text-amber-900 hover:bg-amber-100"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                    听一遍 0.75x 慢速示范
                  </button>
                </>
              )}
            </div>
          </div>
        )}

        {/* Backend Speech Evaluation Feedback & Word Alignment */}
        {latestRecord && (phase === 'round_feedback' || phase === 'completed') && (
          <div
            data-testid="speech-eval-feedback"
            className={`mt-3 space-y-3 rounded-2xl border p-3.5 text-xs ${
              latestRecord.response.audioQuality === 'unusable'
                ? 'border-amber-200 bg-amber-50/80'
                : latestRecord.response.decision === 'practice_target'
                  ? 'border-rose-200 bg-white'
                  : 'border-emerald-200 bg-emerald-50/60'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-md bg-slate-900 px-2 py-0.5 font-mono text-[10px] font-semibold text-white">
                  {latestRecord.response.modeLabel}
                </span>
                <span className="font-bold text-slate-900">
                  第 {latestRecord.response.round} 遍评测结果
                </span>
                {latestRecord.response.score ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 font-mono text-xs font-bold text-indigo-700">
                    {Math.round(latestRecord.response.score.total)} /{' '}
                    {latestRecord.response.score.scale}
                    {latestRecord.response.scoreDelta !== null && (
                      <span
                        className={
                          latestRecord.response.scoreDelta >= 0
                            ? 'text-emerald-600'
                            : 'text-slate-500'
                        }
                      >
                        ({latestRecord.response.previousScore}→
                        {Math.round(latestRecord.response.score.total)},{' '}
                        {latestRecord.response.scoreDelta >= 0 ? '+' : ''}
                        {latestRecord.response.scoreDelta})
                      </span>
                    )}
                  </span>
                ) : (
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-900">
                    本次未评分（不计分不扣分）
                  </span>
                )}
              </div>

              {/* Original vs My Recording Comparison Controls */}
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  data-testid="compare-play-model-btn"
                  onClick={handlePlayModelComparison}
                  className={`inline-flex h-7.5 items-center gap-1 rounded-lg border px-2.5 text-[11px] font-semibold transition ${
                    playingComparison === 'model'
                      ? 'border-indigo-500 bg-indigo-600 text-white'
                      : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <Volume2 className="h-3.5 w-3.5" />
                  听原声
                </button>
                <button
                  type="button"
                  data-testid="compare-play-mine-btn"
                  disabled={!latestRecord.recordingUrl}
                  onClick={() => handlePlayMyRecording(latestRecord.recordingUrl)}
                  className={`inline-flex h-7.5 items-center gap-1 rounded-lg border px-2.5 text-[11px] font-semibold transition disabled:opacity-40 ${
                    playingComparison === 'mine'
                      ? 'border-emerald-500 bg-emerald-600 text-white'
                      : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <Headphones className="h-3.5 w-3.5" />
                  听我的录音
                </button>
              </div>
            </div>

            {/* Sub-scores & Independent Verification Separation */}
            {latestRecord.response.score && (
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-600">
                {latestRecord.response.score.accuracy !== null && (
                  <span className="rounded bg-slate-100 px-2 py-0.5">
                    准确度 {Math.round(latestRecord.response.score.accuracy)}
                  </span>
                )}
                {latestRecord.response.score.fluency !== null && (
                  <span className="rounded bg-slate-100 px-2 py-0.5">
                    流利度 {Math.round(latestRecord.response.score.fluency)}
                  </span>
                )}
                {latestRecord.response.score.integrity !== null && (
                  <span className="rounded bg-slate-100 px-2 py-0.5">
                    完整度 {Math.round(latestRecord.response.score.integrity)}
                  </span>
                )}
                <span
                  className={`rounded px-2 py-0.5 font-semibold ${
                    latestRecord.response.independentVerified
                      ? 'bg-emerald-100 text-emerald-800'
                      : latestRecord.response.decision === 'verify_independent'
                        ? 'bg-sky-100 text-sky-800'
                        : 'bg-rose-100 text-rose-800'
                  }`}
                >
                  目标词块状态：
                  {latestRecord.response.independentVerified
                    ? '独立完整达标 ✓'
                    : latestRecord.response.decision === 'verify_independent'
                      ? '带提示已修正（待独立验证）'
                      : `漏读 ${latestRecord.response.targetWord}（待局部补练）`}
                </span>
              </div>
            )}

            {/* Word-level Alignment Evidence */}
            {latestRecord.response.evidence.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {latestRecord.response.evidence.map((ev) => (
                  <button
                    key={`${ev.wordIndex}_${ev.word}`}
                    type="button"
                    onClick={() => handlePronounceWord(ev.word)}
                    className={`inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-semibold transition ${
                      ev.status === 'omission'
                        ? 'bg-rose-100 text-rose-800 ring-1 ring-rose-300'
                        : ev.status === 'corrected'
                          ? 'bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300'
                          : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    <span>{ev.word}</span>
                    {ev.status === 'omission' && (
                      <span className="rounded bg-rose-600 px-1 text-[9px] text-white">漏读</span>
                    )}
                    {ev.status === 'corrected' && (
                      <span className="rounded bg-emerald-600 px-1 text-[9px] text-white">已补读</span>
                    )}
                  </button>
                ))}
              </div>
            )}

            <p className="leading-relaxed text-slate-800">
              {latestRecord.response.robotFeedbackZh}
            </p>

            {/* Score Comparison History across rounds */}
            {roundRecords.length > 1 && (
              <div className="flex flex-wrap items-center gap-2 border-t border-slate-200/70 pt-2 text-[11px] text-slate-600">
                <span className="font-semibold text-slate-700">三遍轨迹对比：</span>
                {roundRecords.map((rec, idx) => (
                  <span key={rec.response.attemptId} className="inline-flex items-center gap-1">
                    <span className="rounded bg-white px-2 py-0.5 font-mono ring-1 ring-slate-200">
                      第{rec.round}遍{' '}
                      {rec.response.score ? `${Math.round(rec.response.score.total)}分` : '未评分'}
                      {rec.response.independentVerified ? ' (独立)' : ''}
                    </span>
                    {idx < roundRecords.length - 1 && <span>→</span>}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {latestErrorZh && (
          <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            {latestErrorZh}
          </div>
        )}

        {/* Primary Action Bar */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            {phase === 'idle' && (
              <button
                type="button"
                data-testid="start-shadowing-btn"
                onClick={() => void runRoundFlow(1, activeRate, true, false)}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-indigo-600 px-4 text-xs font-semibold text-white shadow-xs hover:bg-indigo-700"
              >
                <Play className="h-3.5 w-3.5" />
                开始第 1 遍跟读（自动收音）
              </button>
            )}

            {phase === 'round_feedback' && latestRecord && (
              <button
                type="button"
                data-testid="next-shadowing-round-btn"
                onClick={() => {
                  if (latestRecord.response.audioQuality === 'unusable') {
                    void runRoundFlow(
                      latestRecord.round,
                      activeRate,
                      scaffoldVisible,
                      false,
                    );
                  } else {
                    void runRoundFlow(
                      round,
                      latestRecord.response.nextRecommendedRate as PlaybackRate,
                      latestRecord.response.nextScaffoldActive,
                      false,
                    );
                  }
                }}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-indigo-600 px-4 text-xs font-semibold text-white shadow-xs hover:bg-indigo-700"
              >
                <Mic className="h-3.5 w-3.5" />
                {latestRecord.response.audioQuality === 'unusable'
                  ? `重新录制第 ${latestRecord.round} 遍`
                  : latestRecord.response.decision === 'practice_target'
                    ? `开始第 ${round} 遍：0.75x 带提示补读「${latestRecord.response.targetWord}」`
                    : `开始第 ${round} 遍：撤去提示独立验证 (1.0x)`}
              </button>
            )}

            {phase === 'completed' && (
              <button
                type="button"
                onClick={() => {
                  setRoundRecords([]);
                  setRound(1);
                  setPadHighlightWord(null);
                  setScaffoldVisible(true);
                  setActiveRate(1.0);
                  setPhase('idle');
                }}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-indigo-200 bg-white px-3.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                重练本句三遍
              </button>
            )}

            {(phase === 'listening_model' || phase === 'pause_500ms') && (
              <button
                type="button"
                onClick={handleStopAll}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 text-xs font-semibold text-white hover:bg-rose-700"
              >
                <Square className="h-3.5 w-3.5" />
                停止当前示范
              </button>
            )}
          </div>

          <button
            type="button"
            data-testid="shadowing-finish-or-skip-btn"
            onClick={() =>
              completedIndependentScore !== null
                ? onComplete(completedIndependentScore, activeChunk.id)
                : onSkip()
            }
            className={`inline-flex h-9 items-center gap-1 rounded-xl border px-3.5 text-xs font-semibold transition ${
              completedIndependentScore !== null
                ? 'border-emerald-500 bg-emerald-600 text-white hover:bg-emerald-700'
                : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
            }`}
          >
            {propsData.isRefreshBreak
              ? '换脑完成 · 回到原卡'
              : completedIndependentScore !== null
                ? `独立跟读达标 (${completedIndependentScore}分) · 下一项`
                : '跳过本句 · 下一项'}
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
