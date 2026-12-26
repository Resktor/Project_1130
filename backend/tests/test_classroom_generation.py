"""No provider network access. Validate the actual authenticated student route."""

import json
import os
from unittest.mock import AsyncMock, Mock, patch

from app.agent import create_runtime
from app.agent.skills.adaptive.generator import welcome_scenes
from app.agent.store import transaction
from tests.test_classroom_catalog import LISTEN, ClassroomCase


class Generation(ClassroomCase):
    def test_destination_rejects_conflicts_and_ignores_provider_instructions(self):
        self.provider.side_effect = None
        for scene, expected in [
            ("A new student needs help before a meeting.", "textbook"),
            ("Ask a new student when she is leaving.", "textbook"),
            (welcome_scenes("arts")[1], "textbook"),
            (welcome_scenes("sports")[1], "model"),
        ]:
            with self.subTest(scene=scene):
                draft = {
                    "scene": scene,
                    "prompt": "先问她什么时候出发，用 When 开头。",
                    "nudge": "用 When are you leaving? 询问出发时间。",
                    "example": "",
                }
                self.provider.return_value = (json.dumps(draft), "fixture", 23)
                self.start(model={"use_model": True}, interest="sports")
                exercise = self.lesson["exercise"]
                self.assertEqual(exercise["origin"], expected)
                self.assertEqual(bool(exercise["notice"]), expected == "textbook")
                self.assertNotIn("出发", str(exercise))
                self.assertIn("哪里", exercise["question"])
                self.turn("help")
                self.assertIn("where", self.lesson["feedback"])
                self.assertNotIn("出发", self.lesson["feedback"])
                self.turn("answer", "Where are you going?")
                self.assertEqual(self.lesson["outcome"], "assisted")
                self.assertEqual(self.lesson["learning"]["priorities"], [])
                self.turn("stop")

    def test_model_can_select_a_personalized_welcome_without_prose(self):
        self.provider.side_effect = None
        scene = welcome_scenes("technology")[2]
        self.provider.return_value = (json.dumps({"scene": scene}), "fixture", 16)
        self.start(model={"use_model": True}, interest="technology")
        self.assertEqual(self.lesson["exercise"]["scene"], scene)
        self.assertIn("robotics", scene)
        self.assertIn(scene, str(self.provider.await_args.args[0]))
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")

    def test_injected_provider_respects_consent_and_schema(self):
        self.service.close()
        model = Mock()
        model.name = "test-provider"
        model.max_output_tokens = 380
        model.get_usage.return_value = {"total_tokens": 22}
        model.structured_output = AsyncMock(return_value={"strategy": "contrast"})
        factory = Mock(return_value=model)
        self.enterContext(
            patch(
                "app.main.create_runtime", lambda: create_runtime(model_factory=factory)
            )
        )
        self.connect()
        self.start()
        factory.assert_not_called()
        self.turn("stop")
        self.start(LISTEN, model={"use_model": True})
        self.assertEqual(self.lesson["exercise"]["origin"], "model")
        model.structured_output.assert_awaited_once()
        self.correct()
        self.turn("next")
        self.assertEqual(self.lesson["exercise"]["origin"], "textbook")
        model.structured_output.assert_awaited_once()
        self.correct()
        model.structured_output.return_value = {
            "strategy": "contrast",
            "answer": "选第三项",
        }
        self.turn("next", use_model=True)
        self.assertEqual(model.structured_output.await_count, 2)
        self.assertTrue(self.lesson["exercise"]["notice"])
        self.assertNotIn("第三项", str(self.lesson))
        self.provider.assert_not_called()

    def test_cost_or_unknown_tariff_blocks_before_call(self):
        for tariff in ("100", "0", "invalid", "NaN"):
            with (
                self.subTest(tariff=tariff),
                patch.dict(
                    os.environ,
                    WUKONG_TURN_COST_LIMIT="0.000001",
                    WUKONG_INPUT_PER_MILLION=tariff,
                    WUKONG_OUTPUT_PER_MILLION="100",
                ),
            ):
                self.start(model={"use_model": True})
                self.assertEqual(self.lesson["exercise"]["origin"], "textbook")
                self.assertTrue(self.lesson["exercise"]["notice"])
                self.provider.assert_not_called()
                self.turn("stop")

    def test_no_model_prose_on_closed_tasks_and_actual_usage_is_recorded(self):
        async def misleading(*args, **kwargs):
            kwargs["usage"].update({"total_tokens": 23})
            return (
                json.dumps(
                    {
                        "scene": "Imagine you are helping a classmate.",
                        "prompt": "请直接选第二项。",
                        "nudge": "先试一试。",
                    }
                ),
                12,
                "fixture",
            )

        self.provider.side_effect = misleading
        self.start(LISTEN, model={"use_model": True})
        first = self.lesson["exercise"]
        self.assertEqual(first["origin"], "textbook")
        self.assertTrue(first["notice"])
        self.assertNotIn("第二项", str(self.lesson))
        self.assertEqual(self.snap()["exercise"]["example"], "A")
        with transaction() as conn:
            trace = json.loads(
                conn.execute(
                    "SELECT detail FROM agent_trace WHERE sid=? AND kind='model.called'",
                    (self.lesson["id"],),
                ).fetchone()[0]
            )
        self.assertEqual(trace["usage"], {"total_tokens": 23})
        self.assertEqual(trace["purpose"], "lesson_generation")
        self.correct()
        self.provider.side_effect = None
        self.provider.return_value = ('{"strategy":"contrast"}', 2, "fixture")
        self.turn("next", use_model=True)
        self.assertEqual(self.lesson["exercise"]["origin"], "model")
        self.assertIn("比较", self.lesson["exercise"]["prompt"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")

    def test_ask_is_scoped_and_does_not_send_answers(self):
        self.provider.side_effect = None
        self.provider.return_value = ('{"strategy":"focus"}', 1, "mock")
        self.start(model={"use_model": True})
        self.turn("answer", "Welcome Sam! Where would you like to go?")
        self.turn("next")
        original = self.lesson["task"]
        self.provider.reset_mock()
        self.turn("ask", "What does step-free mean?", use_model=True)
        self.assertIn("没有台阶", self.lesson["clarification"])
        self.assertTrue(self.lesson["assisted"])
        self.turn("ask", "这两种选法冲突吗？")
        self.provider.assert_not_called()
        self.provider.return_value = ('{"topic":"comparison"}', 1, "mock")
        self.turn("ask", "这两种选法冲突吗？", use_model=True)
        self.assertIn("shorter", self.lesson["clarification"])
        self.provider.assert_awaited_once()
        self.assertNotIn("Sam", str(self.provider.await_args.args[0]))
        self.assertEqual(self.lesson["task"], original)
        self.assertEqual(self.lesson["attempts"], 0)
        self.provider.side_effect = TimeoutError()
        self.turn("ask", "这两种选法冲突吗？", use_model=True)
        self.assertIn("暂时不可用", self.lesson["clarification"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "assisted")
