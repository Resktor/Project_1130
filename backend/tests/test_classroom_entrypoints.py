"""The learner bookshelf and v1 clients must share one set of lesson invariants."""

import json
import os
import secrets
from unittest.mock import patch

from tests.test_classroom_catalog import (
    BOOK,
    LISTEN,
    SPEAK,
    URL,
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

    def test_voice_needs_explicit_confidence_even_with_a_valid_version(self):
        self.start()
        self.authorize("student")
        answer = self.snap()["exercise"]["example"]
        version = self.lesson["version"]
        for fields in ({}, {"confidence": 0.89}):
            self.finish(self.event("voice", text=answer, version=version, **fields))
            current = self.client.get(self.url).json()
            self.assertIn("没有听清", current["feedback"])
            self.assertFalse(current["graded"])
            self.assertEqual(current["attempts"], 0)
            self.assertEqual(self.chapters()[1]["memory"]["attempts"], 0)
            version = current["version"]
        self.finish(self.event("voice", text=answer, version=version, confidence=0.9))
        self.assertEqual(self.client.get(self.url).json()["outcome"], "independent")
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 1)

    def create_session(self, unit=SPEAK, student="learner"):
        response = self.client.post(
            "/api/v1/sessions",
            headers=self.headers,
            json={
                "student": student,
                "skill": "textbook",
                "mode": "demo",
                "course": {"book": BOOK, "unit": unit},
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def lifecycle(self, sid, action):
        return self.client.post(f"/api/v1/agents/{sid}/{action}", headers=self.headers)

    def test_both_api_hosts_reject_duplicate_starts_including_paused(self):
        self.start()
        self.authorize()
        sid = self.lesson["id"]
        second = self.create_session()
        for state in ("running", "paused"):
            if state == "paused":
                self.turn("pause")
            result = self.lifecycle(second, "start")
            self.assertEqual(result.status_code, 409, result.text)
            self.assertEqual(result.headers["X-Existing-Session"], sid)
            self.assertEqual(self.chapters()[1]["session"]["id"], sid)
            self.assertEqual(self.chapters()[1]["other_sessions"], [])
            self.assertEqual(
                self.client.post(
                    URL + "/lessons", json={"course": {"book": BOOK, "unit": SPEAK}}
                ).status_code,
                409,
            )
        self.finish(self.lifecycle(self.create_session(LISTEN), "start"))
        self.finish(self.lifecycle(self.create_session(student="another"), "start"))
        self.turn("stop")
        self.finish(self.lifecycle(second, "start"))
        self.assertEqual(self.chapters()[1]["session"]["id"], second)

    def test_unstarted_session_cannot_block_chapter_erasure(self):
        self.start()
        self.authorize()
        second = self.create_session()
        self.assertEqual(self.lifecycle(second, "start").status_code, 409)
        self.turn("stop")
        memory = URL + "/memory/" + SPEAK
        result = self.client.post(
            memory + "/clear",
            json={
                "revision": self.client.get(memory).json()["revision"],
                "scope": "chapter",
                "password": self.password,
            },
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.lifecycle(second, "start").status_code, 404)

    def test_pre_upgrade_duplicates_can_be_selected_one_at_a_time(self):
        self.start()
        self.authorize()
        first = self.lesson["id"]
        self.turn("pause")
        second = self.create_session()
        with transaction() as db:
            db.execute(
                """UPDATE agent_session SET status='paused',
                      snapshot=(SELECT snapshot FROM agent_session WHERE id=?) WHERE id=?""",
                (first, second),
            )
        chapter = self.chapters()[1]
        self.assertEqual(chapter["session"]["id"], first)
        self.assertEqual([s["id"] for s in chapter["other_sessions"]], [second])
        self.assertEqual(self.lifecycle(second, "resume").status_code, 200)
        self.assertEqual(self.chapters()[1]["session"]["id"], second)
        self.assertEqual(self.lifecycle(first, "resume").status_code, 409)
        self.assertEqual(self.lifecycle(second, "pause").status_code, 200)
        self.assertEqual(self.lifecycle(first, "resume").status_code, 200)
        self.assertEqual(self.chapters()[1]["session"]["id"], first)
