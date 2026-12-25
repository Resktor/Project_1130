"""One isolated speculative turn, committed only on receipt by AgentRuntime."""

import time

from fastapi import HTTPException

from .context import Context


async def run_turn(ctx: Context, action, role):
    state, event = ctx.state, ctx.event
    snap = ctx.snapshot
    now = time.time()
    ctx.log(
        "student.input.received"
        if event.type in ("text", "voice", "point", "click")
        else "event.received",
        {"type": event.type},
    )
    if action:
        return await ctx.call(action.tool, action.arguments, role)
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
        return {"reason": "duration"}
    if event.type != "ready":
        ctx.manager.memory.restore(ctx)
    if event.type == "teacher":
        snap["goal"] = event.text[:160]
        state["config"]["goal"] = snap["goal"]
        return ctx.progress()
    if event.type in ("speech_start", "speech_end"):
        snap["speaking"] = event.type == "speech_start"
        return ctx.progress()
    if event.type == "tool_failure":
        # A client failure report is advisory; it cannot complete a pending directive.
        snap["feedback"] = "播放或识别中断，已保留当前任务，请检查后重试。"
        await ctx.call("tablet.show_feedback", {"text": snap["feedback"]})
        ctx.log("system.error", {"recovery": "await_retry"})
        return ctx.progress()
    if event.type in ("robot", "receipt", "external"):
        ctx.log(
            "robot.state.changed" if event.type == "robot" else "external.observed",
            {"type": event.type},
        )
        return {"observed": event.type}
    if event.type == "camera" and not ctx.config["visual_consent"]:
        raise PermissionError("consent")
    ctx.skill.input_schema.model_validate(event.model_dump())
    if event.type == "asr_failure":
        snap["misses"] = snap.get("misses", 0) + 1
    if event.type in ("silence", "camera", "asr_failure"):
        if (
            snap["speaking"]
            or ctx.skill.suppress_hint(ctx)
            or snap.get("offered")
            or now < snap.get("cool_until", 0)
            or event.type == "camera"
            and event.text != "hand"
            or event.type == "asr_failure"
            and snap["misses"] < 2
        ):
            return {"suppressed": True}
        snap.update(offered=True, cool_until=now + ctx.config["cooldown"])
        tool = "lesson.provide_hint"
    elif event.type == "ready":
        tool = "lesson.start"
    elif event.type in ("voice", "text", "help"):
        snap.update(speaking=False, offered=False, misses=0)
        tool = (
            "lesson.provide_hint" if event.type == "help" else "lesson.evaluate_answer"
        )
    elif event.type in ("click", "point"):
        tool = "lesson.generate_task"
    else:
        result = ctx.skill.handle_auxiliary(ctx)
        ctx.skill.state_schema.model_validate(snap)
        return result
    before = ctx.progress()
    result = (await ctx.call(tool))["data"]
    ctx.skill.state_schema.model_validate(snap)
    if event.type == "ready":
        ctx.manager.memory.restore(ctx)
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
    ctx.manager.record(ctx, before, now)
    return result
