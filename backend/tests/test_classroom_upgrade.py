"""Resume saved exercises from before the prompt and paragraph fixes."""

from app.agent.skills.adaptive.curriculum import TARGETS
from app.agent.skills.adaptive.writing import PARAGRAPH
from app.agent.store import dump, transaction
from tests.test_classroom_catalog import WRITE, ClassroomCase


class SavedLessons(ClassroomCase):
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
