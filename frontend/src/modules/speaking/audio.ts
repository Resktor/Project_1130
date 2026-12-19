/**
 * Local English audio playback for the Welcome Desk speaking trial mode.
 * - Reuses exact-match extracted MP3 assets under /speaking/*.mp3 (no runtime dependency on in/).
 * - Falls back to browser English SpeechSynthesis for dynamic, slowed, or rephrased utterances.
 * - Strictly driven by real audio/TTS start & end events; never fakes completion with timers.
 * - Never invoked in official robot mode (computer stays silent so it never overlaps Wukong).
 */

const EXACT_CLIP_MAP: Record<string, string> = {
  'Sure.': '/speaking/sure.mp3',
  'Via Market Ramp? Which way do I go at the plaza?': '/speaking/via_market_ramp.mp3',
  'Great, thanks for your help!': '/speaking/great_thanks.mp3',
};

export interface PlaybackCallbacks {
  onStart?: () => void;
  onEnd: () => void;
  onError: (message: string) => void;
}

let activeAudio: HTMLAudioElement | null = null;
let activeUtterance: SpeechSynthesisUtterance | null = null;
let activeCancelToken = 0;

if (typeof window !== 'undefined' && window.speechSynthesis) {
  window.speechSynthesis.getVoices();
}

export function stopSpeakingAudio(): void {
  activeCancelToken += 1;
  if (activeAudio) {
    activeAudio.onplaying = null;
    activeAudio.onended = null;
    activeAudio.onerror = null;
    activeAudio.pause();
    activeAudio.currentTime = 0;
    activeAudio = null;
  }
  activeUtterance = null;
  const synth = typeof window !== 'undefined' ? window.speechSynthesis : undefined;
  if (synth && (synth.speaking || synth.pending)) {
    synth.cancel();
  }
}

function pickEnglishVoice(synth: SpeechSynthesis): SpeechSynthesisVoice | undefined {
  const voices = synth.getVoices().filter((v) => v.lang.toLowerCase().startsWith('en'));
  return (
    voices.find((v) => v.localService && v.lang.toLowerCase().startsWith('en-us')) ??
    voices.find((v) => v.localService && v.lang.toLowerCase().startsWith('en-gb')) ??
    voices.find((v) => v.localService) ??
    voices.find((v) => v.lang.toLowerCase().startsWith('en-us')) ??
    voices[0]
  );
}

export function playLocalEnglishUtterance(
  text: string,
  rate = 1.0,
  callbacks: PlaybackCallbacks,
): () => void {
  stopSpeakingAudio();
  const token = activeCancelToken;
  const safeRate = Math.min(1.4, Math.max(0.6, Number.isFinite(rate) ? rate : 1.0));
  const trimmed = text.trim();
  const clipUrl = EXACT_CLIP_MAP[trimmed];

  let started = false;
  let settled = false;

  const fireStart = () => {
    if (token !== activeCancelToken || started || settled) return;
    started = true;
    callbacks.onStart?.();
  };
  const fireEnd = () => {
    if (token !== activeCancelToken || settled) return;
    settled = true;
    callbacks.onEnd();
  };
  const fireError = (message: string) => {
    if (token !== activeCancelToken || settled) return;
    settled = true;
    callbacks.onError(message);
  };

  if (clipUrl) {
    const audio = new Audio(clipUrl);
    (audio as HTMLAudioElement & { preservesPitch?: boolean }).preservesPitch = true;
    audio.playbackRate = safeRate;
    audio.onplaying = () => fireStart();
    audio.onended = () => {
      if (activeAudio === audio) activeAudio = null;
      fireEnd();
    };
    audio.onerror = () => {
      if (activeAudio === audio) activeAudio = null;
      fireError('本地英语音频加载失败，请点击重试播报。');
    };
    activeAudio = audio;
    void audio
      .play()
      .then(() => fireStart())
      .catch(() => {
        if (activeAudio === audio) activeAudio = null;
        fireError('浏览器阻止了自动播放，请点击「重试播报」继续收听。');
      });

    return () => {
      if (token === activeCancelToken) stopSpeakingAudio();
    };
  }

  const synth = typeof window !== 'undefined' ? window.speechSynthesis : undefined;
  if (!synth || typeof SpeechSynthesisUtterance === 'undefined') {
    queueMicrotask(() =>
      fireError('当前浏览器不支持英语语音合成，无法在本地播放该台词。请使用 Chrome / Edge 或切换真机模式。'),
    );
    return () => {};
  }

  const wasSpeaking = synth.speaking || synth.pending;
  const utterance = new SpeechSynthesisUtterance(trimmed);
  utterance.lang = 'en-US';
  utterance.rate = safeRate;
  utterance.pitch = 1.0;

  const voice = pickEnglishVoice(synth);
  if (voice) utterance.voice = voice;

  utterance.onstart = () => fireStart();
  utterance.onend = () => {
    if (activeUtterance === utterance) activeUtterance = null;
    fireEnd();
  };
  utterance.onerror = (ev) => {
    if (activeUtterance === utterance) activeUtterance = null;
    if (token !== activeCancelToken) return;
    const errCode = ev.error || 'unknown';
    if (errCode === 'canceled' || errCode === 'interrupted') {
      fireError('英语播报被中断，请点击「重试播报」继续。');
      return;
    }
    fireError(`浏览器英语播报失败（${errCode}），请点击「重试播报」或检查系统语音设置。`);
  };

  activeUtterance = utterance;
  const startSpeak = () => {
    if (token !== activeCancelToken || settled) return;
    try {
      synth.speak(utterance);
    } catch {
      if (activeUtterance === utterance) activeUtterance = null;
      fireError('无法启动浏览器英语播报，请点击「重试播报」。');
    }
  };

  if (wasSpeaking) {
    window.setTimeout(startSpeak, 40);
  } else {
    startSpeak();
  }

  return () => {
    if (token === activeCancelToken) stopSpeakingAudio();
  };
}
