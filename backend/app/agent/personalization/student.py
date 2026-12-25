"""Deterministic learner projections. Only scoped, verified evidence belongs here."""

from dataclasses import dataclass
from math import ceil, isfinite
from typing import Literal

from ..protocol import Id, Strict

DAY = 86400
TTL = 90 * DAY


class Assessment(Strict):
    item_id: Id
    result: Literal[
        "independent_correct",
        "independent_incorrect",
        "assisted_correct",
        "assisted_incorrect",
    ]
    revised: bool
    rubric_version: Literal[1] = 1


@dataclass(frozen=True)
class Attempt:
    seq: int
    sid: str
    fact: Assessment
    occurred: int
    expires: int


@dataclass(frozen=True)
class Performance:
    score: float
    independent_count: int
    independent_weight: float
    evidence_count: int
    support_rate: float | None
    transferred: bool
    latest_seq: int

    @property
    def band(self) -> str:
        if self.independent_weight < 3:
            return "unknown"
        if self.score < 0.45:
            return "needs_support"
        if self.score >= 0.8 and self.transferred:
            return "independent"
        return "steady"

    def state(self):
        return {
            "score": round(self.score, 6),
            "independent_count": self.independent_count,
            "evidence_count": self.evidence_count,
            "support_rate": self.support_rate,
            "source_max_seq": self.latest_seq,
            "algorithm_version": 1,
        }


class StudentModel:
    """No text, model output, ASR failures or raw device data enters the score."""

    @staticmethod
    def evaluate(attempts: list[Attempt], now: int) -> Performance:
        recent = sorted(
            (a for a in attempts if a.expires > now),
            key=lambda a: (a.occurred, a.seq),
            reverse=True,
        )[:50]
        success = failure = 0.0
        assisted = 0
        for item in recent:
            weight = 2 ** (-max(now - item.occurred, 0) / (30 * DAY))
            if item.fact.result == "independent_correct":
                success += weight
            elif item.fact.result == "independent_incorrect":
                failure += weight
            else:
                assisted += 1
        transferred = (
            len(recent) >= 2
            and recent[0].sid != recent[1].sid
            and recent[0].fact.item_id != recent[1].fact.item_id
            and all(
                a.fact.result == "independent_correct" and not a.fact.revised
                for a in recent[:2]
            )
        )
        return Performance(
            score=(1 + success) / (2 + success + failure),
            independent_count=len(recent) - assisted,
            independent_weight=success + failure,
            evidence_count=len(recent),
            support_rate=assisted / len(recent) if recent else None,
            transferred=transferred,
            latest_seq=max((a.seq for a in recent), default=0),
        )

    @staticmethod
    def wait_seconds(samples: list[float]) -> int:
        """Nearest-rank P75 from the most recent valid response times in seconds."""
        valid = sorted([s for s in samples if isfinite(s) and 0 < s <= 180][-20:])
        if len(valid) < 5:
            return 20
        p75 = valid[ceil(0.75 * len(valid)) - 1]
        return max(12, min(45, ceil(1.3 * p75)))
