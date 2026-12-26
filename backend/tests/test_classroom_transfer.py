"""Verify the NEW exercise table against a separate calculation, including scoring."""

import unittest
from copy import deepcopy

from app import kb_service
from app.agent.skills.adaptive import curriculum, materials, planner, syllabus
from tests.test_classroom_catalog import SPEAK, ClassroomCase


class RouteVariations(unittest.TestCase):
    def test_new_data_are_solvable_not_cosmetic_and_never_write_to_the_book(self):
        book = syllabus.pin(deepcopy(kb_service.load_kb(SPEAK)), "speaking")
        original = deepcopy(book)
        for key in ("units", "comparison"):
            for level in curriculum.LEVELS:
                for interest in materials.INTERESTS:
                    recent = []
                    variants = set()
                    for _ in range(8):
                        item = materials.supplement(
                            "speaking",
                            book,
                            planner.Plan(key, level, ""),
                            {"interest": interest},
                            recent,
                        )
                        self.assertTrue(item.facts.get("practice_conditions"))
                        self.assertNotIn(item.item, recent)
                        recent.append(item.item)
                        table = item.facts["routes"]
                        self.assertEqual(len(table), 3)
                        self.assertEqual(len({r["name"] for r in table}), 3)
                        self.assertTrue(
                            all(r["meters"] > 0 and r["seconds"] > 0 for r in table)
                        )
                        metric = item.facts["unit" if key == "units" else "metric"]
                        small, large = sorted(
                            [r for r in table if not r["stairs"]],
                            key=lambda r: r[metric],
                        )
                        gap = large[metric] - small[metric]
                        self.assertGreater(gap, 0)
                        old = 10 if metric == "seconds" else 40
                        self.assertNotEqual(gap, old)
                        variants.add((small["name"], metric, gap))
                        self.assertTrue(
                            curriculum.assess(item, level, item.example).passed
                        )
                        other = "meters" if metric == "seconds" else "seconds"
                        if key == "units":
                            correct = f"{gap} {metric}"
                            invalid = [f"{old} {metric}", f"{gap} {other}"]
                        else:
                            word = "faster" if metric == "seconds" else "shorter"
                            correct = f"{small['name']} is {gap} {metric} {word}."
                            invalid = [
                                f"{large['name']} is {word}.",
                                f"{small['name']} is {old} {metric} {word}.",
                            ]
                        self.assertTrue(curriculum.assess(item, level, correct).passed)
                        for wrong in invalid:
                            self.assertFalse(
                                curriculum.assess(item, level, wrong).passed,
                                (item, wrong),
                            )
                    self.assertGreaterEqual(len(variants), 6)
                    self.assertEqual({v[1] for v in variants}, {"seconds", "meters"})
                    self.assertEqual(len({v[0] for v in variants}), 2)
        self.assertEqual(original, book)

    def test_stored_old_exercise_and_natural_number_formats(self):
        item = curriculum.Exercise(
            item="gap_seconds",
            target="units",
            source="Old",
            passage="Time?",
            question="Time?",
            instruction="Fill",
            example="10 seconds",
            hint="Compare",
            facts={"gap": 10, "unit": "seconds"},
        )
        for answer in ("10s", "10 seconds", "ten seconds"):
            self.assertTrue(curriculum.assess(item, "easy", answer).passed)
        item.facts.update(gap=25, unit="meters")
        for answer in ("25 m", "25 metres", "twenty five meters", "twenty-five metres"):
            self.assertTrue(curriculum.assess(item, "normal", answer).passed, answer)
        for unsure in (
            "25 metres?",
            "26 米？",
            "20 seconds？",
            "maybe 25 m",
            "25 or 10 meters",
        ):
            self.assertIsNone(curriculum.assess(item, "normal", unsure).passed, unsure)
        for wrong in (
            "twenty five seconds",
            "twenty four meters",
            "ten fifteen meters",
            "-25m",
            "25.5 m",
            "125 meters",
            "25 or 10 meters",
        ):
            self.assertFalse(curriculum.assess(item, "normal", wrong).passed, wrong)


class AppliedTransfer(ClassroomCase):
    def test_responding_to_a_time_error_generates_a_time_test_and_resumes_exactly(self):
        self.start(interest="sports")
        for _ in range(8):
            self.correct()
            self.turn("next")
        original = self.lesson["exercise"]["routes"]
        self.turn("answer", "Glass Hall is ten meters faster.")
        self.correct()
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        visible = self.lesson["exercise"]
        self.assertIn("time", visible["passage"])
        self.assertTrue(visible["practice_conditions"])
        self.assertIn("新", visible["source"])
        self.assertNotIn("gap", visible)
        self.assertNotEqual(original, visible["routes"])
        self.turn("change")
        updated = self.lesson["exercise"]
        self.assertNotEqual(visible["routes"], updated["routes"])
        self.assertIn("time", updated["passage"])
        self.turn("pause")
        self.service.close()
        self.connect()
        self.lesson = self.client.get(self.url).json()
        self.turn("resume")
        self.assertEqual(self.lesson["exercise"], updated)
        times = [r["seconds"] for r in updated["routes"] if not r["stairs"]]
        self.turn("answer", f"{abs(times[0] - times[1])} seconds")
        self.assertEqual(self.lesson["outcome"], "independent")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "distance")
        self.assertEqual(self.lesson["exercise"]["routes"], original)
        self.assertNotIn("practice_conditions", self.lesson["exercise"])
        self.assertEqual(self.lesson["mandatory_total"], 20)
