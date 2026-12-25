"""The learner bookshelf and v1 clients must share one set of lesson invariants."""

import json
import os
import secrets
from unittest.mock import patch

from tests.test_classroom_catalog import (
    LISTEN,
    ClassroomCase,
    transaction,
    uid,
)


class Entrypoints(ClassroomCase):
    def authorize(self, role="teacher"):
        with transaction() as db:
            owner = db.execute("SELECT owner FROM course_student LIMIT 1").fetchone()[0]
        token = secrets.token_hex(24)
        account = {"owner": owner, "student": "learner", "role": role, "token": token}
        self.enterContext(patch.dict(os.environ, WUKONG_ACCOUNTS=json.dumps([account])))
        self.headers = {"Authorization": "Bearer " + token}

    def event(self, kind, **fields):
        return self.client.post(
            f"/api/v1/sessions/{self.lesson['id']}/events",
            headers=self.headers,
            json={"type": kind, **fields},
        )

    def finish(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        job = response.json()
        for _ in range(60):
            if job["status"] not in ("pending", "running"):
                self.assertEqual(job["status"], "completed", job)
                return job["id"]
            job = self.client.get(
                f"/api/v1/executions/{job['id']}", headers=self.headers
            ).json()
        self.fail("event did not settle")

    def test_unversioned_and_stale_inputs_cannot_grade_the_next_exercise(self):
        self.start(LISTEN)
        self.authorize("student")
        first = self.snap()["exercise"]["example"]
        old = self.lesson["version"]
        self.correct()
        self.turn("next")
        current = self.snap()["exercise"]["example"]
        self.assertNotEqual(first, current)
        for kind, payload in (
            ("text", {"text": first}),
            ("voice", {"text": first}),
            ("point", {"pointing": "H"}),
            ("click", {"text": "next"}),
            ("help", {}),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(self.event(kind, **payload).status_code, 422)
                self.assertEqual(
                    self.event(kind, version=old, **payload).status_code, 409
                )
        self.assertEqual(self.client.get(self.url).json(), self.lesson)
        submit = {"text": current, "event_id": uid(), "version": self.lesson["version"]}
        original = self.finish(self.event("text", **submit))
        self.assertEqual(self.finish(self.event("text", **submit)), original)
        saved = self.client.get(self.url).json()
        self.assertEqual(saved["outcome"], "independent")
        self.assertEqual(saved["attempts"], 0)
        self.assertEqual(saved["mandatory_done"], 2)

    def test_observations_still_work_without_a_task_version(self):
        self.start()
        self.authorize()
        self.finish(self.event("external"))
        self.assertEqual(self.snap()["rounds"], [])
        self.assertEqual(self.snap()["task"], self.lesson["task"])
