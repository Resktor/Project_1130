import { createContext } from "react";
export type Reason =
  "duplicate" | "erased" | "retry" | "unanswered" | "blank" | "idle" | "draft";
export type LearningEvent = {
  reason: Reason;
  idle: number;
  draft: string;
  question: string;
  answer: string;
  feedback: string;
  review?: "correct" | "ask" | "resume";
};
export type WritingField = HTMLTextAreaElement | HTMLInputElement;
export interface ObservationChannel {
  reader?: (question: string, source: "question" | "chest") => boolean;
  help?: () => void;
  fallbackHelp?: (reason: Reason, target: WritingField) => void;
  independent?: boolean;
  decline?: () => void;
  context?: (
    reason: Reason,
    field: WritingField,
    idle: number,
  ) => LearningEvent | undefined;
  offer?: (reason: Reason, field: WritingField) => boolean;
}
export const ObservationContext = createContext<ObservationChannel | null>(
  null,
);
