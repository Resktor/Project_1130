import { Wand2, Wrench } from 'lucide-react';
import { WukongMirrorDrawer } from './WukongMirrorDrawer';
import { cues, headings } from './dynamic/widgets/EssayWorkshop';
import type { empty } from './dynamic/widgets/WritingAtomicCard';

type WritingDraft = typeof empty;

const DEMO_READING = {
  topic: '社交媒体',
  people: 'university students',
  scope: '人际交往',
  length: '100–150 词',
} as const;

const DEMO_MARKS = [1, 3, 7, 9];
const DEMO_STORY =
  '小雨和小安是大学室友。放假回家后，小雨每周日都在微信群里给小安发一张晚饭的照片。';
const DEMO_EFFECT =
  '以前放假时她们很少联系。现在她们每周都聊自己做的菜，多了共同话题，关系也更亲近了。';
const DEMO_STANCE = 'both' as const;
const DEMO_SENTENCE =
  'Social media helps college students stay connected but can also reduce face-to-face conversations.';

const DEMO_TEXTS: Record<number, string> = {
  3: 'Many college students use social media every day to share photos and news with friends.',
  4: '3',
  5: 'Online groups help friends stay close even when they live in different cities.',
  6: 'For example, Yu sends her roommate An a photo of her dinner in their group chat every Sunday during the holidays.',
  7: 'They both love cooking, so the photos give them something to talk about and help them feel closer.',
  8: 'However, social media can interrupt conversations at dinner. For example, An watches short videos while her friends are talking. As a result, she misses their stories and cannot join the conversation.',
  9: 'P,Ev,Ex',
  10: 'Overall, college students should stay in touch online but put their phones away when they meet friends.',
};

const DEMO_FINAL_ESSAY = [
  `${DEMO_TEXTS[3]} ${DEMO_SENTENCE}`,
  `${DEMO_TEXTS[5]} ${DEMO_TEXTS[6]} ${DEMO_TEXTS[7]}`,
  DEMO_TEXTS[8],
  DEMO_TEXTS[10],
].join('\n\n');

function buildStepAnswerPatch(step: number): Partial<WritingDraft> {
  if (step === 0) {
    return {
      reading: { ...DEMO_READING },
      readingFeedback: {},
      readingEvidence: {},
      marks: [],
      cue: 'start',
    };
  }
  if (step === 1) {
    return {
      story: DEMO_STORY,
      effect: DEMO_EFFECT,
      cue: 'story',
    };
  }
  if (step === 2) {
    return {
      stance: DEMO_STANCE,
      sentence: DEMO_SENTENCE,
      reviewed: false,
      cue: 'draft',
    };
  }
  if (step === 11 || step === 12) {
    return {
      texts: { 11: DEMO_FINAL_ESSAY },
      cue: cues[step],
    };
  }
  if (step in DEMO_TEXTS) {
    return {
      texts: { [step]: DEMO_TEXTS[step] },
      cue: cues[step],
    };
  }
  return {};
}

function buildPrerequisiteDefaults(targetStep: number): Partial<WritingDraft> {
  const patch: Partial<WritingDraft> = {};
  const texts: Record<number, string> = {};

  if (targetStep >= 1) {
    patch.reading = { ...DEMO_READING };
    patch.marks = [...DEMO_MARKS];
  }
  if (targetStep >= 2) {
    patch.story = DEMO_STORY;
    patch.effect = DEMO_EFFECT;
  }
  if (targetStep >= 3) {
    patch.stance = DEMO_STANCE;
    patch.sentence = DEMO_SENTENCE;
    patch.original = DEMO_SENTENCE;
  }
  for (let i = 3; i < Math.min(targetStep, 11); i += 1) {
    if (i in DEMO_TEXTS) {
      texts[i] = DEMO_TEXTS[i];
    }
  }
  if (targetStep >= 12) {
    texts[11] = DEMO_FINAL_ESSAY;
  }
  if (Object.keys(texts).length > 0) {
    patch.texts = texts;
  }
  return patch;
}

/**
 * Fill only empty prerequisite fields from `patch` without overwriting user-entered draft text.
 */
export function mergeMissingWritingDraft(
  current: WritingDraft,
  patch?: Partial<WritingDraft>,
): WritingDraft {
  if (!patch) return current;
  const next: WritingDraft = { ...current };

  if (patch.reading) {
    next.reading = {
      topic: current.reading.topic.trim() ? current.reading.topic : patch.reading.topic,
      people: current.reading.people.trim() ? current.reading.people : patch.reading.people,
      scope: current.reading.scope.trim() ? current.reading.scope : patch.reading.scope,
      length: current.reading.length.trim() ? current.reading.length : patch.reading.length,
    };
  }
  if (patch.marks && current.marks.length === 0) {
    next.marks = [...patch.marks];
  }
  if (patch.story && !current.story.trim()) {
    next.story = patch.story;
  }
  if (patch.effect && !current.effect.trim()) {
    next.effect = patch.effect;
  }
  if (patch.stance && !current.stance) {
    next.stance = patch.stance;
  }
  if (patch.sentence && !current.sentence.trim()) {
    next.sentence = patch.sentence;
  }
  if (patch.original && !current.original.trim()) {
    next.original = next.sentence.trim() || patch.original;
  }
  if (patch.texts) {
    const mergedTexts: Record<number, string> = { ...current.texts };
    for (const [key, value] of Object.entries(patch.texts)) {
      const idx = Number(key);
      if (!(mergedTexts[idx] || '').trim()) {
        mergedTexts[idx] = value;
      }
    }
    next.texts = mergedTexts;
  }
  return next;
}

export interface WritingMirrorDrawerProps {
  hidden?: boolean;
  step?: number;
  onApplyDebugPatch?: (patch: Partial<WritingDraft>) => void;
  onJumpStep?: (targetStep: number, patch?: Partial<WritingDraft>) => void;
}

/**
 * Writing classroom wrapper around the shared WukongMirrorDrawer,
 * mounting the 13-step answer autofill & step-jump debug panel into its footer slot.
 */
export function WritingMirrorDrawer({
  hidden = false,
  step = 0,
  onApplyDebugPatch,
  onJumpStep,
}: WritingMirrorDrawerProps) {
  const clampedStep = Math.max(0, Math.min(headings.length - 1, step));

  const handleJump = (target: number) => {
    const nextStep = Math.max(0, Math.min(headings.length - 1, target));
    const prereqPatch =
      nextStep > 0 ? buildPrerequisiteDefaults(nextStep) : undefined;
    onJumpStep?.(nextStep, prereqPatch);
  };

  return (
    <WukongMirrorDrawer
      hidden={hidden}
      subtitle="本地演示 · 动作与表情映射"
      planPrefix="writing-virtual-"
    >
      {(onApplyDebugPatch || onJumpStep) && (
        <div data-testid="writing-debug-shortcuts">
          <div className="mb-2 flex items-center justify-between gap-2 text-[11px]">
            <span className="inline-flex items-center gap-1 font-bold text-[#1b3741]">
              <Wrench className="h-3 w-3 text-[#516667]" />
              课堂调试快捷区
            </span>
            <span className="rounded bg-[#f6f5ef] px-1.5 py-0.5 font-mono text-[10px] text-[#35525a]">
              {clampedStep + 1}/{headings.length} · {headings[clampedStep]}
            </span>
          </div>

          {onApplyDebugPatch && (
            <button
              type="button"
              data-testid="debug-fill-step-btn"
              onClick={() => onApplyDebugPatch(buildStepAnswerPatch(clampedStep))}
              className="mb-2 flex w-full items-center justify-center gap-1.5 rounded-lg bg-[#116859] px-2.5 py-1.5 text-xs font-semibold text-white shadow-2xs transition hover:bg-[#0e584b]"
            >
              <Wand2 className="h-3.5 w-3.5" />
              一键填入本步答案
            </button>
          )}

          {onJumpStep && (
            <div className="space-y-1.5">
              <div className="grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  data-testid="debug-prev-step-btn"
                  disabled={clampedStep <= 0}
                  onClick={() => handleJump(clampedStep - 1)}
                  className="rounded-lg border border-[#dcdbd2] bg-[#f6f5ef] px-2 py-1 text-[11px] font-medium text-[#1b3741] transition hover:border-[#116859]/40 hover:bg-[#e1f1e9] hover:text-[#116859] disabled:cursor-not-allowed disabled:opacity-45"
                >
                  ← 上一步
                </button>
                <button
                  type="button"
                  data-testid="debug-next-step-btn"
                  disabled={clampedStep >= headings.length - 1}
                  onClick={() => handleJump(clampedStep + 1)}
                  className="rounded-lg border border-[#dcdbd2] bg-[#f6f5ef] px-2 py-1 text-[11px] font-medium text-[#1b3741] transition hover:border-[#116859]/40 hover:bg-[#e1f1e9] hover:text-[#116859] disabled:cursor-not-allowed disabled:opacity-45"
                >
                  下一步 →
                </button>
              </div>
              <select
                aria-label="调试步骤跳转"
                data-testid="debug-step-select"
                value={clampedStep}
                onChange={(e) => handleJump(Number(e.target.value))}
                className="w-full rounded-lg border border-[#dcdbd2] bg-white px-2 py-1.5 text-[11px] font-medium text-[#1b3741] outline-none focus:border-[#116859]"
              >
                {headings.map((label, idx) => (
                  <option key={label} value={idx}>
                    {idx + 1}/13 {label}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      )}
    </WukongMirrorDrawer>
  );
}
