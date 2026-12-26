"""Exercise an empty remote stream. No browser, robot, sound or recognizer is required."""

import secrets
from contextlib import ExitStack
from unittest.mock import patch

from fastapi import HTTPException

from app.agent.adapters import WukongRobotAdapter
from app.agent.store import transaction
from app.speaking_mic import MicResponse
from tests.test_classroom_catalog import LISTEN, URL, ClassroomCase


class Voice(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.mic = self.enterContext(patch.object(WukongRobotAdapter, "listen"))
        self.mic.side_effect = self.empty

    def empty(self, current):
        self.assertTrue(current())
        response = MicResponse(iter(()), media_type="application/octet-stream")
        response.resources = ExitStack()
        return response

    def request(self, expected=200, *, headers=None, **changes):
        values = {
            "event_id": secrets.token_hex(32),
            "consent": True,
            "version": self.lesson["version"],
            "task": self.lesson["task"],
            **changes,
        }
        r = self.client.post(
            self.url + "/microphone",
            headers=headers or {"x-classroom": "speaking"},
            json=values,
        )
        self.assertEqual(r.status_code, expected, r.text[:240])
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        if expected == 200:
            self.assertEqual(r.content, b"")

    def test_user_consent_turn_scope_and_replay(self):
        self.start()
        self.request(403, consent=False)
        self.request(403, headers={"x-classroom": "learning"})
        self.request(
            403, headers={"x-classroom": "speaking", "origin": "https://example.org"}
        )
        self.request(409, task="previous")
        self.request(409, version=0)
        self.request(409, pointing="R")
        self.mic.assert_not_called()
        event = secrets.token_hex(32)
        self.request(event_id=event)
        self.request(409, event_id=event)
        self.mic.assert_called_once()
        self.turn("quiet_on")
        self.request(409)
        self.turn("quiet_off")
        self.turn("pause")
        self.request(409)
        self.turn("resume")
        self.correct()
        self.request(409)
        self.mic.assert_called_once()
        self.start(LISTEN)
        self.request(409)
        self.mic.assert_called_once()

    def test_failed_adapter_releases_for_manual_retry_without_grading(self):
        self.start()
        for error in (
            HTTPException(503, "offline"),
            ConnectionError("private payload"),
        ):
            self.mic.side_effect = error
            self.request(503)
        self.mic.side_effect = self.empty
        self.request()
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT sum(active) FROM course_capture").fetchone()[0], 0
            )
        self.assertEqual(self.client.get(self.url).json(), self.lesson)
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 0)
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")

    def test_speaker_invitation_and_other_captures_yield_until_pause(self):
        self.start(proactive=True)

        def capture(current):
            response = self.empty(current)
            self.request(409)
            self.turn("invite", expected=409)
            r = self.client.post(
                self.url + "/robot",
                headers={"x-classroom": "speaking"},
                json={"version": self.lesson["version"], "channel": "face"},
            )
            self.assertEqual(r.status_code, 409)
            self.robot.assert_not_called()
            self.turn("pause")
            self.assertFalse(current())
            return response

        self.mic.side_effect = capture
        self.request()
        self.assertEqual(self.lesson["status"], "paused")
        self.assertFalse(self.lesson["rounds"])
        self.turn("resume")
        self.assertEqual(self.mic.call_count, 1)

    def test_cookie_revocation_stops_an_active_turn(self):
        self.start()

        def logout(current):
            response = self.empty(current)
            self.client.post(URL + "/logout")
            self.assertFalse(current())
            return response

        self.mic.side_effect = logout
        self.request()
        self.request(401)
        self.mic.assert_called_once()
