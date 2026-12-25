"""Student-facing regressions, using synthetic answers and isolated storage."""

from app.agent.skills.adaptive import curriculum, planner
from app.agent.store import transaction
from tests.test_classroom_catalog import ClassroomCase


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
            "Where is my book?",
            "Where are they going?",
        ):
            with self.subTest(text=text):
                self.assertFalse(curriculum.grade_destination(text).passed)
        self.start()
        self.turn("answer", "Hi! Which campus building are you trying to reach?")
        self.assertEqual(self.lesson["outcome"], "independent")
        self.assertEqual(self.chapters()[1]["memory"]["priorities"], [])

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

    def test_under_length_revision_stays_available_as_a_draft(self):
        self.start("unit-3")
        for _ in range(11):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "revise")
        draft = "Social media shapes daily life.\n\nIt connects friends.\n\nIt can distract us.\n\nWe should be careful."
        self.turn("answer", draft)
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
