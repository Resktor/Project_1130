"""Exercise the local supplement bank across topics, difficulties and interests."""

import unittest
from copy import deepcopy
from itertools import product
from types import SimpleNamespace

from app import kb_service
from app.agent.skills.adaptive import (
    curriculum,
    evidence,
    focus,
    materials,
    planner,
    syllabus,
)
from app.agent.skills.adaptive.api import validate_answer
from app.agent.store import dump
from tests.test_classroom_catalog import LISTEN, SPEAK, WRITE


def conditions(item):
    # Shuffling options changes the letter of the answer but not the task.
    return dump(
        [
            item.target,
            item.question,
            item.passage,
            item.audio,
            item.facts.get("routes"),
            sorted(row["label"] for row in item.choices),
        ]
    )


class PracticeMatrix(unittest.TestCase):
    def test_examples_and_retest_identity(self):
        for track, unit in (
            ("speaking", SPEAK),
            ("listening", LISTEN),
            ("writing", WRITE),
        ):
            book = syllabus.pin(deepcopy(kb_service.load_kb(unit)), track)
            original = deepcopy(book)
            targets = {row["target"] for row in syllabus.required(book, track, "A")}
            topics = [
                (target, key)
                for target in sorted(targets)
                for key in (
                    [k for k, v in focus.OBJECTIVES.items() if v.group == target]
                    or [""]
                )
            ]
            seen = {}
            for (target, key), level, interest in product(
                topics, curriculum.LEVELS, materials.INTERESTS
            ):
                plan = planner.Plan(target, level, "review", point=key)
                with self.subTest(track=track, plan=plan, interest=interest):
                    recent = []
                    for _ in range(100):
                        item = materials.supplement(
                            track, book, plan, {"interest": interest}, recent
                        )
                        if item.item in recent:
                            break
                        recent.append(item.item)
                        self.assertEqual(item.target, target)
                        self.assertEqual(focus.identify(target, item.item), key)
                        self.check_example(item, level, track)
                        identity = evidence.test_id(item.item)
                        self.assertEqual(
                            seen.setdefault(conditions(item), identity), identity
                        )
                    else:
                        self.fail("supplement bank did not cycle")
            self.assertEqual(book, original)

    def check_example(self, item, level, track):
        point = item.facts.get("point")
        request = SimpleNamespace(answer=item.example, pointing=point)
        validate_answer(item.model_dump(), request)
        grade = curriculum.assess(item, level, item.example, point)
        self.assertTrue(grade.passed, (item.item, grade))
        if evidence.listening(item.target, item.item):
            evidence.check_playback("current", item.model_dump(), "current", track)
        grade = evidence.record_playback(
            item, grade, evidence.listening(item.target, item.item), track
        )
        self.assertTrue(
            evidence.eligible(item.target, item.item, grade.issue, track), item.item
        )
