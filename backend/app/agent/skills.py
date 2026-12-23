"""Course policy remains in the existing Unit 2 and Unit 3 modules."""

import asyncio
import json
import time

from pydantic import BaseModel

from .. import social, speaking_review, speaking_workshop, workshop, writing_dialogue
from .. import speaking_agent as tutor
from .. import speaking_api as api
from ..schemas import ReadingAnswers
from .protocol import AgentDecision, Event


class SpeakingPlan(AgentDecision):
    intervention: tutor.Decision | None = None
    review_focus: str | None = None


class LessonState(BaseModel):
    task: str
    completed: bool
    attempts: int


class SkillRegistry(dict):
    def register(self, skill):
        if skill.skill_id in self:
            raise ValueError(skill.skill_id)
        self[skill.skill_id] = skill


class Speaking:
    skill_id = "speaking"
    description = "迎新服务台"
    learning_objectives = "根据需求比较路线并独立改道"
    required_tools = ("robot.speak", "tablet.show_question")
    input_schema = Event
    state_schema = LessonState
    prompts = tutor.SYSTEM
    success_criteria = "地图、单位、语义与任务一致"
    assessment_policy = tutor.evidence_check
    completion_conditions = "完成末轮回执"
    material = staticmethod(api.materials)

    @staticmethod
    def followup(previous, config):
        from fastapi import HTTPException

        lesson = previous["lesson"]
        if config["scenario"] or not lesson.get("reflection"):
            raise HTTPException(
                422, "followup requires a review and derives its own scenario"
            )
        return api.Create(
            studentId=config["student"],
            lesson="followup",
            previousSessionId=lesson["sessionId"],
        ), [lesson]

    async def run(self, ctx):
        e, c, snap = ctx.event, ctx.config, ctx.snapshot
        if e.type == "ready":
            prior = ctx.memories.get("last_speaking")
            req = api.Create(
                studentId=c["student"],
                scenarioId=c["scenario"],
                agent="deepseek" if c["mode"] == "full" else None,
                lesson="quick" if c["mode"] == "quick" else "workshop",
                demo=c["mode"] == "demo",
            )
            history = [prior] if prior else []
            if c.get("previous_session_id"):
                req, history = ctx.runtime.previous_lesson(ctx.state["owner"], c)
            snap["lesson"] = api.build_session(req, history)
            if prior and req.lesson == "workshop":
                snap["lesson"]["plan"].insert(
                    0, "最近练习 " + prior["scenarioId"] + " · " + prior["nextPractice"]
                )
        s = snap["lesson"]
        s["currentDirective"] = s["trace"][-1]
        w = s.get("workshop", {})
        kind = {
            "text": "asr_final",
            "voice": "asr_final",
            "click": "accept_help",
            "help": "asr_final",
        }.get(e.type, e.type)
        if kind in ("silence", "camera", "asr_failure"):
            if not w or not w.get("agent"):
                await ctx.call(
                    "tablet.show_feedback", {"text": "需要提示吗？可以说 Help。"}
                )
                return {"offer": True}
            kind = "offer_help"
        if kind == "accept_help" and not w.get("offer"):
            raise ValueError("no offer")
        event = api.Input(
            studentId=c["student"],
            version=s["sessionVersion"],
            type=kind,
            speechId=e.event_id if kind == "asr_final" else None,
            pointing=e.pointing,
            confidence=e.confidence,
            text=("Help" if e.type == "help" else e.text)
            if kind == "asr_final"
            else "",
            trigger=("hands" if e.type == "camera" else "idle")
            if kind == "offer_help"
            else None,
        )

        async def decide(state, item, card):
            messages = tutor.context(state, item, card)
            messages[0]["content"] += (
                "\n上面的 action 等字段放进 intervention，最终必须有 intervention，外层 decision 与教学意图一致，extend 对应 advance。"
            )
            candidates = [
                a["key"] for a in w["answers"] if a["revised"] or a["assisted"]
            ]
            final_turn = w["index"] == len(
                speaking_workshop.steps_for(state)
            ) - 1 and not w.get("bonus")
            if candidates and final_turn:
                messages[0]["content"] += (
                    "\n可结合历次弱项和授权学情，从以下本课修正或受助任务中选一个 review_focus，"
                    "只返回任务键。" + json.dumps(candidates)
                )
            start = time.monotonic()
            plan = await ctx.planner.decide(messages, SpeakingPlan)
            if not plan.intervention or plan.decision != {"extend": "advance"}.get(
                plan.intervention.action, plan.intervention.action
            ):
                raise ValueError("intervention")
            if final_turn and plan.review_focus in candidates:
                state["reviewFocus"] = plan.review_focus
            return tutor.validate_decision(
                plan.intervention.model_dump(),
                (time.monotonic() - start) * 1000,
                ctx.planner.model.name,
            )

        await api.reduce(s, event, decide, local_practice=c["mode"] == "quick")
        for _ in range(5):
            d = s["currentDirective"]
            if d["status"] != "generated":
                break

            def ack(status, directive=d):
                if not api.receipt(
                    s,
                    api.Input(
                        studentId=c["student"],
                        version=s["sessionVersion"],
                        type="receipt",
                        directiveId=directive["directiveId"],
                        status=status,
                    ),
                ):
                    raise ValueError("receipt")

            ack("sent")
            ack("running")
            await self.render(ctx, d)
            ack("completed")
        if s.get("reflection"):
            speaking_review.personalize(
                s, ctx.memories.get("last_speaking", {}).get("weaknesses", [])
            )
        s["sessionVersion"] += 1
        snap.update(
            task="done" if s["completed"] else w.get("key", s["phase"]),
            completed=s["completed"],
            attempts=w.get("attempts", 0),
            feedback=d.get("feedback", {}).get("note", d["reason"]),
        )
        return ctx.progress()

    async def render(self, ctx, d):
        async def optional(name, value):
            try:
                await ctx.call(name, {"name": value})
            except (
                ValueError,
                ConnectionError,
                TimeoutError,
                NotImplementedError,
                PermissionError,
            ):
                ctx.log("channel.degraded", {"tool": name})

        async with asyncio.TaskGroup() as group:
            group.create_task(optional("robot.expression", d["expression"]))
            if ctx.config["motion"] == "preview":
                group.create_task(optional("robot.gesture", d["gesture"]))
            if d["allowSpeech"]:
                group.create_task(
                    ctx.call(
                        "robot.speak",
                        {"text": d["utteranceEn"], "rate": min(0.9, d["speechRate"])},
                    )
                )
                group.create_task(
                    ctx.call("tablet.show_question", {"text": d["utteranceEn"]})
                )

    def summary(self, ctx):
        s = ctx.snapshot["lesson"]
        result = {
            k: s[k]
            for k in ("scenarioId", "learningEvidence", "hadReference", "nextPractice")
        }
        result["weaknesses"] = s.get("reflection", {}).get("weaknesses", [])
        return result


class Writing:
    skill_id = "writing"
    description = "社交媒体与大学生交往"
    learning_objectives = "完成四段 100–150 词英语作文"
    required_tools = ("tablet.show_question", "tablet.show_feedback")
    input_schema = Event
    state_schema = LessonState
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


def build_skills():
    skills = SkillRegistry()
    for skill in (Speaking(), Writing()):
        skills.register(skill)
    return skills
