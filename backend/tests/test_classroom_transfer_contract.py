"""End-to-end provider serialization and device guard, with all transport offline."""

import asyncio
import json
import os
import secrets
from unittest.mock import patch

import httpx

from app import llm_service
from app.agent.store import transaction
from app.llm_service import call_chat_completion
from tests.test_classroom_catalog import LISTEN, ClassroomCase


class TransferContract(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.payloads = []
        self.response = {"strategy": "contrast"}
        self.token = secrets.token_urlsafe(24)
        self.enterContext(
            patch.dict(
                os.environ,
                DEEPSEEK_API_KEY=self.token,
                DEEPSEEK_BASE_URL="https://api.deepseek.com/v1",
            )
        )
        # Exercise the actual client and codec. No sockets, model or device credentials.
        transport = httpx.MockTransport(self.respond)
        client = httpx.AsyncClient(transport=transport, trust_env=False)
        self.addCleanup(lambda: asyncio.run(client.aclose()))
        self.enterContext(
            patch.object(llm_service, "get_http_client", return_value=client)
        )
        self.provider.side_effect = call_chat_completion

    def respond(self, req):
        self.assertEqual(str(req.url), "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(req.headers["authorization"], f"Bearer {self.token}")
        body = json.loads(req.content)
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.payloads.append(body)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(self.response)}}],
                "usage": {
                    "prompt_tokens": 80,
                    "completion_tokens": 10,
                    "total_tokens": 90,
                },
            },
        )

    def test_grammar_transfer_keeps_raw_answers_out_and_retains_the_local_rubric(self):
        self.start(LISTEN, model={"use_model": True})
        for _ in range(5):
            self.correct()
            self.turn("next", use_model=True)
        self.assertEqual(self.lesson["exercise"]["origin"], "model")
        before = len(self.payloads)
        self.turn("ask", "为什么用 prepared 而不能用 prepare？", use_model=True)
        self.assertEqual(len(self.payloads), before)
        self.turn("answer", "prepareed")
        self.turn("answer", "preparred")
        self.assertEqual(self.lesson["outcome"], "failed")
        self.turn("next", use_model=True)
        self.assertEqual(len(self.payloads), before + 1)
        last = self.payloads[-1]
        content = json.loads(last["messages"][-1]["content"])
        self.assertFalse(content["textbook_task"])
        self.assertEqual(content["recent_results"][-1]["issue"], "past_spelling")
        self.assertIn("(prepare)", content["material"])
        self.assertEqual(self.lesson["exercise"]["origin"], "model")
        self.assertEqual(self.snap()["exercise"]["example"], "prepared")
        for private in (
            "prepareed",
            "preparred",
            "prepared",
            self.token,
            self.password,
            self.credentials["alias"],
        ):
            self.assertNotIn(private, str(last))
        with transaction() as c:
            events = c.execute(
                "SELECT detail FROM agent_trace WHERE kind='model.called'"
            ).fetchall()
        self.assertEqual(json.loads(events[-1][0])["usage"]["total_tokens"], 90)
        self.assertNotIn(self.token, str(self.snap()))
        self.assertNotIn(self.token, str([r[0] for r in events]))
        self.robot.assert_not_called()

    def test_provider_cannot_replace_table_or_trigger_real_world_actions(self):
        self.start(model={"use_model": True})
        for _ in range(8):
            self.correct()
            self.turn("next", use_model=True)
        self.turn("answer", "Glass Hall is ten meters faster.")
        self.correct()
        self.response = {"strategy": "contrast", "routes": [], "tool": "robot.gesture"}
        self.turn("next", use_model=True)
        displayed = self.lesson["exercise"]
        self.assertTrue(displayed["notice"])
        self.assertEqual(displayed["origin"], "textbook")
        self.assertTrue(displayed["practice_conditions"])
        self.robot.assert_not_called()

        def send(online):
            return self.client.post(
                self.url + "/robot",
                headers={"x-classroom": "speaking"},
                json={
                    "version": self.lesson["version"],
                    "channel": "voice",
                    "online_voice": online,
                },
            )

        self.assertEqual(send(False).status_code, 403)
        self.robot.assert_not_called()

        async def simulated(name, command):
            self.assertEqual(name, "robot.perform_claimed")
            self.assertEqual(command["utteranceEn"], displayed["passage"])
            self.assertFalse(command["motionConfirmed"])
            self.assertEqual(command["gesture"], "rest")
            return {
                "directiveId": command["directiveId"],
                "face": "completed",
                "voice": "completed",
            }

        self.robot.side_effect = simulated
        self.assertEqual(send(True).json()["status"], "completed")
        self.assertEqual(send(True).status_code, 409)
        self.assertEqual(self.robot.await_count, 1)
        times = [row["seconds"] for row in displayed["routes"] if not row["stairs"]]
        self.turn("answer", f"{abs(times[0] - times[1])} seconds")
        self.assertEqual(self.lesson["outcome"], "independent")
