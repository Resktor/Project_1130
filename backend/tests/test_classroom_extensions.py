"""A fourth textbook format. No changes to the web routes, runtime or loop."""

import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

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
