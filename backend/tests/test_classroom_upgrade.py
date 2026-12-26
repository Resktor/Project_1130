"""Resume saved exercises from before the prompt and paragraph fixes."""

import json

from app import kb_service
from app.agent.skills.adaptive import materials, planner, syllabus
from app.agent.skills.adaptive.curriculum import TARGETS
from app.agent.skills.adaptive.writing import PARAGRAPH
from app.agent.store import dump, transaction
from tests.test_classroom_catalog import WRITE, ClassroomCase


class SavedLessons(ClassroomCase):
    def test_writing_retest_changes_conditions_even_after_an_interest_change(self):
        book = syllabus.pin(dict(kb_service.load_kb(WRITE)), "writing")
        for target, first, count in (
            ("writing_revise", "extra_writing_revise", 2),
            ("writing_opinion", "writing_opinion", 4),
        ):
            with self.subTest(target=target):
                plan = planner.Plan(target, "normal", "review")
                recent = [f"{first}_sports_{i}" for i in range(count - 1)]
                task = materials.supplement(
                    "writing", book, plan, {"interest": "technology"}, recent
                )
                self.assertEqual(task.item, f"{first}_{count - 1}")

    def test_legacy_writing_retest_ignores_interest_and_preserves_saved_essay(self):
        # A previous version changed the identifier when the learner changed
        # interests, even when all the draft choices were exactly the same.
        group = "writing_revise"
        variants = ["extra_writing_revise_sports_0", "extra_writing_revise_art_0"]
        for variant in variants:
            self.revision()
            self.correct()
            with transaction() as c:
                c.execute(
                    "UPDATE course_evidence SET variant=? WHERE sid=? AND target=?",
                    (variant, self.lesson["id"], group),
                )
        self.revision()
        self.turn("pause")
        snapshot = self.snap()
        self.assertTrue(snapshot["portfolio"]["solo"])
        with transaction() as c:
            profile = json.loads(
                c.execute("SELECT progress FROM course_student").fetchone()[0]
            )
            state = profile["targets"][group]
            state["mastered"] = True
            state["last_success"]["item"] = variants[-1]
            c.execute("UPDATE course_student SET progress=?", (dump(profile),))
            original = [
                tuple(row)
                for row in c.execute("SELECT * FROM course_evidence ORDER BY rowid")
            ]
        self.restart()
        with transaction() as c:
            profile = json.loads(
                c.execute("SELECT progress FROM course_student").fetchone()[0]
            )
            state = profile["targets"][group]
            self.assertFalse(state["mastered"])
            self.assertEqual(state["independent"], 2)
            self.assertEqual(state["last_success"]["item"], "extra_writing_revise_0")
            self.assertEqual(
                [
                    tuple(row)
                    for row in c.execute("SELECT * FROM course_evidence ORDER BY rowid")
                ],
                original,
            )
        for key in ("task", "rounds", "portfolio", "exercise"):
            self.assertEqual(self.snap()[key], snapshot[key])
        version = self.lesson["version"]
        self.restart()
        self.assertEqual(self.lesson["version"], version)
        self.turn("resume")
        self.correct()
        self.assertEqual(self.lesson["mandatory_done"], 12)
        self.assertIn(TARGETS[group].label, self.lesson["learning"]["mastered"])

    def test_expired_writing_detail_retains_one_independent_result(self):
        state = {
            **planner.empty_state(),
            "attempts": 2,
            "independent": 2,
            "mastered": True,
            "last_success": {"sid": "old", "item": "writing_opinion_books_1"},
        }
        current = planner.revalidate("writing_opinion", state)
        self.assertFalse(current["mastered"])
        self.assertTrue(current["needs_review"])
        self.assertEqual(current["last_success"]["item"], "writing_opinion_1")
        self.assertEqual(current["independent"], 2)
        self.assertEqual(planner.revalidate("writing_opinion", current), current)

    def save_snapshot(self, snap):
        with transaction() as c:
            c.execute(
                "UPDATE agent_session SET snapshot=? WHERE id=?",
                (dump(snap), self.lesson["id"]),
            )

    def restart(self):
        self.service.close()
        self.connect()
        self.lesson = self.client.get(self.url).json()
        self.assertEqual(self.lesson["status"], "paused")
        self.robot.assert_not_called()
        self.provider.assert_not_called()

    def test_old_prompt_cannot_return_on_the_screen_or_robot(self):
        self.start(interest="sports")
        self.turn("pause")
        snap = self.snap()
        item = snap["exercise"]
        item["origin"] = "model"
        item["facts"].update(prompt="问她什么时候出发。", scene="Ask when to leave.")
        item["hint"] = "先问什么时候出发。 " + item["hint"]
        snap["robot"]["line"] = snap["feedback"] = item["hint"]
        self.save_snapshot(snap)
        self.restart()
        self.assertEqual(self.lesson["task"], snap["task"])
        self.assertEqual(self.lesson["exercise"]["origin"], "textbook")
        self.assertIn("basketball", self.lesson["exercise"]["scene"])
        self.assertNotIn("出发", str(self.lesson))
        self.assertEqual(self.lesson["robot"]["line"], TARGETS["destination"].clue)
        self.assertTrue(self.lesson["assisted"])
        version = self.lesson["version"]
        self.restart()
        self.assertEqual(self.lesson["version"], version)
        self.turn("resume")
        self.correct()
        self.assertEqual(self.lesson["outcome"], "assisted")

    def revision(self):
        self.start(WRITE)
        for _ in range(11):
            step = self.lesson["required_id"]
            if step == "solo":
                self.turn("answer", PARAGRAPH.replace(". ", ".\n"))
            elif step == "identify":
                self.turn("answer", "P,Ev,Ex")
            else:
                self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "revise")

    def test_only_a_provably_truncated_preview_is_rebuilt_once(self):
        self.revision()
        self.turn("pause")
        snap = self.snap()
        facts = snap["exercise"]["facts"]
        complete = facts["draft"]
        facts["draft"] = complete.replace(PARAGRAPH, PARAGRAPH.split(". ")[-1])
        self.assertNotEqual(facts["draft"], complete)
        self.save_snapshot(snap)
        self.restart()
        self.assertEqual(self.lesson["exercise"]["draft"], complete)
        self.assertEqual(self.snap()["portfolio"], snap["portfolio"])
        self.assertEqual(self.snap()["rounds"], snap["rounds"])
        version = self.lesson["version"]
        self.restart()
        self.assertEqual(self.lesson["version"], version)

    def test_unknown_preview_and_students_own_under_length_revision_are_kept(self):
        self.revision()
        self.turn("pause")
        snap = self.snap()
        snap["exercise"]["facts"]["draft"] = "My own preview."
        self.save_snapshot(snap)
        self.restart()
        self.assertEqual(self.lesson["exercise"]["draft"], "My own preview.")
        self.turn("resume")
        revision = "My own first paragraph.\n\nPoint.\n\nExample.\n\nConclusion."
        self.turn("answer", revision)
        self.assertFalse(self.lesson["graded"])
        self.turn("pause")
        version = self.lesson["version"]
        self.restart()
        self.assertEqual(self.lesson["version"], version)
        self.assertEqual(self.lesson["exercise"]["draft"], revision)
        self.assertEqual(self.snap()["portfolio"]["revise"], revision)
