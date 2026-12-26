"""An injected store must not silently write part of the student's work elsewhere."""

import sqlite3
from unittest.mock import patch

from app.agent import create_runtime
from app.agent.store import Store, transaction
from tests.test_classroom_catalog import SPEAK, URL, ClassroomCase


class Storage(ClassroomCase):
    def test_login_plan_evidence_and_recovery_share_the_selected_store(self):
        self.service.close()
        path = self.path.parent / "separate.db"

        def connect():
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            return conn

        store = Store(connect)
        with patch("app.main.create_runtime", lambda: create_runtime(store=store)):
            self.connect(register=True)
            self.start()
            self.turn("answer", "Hi, where are you going?")
            self.turn("pause")
            self.service.close()
            self.connect()
            self.lesson = self.client.get(self.url).json()
            self.assertEqual(self.lesson["status"], "paused")
            self.assertEqual(self.lesson["outcome"], "independent")
            self.turn("resume")
            self.turn("next")
            self.assertEqual(self.lesson["required_id"], "access")
            self.turn("stop")
            info = URL + "/memory/" + SPEAK
            data = self.client.get(info).json()
            self.assertEqual(len(data["records"]), 1)
            with store.transaction() as conn:
                for table in (
                    "course_account",
                    "course_login",
                    "course_student",
                    "course_evidence",
                    "course_checkpoint",
                    "agent_job",
                    "agent_session",
                    "agent_trace",
                    "agent_memory",
                ):
                    self.assertTrue(
                        conn.execute(f"SELECT 1 FROM {table}").fetchone(), table
                    )
                self.assertEqual(
                    conn.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )
            with transaction() as default:
                for table in (
                    "course_student",
                    "course_evidence",
                    "course_checkpoint",
                    "agent_job",
                    "agent_session",
                    "agent_trace",
                    "agent_memory",
                ):
                    self.assertIsNone(
                        default.execute(f"SELECT 1 FROM {table}").fetchone(), table
                    )
            row = data["records"][0]
            r = self.client.post(
                info + "/exclude",
                json={
                    "sid": row["sid"],
                    "instance": row["instance"],
                    "reason": "accidental",
                    "revision": data["revision"],
                },
            )
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(self.chapters()[1]["memory"]["attempts"], 0)
            r = self.client.post(
                info + "/clear",
                json={
                    "password": self.password,
                    "revision": r.json()["revision"],
                    "scope": "chapter",
                },
            )
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(self.client.get(self.url).status_code, 404)
            self.service.close()
        self.connect()
        self.assertEqual(self.client.get(info).json()["records"], [])
