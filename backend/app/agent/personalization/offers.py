"""Transactional invitations, review reservations and bounded response times."""

import json
from dataclasses import dataclass

from ..protocol import uid
from . import repository as repo
from .planner import TeachingPlanner, next_due
from .student import DAY, StudentModel

LEASE_SECONDS = 15
SAMPLE_LIFETIME = 30 * DAY


def response_times(c, scope, now: int, elapsed=None):
    row = c.execute(
        f"""SELECT value_json FROM learner_state WHERE {repo.CONCEPT}
        AND facet='latency' AND expires>?""",
        (*scope, "_settings", now),
    ).fetchone()
    samples = (
        [
            (ts, seconds)
            for ts, seconds in json.loads(row[0])
            if now - SAMPLE_LIFETIME < ts <= now
        ]
        if row
        else []
    )
    if elapsed is not None and 0 < elapsed <= 180:
        samples = [*samples, (now, elapsed)][-20:]
        repo.save_state(
            c, scope, "_settings", "latency", samples, now, now + SAMPLE_LIFETIME
        )
    return [seconds for _, seconds in samples]


@dataclass(frozen=True)
class Candidate:
    concept: str
    revision: int
    previous_item: str


class Offers:
    def __init__(self, c, scope: repo.Scope, sid: str):
        self.c, self.scope, self.sid = c, scope, sid

    def due(self, now: int, concepts) -> Candidate | None:
        # A previous crash may have interrupted the display acknowledgement.
        self.c.execute(
            f"""UPDATE review_plan SET state='due',offer_id=NULL,lease_until=NULL,revision=revision+1
            WHERE {repo.WHERE} AND skill='speaking' AND state='offered' AND lease_until<=?""",
            (*self.scope, now),
        )
        rows = self.c.execute(
            f"""SELECT concept,revision,due FROM review_plan WHERE {repo.WHERE}
            AND skill='speaking' AND state IN ('due','snoozed') AND due<=?""",
            (*self.scope, now),
        )
        candidates = []
        for concept, rev, due in rows:
            if concept not in concepts:
                continue
            history = repo.history(self.c, self.scope, concept, now)
            plan = TeachingPlanner.review(history, repo.review_zone())
            if (
                not plan
                or plan.state != "due"
                or plan.due > now
                or plan.sid == self.sid
            ):
                continue
            score = StudentModel.evaluate(history, now).score
            candidates.append(
                (due, score, concept, Candidate(concept, rev, plan.item_id))
            )
        return min(candidates)[-1] if candidates else None

    def issue(self, instance, event_id, decision, now, review: Candidate | None = None):
        oid = uid()
        expires = now + LEASE_SECONDS
        if (
            review
            and not self.c.execute(
                f"""UPDATE review_plan SET state='offered',offer_id=?,lease_until=?,revision=revision+1
            WHERE {repo.CONCEPT} AND revision=? AND state IN ('due','snoozed') AND due<=?""",
                (oid, expires, *self.scope, review.concept, review.revision, now),
            ).rowcount
        ):
            raise ValueError("review changed")
        self.c.execute(
            """INSERT INTO coach_offer
            VALUES(?,?,?,?,?,?,?,?,'1',?,'pending',?,?,NULL,NULL)""",
            (
                oid,
                *self.scope,
                self.sid,
                instance,
                event_id,
                decision.strategy,
                decision.reason,
                now,
                expires,
            ),
        )
        return {
            "id": oid,
            "status": "pending",
            "reason": decision.reason,
            "strategy": decision.strategy,
            "expires": expires,
            "concept": review.concept if review else None,
        }

    def valid_review(self, offer, now):
        return (
            self.c.execute(
                f"""SELECT 1 FROM review_plan WHERE {repo.CONCEPT}
            AND state='offered' AND offer_id=? AND lease_until>?""",
                (*self.scope, offer["concept"], offer["id"], now),
            ).fetchone()
            is not None
        )

    def respond(self, offer, response, now, deadline):
        """Only the pending -> shown -> choice path may consume a display budget."""
        before = "pending" if response == "shown" else "shown"
        if not self.c.execute(
            f"""UPDATE coach_offer SET status=?,shown=coalesce(shown,?),expires=?
            WHERE {repo.WHERE} AND sid=? AND id=? AND status=? AND expires>?""",
            (response, now, deadline, *self.scope, self.sid, offer["id"], before, now),
        ).rowcount:
            raise ValueError("stale offer")
        if offer["concept"] and response == "shown":
            self.c.execute(
                f"""UPDATE review_plan SET lease_until=?,revision=revision+1
                WHERE {repo.CONCEPT} AND offer_id=?""",
                (deadline, *self.scope, offer["concept"], offer["id"]),
            )
        offer.update(status=response, expires=deadline)

    def close(self, offer, status, now, *, snooze=False):
        self.c.execute(
            f"""UPDATE coach_offer SET status=? WHERE {repo.WHERE}
            AND sid=? AND id=? AND status IN ('pending','shown')""",
            (status, *self.scope, self.sid, offer["id"]),
        )
        if offer.get("concept"):
            due = next_due(now, 1, repo.review_zone()) if snooze else None
            self.c.execute(
                f"""UPDATE review_plan SET state=?,due=coalesce(?,due),
                offer_id=NULL,lease_until=NULL,revision=revision+1
                WHERE {repo.CONCEPT} AND offer_id=?""",
                (
                    "snoozed" if snooze else "due",
                    due,
                    *self.scope,
                    offer["concept"],
                    offer["id"],
                ),
            )
