"""Consent-aware idle prompts and non-graded questions about the current task."""

import time

from fastapi import HTTPException

from ...proactive import ProactivePolicy, Signals, enabled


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
