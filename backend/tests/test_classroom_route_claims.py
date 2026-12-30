"""Only comparisons and accessibility statements verified against the pinned map count."""

import unittest

from app import kb_service
from app.agent.skills.adaptive import curriculum, materials, planner, syllabus
from app.agent.skills.adaptive.mandatory import textbook_task
from tests.test_classroom_catalog import SPEAK


class RouteClaims(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = syllabus.pin(dict(kb_service.load_kb(SPEAK)), "speaking")

    def check(self, key, expected, *answers, scenario="A"):
        item = textbook_task(
            "speaking", self.book, key, {"interest": "arts"}, {"scenario": scenario}
        )
        for answer in answers:
            with self.subTest(key=key, answer=answer):
                grade = curriculum.assess(item, "normal", answer, item.facts["point"])
                self.assertIs(grade.passed, expected, grade)

    def test_subject_and_final_choice_are_checked_separately(self):
        for scene, right, wrong, word in [
            ("A", "Market Ramp", "Glass Hall", "shorter"),
            ("B", "Glass Hall", "Market Ramp", "faster"),
        ]:
            fact = f"Although {right} is {word} than {wrong}, I recommend "
            self.check("choice", False, fact + wrong, scenario=scene)
            self.check("choice", True, fact + right, scenario=scene)
        self.check(
            "time",
            False,
            "Glass Hall is ten seconds faster than Market Ramp. Actually, Market Ramp is faster.",
        )
        self.check(
            "distance",
            False,
            "Glass Hall is forty meters longer than Market Ramp, but Market Ramp is farther.",
        )
        self.check(
            "distance", None, "Glass Hall is thirty ten meters longer than Market Ramp."
        )
        self.check(
            "time", None, "Glass Hall is minus ten seconds faster than Market Ramp."
        )

    def test_intent_object_and_negation(self):
        for key, bad, good in [
            (
                "access",
                "Can you take a photo of the stairs?",
                "Can you use the stairs with that suitcase?",
            ),
            (
                "priority",
                "Which train is faster, the short one or the long one?",
                "Would you prefer to arrive sooner or walk less?",
            ),
            (
                "switch",
                "How do I get from the Student Center to the Main Gate?",
                "How do I get from the Main Gate to the Student Center?",
            ),
            (
                "follow",
                "I can't use the step-free route. Which path can I take?",
                "I need a step-free route. Which path can I take?",
            ),
            (
                "details",
                "How long is the English class?",
                "How long does it take to walk to the Student Center?",
            ),
        ]:
            self.check(key, False, bad)
            self.check(key, True, good)
            self.check(key, None, "What time is it?")

    def test_duration_is_not_a_request_for_directions(self):
        for scene in ("A", "B"):
            self.check(
                "switch",
                None,
                "How long will it take to get to the Student Center?",
                "How far do I have to walk to the Student Centre?",
                scenario=scene,
            )
            self.check(
                "switch",
                True,
                "Which way is the Student Center?",
                "How do I get to the Student Centre from the Main Gate?",
                scenario=scene,
            )
            self.check(
                "switch", False, "How do I go from the Student Centre to the gate?", scenario=scene
            )

    def test_venue_alone_does_not_make_an_event_a_trip(self):
        for scene in ("A", "B"):
            self.check(
                "details",
                None,
                "How long is the lecture at the Student Center?",
                "How long is the concert in Glass Hall?",
                "How long is the lunch break?",
                "How long does it take to bake a cake?",
                scenario=scene,
            )
            self.check(
                "details",
                True,
                "How long will it take to get to the Student Center?",
                "How long is the walk to class?",
                "How far is the Student Centre?",
                scenario=scene,
            )

    def test_time_direction_quantity_and_scope(self):
        self.check(
            "time",
            True,
            "Glass Hall is faster than Market Ramp by 10 seconds.",
            "Market Ramp takes 10 seconds longer than Glass Hall.",
            "It takes ten fewer seconds to go through Glass Hall than via Market Ramp.",
            "Glass Hall is ten seconds quicker than Market Ramp.",
            "You save ten seconds if you take Glass Hall instead of Market Ramp.",
            "Glass Hall isn't as slow as Market Ramp. It's ten seconds faster.",
            "Glass Hall takes 10 seconds less than Market Ramp.",
            "The faster route is Glass Hall: it saves 10 seconds.",
            "It takes ten more seconds through Market Ramp than through Glass Hall.",
            "Market Ramp is slower by 10 s.",
        )
        self.check(
            "time",
            False,
            "Glass Hall takes 10 seconds longer than Market Ramp.",
            "Market Ramp is faster by 10 seconds.",
            "Glass Hall is quicker by 20 seconds.",
            "You save ten meters via Glass Hall.",
        )
        self.check(
            "time",
            None,
            "Glass Hall isn't faster by ten seconds.",
            "I wonder if it is ten seconds quicker.",
            "Is Glass Hall 10 seconds faster?",
            "Glass Hall is faster by 10 or 20 seconds.",
            "Glass Hall is faster and slower by 10 seconds.",
            "Glass Hall is faster than Glass Hall by ten seconds.",
            "Glass Hall and Market Ramp differ by 10 seconds.",
            "Glass Hall takes 4 minutes and 30 seconds.",
            "Glass Hall is ten seconds faster than Market Ramp, but it has stairs.",
        )

    def test_distance_and_detour_use_the_right_dimension(self):
        self.check(
            "distance",
            True,
            "Market Ramp is 40 metres shorter than Glass Hall.",
            "You walk forty more meters on Glass Hall than on Market Ramp.",
        )
        self.check(
            "distance",
            False,
            "Market Ramp is forty meters farther than Glass Hall.",
            "Glass Hall is forty seconds longer.",
        )
        self.check("impact", True, "You will walk 40 extra meters.")
        self.check("impact", True, "It will take ten seconds more.", scenario="B")
        self.check("impact", False, "It's ten seconds faster.", scenario="B")

    def test_stairs_and_scope_of_negation(self):
        self.check(
            "stairs",
            True,
            "Library Terrace has steps.",
            "There are stairs along the left path.",
            "Library Terrace isn't step-free.",
            "No, Library Terrace has stairs.",
        )
        self.check(
            "stairs",
            False,
            "Library Terrace has zero stairs.",
            "Library Terrace is step-free.",
            "There are no stairs on Library Terrace at all.",
            "The path at Library Terrace does not include any stairs.",
            "Library Terrace doesn't have any steps.",
        )
        self.check(
            "stairs",
            None,
            "Does Library Terrace have stairs?",
            "I am not sure if Library Terrace has stairs.",
            "I don't think Library Terrace is step-free.",
            "Library Terrace has stairs and no stairs.",
        )

    def test_both_accessible_routes_must_be_asserted(self):
        self.check(
            "options",
            True,
            "Both Glass Hall and Market Ramp are accessible.",
            "Neither Glass Hall nor Market Ramp has stairs.",
            "Neither Glass Hall nor Market Ramp has any stairs.",
            "You can take Market Ramp and Glass Hall without any steps.",
            "Market Ramp is step-free and Glass Hall has no stairs.",
        )
        self.check(
            "options",
            False,
            "Neither Glass Hall nor Market Ramp is step-free.",
            "Glass Hall and Market Ramp are not step-free.",
            "Glass Hall is accessible but Market Ramp has stairs.",
            "Library Terrace and Market Ramp are both step-free.",
        )
        self.check(
            "options",
            None,
            "Glass Hall or Market Ramp may be accessible.",
            "Market Ramp is step-free. What about Glass Hall?",
            "Market Ramp, Glass Hall and stairs.",
            "The middle path and the right path are both step-free.",
        )

    def test_recommendation_must_not_ignore_a_wrong_stated_difference(self):
        self.check(
            "choice", True, "I recommend Market Ramp because it's forty metres shorter."
        )
        self.check(
            "choice", False, "I recommend Market Ramp because it's ten metres shorter."
        )
        self.check("choice", None, "Is Market Ramp the shorter route?")
        self.check("choice", None, "Market Ramp is shorter and longer than Glass Hall.")
        self.check("choice", True, "Glass Hall is faster by 10 seconds.", scenario="B")

    def test_practice_recommendations_verify_their_own_table(self):
        recent = []
        for _ in range(2):
            item = materials.supplement(
                "speaking",
                self.book,
                planner.Plan("comparison", "easy", ""),
                {"interest": "sports"},
                recent,
            )
            recent.append(item.item)
            time = item.facts["metric"] == "seconds"
            name = item.facts["name"]
            word = "faster" if time else "shorter"
            metric = item.facts["metric"]
            values = [r[metric] for r in item.facts["routes"] if not r["stairs"]]
            amount = f"{abs(values[0] - values[1])} {metric}"
            incorrect = "ten seconds" if time else "forty meters"
            for phrase, expected in [
                (f"{name} is {word}.", True),
                (f"{name} is {amount} {word}.", True),
                (f"{name} is {incorrect} {word}.", False),
                (f"Is {name} {word}?", None),
                (f"{name} is {word} than {name}.", None),
                (f"{name} is {word} but has stairs.", None),
            ]:
                with self.subTest(phrase=phrase):
                    self.assertIs(
                        curriculum.assess(item, "easy", phrase).passed, expected
                    )
