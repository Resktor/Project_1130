// The model supplies a teaching decision only. Device reactions are selected locally.
export type Reaction = "thinking" | "nod" | "smile";
export type DialogueAction = "ask" | "correct" | "resume" | "phrases";

export function writingReaction(
  section: number,
  previous: DialogueAction | undefined,
  current: DialogueAction,
  turns: number,
): Reaction | undefined {
  if (current === "correct" || current === "phrases") return;
  if (previous === "correct" && current === "resume") return "nod";
  if (current === "resume" && turns >= 1) return "smile";
  if (section === 7 && current === "ask" && turns === 1) return "thinking";
}
