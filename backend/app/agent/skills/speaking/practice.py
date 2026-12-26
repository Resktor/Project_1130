"""Local-only practice adapter. A short-lived turn binds the policy to Unit 2."""

import os

from fastapi import HTTPException

from .... import speaking_focus
from ...personalization import repository as repo
from ...personalization.offers import Offers, response_times
from ...personalization.planner import TeachingPlanner
from ...personalization.student import Assessment, StudentModel
from ...proactive import ProactivePolicy, Signals, enabled, sandbox
from .evidence import CONCEPTS
from .practice_cards import REVIEWS, choose, hint

ACTIVITIES = {
    "editing_start": ("editing", True),
    "editing_end": ("editing", False),
    "hidden": ("hidden", True),
    "foreground": ("hidden", False),
    "playback_start": ("playing", True),
    "playback_end": ("playing", False),
    "quiet_on": ("quiet", True),
    "quiet_off": ("quiet", False),
}
INPUT = ("text", "voice", "point", "focus_answer", "speech_start", "speech_end")


class SpeakingPractice:
    @staticmethod
    def intercept(ctx):
        if not sandbox():
            raise HTTPException(403, "practice disabled")
        event = ctx.event
        if event.type != "ready":
            w = ctx.snapshot["lesson"]["workshop"]
            ctx.local["repairs"] = w["repairs"]
            if (
                event.type in ("text", "voice")
                and event.confidence >= 0.7
                and (
                    event.text.lower().strip(" .?!")
                    in ("can you help me", "help", "give me a hint")
                )
            ):
                ctx.local["help"] = True
                return True
        return event.type in (
            "help",
            "silence",
            "asr_failure",
            "camera",
            "activity",
            "offer_response",
            "review_answer",
        )

    @staticmethod
    def commit(c, ctx, now):
        if ctx.state["status"] != "running":
            SpeakingPractice.transition(c, ctx.state, ctx.state["status"], now)
            return
        turn = PracticeTurn(c, ctx.state, now, ctx.committed_events)
        turn.process(ctx.event, ctx.local)

    @staticmethod
    def transition(c, state, status, now):
        if not state["snapshot"].get("lesson"):
            return
        turn = PracticeTurn(c, state, now, [])
        info = turn.info
        if status == "refresh":
            turn.check_offer()
            turn.plan()
            turn.schedule()
            return
        turn.cancel("transition")
        turn.discard_sample()
        info.update(editing=False, hidden=False, playing=False, next_check_at=None)
        if status == "running":
            info.update(last_activity=now, expired=False)
            turn.plan()
            turn.schedule()


class PracticeTurn:
    def __init__(self, c, state, now, events):
        self.c, self.now, self.events = c, now, events
        self.ts = int(now)
        self.snap, self.config = state["snapshot"], state["config"]
        self.lesson = self.snap["lesson"]
        if (
            self.lesson["source"] != "simulated"
            or self.lesson["studentId"] != state["student"]
        ):
            raise PermissionError("invalid practice scope")
        self.w = self.lesson["workshop"]
        self.scope = repo.Scope(state["owner"], state["student"], "simulated")
        self.offers = Offers(c, self.scope, state["id"])
        self.info = self.snap.setdefault(
            "coach",
            {
                "quiet": False,
                "last_activity": now,
                "shown_count": 0,
                "dismissals": 0,
                "quiet_until": 0,
            },
        )
        prefs = repo.preferences(c, self.scope, self.ts)
        self.info.update(
            proactive=sandbox() and enabled() and prefs["proactive"],
            review_enabled=prefs["review_enabled"]
            and os.getenv("REVIEW_ENABLED", "1") == "1",
        )

    def plan(self, elapsed=None):
        info, key = self.info, self.w["key"]
        concept = CONCEPTS.get(key)
        history = repo.history(self.c, self.scope, concept, self.ts) if concept else []
        performance = StudentModel.evaluate(history, self.ts)
        priority = any(
            key in row["tasks"] and row["status"] in ("priority", "verify")
            for row in self.w.get("focus", {}).get("items", {}).values()
        )
        choice = TeachingPlanner.plan(
            performance, self.config["difficulty"], priority=priority
        )
        info["plan"] = {
            "concept": concept,
            "strategy": choice.strategy,
            "reason": choice.reason,
            "band": performance.band,
            "examples": performance.evidence_count,
        }
        info["wait_seconds"] = StudentModel.wait_seconds(
            response_times(self.c, self.scope, self.ts, elapsed)
        )

    def busy(self):
        return bool(
            self.snap.get("speaking")
            or self.lesson.get("speaking")
            or any(self.info.get(k) for k in ("playing", "hidden", "editing"))
            or self.lesson["floorOwner"] != "student"
            or self.lesson["currentDirective"]["status"] != "completed"
            or self.w.get("focus", {}).get("card")
        )

    def decide(self, observation, review=False):
        i = self.info
        signals = Signals(
            last_activity=i["last_activity"],
            wait_seconds=i["wait_seconds"],
            cooldown=self.config["cooldown"],
            last_shown=i.get("last_shown"),
            quiet_until=i["quiet_until"],
            shown_count=i["shown_count"],
            active=self.snap["deadline"] > self.now,
            busy=self.busy(),
            quiet=i["quiet"],
            consent=i["proactive"],
            shown_here=bool(i.get("shown_here") or i.get("expired")),
            has_offer="offer" in i,
            already_helped=bool(i.get("hint") or self.w.get("assistance")),
            review_due=review,
            errors=i.get("errors", 0),
            misses=i.get("misses", 0),
            strategy=i["plan"]["strategy"],
        )
        return ProactivePolicy.decide(signals, observation, self.now)

    def schedule(self):
        info = self.info
        offer = info.get("offer", {})
        info["next_check_at"] = (
            offer["expires"]
            if offer.get("status") == "pending"
            else self.decide("schedule").next_check_at
        )

    def discard_sample(self):
        self.info.pop("prompt_at", None)
        self.info.pop("first_input", None)

    def cancel(self, reason, *, snooze=False):
        offer = self.info.pop("offer", None)
        if not offer:
            return
        status = "expired" if reason == "expired" else "cancelled"
        self.offers.close(offer, status, self.ts, snooze=snooze)
        self.info.pop("review", None)
        self.events.append(("coach.cancelled", {"reason": reason, "id": offer["id"]}))

    def check_offer(self):
        info = self.info
        offer = info.get("offer")
        if not offer:
            return
        if offer["expires"] <= self.now:
            self.cancel("expired")
            info["expired"] = True
        elif (
            not info["proactive"]
            or info["quiet"]
            or (
                offer["concept"]
                and (
                    not info["review_enabled"]
                    or not self.offers.valid_review(offer, self.ts)
                )
            )
        ):
            self.cancel("disabled")
        elif self.busy() and "review" not in info:
            self.cancel("busy")

    def quiet(self, value):
        self.info["quiet"] = self.w["quiet"] = value
        speaking_focus.refresh(self.lesson)
        if value:
            self.cancel("quiet")

    def assist(self, strategy):
        self.discard_sample()
        self.info["hint"] = hint(self.w, strategy)
        if strategy not in ("switch_text", "recall") and not self.w.get("hintUsed"):
            self.w["hintUsed"] = True
            self.lesson["scaffoldExposure"] += 1
        self.events.append(("coach.help", {"strategy": strategy}))

    def respond(self, event):
        info = self.info
        offer = info.get("offer")
        if not offer or offer["id"] != event.offer_id:
            raise HTTPException(409, "inactive offer")
        response = event.response
        if response == "quiet":
            self.quiet(True)
            return
        if response == "dismissed" and "review" in info:
            self.cancel("skipped", snooze=True)
            return
        if self.busy():
            raise HTTPException(409, "not your turn")
        if event.type == "review_answer":
            self.grade(event, offer)
            return
        required = "pending" if response == "shown" else "shown"
        if offer["status"] != required:
            raise HTTPException(409, "unexpected offer response")
        self.offers.respond(offer, response, self.ts, self.snap["deadline"])
        self.events.append(
            ("coach.response", {"id": offer["id"], "response": response})
        )
        if response == "shown":
            info.update(
                shown_count=info["shown_count"] + 1,
                last_shown=self.now,
                shown_here=True,
            )
        elif response == "dismissed":
            info.update(quiet_until=self.now + 300, dismissals=info["dismissals"] + 1)
            self.cancel("dismissed", snooze=True)
            if info["dismissals"] >= 2:
                self.quiet(True)
        elif offer["concept"]:
            info["dismissals"] = 0
            info["review"] = {"item_id": offer["item_id"], "prompt": offer["prompt"]}
        else:
            info["dismissals"] = 0
            info.pop("offer")
            self.assist(offer["strategy"])

    def grade(self, event, offer):
        if "review" not in self.info or offer["status"] != "accepted":
            raise HTTPException(409, "review not accepted")
        concept = offer["concept"]
        item_id, card = choose(concept, offer["previous_item"])
        if item_id != offer["item_id"]:
            raise HTTPException(409, "review changed")
        correct = card.grade(event.text)
        if correct is None:
            raise HTTPException(422, "answer the gap only")
        self.offers.close(offer, "accepted", self.ts)
        seq = repo.record(
            self.c,
            self.scope,
            self.offers.sid,
            event.event_id,
            "review_" + offer["id"],
            concept,
            Assessment(
                item_id=item_id,
                result="independent_correct" if correct else "independent_incorrect",
                revised=False,
            ),
            self.ts,
        )
        if not seq:
            raise HTTPException(409, "duplicate review")
        self.info.pop("review")
        self.info.pop("offer")
        self.info["feedback"] = (
            "答对了，继续今天的练习。"
            if correct
            else f"本题答案是 {card.answer}，下次再练。"
        )
        self.events.append(
            ("learning.updated", {"seq": seq, "concept": concept, "correct": correct})
        )

    def observe(self, event, kind, local):
        info = self.info
        if kind in INPUT or kind in (
            "activity",
            "help",
            "teacher",
            "tool_failure",
            "asr_failure",
        ):
            info.update(last_activity=self.now, expired=False)
            if (
                kind != "activity"
                or event.activity
                in (
                    "editing_start",
                    "hidden",
                    "playback_start",
                )
            ) and (
                "review" not in info
                or kind
                in (
                    "text",
                    "voice",
                    "point",
                    "teacher",
                    "help",
                    "focus_answer",
                )
            ):
                self.cancel("input")
        if (
            kind in ("speech_start", "text", "voice", "point")
            or event.activity == "editing_start"
        ):
            info.setdefault("first_input", self.now)
        if kind in (
            "help",
            "tool_failure",
            "asr_failure",
            "teacher",
            "focus_answer",
        ) or event.activity in ("hidden", "playback_start"):
            self.discard_sample()
        if kind == "activity":
            field, value = ACTIVITIES[event.activity]
            if field == "quiet":
                self.quiet(value)
            else:
                info[field] = value
        if kind in ("text", "voice", "asr_failure"):
            unclear = kind == "asr_failure" or event.confidence < 0.7
            info.update(
                editing=False, misses=info.get("misses", 0) + 1 if unclear else 0
            )
            if unclear:
                self.discard_sample()
                return "asr_failure"
            if self.w["repairs"] > local["repairs"]:
                info["errors"] = info.get("errors", 0) + 1
        if kind == "camera" and event.text == "hand" and event.confidence >= 0.7:
            return "hand"
        return kind

    def process(self, event, local):
        info = self.info
        kind = "help" if local.get("help") else event.type
        prior = info.get("offer")
        self.check_offer()
        if kind in ("offer_response", "review_answer"):
            # Commit expiry/withdrawal even when a delayed receipt triggered it.
            if not prior or "offer" in info:
                self.respond(event)
            info["last_activity"] = self.now
            self.plan()
            self.schedule()
            return
        observation = self.observe(event, kind, local)
        elapsed = None
        if kind in ("text", "voice", "point") and "prompt_at" in info:
            elapsed = info["first_input"] - info["prompt_at"]
            self.discard_sample()
        if info.get("task") != self.snap["task"]:
            info.update(
                task=self.snap["task"],
                errors=0,
                shown_here=False,
                expired=False,
                prompt_at=self.now,
                last_activity=self.now,
            )
            for k in ("first_input", "hint", "feedback"):
                info.pop(k, None)
        self.plan(elapsed)
        # Editing and speech onset *are* valid first responses. Only an
        # unrelated drill, absence or media interruption invalidates a sample.
        if (
            self.w.get("focus", {}).get("card")
            or info.get("hidden")
            or info.get("playing")
        ):
            self.discard_sample()
        review = None
        if (
            kind == "ready"
            and info["proactive"]
            and info["review_enabled"]
            and not self.config.get("goal")
            and not self.config.get("scenario")
            and not self.busy()
        ):
            review = self.offers.due(self.ts, REVIEWS)
        decision = self.decide(observation, review is not None)
        if decision.action == "answer_help":
            self.assist(decision.strategy)
        elif decision.action in ("offer_hint", "offer_review"):
            self.discard_sample()
            instance = f"{self.lesson['sessionId']}_{len(self.w['answers'])}"
            offer = self.offers.issue(
                instance, event.event_id, decision, self.ts, review
            )
            if review:
                item_id, card = choose(review.concept, review.previous_item)
                offer.update(
                    item_id=item_id,
                    previous_item=review.previous_item,
                    prompt=card.prompt,
                )
            info["offer"] = offer
            self.events.append(
                (
                    "coach.offer",
                    {
                        "id": offer["id"],
                        "strategy": decision.strategy,
                        "reason": decision.reason,
                    },
                )
            )
        self.schedule()
