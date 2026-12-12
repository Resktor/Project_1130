import { UNIT1_AUDIO_MAP } from '../data/unit1AudioMap';

let activeTimer: number | null = null;
let activeAudio: HTMLAudioElement | null = null;
let beforeSpeakHandler: (() => void) | null = null;

// Preload Unit 1 static clips once so point-read & shadowing start instantaneously
const audioCache = new Map<string, HTMLAudioElement>();
for (const url of new Set(Object.values(UNIT1_AUDIO_MAP))) {
  const audio = new Audio(url);
  audio.preload = 'auto';
  (audio as HTMLAudioElement & { preservesPitch?: boolean }).preservesPitch = true;
  audioCache.set(url, audio);
}

export function setBeforeSpeakHandler(handler: (() => void) | null): void {
  beforeSpeakHandler = handler;
}

export function stopSpeech(): void {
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
): void {
  beforeSpeakHandler?.();
  stopSpeech();

  const cachedUrl = UNIT1_AUDIO_MAP[text.trim()];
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
      onEnd?.();
    };
    activeAudio = audio;
    void audio.play().catch(() => onEnd?.());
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

  // Fallback for dynamic AI replies: prefer local offline English voice to avoid cloud TTS lag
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
  utterance.onerror = () => onEnd?.();
  synth.speak(utterance);
}

export function speakChinese(text: string): void {
  beforeSpeakHandler?.();
  stopSpeech();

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
