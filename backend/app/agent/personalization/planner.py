"""Local teaching choices. Planning never grades answers or orders a device action."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .student import DAY, Attempt, Performance

INTERVALS = (1, 3, 7, 14)


@dataclass(frozen=True)
class Plan:
    strategy: str
    reason: str


@dataclass(frozen=True)
class Review:
    due: int
    stage: int
    state: str
    item_id: str
    sid: str


def next_due(timestamp: int, days: int, zone: ZoneInfo | None = None) -> int:
    if zone is None:
        # Keep the original 24-hour interval for deployments without a school zone.
        return timestamp + days * DAY
    target = datetime.fromtimestamp(timestamp, zone).date() + timedelta(days=days)
    return int(datetime.combine(target, time(8), zone).timestamp())


class TeachingPlanner:
    @staticmethod
    def plan(performance: Performance, difficulty: str, *, priority=False) -> Plan:
        if priority:
            return Plan("starter", "repeated_error")
        if difficulty == "easy":
            return Plan("starter", "teacher_easy")
        if difficulty == "hard":
            return Plan("recall", "teacher_hard")
        if performance.band == "needs_support":
            return Plan("starter", "independent_errors")
        if performance.band == "independent":
            return Plan("recall", "independent_transfer")
        if performance.evidence_count >= 2 and (performance.support_rate or 0) >= 0.5:
            return Plan("starter", "recent_support")
        return Plan("keyword", "default")

    @staticmethod
    def review(attempts: list[Attempt], zone: ZoneInfo | None = None) -> Review | None:
        """Replay in order so retracting a grade also retracts its review progression."""
        current = None
        for row in sorted(attempts, key=lambda a: (a.occurred, a.seq)):
            fact = row.fact
            if fact.revised or fact.result != "independent_correct":
                stage = 0
            elif (
                current is None
                or current.state == "done"
                or row.occurred < current.due
                or row.sid == current.sid
                or fact.item_id == current.item_id
            ):
                continue
            elif current.stage == len(INTERVALS) - 1:
                current = Review(
                    current.due, current.stage, "done", fact.item_id, row.sid
                )
                continue
            else:
                stage = current.stage + 1
            current = Review(
                next_due(row.occurred, INTERVALS[stage], zone),
                stage,
                "due",
                fact.item_id,
                row.sid,
            )
        return current
