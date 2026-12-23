"""One isolated speculative turn, committed only on receipt by AgentRuntime."""

import time

from fastapi import HTTPException

from .. import speaking_focus
from .models import Planner
from .store import dump, transaction


class Context:
    def __init__(self, runtime, state, event, jid):
        self.runtime, self.state, self.event, self.jid = runtime, state, event, jid
        self.config = state["config"]
        self.snapshot = state["snapshot"]
        self.engine = runtime.engine
        self.skill = runtime.skills[self.config["skill"]]
        self.robot = runtime.device(state["id"])
        self.calls = 0
        self.changes = {}
        self.memories = runtime.store.retrieve(state["owner"], state["student"])
        self.planner = Planner(runtime.model(), self)

    def log(self, kind, detail, call=None):
        self.runtime.trace(
            self.state["id"], kind, detail, self.jid, self.event.event_id, call
        )

    async def call(self, name, args=None, role="skill"):
        return await self.engine.execute(name, args or {}, self, role)

    def progress(self):
        return {
            k: self.snapshot.get(k)
            for k in ("goal", "task", "completed", "attempts", "feedback")
        }


async def run_turn(runtime, state, event, jid, action, role):
    ctx = Context(runtime, state, event, jid)
    snap = ctx.snapshot
    now = time.time()
    ctx.log(
        "student.input.received"
        if event.type in ("text", "voice", "point", "click")
        else "event.received",
        {"type": event.type},
    )
    if action:
        return await ctx.call(action.tool, action.arguments, role), ctx.changes
    if event.type == "ready":
        missing = (
            set(ctx.skill.required_tools)
            - ctx.engine.registry.available("skill").keys()
        )
        if missing:
            raise NotImplementedError("missing tools")
        if snap:
            raise HTTPException(409, "already started")
        snap.update(
            deadline=now + ctx.config["minutes"] * 60,
            goal=ctx.config["goal"] or ctx.skill.learning_objectives,
            task="",
            attempts=0,
            completed=False,
            dialogue=[],
            speaking=False,
        )
    elif not snap:
        raise HTTPException(409, "start required")
    if event.type == "timer" or now >= snap["deadline"]:
        state["status"] = "paused"
        return {"reason": "duration"}, {}
    lesson = snap.get("lesson", {})
    if speaking_focus.persistent(lesson):
        with transaction() as c:
            changed = speaking_focus.restore(c, state["owner"], lesson)
        if changed and event.type == "focus_answer":
            # Commit the refreshed snapshot without grading a different card.
            return {"practice": False, "reason": "focus_changed"}, {}
    if event.type == "focus_answer":
        if not lesson or snap.get("speaking"):
            raise HTTPException(409, "Practice unavailable")
        speaking_focus.respond(lesson, event.text)
        return {"practice": True}, {}
    if event.type == "teacher":
        snap["goal"] = event.text[:160]
        state["config"]["goal"] = snap["goal"]
        return ctx.progress(), {}
    if event.type in ("speech_start", "speech_end"):
        snap["speaking"] = event.type == "speech_start"
        return ctx.progress(), {}
    if event.type == "tool_failure":
        # A client failure report is advisory; it cannot complete a pending directive.
        snap["feedback"] = "播放或识别中断，已保留当前任务，请检查后重试。"
        await ctx.call("tablet.show_feedback", {"text": snap["feedback"]})
        ctx.log("system.error", {"recovery": "await_retry"})
        return ctx.progress(), {}
    if event.type in ("robot", "receipt", "external"):
        ctx.log(
            "robot.state.changed" if event.type == "robot" else "external.observed",
            {"type": event.type},
        )
        return {"observed": event.type}, {}
    if event.type == "camera" and not ctx.config["visual_consent"]:
        raise PermissionError("consent")
    if event.type == "asr_failure":
        snap["misses"] = snap.get("misses", 0) + 1
    if event.type in ("silence", "camera", "asr_failure"):
        if (
            snap["speaking"]
            or lesson.get("workshop", {}).get("focus", {}).get("card")
            or snap.get("offered")
            or now < snap.get("cool_until", 0)
            or event.type == "camera"
            and event.text != "hand"
            or event.type == "asr_failure"
            and snap["misses"] < 2
        ):
            return {"suppressed": True}, {}
        snap.update(offered=True, cool_until=now + ctx.config["cooldown"])
        tool = "lesson.provide_hint"
    elif event.type == "ready":
        tool = "lesson.start"
    elif event.type in ("voice", "text", "help"):
        snap.update(speaking=False, offered=False, misses=0)
        tool = (
            "lesson.provide_hint" if event.type == "help" else "lesson.evaluate_answer"
        )
    else:
        tool = "lesson.generate_task"
    ctx.skill.input_schema.model_validate(event.model_dump())
    before = ctx.progress()
    result = (await ctx.call(tool))["data"]
    ctx.skill.state_schema.model_validate(snap)
    if event.type == "ready" and snap.get("lesson"):
        with transaction() as c:
            speaking_focus.restore(c, state["owner"], snap["lesson"])
    if snap["completed"]:
        state["status"] = "completed"
    after = ctx.progress()
    ctx.log(
        "lesson.evaluated",
        {
            "task": after["task"],
            "changed": before["task"] != after["task"],
            "calls": ctx.calls,
        },
    )
    snap["dialogue"] = (
        snap["dialogue"]
        + [
            {
                "type": event.type,
                "text": event.text,
                "task": before["task"],
                "feedback": after["feedback"],
            }
        ]
    )[-80:]
    updates = {"progress": dict(skill=ctx.skill.skill_id, **after)}
    if before["attempts"] and before["task"] != after["task"]:
        updates["episodes"] = (
            ctx.memories.get("episodes", [])
            + [{"task": before["task"], "attempts": before["attempts"], "ts": now}]
        )[-30:]
    if snap["completed"]:
        updates["last_" + ctx.skill.skill_id] = ctx.skill.summary(ctx)
    if len(dump(snap)) > 1000000:
        raise ValueError("snapshot_limit")
    return result, updates
