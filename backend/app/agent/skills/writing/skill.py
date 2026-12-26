"""Unit 3 writing workshop and local assessment policy."""

import json

from .... import social, workshop, writing_dialogue
from ....schemas import ReadingAnswers
from ...skill import Skill


class Writing(Skill):
    skill_id = "writing"
    description = "社交媒体与大学生交往"
    learning_objectives = "完成四段 100–150 词英语作文"
    required_tools = ("tablet.show_question", "tablet.show_feedback")
    prompts = "你是悟空，依据当前写作任务评估语义。只给针对性反馈，不代写。求助、插问、未达标不能推进。"
    success_criteria = "分段检查、语义与体裁要求"
    assessment_policy = staticmethod(workshop.check)
    completion_conditions = "通过 revise"
    material = staticmethod(social.lesson)

    async def run(self, ctx):
        e, s = ctx.event, ctx.snapshot
        if e.type == "ready":
            s.update(index=0, draft={}, feedback=social.lines["start"])
        i = s["index"]
        cue = workshop.CUES[i]
        if e.type in ("help", "silence", "camera", "asr_failure"):
            s["feedback"] = "需要帮忙吗？" + social.lines[cue]
            await ctx.call("tablet.show_feedback", {"text": s["feedback"]})
            return ctx.progress()
        if e.type == "ready":
            s["prompt"] = "".join(social.resource["parts"])
            s["feedback"] = "按主题、对象、讨论范围、篇幅填写，用 | 分隔。"
        elif i == 0 and e.type == "click":
            # Explicit guided reading, matching the classroom's writing_guide.
            s["feedback"] = social.lines["story"]
            i = 1
        elif i == 0 and e.type == "text":
            answers = ReadingAnswers.model_validate(
                dict(
                    zip(
                        ("topic", "people", "scope", "length"),
                        e.text.split("|"),
                        strict=True,
                    )
                )
            )
            feedback, evidence = writing_dialogue.check_reading_local(
                social.resource["parts"], answers
            )
            s["evidence"] = evidence
            s["feedback"] = " ".join(filter(None, feedback.values()))
            if not evidence:
                s["draft"]["start"] = e.text
                i = 1
                s["attempts"] = 0
            else:
                s["attempts"] += 1
        elif e.type in ("text", "voice"):
            draft = s["draft"]
            previous = (
                [draft.get("solo", "")]
                if i == 9
                else [draft.get(k, "") for k in ("point", "example")]
            )
            issue = (
                workshop.guidance(1, e.text, "", [], bool(s["attempts"]))
                if i == 1
                else workshop.check(i, e.text, previous)
            )
            feedback = social.lines.get(issue, issue or "")
            passed = not issue
            if ctx.config["mode"] == "full":
                data = {
                    "task": social.lines[cue],
                    "draft": draft,
                    "answer": e.text,
                    "issue": issue,
                    "attempts": s["attempts"],
                }
                plan = await ctx.planner.decide(
                    [
                        {"role": "system", "content": self.prompts},
                        {
                            "role": "user",
                            "content": json.dumps(data, ensure_ascii=False),
                        },
                    ]
                )
                # Semantic paraphrases are assessed by the provider, factual constraints stay local.
                mandatory = i in (4, 9, 11) or issue in (
                    "short_text",
                    "more_detail",
                    "repeat_example",
                )
                passed = plan.decision == "advance" and (not issue or not mandatory)
                if plan.decision == "pause":
                    ctx.state["status"] = "paused"
                feedback = plan.feedback or feedback
            if passed:
                draft[cue] = e.text
                i += 1
                s["attempts"] = 0
            else:
                s["attempts"] += 1
            s["feedback"] = feedback
            if feedback:
                await ctx.call("tablet.show_feedback", {"text": feedback})
        else:
            raise ValueError("unsupported writing event")
        s.update(index=i, task=workshop.CUES[i], completed=i == 12)
        await ctx.call(
            "tablet.show_question",
            {"text": s["prompt"] if i == 0 else social.lines[s["task"]]},
        )
        return ctx.progress()

    def summary(self, ctx):
        return workshop.essay_format(ctx.snapshot["draft"]["revise"])
