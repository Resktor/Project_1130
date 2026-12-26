"""Consent-aware idle prompts and non-graded questions about the current task."""

import time

from fastapi import HTTPException

from ...proactive import ProactivePolicy, Signals, enabled
from . import focus, word_coach


def decision(snap, options, now):
    return ProactivePolicy.decide(
        Signals(
            last_activity=snap["activity"],
            errors=snap.get("repeat_errors", 0),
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


def offer(snap):
    """A choice of help, not an answer. Use the same consent/turn gate as invite()."""
    item = snap["exercise"]
    point = focus.identify(item["target"], item["item"], snap["track"])
    if point == "past":
        if snap.get("last_issue") == "past_spelling":
            return "要一起检查动词的拼写吗？"
        return "想用另一个动词做个对比吗？"
    if snap["track"] == "speaking" and item["target"] in {"units", "comparison"}:
        if snap.get("last_issue") == "wrong_unit":
            return "要一起辨认这题该用哪种单位吗？"
        return "要一起看怎么比较两条路线吗？"
    if point:
        return "要我帮你找一句和这题有关的线索吗？"
    if snap["track"] == "writing":
        return "想一起看看这一步要写什么吗？"
    return "需要一点提示吗？"


def hint(snap, item):
    if focus.identify(item.target, item.item, snap["track"]) == "past":
        if snap.get("help_count", 0) >= 2:
            return word_coach.PAST_REASON
        if snap.get("help_count"):
            return word_coach.PAST_EXAMPLE
        if (
            snap.get("offer_task") == snap["task"]
            and snap.get("last_issue") != "past_spelling"
        ):
            return "比较 I dance every day 和 I danced yesterday。过去的动作改变了动词的词尾。请找找这句的时间线索。"
        if snap.get("last_issue") == "past_spelling":
            return (
                "先写出原形 prepare，再检查词尾。这个动词已经有 e，变过去式时只加 d。"
            )
        return word_coach.PAST_HINT
    return item.hint
