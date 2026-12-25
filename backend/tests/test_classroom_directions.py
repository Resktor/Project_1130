"""Match route instructions against the current task before storing an outcome."""

import unittest

from app import kb_service
from app.agent.skills.adaptive import curriculum, materials, planner, syllabus
from app.agent.skills.adaptive.mandatory import textbook_task
from app.agent.store import transaction
from tests.test_classroom_catalog import SPEAK, ClassroomCase


class Directions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = syllabus.pin(dict(kb_service.load_kb(SPEAK)), "speaking")

    def check(self, key, expected, *answers, scenario="A"):
        task = textbook_task(
            "speaking", self.book, key, {"interest": "arts"}, {"scenario": scenario}
        )
        for answer in answers:
            with self.subTest(key=key, answer=answer, scenario=scenario):
                grade = curriculum.assess(task, "normal", answer, task.facts["point"])
                self.assertIs(grade.passed, expected, grade)

    def test_present_destination(self):
        self.check("meet", True, "Hi, where are you headed?", "Where to today?")
        self.check(
            "meet",
            False,
            "Where did you go last summer?",
            "Where did you travel?",
            "Which building did you visit yesterday?",
        )
        self.check("meet", None, "Where did you come from?", "Where is the bus?")

    def test_heading_and_locations(self):
        self.check(
            "start",
            True,
            "Go straight to Central Plaza.",
            "From the Main Gate, head straight ahead until you reach the plaza.",
            "Walk directly towards Central Plaza.",
        )
        self.check(
            "start",
            False,
            "Go straight away from Central Plaza.",
            "Walk straight from the plaza to the gate.",
            "Don't go straight to Central Plaza.",
        )
        self.check(
            "start",
            None,
            "Is the plaza straight ahead?",
            "Plaza, straight.",
            "I don't know.",
        )
        self.check(
            "point",
            True,
            "Market Ramp is in the middle.",
            "The middle path is Market Ramp.",
            "Market Ramp isn't on the left. It's the middle path.",
        )
        self.check(
            "point",
            False,
            "Market Ramp is nowhere near the middle path.",
            "The ramp isn't in the middle.",
            "Market Ramp is on the right.",
        )
        self.check("point", None, "Maybe the ramp is in the middle.")
        self.check("repair", True, "Not quite. Take the middle path via Market Ramp.")
        self.check(
            "repair", True, "No, it's the right path via Glass Hall.", scenario="B"
        )

    def test_detour_requires_an_open_suggestion_in_both_scenarios(self):
        for scenario, route, closed in [
            ("A", "Glass Hall", "Market Ramp"),
            ("B", "Market Ramp", "Glass Hall"),
        ]:
            self.check(
                "detour",
                True,
                route,
                f"Let's take {route} instead.",
                f"Avoid {closed} and use {route} instead.",
                f"{closed} is closed. Go via {route}.",
                f"Take {route} instead of {closed}.",
                f"Don't take {closed}, take {route}.",
                scenario=scenario,
            )
            self.check(
                "detour",
                False,
                f"Avoid {route}.",
                f"Don't go through {route}.",
                f"No {route}.",
                f"{route} is closed.",
                f"Skip {route} and take {closed}.",
                f"Go via {closed} instead of {route}.",
                scenario=scenario,
            )
            self.check(
                "detour",
                None,
                f"Maybe {route}?",
                f"{route} or {closed}.",
                f"I saw {route}.",
                f"Can we take {route}?",
                "I don't know.",
                scenario=scenario,
            )

    def test_preference_and_accessibility_apply_together(self):
        self.check(
            "recap",
            True,
            "You want a shorter route to the Student Centre without any steps.",
        )
        self.check(
            "recap",
            True,
            "You're late. You need a step-free route to the Student Center.",
            scenario="B",
        )
        self.check(
            "recap",
            False,
            "You need a shorter step-free route from the Student Center.",
        )
        self.check(
            "recap",
            False,
            "You want a faster route to the Student Center with stairs.",
            scenario="B",
        )
        self.check(
            "recap", None, "Maybe a shorter step-free route to the Student Center?"
        )

    def test_landmarks_are_ordered(self):
        self.check(
            "brief",
            True,
            "From the Main Gate, go to Central Plaza and take the right path through Glass Hall to the Student Centre.",
            "To get to the Student Center, start at the gate. At Central Plaza, take the right path via Glass Hall.",
        )
        self.check(
            "brief",
            False,
            "From the Student Center, go through Glass Hall on the right to Central Plaza and then the Main Gate.",
            "From the Main Gate, go to the Student Center. Then take the right path through Glass Hall to Central Plaza.",
        )
        self.check(
            "echo",
            False,
            "From the Student Center, take the middle path through Market Ramp to Central Plaza.",
        )
        self.check("echo", None, "Central Plaza, Market Ramp, middle, Student Center.")

    def test_extra_cards_use_the_same_checks(self):
        for key in ("via", "detour"):
            item = materials.supplement(
                "speaking",
                self.book,
                planner.Plan(key, "easy", ""),
                {"interest": "arts"},
                [],
            )
            self.assertTrue(curriculum.assess(item, "easy", item.example).passed)
            self.assertIsNot(
                curriculum.assess(item, "easy", "Skip " + item.example).passed, True
            )
            if key == "via":
                self.assertIsNot(
                    curriculum.assess(
                        item, "easy", item.example.replace("via", "away from")
                    ).passed,
                    True,
                )


class DirectionsMemory(ClassroomCase):
    def test_contradicting_a_correct_click_cannot_build_cross_lesson_mastery(self):
        for scenario, point, answer in [
            ("A", "H", "Avoid Glass Hall."),
            ("B", "R", "Avoid Market Ramp."),
        ]:
            self.start()
            while self.lesson["required_id"] != "detour":
                self.correct()
                self.turn("next")
            self.assertEqual(self.snap()["scenario"], scenario)
            self.turn("answer", "Maybe?", pointing=point)
            self.assertEqual(self.lesson["attempts"], 0)
            for _ in range(2):
                self.turn("answer", answer, pointing=point)
            self.assertEqual(self.lesson["outcome"], "failed")
            self.assertIn("临时改道", self.lesson["learning"]["priorities"])
            self.assertNotIn("临时改道", self.lesson["learning"]["mastered"])
            if scenario == "A":
                self.turn("next")
                self.complete()
        with transaction() as c:
            rows = c.execute(
                "SELECT variant,outcome FROM course_evidence WHERE target='detour' AND variant LIKE 'campus_%' ORDER BY rowid"
            ).fetchall()
        self.assertEqual(
            [tuple(row) for row in rows],
            [
                (f"campus_{scenario}_detour", outcome)
                for scenario in ("A", "B")
                for outcome in ("miss", "failed")
            ],
        )
