"""Correct one episode without granting mastery or removing another chapter."""

import json
import os
import secrets
import time
from unittest.mock import patch

from app.agent.store import transaction
from tests.test_classroom_catalog import LISTEN, SPEAK, URL, WRITE, ClassroomCase, app


class Records(ClassroomCase):
    def records(self, unit=SPEAK):
        r = self.client.get(URL + "/memory/" + unit)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def failed(self):
        self.start()
        self.turn("answer", "When are you leaving?")
        self.turn("answer", "When will you arrive?")

    def decision(self, row, revision):
        return {
            "sid": row["sid"],
            "instance": row["instance"],
            "revision": revision,
            "reason": "grading",
        }

    def test_exclude_then_replay_later_independent_result_and_restore(self):
        self.failed()
        self.turn("next")
        self.correct()
        self.turn("next")
        self.correct()
        self.turn("pause")
        data = self.records()
        target = data["records"][-1]
        self.assertEqual([r["number"] for r in data["records"]], [2, 1, 1])
        self.assertEqual(data["learning"]["priorities"], ["询问目的地"])
        self.assertEqual(
            data["review"],
            {
                "targets": 1,
                "reviewed": 1,
                "independent": 1,
                "relapses": 0,
                "help_requests": 0,
            },
        )
        self.assertEqual(target["outcome"], "failed")
        self.assertNotIn("When are you", str(data))
        body = self.decision(target, data["revision"])
        addr = URL + "/memory/" + SPEAK + "/exclude"
        r = self.client.post(addr, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        updated = self.records()
        self.assertEqual(updated["learning"]["attempts"], 2)
        self.assertEqual(updated["learning"]["independent"], 2)
        self.assertEqual(updated["learning"]["priorities"], [])
        self.assertEqual(updated["learning"]["mastered"], [])
        self.assertEqual(updated["review"]["targets"], 0)
        self.assertEqual(updated["review"]["independent"], 0)
        self.assertEqual(updated["records"][-1]["actor"], "learner")
        self.assertEqual(self.client.post(addr, json=body).status_code, 409)
        self.assertEqual(
            self.client.post(
                addr, json={**body, "revision": updated["revision"]}
            ).status_code,
            409,
        )
        self.service.close()
        self.connect()
        self.assertFalse(self.chapters()[1]["memory"]["priorities"])
        self.lesson = self.client.get(self.url).json()
        self.assertEqual(self.lesson["rounds"][0]["outcome"], "withdrawn")
        self.turn("resume")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "priority")
        self.assertEqual(self.lesson["mandatory_done"], 2)

    def test_exclusion_after_a_miss_expires_keeps_earlier_knowledge(self):
        self.failed()
        self.turn("next")
        self.turn("answer", "When are you leaving?")
        self.turn("answer", "When will you arrive?")
        self.turn("pause")
        with transaction() as c:
            c.execute(
                "UPDATE course_evidence SET created=? WHERE rowid IN (SELECT rowid FROM course_evidence ORDER BY rowid LIMIT 3)",
                (int(time.time()) - 91 * 86400,),
            )
        self.service.close()
        self.connect()
        data = self.records()
        self.assertEqual(len(data["records"]), 1)
        row = data["records"][0]
        self.assertIsNone(row["required_id"])
        response = self.client.post(
            URL + "/memory/" + SPEAK + "/exclude",
            json=self.decision(row, data["revision"]),
        )
        self.assertEqual(response.status_code, 200, response.text)
        with transaction() as c:
            progress = json.loads(
                c.execute("SELECT progress FROM course_student").fetchone()[0]
            )
        prior = progress["targets"][row["target"]]
        self.assertEqual(
            (prior["errors"], prior["attempts"], prior["priority"]), (2, 1, True)
        )

    def test_legacy_replay_rollback_and_incomplete_history(self):
        self.failed()
        with transaction() as c:
            c.execute("DELETE FROM course_checkpoint")
        data = self.records()
        body = self.decision(data["records"][0], data["revision"])
        addr = URL + "/memory/" + SPEAK + "/exclude"
        with (
            patch(
                "app.agent.skills.adaptive.records._refresh",
                side_effect=RuntimeError("rollback"),
            ),
            self.assertRaises(RuntimeError),
        ):
            self.client.post(addr, json=body)
        self.assertEqual(self.records(), data)

        self.assertEqual(self.client.post(addr, json=body).status_code, 200)
        self.lesson = self.client.get(self.url).json()
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertEqual(self.lesson["outcome"], "withdrawn")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "access")
        # A missing prefix before a pre-upgrade row cannot safely be guessed.
        self.correct()
        with transaction() as c:
            c.execute(
                "DELETE FROM course_checkpoint WHERE event_id IN (SELECT event_id FROM course_evidence WHERE target='access')"
            )
            c.execute(
                "UPDATE course_student SET progress=json_set(progress,'$.targets.access.attempts',10)"
            )
        data = self.records()
        body = self.decision(data["records"][0], data["revision"])
        self.assertEqual(self.client.post(addr, json=body).status_code, 409)
        self.assertEqual(self.records(), data)

    def test_retry_after_91_days_removes_all_and_only_this_attempt(self):
        self.start()
        self.turn("answer", "When are you leaving?")
        self.turn("pause")
        self.service.close()
        with patch("time.time", return_value=int(time.time()) + 91 * 86400):
            self.connect()
            with transaction() as c:
                for table in ("course_checkpoint", "course_evidence"):
                    self.assertIsNone(c.execute(f"SELECT 1 FROM {table}").fetchone())
            self.lesson = self.client.get(self.url).json()
            self.turn("resume")
            self.correct()
            data = self.records()
            self.assertEqual(data["records"][0]["outcome"], "revised")
            change = self.client.post(
                URL + "/memory/" + SPEAK + "/exclude",
                json=self.decision(data["records"][0], data["revision"]),
            )
            self.assertEqual(change.status_code, 200, change.text)
            updated = self.records()
            self.assertEqual(updated["learning"]["attempts"], 0)
            self.assertFalse(updated["learning"]["due"])
            self.assertFalse(self.snap()["extras"])
            self.assertEqual(self.snap()["mandatory_done"], 1)
            self.assertFalse(self.snap()["repeat_errors"])

    def test_expired_retry_preserves_prior_learning_across_two_cleanups(self):
        self.failed()
        self.turn("next")
        self.turn("answer", "When are you leaving?")
        self.turn("pause")
        for _ in range(2):
            with transaction() as c:
                c.execute("UPDATE course_evidence SET created=0")
            self.service.close()
            self.connect()
            self.lesson = self.client.get(self.url).json()
            self.turn("resume")
            self.turn("help")
            self.turn("pause")
        self.turn("resume")
        self.correct()
        data = self.records()
        change = self.client.post(
            URL + "/memory/" + SPEAK + "/exclude",
            json=self.decision(data["records"][0], data["revision"]),
        )
        self.assertEqual(change.status_code, 200, change.text)
        self.assertEqual(self.snap()["repeat_errors"], 2)
        self.assertEqual(self.records()["learning"]["attempts"], 1)
        self.assertEqual(self.records()["learning"]["priorities"], ["询问目的地"])

    def test_pre_upgrade_lost_attempt_cannot_be_partially_excluded(self):
        self.start()
        self.turn("answer", "When are you leaving?")
        self.turn("pause")
        with transaction() as c:
            c.execute("DELETE FROM course_checkpoint")
            c.execute("DELETE FROM course_evidence")
        self.service.close()
        self.connect()
        self.lesson = self.client.get(self.url).json()
        self.turn("resume")
        self.correct()
        data = self.records()
        change = self.client.post(
            URL + "/memory/" + SPEAK + "/exclude",
            json=self.decision(data["records"][0], data["revision"]),
        )
        self.assertEqual(change.status_code, 409, change.text)
        self.assertIn("缺少", change.text)
        self.assertEqual(self.records(), data)

    def test_review_coverage_ignores_a_skip_and_tracks_relapse_once(self):
        self.failed()
        self.turn("next")
        self.turn("skip")
        self.assertEqual(self.records()["review"]["reviewed"], 0)
        self.turn("stop")
        self.start()
        self.correct()
        self.assertEqual(self.records()["review"]["reviewed"], 0)
        self.turn("next")
        self.correct()
        self.assertEqual(self.records()["review"]["independent"], 1)
        self.turn("stop")
        self.start()
        self.correct()
        self.turn("next")
        self.correct()
        self.assertTrue(self.records()["learning"]["mastered"])
        self.turn("stop")
        self.failed()
        self.assertEqual(self.records()["review"]["relapses"], 1)
        self.assertEqual(self.records()["review"]["reviewed"], 1)

    def test_interrupted_misses_are_reversible_without_awarding_a_grade(self):
        addr = URL + "/memory/" + SPEAK + "/exclude"
        for index in range(2):
            self.start()
            self.turn("answer", "When are you leaving?")
            self.turn("help")
            self.turn("pause")
            partial = self.records()
            ongoing = {"sid": self.lesson["id"], "instance": self.lesson["task"]}
            self.assertEqual(len(partial["records"]), index)
            r = self.client.post(addr, json=self.decision(ongoing, partial["revision"]))
            self.assertEqual(r.status_code, 409)
            self.turn("stop")
        data = self.records()
        self.assertEqual(data["learning"]["priorities"], ["询问目的地"])
        self.assertEqual(data["learning"]["attempts"], 0)
        self.assertEqual(len(data["records"]), 2)
        for row in reversed(data["records"]):
            self.assertEqual(
                (row["outcome"], row["required_id"], row["number"]), ("miss", "meet", 1)
            )
            self.assertNotIn("leaving", str(row))
            r = self.client.post(addr, json=self.decision(row, data["revision"]))
            self.assertEqual(r.status_code, 200, r.text)
            data = self.records()
            self.assertFalse(data["learning"]["priorities"])
        self.assertFalse(data["learning"]["due"])
        self.assertEqual(data["review"]["targets"], 0)
        self.assertEqual(data["review"]["help_requests"], 0)
        self.assertTrue(all(r["excluded_at"] for r in data["records"]))
        self.assertFalse(self.snap()["rounds"])
        self.assertFalse(self.snap()["graded"])
        self.assertEqual(self.snap()["mandatory_done"], 0)
        self.start()
        self.assertFalse(self.lesson["extra_total"])

    def test_skip_or_change_after_miss_shows_one_decision_for_that_attempt(self):
        self.failed()
        self.turn("next")
        self.turn("answer", "When are you leaving?")
        self.turn("change")
        self.turn("answer", "When are you leaving?")
        self.turn("skip")
        data = self.records()
        self.assertEqual(
            [r["outcome"] for r in data["records"]], ["miss", "miss", "failed"]
        )
        self.assertEqual(data["learning"]["attempts"], 1)
        self.assertEqual(len({r["instance"] for r in data["records"]}), 3)
        self.assertEqual(data["records"][0]["number"], 1)
        for row in data["records"][:2]:
            response = self.client.post(
                URL + "/memory/" + SPEAK + "/exclude",
                json=self.decision(row, self.records()["revision"]),
            )
            self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.records()["learning"]["attempts"], 1)
        self.assertEqual(self.records()["learning"]["priorities"], ["询问目的地"])

    def test_teacher_is_scoped_and_learner_cannot_rewrite_grade(self):
        self.failed()
        with transaction() as c:
            owner = c.execute("SELECT owner FROM course_student").fetchone()[0]
        address = "/api/v1/students/learner/courses/" + SPEAK + "/evidence"
        token = secrets.token_hex(24)
        headers = {"Authorization": "Bearer " + token}
        identity = {
            "token": token,
            "owner": owner,
            "student": "learner",
            "role": "student",
        }
        data = self.records()
        body = self.decision(data["records"][0], data["revision"])
        with patch.dict(os.environ, WUKONG_ACCOUNTS=json.dumps([identity])):
            self.assertEqual(
                self.client.post(
                    address + "/invalidate", headers=headers, json=body
                ).status_code,
                403,
            )
        identity["role"] = "teacher"
        with patch.dict(
            os.environ, WUKONG_ACCOUNTS=json.dumps([{**identity, "owner": "other"}])
        ):
            self.assertEqual(
                self.client.get(address, headers=headers).json()["records"], []
            )
            self.assertEqual(
                self.client.post(
                    address + "/invalidate", headers=headers, json=body
                ).status_code,
                409,
            )
        with patch.dict(os.environ, WUKONG_ACCOUNTS=json.dumps([identity])):
            self.assertEqual(
                self.client.get(address, headers=headers).json()["records"],
                data["records"],
            )
            self.assertEqual(
                self.client.post(
                    address + "/invalidate", headers=headers, json=body
                ).status_code,
                200,
            )
        self.assertEqual(self.records()["records"][0]["actor"], "teacher")
        self.assertEqual(self.records()["learning"]["attempts"], 0)

    def test_clear_removes_rotated_attempts_after_evidence_expires(self):
        self.start(WRITE)
        other_task = self.lesson["task"]
        self.turn("answer", "music\nstudents\nbook\n10 words")
        self.correct()
        self.turn("next")
        self.turn("stop")
        store = app.state.runtime.store
        for scope in ("learning", "chapter"):
            with self.subTest(scope=scope):
                self.failed()
                self.turn("next")
                rotated = self.lesson["task"]
                self.turn("answer", "When do you leave?")
                self.turn("change")
                self.assertNotEqual(self.lesson["task"], rotated)
                self.turn("stop")
                with transaction() as c:
                    identity = tuple(
                        c.execute(
                            "SELECT owner,student FROM agent_session LIMIT 1"
                        ).fetchone()
                    )
                    episodes = store.get(c, *identity, "episodes")
                    self.assertIn(rotated, [e["task"] for e in episodes])
                    self.assertIn(other_task, [e["task"] for e in episodes])
                    # An unrelated skill may choose a task name of its own.
                    unrelated = {"task": rotated, "skill": "vocabulary", "attempts": 1}
                    store.put(c, *identity, "episodes", episodes + [unrelated])
                    store.put(c, *identity, "progress", unrelated)
                    c.execute(
                        "UPDATE course_evidence SET created=0 WHERE unit=?", (SPEAK,)
                    )
                self.service.close()
                self.connect()
                data = self.records()
                self.assertFalse(data["records"])
                result = self.client.post(
                    URL + "/memory/" + SPEAK + "/clear",
                    json={
                        "revision": data["revision"],
                        "scope": scope,
                        "password": self.password,
                    },
                )
                self.assertEqual(result.status_code, 200, result.text)
                with transaction() as c:
                    remaining = store.get(c, *identity, "episodes")
                    self.assertEqual(
                        [e["task"] for e in remaining if e["skill"] == "textbook"],
                        [other_task],
                    )
                    self.assertIn(unrelated, remaining)
                    self.assertEqual(store.get(c, *identity, "progress"), unrelated)

    def test_scope_clear_preserves_works_unless_explicit(self):
        self.start(LISTEN)
        self.correct()
        self.turn("pause")
        self.start(WRITE)
        url = self.url
        addr = URL + "/memory/" + WRITE + "/clear"

        def clear(scope="learning", password=None):
            return self.client.post(
                addr,
                json={
                    "revision": self.records(WRITE)["revision"],
                    "scope": scope,
                    "password": password or self.password,
                },
            )

        self.assertEqual(clear().status_code, 409)
        self.complete()
        self.assertEqual(clear(password="incorrectguess").status_code, 403)
        self.assertEqual(len(self.records(WRITE)["records"]), 12)
        original = self.records(WRITE)["revision"]
        self.assertEqual(clear().status_code, 200)
        self.assertGreater(self.records(WRITE)["revision"], original)
        self.assertEqual(self.records(WRITE)["records"], [])
        self.assertTrue(self.client.get(url).json()["essay"])
        self.assertEqual(clear("chapter").status_code, 200)
        self.assertGreater(self.records(WRITE)["revision"], original + 1)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertIsNone(self.chapters()[2]["review_id"])
        self.assertEqual(self.records(LISTEN)["learning"]["attempts"], 1)
        with transaction() as c:
            for table in (
                "agent_job",
                "agent_trace",
                "course_checkpoint",
                "course_evidence",
            ):
                self.assertFalse(
                    c.execute(
                        f"SELECT 1 FROM {table} WHERE sid=?", (self.lesson["id"],)
                    ).fetchone()
                )

    def test_forget_and_restart_do_not_reissue_old_revision(self):
        self.failed()
        self.turn("stop")
        initial = self.records()
        with transaction() as c:
            scope = c.execute("SELECT owner,student FROM course_student").fetchone()
        app.state.runtime.memory.forget(*scope)
        self.service.close()
        self.connect()
        erased = self.records()
        self.assertEqual(erased["records"], [])
        self.assertGreater(erased["revision"], initial["revision"])
        self.failed()
        current = self.records()
        self.assertGreater(current["revision"], erased["revision"])
        response = self.client.post(
            URL + "/memory/" + SPEAK + "/exclude",
            json=self.decision(current["records"][0], initial["revision"]),
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.records(), current)
