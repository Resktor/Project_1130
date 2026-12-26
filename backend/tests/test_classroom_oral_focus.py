"""A prompt to ask about stairs cannot certify the ability to list routes."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from app import kb_service
from app.agent.skills.adaptive import (
    curriculum,
    focus,
    materials,
    planner,
    syllabus,
)
from app.agent.skills.adaptive.mandatory import textbook_task
from app.agent.store import dump, transaction
from tests.test_classroom_catalog import SPEAK, URL, ClassroomCase


class OralVariants(unittest.TestCase):
    def test_each_related_card_has_its_own_exercise_and_grade(self):
        book = syllabus.pin(dict(kb_service.load_kb(SPEAK)), "speaking")
        options = {"interest": "campus"}
        original = deepcopy(book)
        for group, keys in {
            "access": ("access", "stairs", "options", "follow"),
            "via": ("point", "repair", "echo", "brief"),
            "preference": ("priority", "recap"),
        }.items():
            for key in keys:
                with self.subTest(group=group, key=key):
                    self.assertEqual(focus.identify(group, key), key)
                    for scenario in ("A", "B"):
                        task = textbook_task(
                            "speaking", book, key, options, {"scenario": scenario}
                        )
                        self.assertEqual(focus.identify(group, task.item), key)
                    plan = planner.Plan(group, "normal", "", point=key)
                    seen = []
                    for _ in range(2):
                        task = materials.supplement(
                            "speaking", book, plan, options, seen
                        )
                        self.assertEqual(focus.identify(group, task.item), key)
                        self.assertEqual(task.facts["card"], key)
                        self.assertNotIn(task.item, seen)
                        seen.append(task.item)
                        point = task.facts.get("point")
                        self.assertTrue(
                            curriculum.assess(
                                task, plan.level, task.example, point
                            ).passed
                        )
                        if key == "point":
                            self.assertTrue(task.pointing)
                            self.assertIsNot(
                                curriculum.assess(
                                    task, plan.level, task.example, "R"
                                ).passed,
                                True,
                            )
                        if key in ("options", "stairs"):
                            self.assertTrue(task.facts["practice_conditions"])
                            for row in task.facts["routes"]:
                                self.assertEqual(
                                    row["name"] in task.example,
                                    row["stairs"] == (key == "stairs"),
                                )
                            self.assertIsNot(
                                curriculum.assess(
                                    task, plan.level, "Can you use stairs?"
                                ).passed,
                                True,
                            )
        self.assertEqual(original, book)

    def test_historical_supplements_and_unidentified_records(self):
        for group, item, key in [
            ("access", "access_b", "access"),
            ("preference", "priority_a", "priority"),
            ("via", "via_R", "branch"),
            ("access", "campus_unknown", ""),
            ("access", "transfer:past:1", ""),
        ]:
            self.assertEqual(focus.identify(group, item), key)
        student = {}
        for sid in ("1", "2"):
            planner.learn(
                student,
                {
                    "target": "access",
                    "item": "unknown" + sid,
                    "outcome": "independent",
                    "issue": "verified",
                },
                sid,
            )
        self.assertNotIn("last_success", focus.get(student, "access", ""))
        self.assertFalse(focus.get(student, "access")["mastered"])


class OralMemory(ClassroomCase):
    def seek(self, key):
        for _ in range(self.lesson["mandatory_total"] + planner.MAX_EXTRA):
            if self.lesson["required_id"] == key:
                return
            self.correct()
            self.turn("next")
        self.fail(key)

    def test_only_full_distance_comparisons_repair_direction(self):
        self.start()
        self.assertEqual(len(self.complete()), 20)
        self.start()
        self.seek("distance")
        for _ in range(2):
            self.turn("answer", "Glass Hall is forty meters shorter than Market Ramp.")
        self.turn("next")
        self.assertIn("更远", self.lesson["exercise"]["question"])
        self.turn("skip")
        self.turn("next")
        self.complete()
        self.assertEqual(self.lesson["mandatory_done"], 20)
        label = "距离差与远近"
        self.start()
        self.seek("time")
        self.correct()
        self.assertIn(label, self.lesson["learning"]["priorities"])
        self.assertEqual(self.lesson["extra_total"], 1)
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "distance")
        self.correct()
        self.turn("next")
        item = self.snap()["exercise"]
        self.turn("answer", f"{item['facts']['gap']} meters")
        self.assertFalse(self.lesson["graded"])
        self.assertEqual(self.lesson["attempts"], 0)
        self.correct()
        self.assertIn(label, self.lesson["learning"]["priorities"])
        self.turn("next")
        self.complete()
        self.start()
        self.seek("distance")
        self.correct()
        self.turn("next")
        self.correct()
        self.assertIn(label, self.lesson["learning"]["mastered"])
        self.assertNotIn(label, self.lesson["learning"]["priorities"])

    def test_old_combined_units_rebuild_then_exclude(self):
        self.start()
        self.seek("distance")
        for _ in range(2):
            self.turn("answer", "Glass Hall is forty meters shorter than Market Ramp.")
        self.turn("pause")
        task = self.lesson["task"]
        with transaction() as c:
            c.execute("""UPDATE course_student SET progress=json_remove(progress,
                '$.track', '$.targets.units.points', '$.targets.units.objective_version')""")
            c.execute(
                "UPDATE course_evidence SET issue='verified' WHERE target='units' AND outcome='independent'"
            )
        self.service.close()
        self.connect()
        self.assertEqual(self.snap()["task"], task)
        self.assertEqual([r["point"] for r in self.snap()["extras"]], ["distance"])
        data = self.records()
        row = data["records"][0]
        self.assertEqual(data["learning"]["priorities"], ["距离差与远近"])
        self.assertEqual(data["learning"]["attempts"], 10)
        result = self.client.post(
            f"{URL}/memory/{SPEAK}/exclude",
            json={
                "revision": data["revision"],
                "sid": row["sid"],
                "instance": row["instance"],
                "reason": "grading",
            },
        )
        self.assertEqual(result.status_code, 200)
        self.assertFalse(self.snap()["extras"])
        self.assertEqual(self.snap()["mandatory_done"], 10)
        self.assertEqual(self.records()["learning"]["attempts"], 9)

    def failed_options(self):
        self.start()
        self.seek("options")
        for _ in range(2):
            self.turn("answer", "Neither Market Ramp nor Glass Hall is step free.")
        self.assertEqual(self.lesson["outcome"], "failed")

    def records(self):
        return self.client.get(f"{URL}/memory/{SPEAK}").json()

    def test_access_does_not_retire_options_and_true_transfer_does(self):
        self.failed_options()
        self.assertEqual(self.lesson["learning"]["priorities"], ["列出无台阶路线"])
        self.turn("next")
        self.assertEqual(self.snap()["exercise"]["facts"]["card"], "options")
        self.turn("answer", "Are you OK with stairs?")
        self.assertEqual(self.lesson["attempts"], 0)
        self.complete()
        self.assertEqual(self.lesson["mandatory_done"], 20)
        self.start()
        self.seek("access")
        self.correct()
        self.assertEqual(self.lesson["learning"]["priorities"], ["列出无台阶路线"])
        self.assertEqual(self.lesson["extra_total"], 1)
        self.assertEqual(self.snap()["extras"][0]["after"], 7)
        self.turn("next")
        self.seek("options")
        self.correct()
        self.assertIn("列出无台阶路线", self.lesson["learning"]["mastered"])
        self.assertEqual(self.lesson["learning"]["priorities"], [])
        self.assertEqual(self.lesson["extra_total"], 0)
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "point")
        self.complete()
        self.assertEqual(self.lesson["mandatory_done"], 20)

    def test_incomplete_names_allow_clarification_but_false_accessibility_is_a_miss(
        self,
    ):
        self.start()
        self.seek("options")
        self.turn("answer", "The middle path and the right path are both step-free.")
        self.assertIn("全名", self.lesson["feedback"])
        self.assertEqual(self.lesson["attempts"], 0)
        self.turn("answer", "Library Terrace and Market Ramp are both step-free.")
        self.assertEqual(self.lesson["attempts"], 1)
        self.correct()
        self.assertEqual(self.lesson["outcome"], "revised")
        self.turn("next")
        self.assertEqual(self.snap()["exercise"]["facts"]["card"], "options")

    def test_old_server_answered_a_new_exercise_without_knowing_its_objective(self):
        self.failed_options()
        self.turn("next")
        with patch.object(focus, "identify", return_value=""):
            self.correct()
        self.turn("pause")
        with transaction() as c:
            original = json.loads(
                c.execute("SELECT progress FROM course_student").fetchone()[0]
            )
            self.assertEqual(
                original["targets"]["access"]["points"][""]["independent"], 1
            )
            c.execute(
                "UPDATE course_student SET progress=json_remove(progress, '$.targets.access.objective_version')"
            )
        self.service.close()
        self.connect()
        with transaction() as c:
            restored = json.loads(
                c.execute("SELECT progress FROM course_student").fetchone()[0]
            )
        points = restored["targets"]["access"]["points"]
        self.assertNotIn("", points)
        self.assertEqual(points["options"]["independent"], 1)
        self.assertTrue(points["options"]["priority"])
        self.assertEqual(self.records()["learning"]["attempts"], 8)

    def test_restart_old_group_and_exclude_only_the_original_error(self):
        self.failed_options()
        self.turn("pause")
        before = self.records()
        snap = self.snap()
        snap["extras"][0].pop("point", None)
        with transaction() as c:
            c.execute("UPDATE agent_session SET snapshot=?", (dump(snap),))
            c.execute(
                "UPDATE course_student SET progress=json_remove(progress,'$.targets.access.points')"
            )
            c.execute(
                "UPDATE course_checkpoint SET prior=json_remove(prior, '$.points') WHERE event_id IN (SELECT event_id FROM course_evidence WHERE target='access')"
            )
            rows = c.execute("SELECT * FROM course_evidence ORDER BY rowid").fetchall()
        self.service.close()
        self.connect()
        self.assertEqual(self.snap()["task"], snap["task"])
        self.assertEqual(self.snap()["extras"][0]["point"], "options")
        migrated = self.records()
        self.assertEqual(migrated["learning"]["priorities"], ["列出无台阶路线"])
        self.assertEqual(migrated["revision"], before["revision"] + 1)
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT * FROM course_evidence ORDER BY rowid").fetchall(),
                rows,
            )
            progress = json.loads(
                c.execute("SELECT progress FROM course_student").fetchone()[0]
            )
            self.assertEqual(focus.get(progress, "access", "access")["independent"], 1)
            self.assertEqual(focus.get(progress, "access", "options")["errors"], 2)
        self.service.close()
        self.connect()
        self.assertEqual(self.records(), migrated)
        error = migrated["records"][0]
        response = self.client.post(
            f"{URL}/memory/{SPEAK}/exclude",
            json={
                "sid": error["sid"],
                "instance": error["instance"],
                "revision": migrated["revision"],
                "reason": "grading",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.records()["learning"]["attempts"], 6)
        self.assertEqual(self.records()["learning"]["priorities"], [])
        self.assertEqual(self.snap()["extras"], [])
