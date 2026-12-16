import { playAudioOnWukong } from '../api/backendClient';
import { UNIT1_AUDIO_MAP } from '../data/unit1AudioMap';

let activeTimer: number | null = null;
let activeAudio: HTMLAudioElement | null = null;
let beforeSpeakHandler: (() => void) | null = null;
let hardwareRouteEnabled = false;
let hardwareVolume = 100;
let activePlaySeq = 0;

// Preload Unit 1 static clips once so point-read & shadowing start instantaneously
const audioCache = new Map<string, HTMLAudioElement>();
for (const url of new Set(Object.values(UNIT1_AUDIO_MAP))) {
  const audio = new Audio(url);
  audio.preload = 'auto';
  (audio as HTMLAudioElement & { preservesPitch?: boolean }).preservesPitch = true;
  audioCache.set(url, audio);
}

/**
 * Shared hardware audio routing:
 * When real Wukong hardware is connected, all spoken audio routes to Wukong's speaker
 * via POST /api/wukong/play-audio and the browser stays silent.
 */
export function setHardwareAudioRoute(enabled: boolean, volume = 100): void {
  hardwareRouteEnabled = enabled;
  hardwareVolume = Math.max(0, Math.min(100, Math.round(volume)));
}

export function isHardwareAudioRouteEnabled(): boolean {
  return hardwareRouteEnabled;
}

export function setBeforeSpeakHandler(handler: (() => void) | null): void {
  beforeSpeakHandler = handler;
}

export function stopSpeech(): void {
  activePlaySeq += 1;
  if (activeTimer !== null) {
    window.clearTimeout(activeTimer);
    activeTimer = null;
  }
  if (activeAudio) {
    activeAudio.onended = null;
    activeAudio.onerror = null;
    activeAudio.pause();
    activeAudio.currentTime = 0;
    activeAudio = null;
  }
  const synth = window.speechSynthesis;
  if (synth && (synth.speaking || synth.pending)) {
    synth.cancel();
  }
}

export function estimateSpeechDurationMs(text: string, rate: number): number {
  const words = Math.max(1, text.trim().split(/\s+/).length);
  const baseMs = Math.max(1100, words * 430);
  return Math.round(baseMs / Math.max(0.5, rate));
}

export function speakEnglish(
  text: string,
  rate = 1.0,
  onEnd?: () => void,
  onError?: (reason: string) => void,
): void {
  beforeSpeakHandler?.();
  stopSpeech();
  const seq = activePlaySeq;

  const cachedUrl = UNIT1_AUDIO_MAP[text.trim()];

  // When real Wukong hardware is connected, route audio exclusively to Wukong's speaker (browser muted).
  if (hardwareRouteEnabled) {
    void playAudioOnWukong({
      audioUrl: cachedUrl,
      text: cachedUrl ? undefined : text,
      rate,
      volume: hardwareVolume,
    })
      .then(() => {
        if (seq === activePlaySeq) onEnd?.();
      })
      .catch(() => {
        if (seq === activePlaySeq) {
          if (onError) onError('悟空真机播报失败，请检查设备连接后重试');
          else onEnd?.();
        }
      });
    return;
  }

  if (cachedUrl) {
    const audio = audioCache.get(cachedUrl)!;
    audio.playbackRate = Math.min(1.5, Math.max(0.5, rate));
    audio.currentTime = 0;
    audio.onended = () => {
      activeAudio = null;
      onEnd?.();
    };
    audio.onerror = () => {
      activeAudio = null;
      if (onError) onError('教材原声加载失败，请检查音频资源或点击重试');
      else onEnd?.();
    };
    activeAudio = audio;
    void audio.play().catch(() => {
      activeAudio = null;
      if (onError) onError('浏览器阻止或中断了原声播放，请再次点击播放');
      else onEnd?.();
    });
    return;
  }

  const synth = window.speechSynthesis as SpeechSynthesis | undefined;
  if (!synth) {
    activeTimer = window.setTimeout(() => {
      activeTimer = null;
      onEnd?.();
    }, estimateSpeechDurationMs(text, rate));
    return;
  }

  const utterance = new SpeechSynthesisUtterance(text);
  const enVoices = synth
    .getVoices()
    .filter((v) => v.lang.toLowerCase().startsWith('en'));
  const voice =
    enVoices.find((v) => v.localService && v.lang.toLowerCase().startsWith('en-us')) ??
    enVoices.find((v) => v.localService) ??
    enVoices.find((v) => v.lang.toLowerCase().startsWith('en-us')) ??
    enVoices[0];
  if (voice) utterance.voice = voice;

  utterance.lang = 'en-US';
  utterance.rate = Math.min(1.5, Math.max(0.5, rate));
  utterance.pitch = 1.0;
  utterance.onend = () => onEnd?.();
  utterance.onerror = () => {
    if (onError) onError('浏览器语音合成播报失败，请点击重试');
    else onEnd?.();
  };
  synth.speak(utterance);
}

export function speakChinese(text: string): void {
  beforeSpeakHandler?.();
  stopSpeech();

  if (hardwareRouteEnabled) {
    void playAudioOnWukong({
      text: text.slice(0, 200),
      volume: hardwareVolume,
    }).catch(() => {});
    return;
  }

  const synth = window.speechSynthesis;
  if (!synth) return;

  const utterance = new SpeechSynthesisUtterance(text);
  const zhVoices = synth
    .getVoices()
    .filter((v) => v.lang.toLowerCase().startsWith('zh'));
  const voice = zhVoices.find((v) => v.localService) ?? zhVoices[0];
  if (voice) utterance.voice = voice;

  utterance.lang = 'zh-CN';
  utterance.rate = 1.05;
  utterance.pitch = 1.08;
  synth.speak(utterance);
}
