import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { telemetryTracker, track } from '../telemetry/tracker';
import { stopSpeech } from '../utils/speechPlayer';
import type {
  Lesson,
  PlaybackMode,
  PlaybackRate,
  SentenceItem,
  SubtitleMode,
} from '../types/textbook';

interface UseAudioTextbookOptions {
  lesson: Lesson | null;
  onSentenceRepeat?: (sentenceId: string, count: number) => void;
}

function enablePreservesPitch(audio: HTMLAudioElement): void {
  const el = audio as HTMLAudioElement & {
    preservesPitch?: boolean;
    mozPreservesPitch?: boolean;
    webkitPreservesPitch?: boolean;
  };
  el.preservesPitch = true;
  el.mozPreservesPitch = true;
  el.webkitPreservesPitch = true;
}

export interface UseAudioTextbookResult {
  isPlaying: boolean;
  isReady: boolean;
  currentTimeMs: number;
  durationMs: number;
  activeSentenceId: string | null;
  activeSentenceIndex: number;
  playbackRate: PlaybackRate;
  playbackMode: PlaybackMode;
  subtitleMode: SubtitleMode;
  audioError: string | null;
  pause: () => void;
  togglePlay: () => void;
  playSentence: (sentenceId: string) => void;
  prevSentence: () => void;
  nextSentence: () => void;
  seekToMs: (targetMs: number, reason?: 'scrubber' | 'programmatic') => void;
  setPlaybackRate: (rate: PlaybackRate) => void;
  setPlaybackMode: (mode: PlaybackMode) => void;
  setSubtitleMode: (mode: SubtitleMode) => void;
}

function findSentenceAtTime(
  sentences: readonly SentenceItem[],
  timeMs: number,
): SentenceItem | null {
  if (sentences.length === 0) {
    return null;
  }

  for (const sentence of sentences) {
    if (timeMs >= sentence.startMs && timeMs < sentence.endMs) {
      return sentence;
    }
  }

  if (timeMs < sentences[0].startMs) {
    return sentences[0];
  }

  for (let i = sentences.length - 1; i >= 0; i -= 1) {
    if (timeMs >= sentences[i].startMs) {
      return sentences[i];
    }
  }

  return sentences[0];
}

export function useAudioTextbook({
  lesson,
  onSentenceRepeat,
}: UseAudioTextbookOptions): UseAudioTextbookResult {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafIdRef = useRef<number | null>(null);
  const pendingSeekMsRef = useRef<number | null>(null);
  const lastLoopAtRef = useRef<number>(0);
  const repeatHistoryRef = useRef<Map<string, number[]>>(new Map());
  const onSentenceRepeatRef = useRef(onSentenceRepeat);
  onSentenceRepeatRef.current = onSentenceRepeat;

  const [isPlaying, setIsPlaying] = useState(false);
  const [isReady, setIsReady] = useState(false);
  const [currentTimeMs, setCurrentTimeMs] = useState(0);
  const [durationMs, setDurationMs] = useState(0);
  const [activeSentenceId, setActiveSentenceId] = useState<string | null>(null);
  const [playbackRate, setPlaybackRateState] = useState<PlaybackRate>(1.0);
  const [playbackMode, setPlaybackModeState] = useState<PlaybackMode>('continuous');
  const [subtitleMode, setSubtitleModeState] = useState<SubtitleMode>('bilingual');
  const [audioError, setAudioError] = useState<string | null>(null);

  // Refs mirror latest state for rAF loop and native audio event listeners
  const lessonRef = useRef<Lesson | null>(lesson);
  const playbackRateRef = useRef<PlaybackRate>(playbackRate);
  const playbackModeRef = useRef<PlaybackMode>(playbackMode);
  const subtitleModeRef = useRef<SubtitleMode>(subtitleMode);
  const activeSentenceIdRef = useRef<string | null>(activeSentenceId);
  const isPlayingRef = useRef<boolean>(isPlaying);

  lessonRef.current = lesson;
  playbackRateRef.current = playbackRate;
  playbackModeRef.current = playbackMode;
  subtitleModeRef.current = subtitleMode;
  activeSentenceIdRef.current = activeSentenceId;
  isPlayingRef.current = isPlaying;

  const recordSentenceHit = useCallback((sentenceId: string) => {
    const now = Date.now();
    const recent = (repeatHistoryRef.current.get(sentenceId) ?? []).filter(
      (ts) => now - ts <= 30_000,
    );
    recent.push(now);
    repeatHistoryRef.current.set(sentenceId, recent);
    if (recent.length >= 3) {
      onSentenceRepeatRef.current?.(sentenceId, recent.length);
    }
  }, []);

  const syncTimeAndSentence = useCallback(() => {
    const audio = audioRef.current;
    const currentLesson = lessonRef.current;
    if (!audio || !currentLesson) {
      return;
    }

    const nowMs = Math.round(audio.currentTime * 1000);
    setCurrentTimeMs(nowMs);

    const sentences = currentLesson.sentences;
    if (sentences.length === 0) {
      return;
    }

    if (playbackModeRef.current === 'single_loop') {
      const target =
        sentences.find((item) => item.id === activeSentenceIdRef.current) ??
        findSentenceAtTime(sentences, nowMs) ??
        sentences[0];

      if (!audio.paused && target && nowMs >= target.endMs - 25) {
        const nowTick = Date.now();
        audio.currentTime = target.startMs / 1000;
        setCurrentTimeMs(target.startMs);
        if (nowTick - lastLoopAtRef.current > 250) {
          lastLoopAtRef.current = nowTick;
          track('sentence_loop_repeat', {
            sentenceIndex: target.index,
            startMs: target.startMs,
            endMs: target.endMs,
          });
          recordSentenceHit(target.id);
        }
        return;
      }

      if (target && target.id !== activeSentenceIdRef.current) {
        activeSentenceIdRef.current = target.id;
        setActiveSentenceId(target.id);
        telemetryTracker.setContext({ sentenceId: target.id });
      }
      return;
    }

    const matched = findSentenceAtTime(sentences, nowMs);
    if (matched && matched.id !== activeSentenceIdRef.current) {
      activeSentenceIdRef.current = matched.id;
      setActiveSentenceId(matched.id);
      telemetryTracker.setContext({ sentenceId: matched.id });
      track('sentence_change', {
        sentenceIndex: matched.index,
        timeMs: nowMs,
        mode: 'continuous',
      });
    }
  }, []);

  // Initialize single persistent HTMLAudioElement
  useEffect(() => {
    const audio = new Audio();
    audio.preload = 'auto';
    enablePreservesPitch(audio);
    audioRef.current = audio;

    const handleLoadedMetadata = () => {
      const metaDurationMs = Number.isFinite(audio.duration)
        ? Math.round(audio.duration * 1000)
        : lessonRef.current?.durationMs ?? 0;
      setDurationMs(metaDurationMs);
      setIsReady(true);
      setAudioError(null);
      audio.playbackRate = playbackRateRef.current;

      if (pendingSeekMsRef.current !== null) {
        audio.currentTime = Math.max(0, pendingSeekMsRef.current) / 1000;
        pendingSeekMsRef.current = null;
      }
    };

    const handlePlay = () => {
      isPlayingRef.current = true;
      setIsPlaying(true);
      audio.playbackRate = playbackRateRef.current;
    };

    const handlePause = () => {
      isPlayingRef.current = false;
      setIsPlaying(false);
    };

    const handleTimeUpdate = () => {
      syncTimeAndSentence();
    };

    const handleEnded = () => {
      const currentLesson = lessonRef.current;
      if (
        playbackModeRef.current === 'single_loop' &&
        currentLesson &&
        currentLesson.sentences.length > 0
      ) {
        const target =
          currentLesson.sentences.find(
            (item) => item.id === activeSentenceIdRef.current,
          ) ?? currentLesson.sentences[currentLesson.sentences.length - 1];
        audio.currentTime = target.startMs / 1000;
        audio.playbackRate = playbackRateRef.current;
        void Promise.resolve(audio.play()).catch(() => {});
        return;
      }

      isPlayingRef.current = false;
      setIsPlaying(false);
      track('audio_ended', {
        durationMs: Math.round((audio.duration || 0) * 1000),
      });
    };

    const handleError = () => {
      isPlayingRef.current = false;
      setIsPlaying(false);
      setIsReady(false);
      setAudioError('音频加载或解码失败，请检查离线音频路径或重新导入本地音频。');
    };

    audio.addEventListener('loadedmetadata', handleLoadedMetadata);
    audio.addEventListener('play', handlePlay);
    audio.addEventListener('pause', handlePause);
    audio.addEventListener('timeupdate', handleTimeUpdate);
    audio.addEventListener('ended', handleEnded);
    audio.addEventListener('error', handleError);

    return () => {
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current);
      }
      audio.pause();
      audio.removeEventListener('loadedmetadata', handleLoadedMetadata);
      audio.removeEventListener('play', handlePlay);
      audio.removeEventListener('pause', handlePause);
      audio.removeEventListener('timeupdate', handleTimeUpdate);
      audio.removeEventListener('ended', handleEnded);
      audio.removeEventListener('error', handleError);
      audio.src = '';
      audioRef.current = null;
    };
  }, [recordSentenceHit, syncTimeAndSentence]);

  // High-frequency rAF loop while audio is playing for crisp single-loop boundaries
  useEffect(() => {
    if (!isPlaying) {
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = null;
      }
      return;
    }

    const tick = () => {
      syncTimeAndSentence();
      rafIdRef.current = requestAnimationFrame(tick);
    };

    rafIdRef.current = requestAnimationFrame(tick);

    return () => {
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = null;
      }
    };
  }, [isPlaying, syncTimeAndSentence]);

  // Reset audio source when switching lesson
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }

    audio.pause();
    isPlayingRef.current = false;
    setIsPlaying(false);
    setAudioError(null);
    pendingSeekMsRef.current = null;

    if (!lesson) {
      setIsReady(false);
      setCurrentTimeMs(0);
      setDurationMs(0);
      setActiveSentenceId(null);
      activeSentenceIdRef.current = null;
      telemetryTracker.setContext({
        unitId: null,
        lessonId: null,
        sentenceId: null,
      });
      return;
    }

    const firstSentenceId = lesson.sentences[0]?.id ?? null;
    setIsReady(false);
    setCurrentTimeMs(0);
    setDurationMs(lesson.durationMs);
    setActiveSentenceId(firstSentenceId);
    activeSentenceIdRef.current = firstSentenceId;

    telemetryTracker.setContext({
      unitId: lesson.unitId,
      lessonId: lesson.id,
      sentenceId: firstSentenceId,
    });

    audio.src = lesson.audioUrl;
    audio.playbackRate = playbackRateRef.current;
    audio.load();
  }, [lesson]);

  const startPlayback = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    stopSpeech();
    audio.playbackRate = playbackRateRef.current;
    void Promise.resolve(audio.play()).catch((err: unknown) => {
      const errName =
        err instanceof Error
          ? err.name
          : typeof DOMException !== 'undefined' && err instanceof DOMException
            ? err.name
            : '';
      if (errName === 'AbortError') {
        return;
      }
      setAudioError('音频未能开始播放，请再次点击播放按钮重试。');
    });
  }, []);

  const pause = useCallback(() => {
    const audio = audioRef.current;
    if (!audio || audio.paused) {
      return;
    }
    audio.pause();
    const pausedMs = Math.round(audio.currentTime * 1000);
    track('audio_pause', {
      currentTimeMs: pausedMs,
      reason: 'programmatic',
    });
  }, []);

  const togglePlay = useCallback(() => {
    const audio = audioRef.current;
    const currentLesson = lessonRef.current;
    if (!audio || !currentLesson) {
      return;
    }

    if (audio.paused) {
      const targetId = activeSentenceIdRef.current ?? currentLesson.sentences[0]?.id ?? null;
      if (
        playbackModeRef.current === 'single_loop' &&
        targetId &&
        audio.ended
      ) {
        const sentence = currentLesson.sentences.find((s) => s.id === targetId);
        if (sentence) {
          audio.currentTime = sentence.startMs / 1000;
        }
      }
      startPlayback();
      track('audio_play', {
        currentTimeMs: Math.round(audio.currentTime * 1000),
        playbackRate: playbackRateRef.current,
        playbackMode: playbackModeRef.current,
      });
    } else {
      audio.pause();
      const pausedMs = Math.round(audio.currentTime * 1000);
      track('audio_pause', {
        currentTimeMs: pausedMs,
      });
    }
  }, [startPlayback]);

  const playSentence = useCallback(
    (sentenceId: string) => {
      const audio = audioRef.current;
      const currentLesson = lessonRef.current;
      if (!audio || !currentLesson) {
        return;
      }

      const sentence = currentLesson.sentences.find((item) => item.id === sentenceId);
      if (!sentence) {
        return;
      }

      activeSentenceIdRef.current = sentence.id;
      setActiveSentenceId(sentence.id);
      setCurrentTimeMs(sentence.startMs);
      telemetryTracker.setContext({ sentenceId: sentence.id });

      if (audio.readyState >= 1) {
        audio.currentTime = sentence.startMs / 1000;
      } else {
        pendingSeekMsRef.current = sentence.startMs;
      }

      track('sentence_click', {
        sentenceIndex: sentence.index,
        startMs: sentence.startMs,
        endMs: sentence.endMs,
      });
      recordSentenceHit(sentence.id);

      startPlayback();
    },
    [recordSentenceHit, startPlayback],
  );

  const prevSentence = useCallback(() => {
    const currentLesson = lessonRef.current;
    if (!currentLesson || currentLesson.sentences.length === 0) {
      return;
    }

    const sentences = currentLesson.sentences;
    const currentIdx = sentences.findIndex(
      (item) => item.id === activeSentenceIdRef.current,
    );
    const targetIdx = currentIdx > 0 ? currentIdx - 1 : 0;
    const target = sentences[targetIdx];

    track('prev_sentence', {
      fromIndex: currentIdx >= 0 ? sentences[currentIdx].index : null,
      toIndex: target.index,
    });
    playSentence(target.id);
  }, [playSentence]);

  const nextSentence = useCallback(() => {
    const currentLesson = lessonRef.current;
    if (!currentLesson || currentLesson.sentences.length === 0) {
      return;
    }

    const sentences = currentLesson.sentences;
    const currentIdx = sentences.findIndex(
      (item) => item.id === activeSentenceIdRef.current,
    );
    const targetIdx =
      currentIdx >= 0 && currentIdx < sentences.length - 1
        ? currentIdx + 1
        : sentences.length - 1;
    const target = sentences[targetIdx];

    track('next_sentence', {
      fromIndex: currentIdx >= 0 ? sentences[currentIdx].index : null,
      toIndex: target.index,
    });
    playSentence(target.id);
  }, [playSentence]);

  const seekToMs = useCallback(
    (targetMs: number, reason: 'scrubber' | 'programmatic' = 'scrubber') => {
      const audio = audioRef.current;
      const currentLesson = lessonRef.current;
      if (!audio || !currentLesson) {
        return;
      }

      const maxDuration = Number.isFinite(audio.duration)
        ? Math.round(audio.duration * 1000)
        : currentLesson.durationMs;
      const clampedMs = Math.max(0, Math.min(targetMs, maxDuration));

      if (audio.readyState >= 1) {
        audio.currentTime = clampedMs / 1000;
      } else {
        pendingSeekMsRef.current = clampedMs;
      }

      setCurrentTimeMs(clampedMs);
      const matched = findSentenceAtTime(currentLesson.sentences, clampedMs);
      if (matched) {
        activeSentenceIdRef.current = matched.id;
        setActiveSentenceId(matched.id);
        telemetryTracker.setContext({ sentenceId: matched.id });
      }

      track('audio_seek', {
        targetMs: clampedMs,
        reason,
      });
    },
    [],
  );

  const setPlaybackRate = useCallback(
    (rate: PlaybackRate) => {
      const prevRate = playbackRateRef.current;
      playbackRateRef.current = rate;
      setPlaybackRateState(rate);
      if (audioRef.current) {
        audioRef.current.playbackRate = rate;
      }
      track('speed_change', {
        fromRate: prevRate,
        toRate: rate,
      });
    },
    [],
  );

  const setPlaybackMode = useCallback(
    (mode: PlaybackMode) => {
      const prevMode = playbackModeRef.current;
      playbackModeRef.current = mode;
      setPlaybackModeState(mode);
      track('playback_mode_change', {
        fromMode: prevMode,
        toMode: mode,
      });
    },
    [],
  );

  const setSubtitleMode = useCallback(
    (mode: SubtitleMode) => {
      const prevMode = subtitleModeRef.current;
      subtitleModeRef.current = mode;
      setSubtitleModeState(mode);
      track('subtitle_mode_change', {
        fromMode: prevMode,
        toMode: mode,
      });
    },
    [],
  );

  const activeSentenceIndex = useMemo(() => {
    if (!lesson || !activeSentenceId) {
      return -1;
    }
    return lesson.sentences.findIndex((item) => item.id === activeSentenceId);
  }, [lesson, activeSentenceId]);

  return {
    isPlaying,
    isReady,
    currentTimeMs,
    durationMs,
    activeSentenceId,
    activeSentenceIndex,
    playbackRate,
    playbackMode,
    subtitleMode,
    audioError,
    pause,
    togglePlay,
    playSentence,
    prevSentence,
    nextSentence,
    seekToMs,
    setPlaybackRate,
    setPlaybackMode,
    setSubtitleMode,
  };
}
