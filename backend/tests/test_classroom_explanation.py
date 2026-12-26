"""Concrete feedback, help consent and interruption on an authored learning objective."""

from unittest.mock import patch

from app.agent.store import transaction
from tests.test_classroom_catalog import LISTEN, URL, ClassroomCase


class TeachingSupport(ClassroomCase):
    def verb(self, **options):
        self.start(LISTEN, **options)
        for _ in range(5):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "voc-q2")

    def test_explicit_grammar_question_is_explained_locally_without_advancing(self):
        self.verb()
        key = self.lesson["task"]
        self.turn("ask", "这道题为什么要用 prepared 而不能用 prepare？")
        reply = self.lesson["clarification"]
        for text in ("prepare", "过去式", "原形", "加 d"):
            self.assertIn(text, reply)
        self.assertEqual(self.lesson["robot"]["line"], reply)
        self.assertTrue(self.lesson["assisted"])
        self.turn("ask", "prepared 是什么意思？")
        self.assertIn("准备", self.lesson["clarification"])
        self.assertEqual(self.lesson["task"], key)
        self.assertEqual(self.lesson["attempts"], 0)
        self.assertEqual(self.lesson["learning"]["attempts"], 5)
        self.correct()
        self.assertEqual(self.lesson["outcome"], "assisted")
        self.turn("next")
        self.assertEqual(self.snap()["exercise"]["example"], "prepared")
        self.provider.assert_not_called()
        self.robot.assert_not_called()

    def test_the_pinned_book_serves_more_than_a_single_word(self):
        self.start(LISTEN)
        task = self.lesson["task"]
        for term, meaning in [
            ("confident", "自信"),
            ("dialogue", "对话"),
            ("gather", "集合"),
            ("headphones", "耳机"),
            ("exciting", "兴奋"),
        ]:
            self.turn("ask", f"What does {term} mean?")
            self.assertIn(meaning, self.lesson["clarification"])
        self.turn("ask", "moonstone 是什么意思？")
        self.assertIn("不能", self.lesson["clarification"])
        self.assertEqual(self.lesson["task"], task)
        self.assertEqual(self.lesson["learning"]["attempts"], 0)

    def test_error_kind_changes_the_correction_and_persists_without_raw_answer(self):
        self.verb()
        self.turn("answer", "prepare")
        self.assertIn("原形", self.lesson["feedback"])
        self.assertNotIn("prepared", self.lesson["feedback"])
        self.turn("answer", "prepareed")
        self.assertIn("拼写", self.lesson["feedback"])
        self.assertEqual(self.lesson["example"], "prepared")
        data = self.client.get(URL + "/memory/" + LISTEN).json()
        self.assertEqual(data["records"][0]["issue"], "past_spelling")
        self.assertNotIn("prepareed", str(data))
        self.turn("next")
        self.turn("answer", "preparing")
        self.assertIn("ing", self.lesson["feedback"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "revised")
        self.assertEqual(self.snap()["extras"][-1]["issue"], "past_progressive")

    def test_historical_issue_guides_a_non_revealing_offer_and_graduated_help(self):
        self.verb(proactive=True)
        self.turn("answer", "prepare")
        self.turn("answer", "prepare")
        self.turn("next")
        t = self.snap()["activity"]
        self.assertLessEqual(self.lesson["invite_after"], 3)
        with patch("time.time", return_value=t + 4):
            self.turn("invite")
            self.assertIn("动词", self.lesson["invitation_text"])
            self.assertNotIn("prepared", self.lesson["invitation_text"])
            self.assertFalse(self.lesson["assisted"])
            self.turn("help")
            hint = self.lesson["feedback"]
            self.assertIn("过去", hint)
            self.turn("help")
            self.assertNotEqual(hint, self.lesson["feedback"])
            self.assertIn("moved", self.lesson["feedback"])
            self.assertTrue(self.lesson["assisted"])
            self.correct()
            self.assertEqual(self.lesson["outcome"], "assisted")
            self.assertFalse(self.lesson["learning"]["mastered"])

    def test_question_about_format_does_not_count_as_a_hint(self):
        self.verb()
        self.assertNotIn("prepare", str(self.lesson["target"]))
        self.turn("ask", "为什么练这题？")
        self.assertNotIn("prepare", self.lesson["clarification"])
        self.turn("ask", "这题怎么提交？")
        self.assertFalse(self.lesson["assisted"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")

    def test_unrelated_vocabulary_is_answered_without_changing_the_grade(self):
        self.verb()
        current = self.lesson["task"]
        self.turn("ask", "headphones 是什么意思？")
        self.assertIn("耳机", self.lesson["clarification"])
        self.assertEqual(self.lesson["task"], current)
        self.assertFalse(self.lesson["assisted"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")
        self.assertEqual(self.lesson["extra_total"], 0)
        with transaction() as c:
            self.assertEqual(
                [
                    row[0]
                    for row in c.execute(
                        "SELECT outcome FROM course_evidence WHERE instance=?",
                        (current,),
                    )
                ],
                ["independent"],
            )

    def test_a_definition_can_reveal_an_answer_or_eliminate_an_option(self):
        self.start(LISTEN)
        # The pinned example for "exciting" gives away the story topic.
        self.turn("ask", "exciting 是什么意思？")
        self.assertIn("space travel", self.lesson["clarification"])
        self.assertTrue(self.lesson["assisted"])
        self.turn("stop")
        self.start(LISTEN)
        while self.lesson["required_id"] != "voc-q1":
            self.correct()
            self.turn("next")
        self.turn("ask", "headphones 是什么意思？")
        self.assertTrue(self.lesson["assisted"])
        self.turn("ask", "这题怎么提交？")
        self.correct()
        self.assertEqual(self.lesson["outcome"], "assisted")

    def test_explicit_other_words_do_not_trigger_the_current_grammar_rule(self):
        self.verb()
        for question, word in (
            ("headphones 是动词吗？", "耳机"),
            ("gather 的过去式是什么？", "gathered"),
        ):
            self.turn("ask", question)
            self.assertIn(word, self.lesson["clarification"])
            self.assertNotIn("prepared", self.lesson["clarification"])
            self.assertFalse(self.lesson["assisted"])
        self.correct()
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "pro-q1")
        self.turn("ask", "headphones 是什么意思？")
        self.assertFalse(self.lesson["assisted"])
        self.turn("ask", "gather 是什么意思？")
        self.assertTrue(self.lesson["assisted"])

    def test_speaking_help_is_scoped_to_the_current_task_even_with_a_model(self):
        self.provider.side_effect = None
        self.provider.return_value = ('{"strategy":"focus"}', 1, "mock")
        self.start(model={"use_model": True})
        self.turn("ask", "seconds 是什么意思？")
        self.assertIn("秒", self.lesson["clarification"])
        self.assertFalse(self.lesson["assisted"])
        self.provider.return_value = ('{"topic":"comparison"}', 1, "mock")
        self.turn("ask", "能讲讲两种走法的区别吗？", use_model=True)
        self.assertIn("shorter", self.lesson["clarification"])
        self.assertFalse(self.lesson["assisted"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")
        self.assertEqual(self.lesson["extra_total"], 0)
        self.turn("next")
        self.turn("ask", "step-free 是什么意思？")
        self.assertTrue(self.lesson["assisted"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "assisted")
        self.assertEqual(self.lesson["extra_total"], 1)
