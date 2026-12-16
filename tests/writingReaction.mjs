import assert from "node:assert/strict";
import { writingReaction } from "../frontend/src/agent/writingReaction.ts";
for (const section of [1,2,3,5,6,7,8,10]) {
  assert.equal(writingReaction(section, "ask", "correct", 2), undefined);
  assert.equal(writingReaction(section, "ask", "phrases", 2), undefined);
  assert.equal(writingReaction(section, "correct", "resume", 2), "nod");
  assert.equal(writingReaction(section, "ask", "resume", 2), "smile");
  assert.equal(writingReaction(section, undefined, "resume", 1), "smile");
  assert.equal(writingReaction(section, "ask", "ask", 2), undefined);
  assert.equal(writingReaction(section, undefined, "ask", 1), section === 7 ? "thinking" : undefined);
}
