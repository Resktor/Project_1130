"""Local clocks and synthetic assessment records only."""

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from app.agent.personalization.planner import TeachingPlanner as Planner
from app.agent.personalization.planner import next_due
from app.agent.personalization.student import (
    DAY,
    TTL,
    Assessment,
    Attempt,
    StudentModel,
)


def attempt(
    seq, ts=100, result="independent_correct", *, sid=None, item=None, revised=False
):
    return Attempt(
        seq,
        sid or f"session_{seq}",
        Assessment(item_id=item or f"card_{seq}", result=result, revised=revised),
        ts,
        ts + TTL,
    )


class Learning(unittest.TestCase):
    def test_weighted_evidence_and_teacher_level(self):
        model = StudentModel.evaluate([], 100)
        self.assertEqual(model.band, "unknown")
        self.assertIsNone(model.support_rate)
        rows = [attempt(i, result="assisted_correct") for i in range(2)]
        model = StudentModel.evaluate(rows, 100)
        self.assertEqual(model.independent_count, 0)
        self.assertEqual(model.score, 0.5)
        self.assertEqual(Planner.plan(model, "normal").reason, "recent_support")
        self.assertEqual(Planner.plan(model, "hard").strategy, "recall")
        rows = [attempt(i, result="independent_incorrect") for i in range(3)]
        model = StudentModel.evaluate(rows, 100)
        self.assertEqual(Planner.plan(model, "normal").reason, "independent_errors")
        self.assertEqual(StudentModel.evaluate(rows, 100 + 30 * DAY).band, "unknown")
        self.assertEqual(StudentModel.evaluate(rows, 100 + TTL).evidence_count, 0)
        self.assertEqual(
            StudentModel.evaluate([attempt(i) for i in range(55)], 100).evidence_count,
            50,
        )

    def test_transfer_requires_two_independent_sessions_and_distinct_items(self):
        for settings in ({"sid": "same"}, {"item": "same"}, {"revised": True}):
            rows = [attempt(i, **settings) for i in range(4)]
            self.assertEqual(StudentModel.evaluate(rows, 100).band, "steady")
        stable = StudentModel.evaluate([attempt(i) for i in range(4)], 100)
        self.assertEqual(stable.band, "independent")
        self.assertEqual(Planner.plan(stable, "normal").strategy, "recall")
        self.assertEqual(Planner.plan(stable, "easy").strategy, "starter")

    def test_wait_uses_bounded_recent_samples_and_excludes_invalid_values(self):
        wait = StudentModel.wait_seconds
        self.assertEqual(wait([1, 2, 3, 4, 0, -10, 181, float("nan")]), 20)
        self.assertEqual(wait([12, 13, 14, 18, 29]), 24)
        self.assertEqual(wait([60] * 5), 45)
        self.assertEqual(wait([60] * 20 + [2] * 20), 12)

    def test_replay_review_distinct_evidence_and_retraction(self):
        first = attempt(1, result="assisted_correct")
        rows = [
            first,
            attempt(2, DAY),
            attempt(3, DAY + 101, item="card_1"),
            attempt(4, DAY + 101, sid="session_1"),
        ]
        initial = Planner.review(rows)
        self.assertEqual((initial.due, initial.stage), (100 + DAY, 0))
        rows.append(attempt(5, DAY + 102))
        advanced = Planner.review(rows)
        self.assertEqual((advanced.due, advanced.stage), (4 * DAY + 102, 1))
        self.assertIsNone(Planner.review(rows[1:]))
        for i, count in enumerate((7, 14), start=6):
            when = Planner.review(rows).due
            rows.append(attempt(i, when))
            self.assertEqual(Planner.review(rows).due, when + count * DAY)
        rows.append(attempt(8, Planner.review(rows).due))
        self.assertEqual(Planner.review(rows).state, "done")
        rows.append(attempt(9, rows[-1].occurred + 1, revised=True))
        self.assertEqual(Planner.review(rows).stage, 0)

    def test_local_calendar_tracks_spring_and_fall_clock_changes(self):
        zone = ZoneInfo("America/New_York")
        for month, day in [(3, 7), (10, 31)]:
            start = datetime(2026, month, day, 22, tzinfo=zone)
            target = datetime.fromtimestamp(
                next_due(int(start.timestamp()), 1, zone), zone
            )
            self.assertEqual((target.date() - start.date()).days, 1)
            self.assertEqual(target.hour, 8)
