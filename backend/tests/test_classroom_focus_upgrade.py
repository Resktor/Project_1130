"""The old grouped profile must be recoverable even on a suspended lesson."""

import json
import time

from app.agent.skills.adaptive import history, planner
from app.agent.store import dump, transaction
from tests.test_classroom_catalog import LISTEN, URL, ClassroomCase


class UpgradeFocus(ClassroomCase):
    def history(self):
        with transaction() as c:
            return [
                tuple(row)
                for row in c.execute("SELECT * FROM course_evidence ORDER BY rowid")
            ]

    def records(self):
        return self.client.get(f"{URL}/memory/{LISTEN}").json()

    def old_data(self, *, defer_until_end=False):
        self.start(LISTEN)
        for _ in range(5):
            self.correct()
            self.turn("next")
        self.turn("answer", "prepare")
        self.turn("answer", "prepare")
        if defer_until_end:
            with transaction() as c:
                c.execute(
                    "UPDATE agent_session SET snapshot=json_set(snapshot, '$.deadline', ?)",
                    (time.time() + 60,),
                )
            for _ in range(5):
                self.turn("next")
                self.assertIsNotNone(self.lesson["required_id"])
                self.correct()
            self.assertEqual(self.lesson["mandatory_done"], 11)
            self.assertEqual(self.lesson["extra_total"], 1)
        self.turn("pause")
        with transaction() as c:
            profile = json.loads(
                c.execute("SELECT progress FROM course_student").fetchone()[0]
            )
            # Same counters and agenda as the older group-only version.
            for state in profile["targets"].values():
                state.pop("points", None)
            snap = self.snap()
            snap["extras"][0].pop("point")
            snap["learning"]["priorities"] = ["社团词汇"]
            c.execute("UPDATE course_student SET progress=?", (dump(profile),))
            c.execute(
                "UPDATE agent_session SET snapshot=? WHERE id=?",
                (dump(snap), self.lesson["id"]),
            )
            c.execute(
                "UPDATE course_checkpoint SET prior=json_remove(prior, '$.points')"
            )
        return self.lesson["task"]

    def restart(self, expected="paused"):
        self.service.close()
        self.connect()
        self.lesson = self.client.get(self.url).json()
        self.assertEqual(self.lesson["status"], expected)
        self.provider.assert_not_called()
        self.robot.assert_not_called()

    def test_rebuild_derived_state_once_and_exclude_the_entire_original_attempt(self):
        task = self.old_data()
        before = self.history()
        rev = self.records()["revision"]
        self.restart()
        first = self.lesson["version"]
        self.assertEqual(self.lesson["task"], task)
        self.assertEqual(self.lesson["learning"]["priorities"], ["prepare 的过去式"])
        self.assertEqual(self.snap()["extras"][0]["point"], "past")
        self.restart()
        self.assertEqual(self.history(), before)
        data = self.records()
        self.assertEqual(data["revision"], rev + 1)
        self.assertEqual(self.lesson["version"], first)
        failed = data["records"][0]
        body = {
            "sid": failed["sid"],
            "instance": failed["instance"],
            "reason": "grading",
            "revision": data["revision"],
        }
        response = self.client.post(f"{URL}/memory/{LISTEN}/exclude", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.records()["learning"]["attempts"], 5)
        self.assertFalse(self.records()["learning"]["priorities"])
        self.assertEqual(self.snap()["extras"], [])
        self.assertEqual(self.history(), before)

    def test_expired_legacy_detail_retains_totals_without_inventing_a_word(self):
        task = self.old_data()
        with transaction() as c:
            c.execute("DELETE FROM course_checkpoint")
            c.execute("DELETE FROM course_evidence")
        self.restart()
        self.assertEqual(self.lesson["task"], task)
        self.assertEqual(self.records()["learning"]["attempts"], 6)
        self.assertEqual(
            self.records()["learning"]["priorities"], ["社团词汇（旧记录待复核）"]
        )
        self.assertEqual(self.records()["learning"]["mastered"], [])
        self.assertEqual(self.history(), [])
        self.turn("resume")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "pro-q1")
        self.complete()

    def test_retiring_the_only_unissued_extra_does_not_leave_an_empty_lesson(self):
        self.old_data(defer_until_end=True)
        with transaction() as c:
            c.execute("DELETE FROM course_checkpoint")
            c.execute("DELETE FROM course_evidence")
        self.restart("completed")
        self.assertTrue(self.snap()["completed"])
        self.assertEqual(self.lesson["mandatory_done"], 11)
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertEqual(len(self.lesson["rounds"]), 11)
        self.assertEqual(
            self.records()["learning"]["priorities"], ["社团词汇（旧记录待复核）"]
        )
        self.start(LISTEN)
        self.assertEqual(self.lesson["mandatory_done"], 0)

    def test_old_failure_across_retention_boundary_retains_priority_and_one_grade(self):
        self.old_data()
        with transaction() as c:
            # Only the second attempt survived the previous cleanup. The old
            # checkpoint covers the whole task, including the expired miss.
            c.execute("UPDATE course_evidence SET created=0 WHERE outcome='miss'")
            history.expire(c, int(time.time()) - 90 * 86400)
        evidence = self.history()
        self.restart()
        data = self.records()
        self.assertEqual(data["learning"]["priorities"], ["prepare 的过去式"])
        self.assertEqual(self.snap()["repeat_errors"], 2)
        self.assertEqual(data["learning"]["attempts"], 6)
        self.assertEqual(self.history(), evidence)
        failed = data["records"][0]
        change = self.client.post(
            f"{URL}/memory/{LISTEN}/exclude",
            json={
                "sid": failed["sid"],
                "instance": failed["instance"],
                "reason": "grading",
                "revision": data["revision"],
            },
        )
        self.assertEqual(change.status_code, 200, change.text)
        self.assertEqual(self.records()["learning"]["attempts"], 5)
        self.assertFalse(self.records()["learning"]["priorities"])

    def test_partial_old_evidence_cannot_overwrite_the_unresolved_group(self):
        self.old_data()
        with transaction() as c:
            # The grouped profile includes an earlier result that is no longer
            # reproducible, even though the most recent checkpoint still exists.
            c.execute("DELETE FROM course_evidence WHERE variant='ov-q2'")
        self.restart()
        data = self.records()
        self.assertEqual(data["learning"]["attempts"], 6)
        row = data["records"][0]
        change = self.client.post(
            f"{URL}/memory/{LISTEN}/exclude",
            json={
                "sid": row["sid"],
                "instance": row["instance"],
                "reason": "grading",
                "revision": data["revision"],
            },
        )
        self.assertEqual(change.status_code, 409, change.text)
        self.assertEqual(self.records(), data)

    def test_new_point_survives_detail_expiry_and_a_new_lesson(self):
        self.start(LISTEN)
        for _ in range(5):
            self.correct()
            self.turn("next")
        self.turn("answer", "prepare")
        self.turn("answer", "prepare")
        self.turn("stop")
        with transaction() as c:
            c.execute("UPDATE course_evidence SET created=0")
        self.service.close()
        self.connect()
        self.assertFalse(self.history())
        self.start(LISTEN)
        self.assertEqual(self.lesson["learning"]["priorities"], ["prepare 的过去式"])
        plan = self.snap()["extras"]
        self.assertEqual([(p["point"], p["after"]) for p in plan], [("past", 6)])
        self.assertLessEqual(len(plan), planner.MAX_EXTRA)
