"""Only comparisons and accessibility statements verified against the pinned map count."""

import unittest

from app import kb_service
from app.agent.skills.adaptive import curriculum, syllabus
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
            "You can take Market Ramp and Glass Hall without any steps.",
            "Market Ramp is step-free and Glass Hall has no stairs.",
        )
        self.check(
            "options",
            False,
            "Neither Glass Hall nor Market Ramp is step-free.",
            "Glass Hall and Market Ramp are not step-free.",
            "Glass Hall is accessible but Market Ramp has stairs.",
        )
        self.check(
            "options",
            None,
            "Glass Hall or Market Ramp may be accessible.",
            "Market Ramp is step-free. What about Glass Hall?",
            "Market Ramp, Glass Hall and stairs.",
        )
