"""Regression for a real Unit 1 error. Use the authenticated path and real SQLite."""

import unittest

from app import kb_service
from app.agent.skills.adaptive import curriculum, focus, materials, planner
from tests.test_classroom_catalog import LISTEN, URL, ClassroomCase


class WordReview(ClassroomCase):
    def start_at(self, required):
        self.start(LISTEN)
        for _ in range(18):
            if self.lesson["required_id"] == required:
                return
            self.correct()
            self.turn("next")
        self.fail("required item missing")

    def missed_past(self):
        self.start_at("voc-q2")
        self.turn("answer", "prepare")
        self.turn("answer", "prepare")
        self.assertEqual(self.lesson["outcome"], "failed")
        self.assertEqual(self.lesson["extra_total"], 1)

    def records(self):
        return self.client.get(f"{URL}/memory/{LISTEN}").json()

    def test_story_topic_does_not_retire_the_wrong_verb(self):
        self.missed_past()
        self.turn("next")
        extra = self.snap()["exercise"]
        self.assertEqual(extra["example"], "prepared")
        self.assertNotIn("space travel", extra["passage"].lower())
        self.assertNotIn("prepared", str(self.lesson["exercise"]).lower())
        self.assertFalse(self.lesson["assisted"])
        self.assertEqual(self.lesson["target"], "动词形式")
        self.assertEqual(
            self.complete(), ["pro-q1", "pro-q2", "lis-q1", "lis-q2", "lis-q3"]
        )
        self.assertEqual(self.lesson["mandatory_done"], 11)
        self.start(LISTEN)
        self.correct()
        self.assertEqual(self.lesson["extra_total"], 1)
        self.assertIn("过去式", "".join(self.lesson["learning"]["priorities"]))
        self.assertNotIn("社团词汇", self.lesson["learning"]["mastered"])
        for key in ("ov-q2", "wu-q1", "wu-q2", "voc-q1"):
            self.turn("next")
            self.assertEqual(self.lesson["required_id"], key)
            self.correct()
            self.assertEqual(self.lesson["extra_total"], 1)
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "voc-q2")
        self.correct()
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertFalse(self.lesson["learning"]["priorities"])
        self.assertIn("过去式", "".join(self.lesson["learning"]["mastered"]))
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "pro-q1")
        self.complete()
        self.start(LISTEN)
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertEqual(self.lesson["mandatory_total"], 11)
        self.provider.assert_not_called()
        self.robot.assert_not_called()

    def test_every_previous_supplement_is_independent_of_the_verb(self):
        for item in (
            "u1-l2-s5_confident",
            "u1-l1-s5_dialogue",
            "u1-l1-s7_exciting",
            "u1-l2-s1_gather",
            "u1-l1-s8_headphones",
        ):
            with self.subTest(item=item):
                student = {}
                tasks = [
                    {"id": q, "target": "kp_club_vocab"}
                    for q in ("ov-q1", "ov-q2", "voc-q1", "voc-q2")
                ]
                for variant, outcome, sid in [
                    ("voc-q2", "miss", "s1"),
                    ("voc-q2", "failed", "s1"),
                    (item, "independent", "s1"),
                    ("ov-q1", "independent", "s2"),
                ]:
                    planner.learn(
                        student,
                        {
                            "target": "kp_club_vocab",
                            "item": variant,
                            "outcome": outcome,
                            "issue": "detail",
                        },
                        sid,
                    )
                extras = planner.initial_extras(tasks, student)
                self.assertEqual([e["after"] for e in extras], [4])

    def test_assisted_retries_skips_and_identical_questions_do_not_clear_focus(self):
        self.missed_past()
        self.turn("next")
        first = self.lesson["exercise"]["passage"]
        self.turn("change")
        self.assertNotEqual(first, self.lesson["exercise"]["passage"])
        self.assertEqual(self.snap()["exercise"]["example"], "prepared")
        self.turn("help")
        self.correct()
        self.assertEqual(self.lesson["outcome"], "assisted")
        while self.lesson["status"] != "completed":
            self.turn("next")
            if self.lesson["required_id"]:
                self.correct()
            else:
                self.turn("skip")
        for _ in range(2):
            self.start_at("voc-q2")
            self.correct()
            self.assertTrue(self.lesson["learning"]["priorities"])
            self.turn("next")
            self.assertIsNone(self.lesson["required_id"])
            self.turn("skip")
            self.turn("next")
            self.complete()
        self.assertIn("过去式", "".join(self.records()["learning"]["priorities"]))

    def test_repeated_verb_error_does_not_borrow_an_unrelated_success_as_transfer(self):
        self.missed_past()
        self.turn("next")
        self.turn("skip")
        self.turn("next")
        self.complete()
        self.start(LISTEN)
        self.correct()
        self.assertEqual(self.records()["review"]["reviewed"], 0)
        self.assertTrue(self.chapters()[0]["memory"]["priorities"])
        self.assertEqual(self.lesson["extra_total"], 1)

    def test_multiple_word_errors_and_selective_exclusion(self):
        self.start_at("voc-q1")
        for wrong in ("A", "D"):
            self.turn("answer", wrong)
        self.turn("next")
        self.assertEqual(self.snap()["exercise"]["example"], "confident")
        self.turn("skip")
        self.turn("next")
        self.turn("answer", "prepare")
        self.turn("answer", "prepare")
        data = self.records()
        self.assertEqual(len(data["learning"]["priorities"]), 2)
        original = next(r for r in data["records"] if r["required_id"] == "voc-q1")
        r = self.client.post(
            f"{URL}/memory/{LISTEN}/exclude",
            json={
                "instance": original["instance"],
                "sid": original["sid"],
                "revision": data["revision"],
                "reason": "grading",
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(self.records()["learning"]["priorities"]), 1)
        self.lesson = self.client.get(self.url).json()
        self.turn("next")
        self.assertEqual(self.snap()["exercise"]["example"], "prepared")
        self.assertEqual(self.lesson["mandatory_done"], 6)


class WordVariants(unittest.TestCase):
    def test_each_point_has_a_distinct_grounded_variant_for_every_interest(self):
        book = kb_service.load_kb(LISTEN)
        for point, definition in focus.POINTS.items():
            for interest in materials.INTERESTS:
                with self.subTest(point=point, interest=interest):
                    recent = []
                    for level in ("easy", "normal"):
                        choice = planner.Plan(definition.group, level, "", point=point)
                        exercise = materials.supplement(
                            "listening", book, choice, {"interest": interest}, recent
                        )
                        self.assertNotIn(exercise.item, recent)
                        self.assertEqual(
                            focus.identify(exercise.target, exercise.item), point
                        )
                        self.assertTrue(
                            curriculum.assess(exercise, level, exercise.example).passed
                        )
                        self.assertFalse(
                            curriculum.assess(exercise, level, "zzzzz").passed
                        )
                        self.assertFalse(exercise.shows_answer_clue())
                        self.assertNotIn("example", exercise.public())
                        recent.append(exercise.item)

    def test_changing_the_interest_of_an_identical_item_is_not_new_evidence(self):
        profile = {}
        for i, item in enumerate(
            [
                "voc-q2",
                "voc-q2",
                "transfer:past:0",
                "transfer:past:0",
                "transfer:past:1",
            ]
        ):
            planner.learn(
                profile,
                {
                    "target": focus.VOCAB,
                    "item": item,
                    "issue": "past",
                    "outcome": "miss" if i < 2 else "independent",
                },
                f"session{i}",
            )
            point = focus.get(profile, focus.VOCAB, "past")
            self.assertEqual(point["mastered"], i == 4)
        planner.learn(
            profile,
            {
                "target": focus.VOCAB,
                "item": "voc-q2",
                "issue": "past",
                "outcome": "miss",
            },
            "again",
        )
        self.assertFalse(point["mastered"])
        self.assertTrue(point["needs_review"])
        self.assertEqual(point["relapses"], 1)
