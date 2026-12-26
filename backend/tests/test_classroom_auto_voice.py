"""Exercise microphone and answer through the classroom API without real hardware."""

import json
import secrets
import time
from contextlib import ExitStack
from unittest.mock import patch

from app.agent.adapters import WukongRobotAdapter
from app.agent.store import transaction
from app.speaking_mic import FORMAT, MicResponse
from tests.test_classroom_catalog import ClassroomCase


def silent_stream(current, *, continuous=False, empty=False):
    def chunks():
        for _ in range(700 if continuous else 1):
            if empty or not current():
                break
            yield bytes(1600)
            if continuous:
                time.sleep(0.05)

    response = MicResponse(
        chunks(),
        media_type="application/octet-stream",
        headers={"X-Audio-Format": FORMAT},
    )
    response.resources = ExitStack()
    return response


def listening_app():
    """Local browser fixture on a disposable loopback port. Replace all microphone I/O."""
    from fastapi import HTTPException

    import classroom
    from app import speaking_api

    def fixture_origin(request):
        if (
            request.headers.get("origin") != str(request.base_url).rstrip("/")
            or request.url.hostname != "127.0.0.1"
            or request.headers.get("x-classroom") != "speaking"
        ):
            raise HTTPException(403, "invalid fixture origin")

    speaking_api.check_origin = fixture_origin
    WukongRobotAdapter.listen = staticmethod(
        lambda current: silent_stream(current, continuous=True)
    )
    return classroom.app


class AutomaticSpeech(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.mic = self.enterContext(patch.object(WukongRobotAdapter, "listen"))
        self.mic.side_effect = silent_stream
        self.start()
        self.assertEqual(self.lesson["exercise"]["auto_submit_confidence"], 0.9)

    def listen(self, *, auto=True, point=None, empty=False):
        event = secrets.token_hex(32)
        value = {
            "event_id": event,
            "version": self.lesson["version"],
            "task": self.lesson["task"],
            "consent": True,
            "auto_submit": auto,
            "pointing": point,
        }
        if empty:
            self.mic.side_effect = lambda current: silent_stream(current, empty=True)
        r = self.client.post(
            self.url + "/microphone", headers={"x-classroom": "speaking"}, json=value
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.content), 0 if empty else 1600)
        return {
            "action": "answer",
            "event_id": event,
            "version": value["version"],
            "answer": self.snap()["exercise"]["example"],
            "pointing": point,
            "recognition": {"task": value["task"], "confidence": 0.96},
        }

    def send(self, body, status):
        r = self.client.post(self.url + "/turns", json=body)
        self.assertEqual(r.status_code, status, r.text[:190])
        return r

    def test_only_one_final_score_for_the_confirmed_current_stream(self):
        answer = self.listen()
        answer["recognition"]["confidence"] = 0.90
        result = self.send(answer, 200).json()
        self.assertEqual(result["outcome"], "independent")
        self.send(answer, 409)
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 1)
        with transaction() as c:
            inputs = [
                json.loads(r[0])
                for r in c.execute(
                    "SELECT detail FROM agent_trace WHERE kind='student.input.received'"
                )
            ]
            self.assertIn({"type": "voice"}, inputs)
            self.assertEqual(
                c.execute("SELECT count(*) FROM course_evidence").fetchone()[0], 1
            )
        self.robot.assert_not_called()

    def test_low_missing_and_out_of_range_confidence_cannot_trigger_grading(self):
        before = self.lesson
        for confidence in (0.89, None, -1, 1.01, "0.95"):
            with self.subTest(confidence=confidence):
                body = self.listen()
                body["recognition"]["confidence"] = confidence
                self.send(body, 422)
        missing = self.listen()
        del missing["recognition"]["confidence"]
        self.send(missing, 422)
        self.assertEqual(self.client.get(self.url).json(), before)
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 0)
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")

    def test_no_fabricated_outdated_superseded_or_manual_automatic_answers(self):
        body = self.listen(auto=False)
        self.send(body, 409)
        first = self.listen()
        second = self.listen()
        self.send(first, 409)
        self.send({**second, "event_id": secrets.token_hex(32)}, 409)
        self.send(
            {**second, "recognition": {**second["recognition"], "task": "old"}}, 409
        )
        expired = self.listen()
        with patch(
            "app.agent.skills.adaptive.voice.monotonic",
            return_value=time.monotonic() + 41,
        ):
            self.send(expired, 409)
        before_pause = self.listen()
        self.turn("pause")
        self.turn("resume")
        self.send({**before_pause, "version": self.lesson["version"]}, 409)
        self.send(self.listen(empty=True), 409)
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 0)

    def test_map_selection_is_bound_to_the_capture(self):
        for _ in range(7):
            self.correct()
            self.turn("next")
        self.assertTrue(self.lesson["exercise"]["pointing"])
        answer = self.listen(point="R")
        self.send({**answer, "pointing": "H"}, 409)
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 7)
        self.assertEqual(
            self.send(self.listen(point="R"), 200).json()["outcome"], "independent"
        )

    def test_high_confidence_transcript_still_has_to_agree_with_the_open_route(self):
        for _ in range(16):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "detour")
        first = self.listen(point="H")
        first["answer"] = "Avoid Glass Hall."
        first["recognition"]["confidence"] = 0.98
        self.lesson = self.send(first, 200).json()
        self.assertEqual(self.lesson["attempts"], 1)
        self.assertFalse(self.lesson["graded"])
        self.send(first, 409)
        corrected = self.listen(point="H")
        corrected["answer"] = "Avoid Market Ramp and take Glass Hall."
        self.lesson = self.send(corrected, 200).json()
        self.assertEqual(self.lesson["outcome"], "revised")
        self.assertEqual(self.lesson["extra_total"], 1)
        self.assertNotIn("临时改道", self.lesson["learning"]["mastered"])
        self.robot.assert_not_called()
