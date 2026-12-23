"""Validate the runtime migration. No runtime imports or persistent data."""

from pathlib import Path
import sqlite3
import unittest


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(
            (
                Path(__file__).resolve().parents[2]
                / "backend/app/agent/personalization/001_learning.sql"
            ).read_text()
        )

    def test_state_scope(self):
        sql = """INSERT INTO learner_state VALUES
                 (?,?,'simulated','speaking','route.via','mastery','{}',1,10,20)"""
        for scope in [("school", "s1"), ("school", "s2"), ("other", "s1")]:
            self.db.execute(sql, scope)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql, ("school", "s1"))

    def test_evidence(self):
        sql = """INSERT INTO learning_evidence VALUES
                 (NULL,'school','s1','simulated','lesson','e','t','speaking',
                  'route.via','assessment','{}',10,20,1,NULL)"""
        self.db.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql)

    def test_offer(self):
        sql = """INSERT INTO coach_offer VALUES
                 (?,'school','s1','simulated','lesson','t',?,'hint','v1',
                  'idle','pending',10,20,NULL,NULL)"""
        self.db.execute(sql, ("o1", "e1"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql, ("o2", "e2"))
        self.db.execute("UPDATE coach_offer SET status='expired'")
        self.db.execute(sql, ("o2", "e2"))
        self.db.execute(
            "UPDATE coach_offer SET shown=12,status='cancelled' WHERE id='o2'"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql, ("o3", "e3"))

    def test_single_review(self):
        sql = """INSERT INTO review_plan VALUES
                 ('school','s1','simulated','speaking','route.via',10,0,'due',NULL,NULL,1)"""
        self.db.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql)


if __name__ == "__main__":
    unittest.main()
