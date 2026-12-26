"""Regression for a real Unit 1 error. Use the authenticated path and real SQLite."""

import unittest

from app import kb_service
from app.agent.skills.adaptive import curriculum, focus, materials, planner
from app.agent.store import transaction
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

    def test_audio_gives_away_the_form_but_keeps_the_grade(self):
        self.missed_past()
        self.turn("next")
        self.complete()
        self.start_at("voc-q2")
        self.assertTrue(self.lesson["exercise"]["answer_audio"])
        self.turn("answer", "prepared", played_task=self.lesson["task"])
        self.assertEqual(self.lesson["outcome"], "assisted")
        self.assertEqual(self.records()["records"][0]["issue"], "audio_clue")
        self.assertEqual(self.lesson["extra_total"], 1)
        self.assertTrue(self.lesson["learning"]["priorities"])

    def rotate_back(self):
        first = self.lesson["exercise"]["passage"]
        self.turn("change")
        self.assertFalse(self.lesson["assisted"])
        self.assertEqual(self.lesson["attempts"], 0)
        self.turn("pause")
        self.service.close()
        self.connect()
        self.lesson = self.client.get(self.url).json()
        self.turn("resume")
        for _ in range(3):
            self.turn("change")
        self.assertEqual(first, self.lesson["exercise"]["passage"])
        self.correct()

    def test_same_sentence_keeps_support_after_restart(self):
        self.missed_past()
        self.turn("next")
        for _ in range(3):
            self.turn("help")
        self.assertIn("prepared", self.lesson["feedback"])
        self.rotate_back()
        self.assertEqual(self.lesson["outcome"], "assisted")

    def test_excluding_a_rotated_miss_gives_the_next_answer_a_new_instance(self):
        self.missed_past()
        self.turn("next")
        original = self.lesson["task"]
        self.turn("answer", "prepare")
        self.turn("change")
        data = self.records()
        result = self.client.post(
            f"{URL}/memory/{LISTEN}/exclude",
            json={
                "revision": data["revision"],
                "sid": self.lesson["id"],
                "instance": original,
                "reason": "grading",
            },
        )
        self.assertEqual(result.status_code, 200)
        self.lesson = self.client.get(self.url).json()
        for _ in range(3):
            self.turn("change")
        self.assertNotEqual(self.lesson["task"], original)
        self.assertEqual(self.lesson["attempts"], 0)
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")
        self.assertEqual(self.records()["records"][0]["instance"], self.lesson["task"])

    def expired_rotation(self, second_miss=False, retained=False):
        self.missed_past()
        self.turn("next")
        original = self.lesson["task"]
        self.turn("answer", "prepare")
        self.turn("change")
        if second_miss:
            self.turn("answer", "prepare")
        if retained:
            for _ in range(3):
                self.turn("change")
            self.correct()
        self.turn("pause")
        with transaction() as c:
            c.execute("UPDATE course_evidence SET created=0 WHERE outcome!='revised'")
        self.service.close()
        self.connect()
        self.lesson = self.client.get(self.url).json()
        self.turn("resume")
        if not retained:
            self.assertEqual(self.records()["records"], [])
            for _ in range(3):
                self.turn("change")
            self.assertEqual(self.lesson["task"], original)
            self.assertEqual(self.lesson["attempts"], 1)
            self.correct()
        self.assertEqual(self.lesson["outcome"], "revised")
        data = self.records()
        self.assertEqual(len(data["records"]), 1)
        return self.client.post(
            f"{URL}/memory/{LISTEN}/exclude",
            json={
                "revision": data["revision"],
                "sid": self.lesson["id"],
                "instance": original,
                "reason": "grading",
            },
        )

    def test_rotated_retry_survives_history_expiry(self):
        change = self.expired_rotation()
        self.assertEqual(change.status_code, 200, change.text)
        self.assertEqual(self.snap()["repeat_errors"], 2)
        self.assertEqual(self.records()["learning"]["attempts"], 6)
        self.assertEqual(self.snap()["mandatory_done"], 6)

    def test_retained_grade_cannot_rewind_another_expired_miss(self):
        change = self.expired_rotation(second_miss=True, retained=True)
        self.assertEqual(change.status_code, 409, change.text)
        self.assertEqual(self.snap()["repeat_errors"], 4)

    def test_interleaved_expired_misses_do_not_erase_another_sentence(self):
        change = self.expired_rotation(second_miss=True)
        self.assertEqual(change.status_code, 409, change.text)
        self.assertEqual(self.snap()["repeat_errors"], 4)
        self.assertEqual(self.records()["learning"]["attempts"], 7)
        self.assertIsNone(self.records()["records"][0]["excluded_at"])
        self.turn("stop")
        result = self.client.post(
            f"{URL}/memory/{LISTEN}/clear",
            json={
                "revision": self.records()["revision"],
                "scope": "learning",
                "password": self.password,
            },
        )
        self.assertEqual(result.status_code, 200)
        self.assertNotIn("form_attempts", self.snap())

    def test_same_sentence_keeps_miss_after_restart(self):
        self.missed_past()
        self.turn("next")
        self.turn("answer", "prepare")
        self.rotate_back()
        self.assertEqual(self.lesson["outcome"], "revised")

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
                    "issue": "form_checked",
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
                "issue": "form_checked",
                "outcome": "miss",
            },
            "again",
        )
        self.assertFalse(point["mastered"])
        self.assertTrue(point["needs_review"])
        self.assertEqual(point["relapses"], 1)
