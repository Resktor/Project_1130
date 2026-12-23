"""Only temporary SQLite stores and synthetic answers."""

import sqlite3
import unittest
from types import SimpleNamespace

from fastapi import HTTPException

from app import speaking_focus as focus
from app.agent.personalization import repository as repo


class Memory(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        self.scope = repo.Scope("o", "s", "simulated")
        with self.c:
            repo.migrate(self.c)
            focus.initialize(self.c)

    def record(self, i, ts=100, result="assisted_correct", instance=None):
        return repo.record(
            self.c,
            self.scope,
            "sid",
            str(i),
            instance or str(i),
            "route.via",
            repo.Assessment(item_id="A_echo", result=result, revised=False),
            ts,
        )

    def test_migration_restart_and_drift(self):
        with self.c:
            self.record(1)
        with self.c:
            repo.migrate(self.c)
        self.assertEqual(len(repo.concepts(self.c, self.scope, 100)), 1)
        with self.c:
            self.c.execute("UPDATE agent_schema_migrations SET checksum='changed'")
        with self.assertRaises(RuntimeError), self.c:
            repo.migrate(self.c)

    def test_transaction_rollback(self):
        with self.assertRaises(RuntimeError), self.c:
            self.record(1)
            raise RuntimeError("cancel")
        for table in ("learning_evidence", "learner_state", "review_plan"):
            self.assertEqual(
                self.c.execute("SELECT count(*) FROM " + table).fetchone()[0], 0
            )

    def test_scope_replay_invalidation_and_expiry(self):
        first = self.record(1)
        self.assertIsNone(self.record(1))
        self.assertIsNone(self.record(2, instance="1"))
        self.record(3, 110, "independent_correct")
        other = self.scope._replace(source="real")
        self.assertEqual(repo.concepts(self.c, other, 110), [])
        with self.assertRaises(LookupError):
            repo.invalidate(self.c, other, first, 110)
        (state,) = repo.concepts(self.c, self.scope, 110)
        self.assertEqual(state["support_rate"], 0.5)
        self.assertEqual(state["review_due"], 100 + repo.DAY)
        self.assertAlmostEqual(state["score"], 2 / 3, places=5)
        for _ in range(2):
            repo.invalidate(self.c, self.scope, first, 110)
        (state,) = repo.concepts(self.c, self.scope, 110)
        self.assertIsNone(state["review_due"])
        self.assertEqual(state["evidence_count"], 1)
        self.assertEqual(repo.concepts(self.c, self.scope, 110 + repo.TTL), [])

    def test_offer_uniqueness(self):
        sql = """INSERT INTO coach_offer VALUES
            (?,'o','s','simulated','sid','t',?,'hint','v1','idle','pending',10,20,NULL,NULL)"""
        self.c.execute(sql, ("id1", "e1"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute(sql, ("id2", "e2"))
        self.c.execute("UPDATE coach_offer SET status='expired'")
        self.c.execute(sql, ("id2", "e2"))

    @staticmethod
    def session():
        return {
            "studentId": "s",
            "source": "simulated",
            "scenarioId": "A",
            "expressedFacts": [],
            "activePointing": None,
            "floorOwner": "student",
            "currentDirective": {"status": "completed"},
            "workshop": {"answers": [], "total": 20, "repairs": 1},
        }

    def test_related_errors_skip_restore_and_concurrency(self):
        s = self.session()

        def miss(key, text, confidence=1):
            focus.observe(
                s,
                SimpleNamespace(text=text, continuing=False, confidence=confidence),
                key,
                0,
            )
            focus.refresh(s)

        miss("time", "Glass Hall is ten meters faster.", 0.4)
        self.assertNotIn("focus", s["workshop"])
        miss("time", "Glass Hall is ten meters faster.")
        miss("distance", "Glass Hall is forty seconds farther.")
        ctx = s["workshop"]["focus"]
        self.assertEqual(ctx["card"]["concept"], "units")
        self.assertEqual(ctx["items"]["units"]["tasks"], ["time", "distance"])
        focus.respond(s, "skip")
        self.assertNotIn("card", ctx)
        focus.persist(self.c, "o", s)
        repo.cleanup(self.c, repo.TTL * 2)
        a, b = self.session(), self.session()
        for lesson in [a, b]:
            focus.restore(self.c, "o", lesson)
            self.assertEqual(lesson["workshop"]["focus"]["card"]["concept"], "units")
            focus.respond(lesson, "seconds")
        focus.persist(self.c, "o", a)
        with self.assertRaises(HTTPException):
            focus.persist(self.c, "o", b)
        self.assertEqual(focus.load(self.c, "other", "s", "simulated"), (None, {}))
        self.assertEqual(focus.load(self.c, "o", "s", "real"), (None, {}))

    def test_independent_use_without_optional_drills(self):
        s = self.session()
        s["sessionId"] = "first"
        e = SimpleNamespace(
            text="When do you want to go?", confidence=1, continuing=False
        )
        for _ in range(2):
            focus.observe(s, e, "meet", 0)
        item = s["workshop"]["focus"]["items"]["destination"]
        answer = {"key": "meet", "point": None, "revised": False, "assisted": False}
        correct = SimpleNamespace(text="Where are you going?", confidence=1)
        for _ in range(2):
            focus.verify(s, correct, answer)
        self.assertEqual(item["status"], "priority")
        s["sessionId"] = "second"
        focus.verify(s, correct, {**answer, "assisted": True})
        self.assertEqual(item["status"], "priority")
        focus.verify(s, correct, answer)
        self.assertEqual(item["status"], "mastered")
        focus.observe(s, e, "meet", 0)
        self.assertEqual(item["status"], "priority")

    def test_all_drill_banks_are_bounded(self):
        for key in focus.BANK:
            s = self.session()
            ctx = s["workshop"]["focus"] = {
                "items": {
                    key: {
                        "errors": 2,
                        "status": "priority",
                        "after": 0,
                        "attempts": 0,
                        "streak": 0,
                    }
                },
                "attempts": 0,
            }
            focus.refresh(s)
            for prompt, answer, wrong in focus.BANK[key][2]:
                self.assertEqual(ctx["card"]["prompt"], prompt)
                focus.respond(s, wrong)
            self.assertNotIn("card", ctx)
            self.assertEqual(ctx["items"][key]["status"], "deferred")
