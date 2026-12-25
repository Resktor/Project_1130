"""Consent-aware idle prompts and non-graded questions about the current task."""

import re
import time

from fastapi import HTTPException

from ...proactive import ProactivePolicy, Signals, enabled


def decision(snap, options, now):
    return ProactivePolicy.decide(
        Signals(
            last_activity=snap["activity"],
            shown_count=snap.get("offers", 0),
            last_shown=snap.get("last_offer"),
            shown_here=snap.get("offer_task") == snap["task"],
            already_helped=snap["assisted"],
            consent=enabled() and options.get("proactive", False),
            quiet=snap["quiet"] or snap.get("declined", 0) >= 2,
            busy=snap.get("speaking", False),
            active=not snap["graded"],
        ),
        "silence",
        now,
    )


def delay(snap, options):
    now = time.time()
    plan = decision(snap, options, now)
    if plan.next_check_at:
        return max(0, round(plan.next_check_at - now, 2))
    return 0 if plan.action == "offer_hint" else None


def invite(ctx):
    snap = ctx.snapshot
    now = time.time()
    if ctx.event.text == "invite":
        if decision(snap, ctx.config["course"], now).action != "offer_hint":
            raise HTTPException(409, "hint not due")
        snap.update(
            offer_task=snap["task"],
            last_offer=now,
            offers=snap.get("offers", 0) + 1,
            invitation=True,
        )
        ctx.committed_events.append(("lesson.hint_offered", {"task": snap["task"]}))
    elif snap.get("invitation"):
        snap.update(invitation=False, declined=snap.get("declined", 0) + 1)
        ctx.committed_events.append(("lesson.hint_dismissed", {"task": snap["task"]}))
    else:
        raise HTTPException(409, "no active invitation")


def clarify(snap, question):
    """A scope/format question does not reveal a hint or count as an attempt."""
    item = snap["exercise"]
    if re.search(
        r"为什么.*(学|练|做|这题)|why.*(task|exercise|study)", question, re.IGNORECASE
    ):
        return snap["reason"] + "。本题目标是「" + snap["target"] + "」。", False
    if re.search(
        r"怎么(提交|填写|回答)|要求|格式|做什么|任务|what.*(do|task)",
        question,
        re.IGNORECASE,
    ):
        return item["question"] + " " + item["instruction"], False
    if re.search(r"原文|出处|教材|来源|source", question, re.IGNORECASE):
        return "本题来自《" + snap["book_title"] + "》的「" + snap[
            "title"
        ] + "」。材料为 " + item["source"] + "。", False
    if re.search(
        r"难|提示|教我|举例|怎么(做|说|写|算|用)|不懂|不会|什么意思|解释|help|hint|explain|区别",
        question,
        re.IGNORECASE,
    ):
        return item["hint"], True
    return (
        "我可以解释这题的要求、教材来源或练习原因。需要解题思路时，请选择「给我提示」。",
        False,
    )
