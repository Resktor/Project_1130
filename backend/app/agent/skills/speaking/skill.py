"""Unit 2 reuses the existing classroom reducer and directive receipts."""

import asyncio
import json
import time

from fastapi import HTTPException

from .... import speaking_agent as tutor
from .... import speaking_api as api
from .... import speaking_focus, speaking_review, speaking_workshop
from ...protocol import AgentDecision
from ...skill import Skill
from .memory import SpeakingMemory
from .practice import SpeakingPractice


class SpeakingPlan(AgentDecision):
    intervention: tutor.Decision | None = None
    review_focus: str | None = None


class Speaking(Skill):
    skill_id = "speaking"
    description = "迎新服务台"
    learning_objectives = "根据需求比较路线并独立改道"
    required_tools = ("robot.speak", "tablet.show_question")
    prompts = tutor.SYSTEM
    success_criteria = "地图、单位、语义与任务一致"
    assessment_policy = staticmethod(tutor.evidence_check)
    completion_conditions = "完成末轮回执"
    material = staticmethod(api.materials)
    practice = SpeakingPractice()

    def __init__(self, *, store=None):
        self.memory = SpeakingMemory(store=store)

    def suppress_hint(self, ctx):
        workshop = ctx.snapshot["lesson"].get("workshop", {})
        return bool(workshop.get("focus", {}).get("card"))

    def handle_auxiliary(self, ctx):
        if ctx.event.type != "focus_answer":
            return super().handle_auxiliary(ctx)
        if ctx.memory.refreshed:
            # Commit a refreshed snapshot without grading a different card.
            return {"practice": False, "reason": "focus_changed"}
        if ctx.snapshot.get("speaking"):
            raise HTTPException(409, "Practice unavailable")
        speaking_focus.respond(ctx.snapshot["lesson"], ctx.event.text)
        return {"practice": True}

    def model_context(self, ctx):
        previous = ctx.memories.get("last_speaking", {})
        return {"previous_speaking_weaknesses": previous.get("weaknesses", [])}

    @staticmethod
    def followup(previous, config):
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
            if ctx.followup is not None:
                req, history = ctx.followup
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
