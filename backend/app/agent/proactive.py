"""Pure prompt arbitration and wake-up times. No grading, I/O or device calls."""

import os
from dataclasses import dataclass
from typing import Literal


def enabled():
    return os.getenv("PROACTIVE_ENABLED", "1") == "1"


def sandbox():
    return os.getenv("PERSONALIZATION_MODE", "off") == "sandbox"


@dataclass(frozen=True)
class Signals:
    last_activity: float
    wait_seconds: int = 20
    cooldown: int = 60
    last_shown: float | None = None
    quiet_until: float = 0
    shown_count: int = 0
    active: bool = True
    busy: bool = False
    quiet: bool = False
    consent: bool = False
    shown_here: bool = False
    has_offer: bool = False
    already_helped: bool = False
    review_due: bool = False
    errors: int = 0
    misses: int = 0
    strategy: str = "keyword"


@dataclass(frozen=True)
class Decision:
    action: Literal["stop", "wait", "offer_hint", "offer_review", "answer_help"]
    reason: str
    next_check_at: float | None = None
    strategy: str | None = None


class ProactivePolicy:
    @staticmethod
    def decide(signals: Signals, observation: str, now: float) -> Decision:
        s = signals
        if not s.active:
            return Decision("stop", "inactive")
        if s.busy:
            return Decision("wait", "busy")
        if observation == "help":
            return Decision("answer_help", "requested", strategy=s.strategy)
        if s.quiet or not s.consent:
            return Decision("wait", "quiet" if s.quiet else "disabled")
        if s.has_offer or s.shown_here or s.already_helped:
            return Decision("wait", "already_offered")
        if s.shown_count >= 3:
            return Decision("wait", "budget")

        after = s.quiet_until
        if s.last_shown is not None:
            after = max(after, s.last_shown + max(60, s.cooldown))
        if now >= after:
            if observation == "ready" and s.review_due:
                return Decision("offer_review", "review_due", strategy="review")
            if observation == "asr_failure" and s.misses >= 2:
                return Decision("offer_hint", "recognition", strategy="switch_text")
            if observation == "hand":
                return Decision("offer_hint", "raised_hand", strategy=s.strategy)

        due = s.last_activity + (3 if s.errors >= 2 else s.wait_seconds)
        if now < max(after, due):
            return Decision(
                "wait", "cooldown" if after > due else "thinking", max(after, due)
            )
        if observation == "silence":
            return Decision(
                "offer_hint",
                "repeated_error" if s.errors >= 2 else "idle",
                strategy=s.strategy,
            )
        # An unrelated event is never a prompt trigger, even if the timer is due.
        return Decision("wait", "await_timer", now)

    @staticmethod
    def wake_at(state: dict, now: float) -> float | None:
        snap = state["snapshot"]
        if state["config"]["mode"] == "practice":
            return snap.get("coach", {}).get("next_check_at")
        if enabled() and not snap.get("speaking") and not snap.get("offered"):
            return now + state["config"]["cooldown"]
        return None

    @staticmethod
    def legacy_hint(ctx, now: float) -> bool:
        """Keep the timing and suppression rules of existing lessons."""
        snap, event = ctx.snapshot, ctx.event
        return not (
            not enabled()
            or snap["speaking"]
            or ctx.skill.suppress_hint(ctx)
            or snap.get("offered")
            or now < snap.get("cool_until", 0)
            or event.type == "camera"
            and event.text != "hand"
            or event.type == "asr_failure"
            and snap["misses"] < 2
        )
