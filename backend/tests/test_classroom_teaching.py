"""Student-facing regressions, using synthetic answers and isolated storage."""

from app.agent.skills.adaptive import curriculum, planner
from app.agent.skills.adaptive.questions import grade_request
from app.agent.skills.adaptive.writing import PARAGRAPH, SAMPLE, compose, grade_writing
from app.agent.store import transaction
from tests.test_classroom_catalog import WRITE, ClassroomCase


class Teaching(ClassroomCase):
    def test_intent_has_an_addressee_and_an_objective(self):
        for text in (
            "Hi! Which campus building are you trying to reach?",
            "Hello! What place would you like to visit?",
            "Could you tell me where you're headed?",
            "Which building do you need directions to?",
            "Where would you like me to take you?",
            "Where can I take you?",
            "What's your final destination?",
        ):
            with self.subTest(text=text):
                self.assertTrue(curriculum.grade_destination(text).passed)
        for text in (
            "Where are you from?",
            "Where can I go for lunch?",
            "Where do you go to eat?",
            "Where do you go for lunch?",
            "Where will you be tomorrow?",
            "Where is my book?",
            "Where are they going?",
        ):
            with self.subTest(text=text):
                self.assertFalse(curriculum.grade_destination(text).passed)
        self.start()
        self.turn("answer", "Hi! Which campus building are you trying to reach?")
        self.assertEqual(self.lesson["outcome"], "independent")
        self.assertEqual(self.chapters()[1]["memory"]["priorities"], [])

    def test_other_questions_require_the_right_objective(self):
        for key, valid, off_topic in [
            (
                "access",
                "Would a flight of stairs be a problem for you?",
                "Where are the stairs?",
            ),
            ("access", "Are you OK with steps?", "How many steps are there?"),
            (
                "access",
                "Would you prefer a step-free route?",
                "Can you count the steps?",
            ),
            (
                "priority",
                "Which matters more, getting there earlier or walking less?",
                "What time is it?",
            ),
            (
                "priority",
                "Would you rather save time or walk less?",
                "Do you prefer tea or coffee?",
            ),
            ("priority", "Are you in a hurry?", "What is your favorite short story?"),
            (
                "switch",
                "Which way to the Student Centre?",
                "How big is the Student Center?",
            ),
            ("follow", "I can't use the stairs. Is there a ramp?", "No stairs?"),
            (
                "details",
                "How many minutes will it take?",
                "How many suitcases are there?",
            ),
            ("details", "How far is it from here?", "What time is it?"),
        ]:
            with self.subTest(key=key, valid=valid):
                self.assertTrue(grade_request(key, valid).passed)
                self.assertIsNone(grade_request(key, off_topic).passed)
        self.start()
        self.correct()
        self.turn("next")
        self.turn("answer", "Where are the stairs?")
        self.assertEqual(self.lesson["attempts"], 0)
        self.assertFalse(self.lesson["graded"])
        self.turn("answer", "Would a flight of stairs be a problem for you?")
        self.turn("next")
        self.turn("answer", "What time is it?")
        self.turn("answer", "Do you prefer tea or coffee?")
        self.assertEqual(self.lesson["learning"]["attempts"], 2)
        self.assertFalse(self.lesson["graded"])
        self.turn(
            "answer", "Which matters more, getting there earlier or walking less?"
        )
        self.assertEqual(self.lesson["outcome"], "independent")
        self.assertEqual(self.lesson["extra_total"], 0)

    def test_unresolved_intent_does_not_become_a_weakness(self):
        self.start()
        task = self.lesson["task"]
        for _ in range(3):
            self.turn("answer", "Pardon? I missed that.")
            self.assertFalse(self.lesson["graded"])
            self.assertEqual(self.lesson["attempts"], 0)
            self.assertEqual(self.lesson["task"], task)
            self.assertIn("不计入", self.lesson["feedback"])
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT COUNT(*) FROM course_evidence").fetchone()[0], 0
            )
        self.turn("answer", "Hi! Where can I go for lunch?")
        self.assertFalse(self.lesson["graded"])
        self.assertEqual(self.lesson["attempts"], 1)
        self.assertIn("对方", self.lesson["feedback"])
        self.turn("answer", "Hello! What place would you like to visit?")
        self.assertEqual(self.lesson["outcome"], "revised")
        self.assertFalse(self.lesson["learning"]["priorities"])

    def test_reconcile_keeps_issued_rounds_and_unrelated_practice(self):
        agenda = []
        planner.enqueue(agenda, "units", 1, "prior", "wrong_unit")
        agenda[0]["done"] = True
        planner.enqueue(agenda, "units", 1, "review", "wrong_unit")
        planner.enqueue(agenda, "access", 1, "issue", "support")
        learner = {"targets": {"units": {"mastered": True}}}
        planner.reconcile(agenda, learner)
        self.assertEqual(
            [(a["target"], a["done"]) for a in agenda],
            [("units", True), ("access", False)],
        )

    def test_request_needs_the_right_action_after_the_context(self):
        for key, good, unrelated in [
            ("access", "Would stairs be an issue for you?", "Are the stairs clean?"),
            (
                "switch",
                "Could you point me in the direction of the Student Center?",
                "How do I get a ticket to the Student Center?",
            ),
            (
                "switch",
                "Can you tell me how to reach the Student Centre?",
                "Where is the bus to the Student Center?",
            ),
            (
                "follow",
                "Could you recommend a step-free route?",
                "I need to avoid stairs. Could you tell me what time it is?",
            ),
            (
                "follow",
                "I can't use stairs. How do I get there?",
                "I need to avoid stairs. How do I sign up?",
            ),
            (
                "follow",
                "Can I take the lift to avoid stairs?",
                "I need to avoid stairs. Can I take a photo?",
            ),
        ]:
            with self.subTest(good=good):
                self.assertTrue(grade_request(key, good).passed)
                self.assertIsNone(grade_request(key, unrelated).passed)
        self.start()
        for _ in range(13):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "follow")
        before = self.lesson["learning"]["attempts"]
        self.turn(
            "answer", "I need to avoid stairs. Could you tell me what time it is?"
        )
        self.assertFalse(self.lesson["graded"])
        self.assertEqual(self.lesson["learning"]["attempts"], before)
        self.turn("answer", "Could you suggest an accessible path?")
        self.assertEqual(self.lesson["outcome"], "independent")

    def test_writing_requires_more_than_copying(self):
        self.start("unit-3")
        for _ in range(5):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "point")
        self.turn("answer", "Friends friends friends friends.")
        self.assertIn("重复", self.lesson["feedback"])
        for _ in range(6):
            if self.lesson["required_id"] == "solo":
                break
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "solo")
        self.turn(
            "answer", "We talk to friends. WE TALK TO FRIENDS! We talk to friends."
        )
        self.assertIn("重复", self.lesson["feedback"])
        self.assertFalse(self.lesson["graded"])
        sentences = [
            "We talk to friends.",
            "Yesterday I called a friend.",
            "That call helped us feel closer.",
        ]
        self.turn("answer", " ".join(sentences))
        self.assertEqual(self.lesson["outcome"], "revised")
        self.turn("next")
        if self.lesson["required_id"] is None:
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "identify")
        self.assertEqual(self.lesson["exercise"]["fields"], sentences)

    def test_conversational_requests_keep_the_travel_context(self):
        self.assertTrue(curriculum.grade_destination("Where’re you going?").passed)
        self.assertIsNone(
            curriculum.grade_destination("Where do you want to go after lunch?").passed
        )
        for key, phrase in (
            ("follow", "I can't take the stairs. Is there another way?"),
            ("follow", "I need to avoid stairs. Can you show me the way?"),
            ("follow", "Can I get there without taking the stairs?"),
            ("switch", "How can I get from here to the Student Center?"),
            ("details", "How long's the walk?"),
            ("details", "How long does it take us to get there?"),
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(grade_request(key, phrase).passed)
        self.assertIsNone(
            grade_request("details", "How long does it take to sign up?").passed
        )
        self.start()
        for _ in range(14):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "details")
        self.turn("answer", "How long does it take to finish my homework?")
        self.assertEqual(self.lesson["attempts"], 1)
        self.assertFalse(self.lesson["graded"])
        self.turn("answer", "How long's the walk?")
        self.assertEqual(self.lesson["outcome"], "revised")

    def test_failed_opening_is_available_for_revision_after_a_restart(self):
        self.start(WRITE)
        for _ in range(3):
            self.correct()
            self.turn("next")
        self.turn("answer", "Phones are everywhere")
        opening = "Phones are everywhere today"
        self.turn("answer", opening)
        self.assertEqual(self.lesson["outcome"], "failed")
        self.turn("next")
        self.turn("skip")
        self.turn("next")
        for _ in range(4):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "solo")
        sentences = [
            "Online chats help friends stay close.",
            "For example, Mr. Lee invited me to dinner at 6.30 yesterday.",
            "This means we can meet more often.",
        ]
        self.turn("answer", " ".join(sentences[1:]))
        self.assertFalse(self.lesson["graded"])
        self.turn("answer", " ".join(sentences))
        self.assertEqual(self.lesson["outcome"], "revised")
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        self.turn("skip")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "identify")
        self.assertEqual(self.lesson["exercise"]["fields"], sentences)
        self.turn("answer", "P,Ev,Ex")
        self.assertEqual(self.lesson["outcome"], "independent")
        self.turn("pause")
        self.service.close()
        self.connect()
        self.lesson = self.client.get(self.url).json()
        self.turn("resume")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "ending")
        self.correct()
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "revise")
        self.assertTrue(self.lesson["exercise"]["draft"].startswith(opening))
        self.assertIn("未达标", self.lesson["exercise"]["instruction"])
        self.assertEqual(self.lesson["rounds"][3]["outcome"], "failed")

    def test_multiline_portfolio_preserves_every_sentence_through_revision(self):
        self.start(WRITE)
        for _ in range(8):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "solo")
        multi = PARAGRAPH.replace(". ", ".\n")
        self.turn("answer", multi)
        self.assertEqual(self.lesson["outcome"], "independent")
        self.turn("next")
        self.assertEqual(len(self.lesson["exercise"]["fields"]), 3)
        self.turn("answer", "P,Ev,Ex")
        self.turn("next")
        self.correct()
        self.turn("next")
        draft = self.lesson["exercise"]["draft"]
        paragraphs = draft.split("\n\n")
        self.assertEqual(len(paragraphs), 4)
        self.assertEqual(paragraphs[2], PARAGRAPH)
        self.assertNotIn("both\n", draft)
        self.assertEqual(draft, compose(SAMPLE))
        self.turn("answer", draft)
        self.assertEqual(self.lesson["status"], "completed")
        self.assertEqual(self.client.get(self.url).json()["essay"], draft)

    def test_compose_strips_only_a_recognized_stance(self):
        self.assertEqual(
            compose(
                {"draft": "positive\r\nMy view.\r\nMy reason.", "point": "One.\nTwo."}
            ),
            "My view. My reason.\n\nOne. Two.",
        )
        self.assertEqual(
            compose({"draft": "My view.\nMy reason."}), "My view. My reason."
        )

    def test_under_length_revision_stays_available_as_a_draft(self):
        self.start("unit-3")
        for _ in range(11):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "revise")
        item = curriculum.Exercise.model_validate(self.snap()["exercise"])
        for count in (99, 100, 150, 151):
            with self.subTest(count=count):
                paragraphs = ["We talk to friends."] * 3 + ["friend " * (count - 12)]
                grade = grade_writing(item, "\n\n".join(paragraphs))
                self.assertEqual(grade.passed, 100 <= count <= 150)
                if count == 151:
                    self.assertIn("删减 1 词", grade.feedback)
        merged = grade_writing(item, " ".join(compose(SAMPLE).splitlines()))
        self.assertFalse(merged.passed)
        self.assertIn("段间空一行", merged.feedback)
        draft = "Social media shapes daily life.\n\nIt connects friends.\n\nIt can distract us.\n\nWe should be careful."
        self.turn("answer", draft)
        self.assertIn("16 词", self.lesson["feedback"])
        self.assertIn("84 词", self.lesson["feedback"])
        self.assertEqual(self.client.get(self.url).json()["exercise"]["draft"], draft)
        final = draft + " I will add more details."
        self.turn("answer", final)
        self.assertEqual(self.lesson["outcome"], "failed")
        self.turn("next")
        self.complete()
        review = self.client.get(self.url).json()
        self.assertEqual(review["essay"], final)
        self.assertTrue(review["essay_is_draft"])
        self.assertEqual(review["rounds"][11]["outcome"], "failed")
        with transaction() as c:
            self.assertFalse(
                any(
                    "add more details" in row[0]
                    for row in c.execute("SELECT detail FROM agent_trace")
                )
            )

    def test_due_review_spacing_mastery_and_reactivation(self):
        learner = {"track": "vocabulary"}

        def learn(outcome, item, sid, now):
            planner.learn(
                learner,
                {
                    "outcome": outcome,
                    "target": "units",
                    "item": item,
                    "issue": "wrong_unit",
                },
                sid,
                now=now,
            )

        learn("assisted", "first", "s1", 100)
        learn("independent", "variant", "s1", 101)
        target = learner["targets"]["units"]
        self.assertEqual(target["review_at"], 101 + 86400)
        tasks = [{"id": "time", "target": "units"}]
        self.assertEqual(planner.initial_extras(tasks, learner, now=102), [])
        self.assertEqual(
            len(planner.initial_extras(tasks, learner, now=101 + 86400)), 1
        )
        learn("independent", "variant", "s2", 101 + 86400)
        self.assertFalse(target["mastered"])
        self.assertEqual(target["review_at"], 101 + 4 * 86400)
        learn("independent", "other", "s2", 102 + 86400)
        self.assertTrue(target["mastered"])
        self.assertNotIn("review_at", target)
        self.assertEqual(
            planner.initial_extras(tasks, learner, now=101 + 50 * 86400), []
        )
        learn("miss", "other", "s3", 103 + 86400)
        self.assertFalse(target["mastered"])
        self.assertTrue(target["needs_review"])
        self.assertEqual(target["relapses"], 1)

    def test_available_time_and_prerequisites_do_not_replace_mandatory_tasks(self):
        self.start(minutes=5, proactive=True)
        self.assertEqual(self.lesson["course"]["minutes"], 5)
        self.turn("answer", "When will you go?")
        self.turn("answer", "When do you leave?")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "access")
        self.assertEqual(self.lesson["extra_total"], 1)
        self.assertEqual(self.chapters()[1]["preferences"]["minutes"], 5)
        self.assertEqual(len(self.complete()), 19)
        self.assertEqual(self.lesson["mandatory_done"], 20)
        # As the student finishes faster than the reserved time, the extra can
        # appear before the final textbook task. The order of originals is fixed.
        rounds = self.lesson["rounds"]
        self.assertEqual(
            [r["required_id"] for r in rounds if r["required_id"]],
            [r["id"] for r in self.snap()["syllabus"]],
        )
        self.assertEqual(len([r for r in rounds[2:] if r["required_id"] is None]), 1)
        syllabus = [{"id": "choice", "target": "comparison"}]
        plan = planner.plan(
            syllabus,
            [],
            {"targets": {"units": {"priority": True}}},
            [],
            prerequisites={"comparison": (("units", "时间与距离单位"),)},
        )
        self.assertEqual(plan.required_id, "choice")
        self.assertIn("时间与距离单位", plan.reason)

    def test_repeated_problem_can_offer_earlier_but_only_after_idle(self):
        self.start(proactive=True)
        self.turn("answer", "When will you leave?")
        self.turn("answer", "When will you arrive?")
        self.turn("next")
        self.assertLessEqual(self.lesson["invite_after"], 3)
        self.turn("invite", expected=409)
        self.turn("quiet_on")
        self.assertIsNone(self.lesson["invite_after"])
