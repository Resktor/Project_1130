"""A fourth textbook format. No changes to the web routes, runtime or loop."""

import json
import os
import shutil
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from app import kb_service
from app.agent import create_runtime
from app.agent.skills.adaptive import CourseDefinition
from app.agent.skills.adaptive.curriculum import Exercise, Grade, Target, norm
from app.agent.skills.adaptive.tracks import Courses
from app.agent.store import transaction
from tests.test_classroom_catalog import URL, ClassroomCase


def word(card):
    return Exercise(
        item=card["id"],
        target="opposite",
        source="Test word pairs",
        passage=card["word"],
        question="请写出反义词。",
        instruction="写一个英文单词。",
        example=card["answer"],
        hint="回忆方向相反的两个单词。",
    )


def grade_word(item, level, answer, pointing):
    passed = norm(answer) == item.example
    return Grade(passed, "opposite", "正确。" if passed else "再想想方向。")


VOCABULARY = CourseDefinition(
    key="vocabulary",
    module_type="vocabulary",
    label="词汇",
    targets={"opposite": Target("方向反义词", "回忆相反的方向。")},
    freeze=lambda content: content,
    syllabus=lambda book, scenario: [
        {"id": row["id"], "target": "opposite"} for row in book["words"]
    ],
    task=lambda book, key, options, snapshot: word(
        next(r for r in book["words"] if r["id"] == key)
    ),
    practice=lambda book, plan, options, recent: word(book["extra"]),
    assess=grade_word,
)


def temporary_library(folder):
    kb = folder / "kb"
    shutil.copytree(kb_service.KB_DIR, kb)
    library = json.loads((kb / "library.json").read_text())
    library["books"][0]["chapters"].append(
        {"unit": "demo-vocabulary", "title": "方向词汇", "description": "练习反义词。"}
    )
    (kb / "library.json").write_text(json.dumps(library))
    source = {
        "unitId": "demo-vocabulary",
        "code": "Extension",
        "moduleType": "vocabulary",
        "words": [{"id": "south", "word": "south", "answer": "north"}],
        "extra": {"id": "east", "word": "east", "answer": "west"},
    }
    (kb / "vocabulary.json").write_text(json.dumps(source))
    return kb


def extension_app():
    """Uvicorn test factory. Called only in the disposable browser-test server."""
    import classroom
    from app import main

    kb_service.KB_DIR = temporary_library(Path(os.environ["DB_PATH"]).parent)
    kb_service.KB_PATH = kb_service.KB_DIR / "unit1_kb.json"
    main.create_runtime = lambda: create_runtime(courses=[VOCABULARY])
    return classroom.app


class Extension(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.service.close()
        self.kb = temporary_library(self.path.parent)
        self.enterContext(patch.object(kb_service, "KB_DIR", self.kb))
        self.enterContext(
            patch.object(kb_service, "KB_PATH", self.kb / "unit1_kb.json")
        )
        self.addCleanup(kb_service.load_kb.cache_clear)

    def install(self, definition, *, second=False):
        if second:
            path = self.kb / "vocabulary.json"
            content = json.loads(path.read_text())
            content["words"].append({"id": "short", "word": "short", "answer": "long"})
            path.write_text(json.dumps(content))
        self.enterContext(
            patch(
                "app.main.create_runtime", lambda: create_runtime(courses=[definition])
            )
        )
        self.connect()
        self.start("demo-vocabulary")

    def fail_first(self):
        self.turn("answer", "west")
        self.turn("answer", "east")
        self.assertEqual(self.lesson["extra_total"], 1)
        self.assertEqual(self.lesson["mandatory_done"], 1)

    def test_optional_failure_continues_required_sequence_and_preserves_review(self):
        broken = Mock(side_effect=ValueError("private practice failure"))
        self.install(replace(VOCABULARY, practice=broken), second=True)
        self.fail_first()
        self.turn("next")
        broken.assert_called_once()
        self.assertEqual(self.lesson["required_id"], "short")
        self.assertIn("加练", self.lesson["exercise"]["notice"])
        self.assertNotIn("private", str(self.lesson))
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertEqual(self.lesson["mandatory_done"], 1)
        self.assertFalse(self.lesson["graded"])
        self.turn("skip", expected=409)
        self.correct()
        self.assertEqual(self.lesson["status"], "completed")
        self.assertEqual(
            [r["required_id"] for r in self.lesson["rounds"]], ["south", "short"]
        )
        self.assertEqual(self.lesson["learning"]["attempts"], 2)
        self.start("demo-vocabulary")
        self.assertEqual(self.lesson["extra_total"], 1)
        self.assertEqual(self.lesson["learning"]["priorities"], ["方向反义词"])

    def test_invalid_last_extra_is_deferred_without_a_phantom_answer(self):
        invalid = word({"id": "invalid", "word": "east", "answer": "wrong"}).model_copy(
            update={"target": "other"}
        )
        self.install(replace(VOCABULARY, practice=Mock(return_value=invalid)))
        self.fail_first()
        self.turn("next")
        self.assertEqual(self.lesson["status"], "completed")
        self.assertEqual(self.lesson["total"], 1)
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertEqual(self.lesson["outcome"], "failed")
        self.assertEqual(len(self.lesson["rounds"]), 1)
        self.assertEqual(self.lesson["learning"]["attempts"], 1)
        self.assertIn("加练", self.lesson["exercise"]["notice"])
        self.assertEqual(self.chapters()[-1]["review_id"], self.lesson["id"])

    def test_unvalidated_optional_payload_cannot_block_the_next_task(self):
        # model_copy(update=...) bypasses Pydantic validation in a course plug-in.
        invalid = word({"id": "east", "word": "east", "answer": "west"}).model_copy(
            update={"notice": None}
        )
        self.install(
            replace(VOCABULARY, practice=Mock(return_value=invalid)), second=True
        )
        self.fail_first()
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "short")
        self.assertIn("加练", self.lesson["exercise"]["notice"])
        self.correct()
        self.assertEqual(self.lesson["status"], "completed")

    def test_failed_replacement_keeps_the_visible_exercise_skippable(self):
        practice = Mock(
            side_effect=[
                word({"id": "east", "word": "east", "answer": "west"}),
                RuntimeError(),
            ]
        )
        self.install(replace(VOCABULARY, practice=practice))
        self.fail_first()
        self.turn("next")
        task = self.lesson["task"]
        self.turn("change")
        self.assertEqual(self.lesson["task"], task)
        self.assertIn("换题", self.lesson["exercise"]["notice"])
        self.turn("skip")
        self.assertEqual(self.lesson["status"], "completed")
        self.assertEqual(self.lesson["learning"]["attempts"], 1)

    def test_required_task_failure_keeps_its_checkpoint(self):
        build = Mock(
            side_effect=[
                word({"id": "south", "word": "south", "answer": "north"}),
                ValueError(),
                word({"id": "short", "word": "short", "answer": "long"}),
            ]
        )
        self.install(replace(VOCABULARY, task=build), second=True)
        self.correct()
        before = self.snap()
        self.turn("next", expected=409)
        self.assertEqual(self.snap(), before)
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "short")
        self.assertEqual(self.lesson["mandatory_done"], 1)

    def check_target(self, target):
        def renamed(item):
            return item.model_copy(update={"target": target})

        self.install(
            replace(
                VOCABULARY,
                targets={target: VOCABULARY.targets["opposite"]},
                syllabus=lambda book, scenario: [{"id": "south", "target": target}],
                task=lambda *args: renamed(VOCABULARY.task(*args)),
                practice=lambda *args: renamed(VOCABULARY.practice(*args)),
            )
        )
        self.fail_first()
        self.assertEqual(self.lesson["learning"]["priorities"], ["方向反义词"])
        self.turn("next")
        self.correct()
        self.service.close()
        self.connect()
        self.start("demo-vocabulary")
        self.correct()
        self.assertEqual(self.lesson["learning"]["mastered"], ["方向反义词"])
        self.assertEqual(self.lesson["extra_total"], 0)
        url = URL + "/memory/demo-vocabulary"
        records = self.client.get(url).json()
        row = records["records"][1]
        result = self.client.post(
            url + "/exclude",
            json={
                "revision": records["revision"],
                "instance": row["instance"],
                "sid": row["sid"],
                "reason": "grading",
            },
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["learning"]["priorities"], ["方向反义词"])

    def test_access_target(self):
        self.check_target("access")

    def test_destination_target(self):
        self.check_target("destination")

    def test_comparison_target(self):
        self.check_target("comparison")

    def test_start_target(self):
        self.check_target("start")

    def test_detour_target(self):
        self.check_target("detour")

    def test_via_target(self):
        self.check_target("via")

    def test_preference_target(self):
        self.check_target("preference")

    def test_registered_course_end_to_end(self):
        with self.assertRaises(ValueError):
            Courses([VOCABULARY, VOCABULARY])
        self.enterContext(
            patch(
                "app.main.create_runtime", lambda: create_runtime(courses=[VOCABULARY])
            )
        )
        self.connect()
        chapter = self.chapters()[-1]
        self.assertEqual(chapter["track_label"], "词汇")
        self.assertFalse(chapter["legacy_entry"])
        self.start(chapter["unit"])
        self.assertEqual(self.lesson["target"], "方向反义词")
        self.turn("answer", "west")
        self.turn("answer", "east")
        self.assertEqual(self.lesson["learning"]["priorities"], ["方向反义词"])
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        self.assertEqual(self.lesson["exercise"]["passage"], "east")
        self.turn("answer", "West")
        self.assertEqual(self.lesson["status"], "completed")
        self.assertEqual(self.lesson["mandatory_done"], 1)
        self.assertEqual(self.chapters()[-1]["memory"]["attempts"], 2)
        self.start(chapter["unit"])
        self.turn("answer", "north")
        self.assertEqual(self.lesson["status"], "completed")
        self.assertEqual(self.lesson["learning"]["mastered"], ["方向反义词"])
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertFalse(self.chapters()[1]["memory"]["attempts"])
        self.provider.assert_not_called()
        self.robot.assert_not_called()

    def test_unknown_type_and_bad_chapter_do_not_disable_other_courses(self):
        (self.kb / "unit1_kb.json").write_text("broken")
        self.connect()
        notices = self.client.get(URL + "/courses").json()["notices"]
        self.assertEqual(len(notices), 2)
        self.assertEqual(len(self.chapters()), 3)
        self.start()
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")
        # Previously validated chapter remains usable.
        self.start("unit-1")
        self.assertEqual(self.lesson["mandatory_total"], 11)

    def test_missing_index_on_first_start_does_not_disable_service(self):
        (self.kb / "library.json").unlink()
        with transaction() as c:
            c.execute("DELETE FROM course_book")
        self.connect()
        result = self.client.get(URL + "/courses").json()
        self.assertTrue(result["notices"])
        self.assertEqual(result["books"], [])
        self.assertEqual(self.client.get("/api/v1/health").status_code, 200)
