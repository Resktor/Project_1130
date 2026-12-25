"""The old grouped profile must be recoverable even on a suspended lesson."""

import json

from app.agent.skills.adaptive import planner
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

    def old_data(self):
        self.start(LISTEN)
        for _ in range(5):
            self.correct()
            self.turn("next")
        self.turn("answer", "prepare")
        self.turn("answer", "prepare")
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

    def restart(self):
        self.service.close()
        self.connect()
        self.lesson = self.client.get(self.url).json()
        self.assertEqual(self.lesson["status"], "paused")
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
