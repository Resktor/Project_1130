"""Public sensor -> course policy -> versioned state, with no physical I/O."""

import json
import os
import secrets
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import db, llm_service, speaking_api
from app.main import app
from app.speaking_dialogue import UNIT


class RuntimeIntegration(unittest.TestCase):
    student = "runtime-test"
    headers = {"Origin": "http://127.0.0.1:5173", "X-Classroom": "speaking"}

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(db, "DEFAULT_DB_PATH", Path(folder) / "runtime.db"))
        self.enterContext(patch.object(llm_service, "is_server_llm_configured", return_value=False))
        self.model = self.enterContext(patch.object(llm_service, "call_chat_completion"))
        self.device = self.enterContext(patch("app.speaking_robot.perform"))
        self.token=secrets.token_hex(32)
        self.other=secrets.token_hex(32)
        self.learner=secrets.token_hex(32)
        accounts=[dict(token=self.token,owner="school",role="teacher"),
                  dict(token=self.other,owner="elsewhere",role="teacher"),
                  dict(token=self.learner,owner="school",role="student",student=self.student)]
        self.enterContext(patch.dict(os.environ,WUKONG_ACCOUNTS=json.dumps(accounts),
            WUKONG_LEGACY_OWNERS=json.dumps({self.student:"school","new":"school"})))
        self.client = self.enterContext(TestClient(app))
        self.auth={"Authorization":"Bearer "+self.token}

    def tearDown(self):
        self.model.assert_not_called()
        self.device.assert_not_called()

    def start(self, lesson="quick", play=True):
        self.state = self.client.post("/api/speaking/sessions", json={
            "studentId": self.student, "lesson": lesson, "scenarioId": "A",
        }).json()
        self.path = "/api/speaking/sessions/" + self.state["sessionId"]
        self.send("ready")
        if play:
            self.play()

    def send(self, kind, **fields):
        response = self.client.post(self.path + "/input", headers=self.headers, json={
            "studentId": self.student, "version": self.state["sessionVersion"], "type": kind, **fields,
        })
        self.assertEqual(response.status_code, 200, response.text[:200])
        self.state = response.json()

    def play(self):
        for _ in range(3):
            if self.state["floorOwner"] != "robot":
                return
            for status in ("sent", "running", "completed"):
                self.send("receipt", status=status, directiveId=self.state["currentDirective"]["directiveId"])
        self.fail("unexpected additional playback")

    def sensor(self, kind, confidence=.95, **data):
        response = self.client.post("/api/events", json={
            "studentId": self.student, "sessionId": self.state["sessionId"],
            "type": kind, "source": "audio" if kind.startswith(("speech", "asr")) else "video",
            "t": 1.0, "detected_t": 1.1, "confidence": confidence, "data": data,
        })
        self.assertEqual(response.status_code, 200, response.text[:200])
        self.state = self.client.get(self.path, params={"studentId": self.student}).json()
        return response.json()["mappedSignal"]

    def test_route_and_coordinates_clarify_only_after_yield(self):
        for point in ({"route": "H"}, {"x": .89, "y": .4}):
            with self.subTest(point=point):
                self.start()
                self.assertEqual(self.sensor("map_point", **point), "map_point")
                self.sensor("asr_final", speech_id=1, text="I'd take this one.", speaker="student")
                self.assertEqual(self.state["candidate"], "H")
                self.assertFalse(self.state["currentDirective"]["allowSpeech"])
                self.sensor("asr_final", speech_id=2, text="Go ahead.")
                self.assertIn("Glass Hall", self.state["currentDirective"]["utteranceEn"])

    def test_invalid_points_clear_old_guess(self):
        self.start()
        for point in (dict(route="R", confidence=.74), dict(route="X"), dict(x=1.2, y=.5),
                      dict(x=.7, y=-.01), dict(x=True, y=0), dict(x="0.8", y=.5), dict(x=.9)):
            self.sensor("map_point", route="H")
            self.sensor("map_point", **point)
            self.assertIsNone(self.state["activePointing"])
        self.sensor("asr_final", speech_id=1, text="I'd take this one.")
        self.sensor("asr_final", speech_id=2, text="Go ahead.")
        self.assertIn("Which route", self.state["currentDirective"]["utteranceEn"])

    def test_coordinate_edges_duplicate_and_speaker(self):
        self.start()
        for x, expected in ((0, "T"), (1/3, "R"), (2/3, "H"), (1, "H")):
            self.sensor("map_point", x=x, y=1, confidence=.75)
            self.assertEqual(self.state["activePointing"], expected)
        version = self.state["sessionVersion"]
        self.sensor("map_point", route="H", x=0, y=0)
        self.sensor("map_point", route="R", speaker="robot")
        self.sensor("asr_final", text="I'd take this one.", speech_id=1, speaker="robot")
        self.assertEqual(self.state["sessionVersion"], version)

    def test_hand_raise_offers_once_without_grading_or_calling_model(self):
        self.start("workshop")
        self.assertEqual(self.sensor("behavior_start", behavior="hand_raise"), "hand_raise")
        self.assertEqual(self.state["workshop"]["offer"]["trigger"], "hands")
        self.assertEqual(self.state["currentDirective"]["intent"], "workshop_offer")
        self.assertEqual(self.state["currentDirective"]["gesture"], "rest")
        self.play()
        self.send("dismiss_help")
        version = self.state["sessionVersion"]
        self.sensor("behavior_start", behavior="hands_up")
        self.sensor("asr_final", text="Hello", speech_id=1)
        self.assertEqual(self.state["sessionVersion"], version)
        self.assertEqual(self.state["rounds"], 0)

    def test_hand_raise_respects_speech_playback_quiet_and_confidence(self):
        self.start("workshop", play=False)
        self.sensor("behavior_start", behavior="hands_up")
        self.assertEqual(self.state["currentDirective"]["intent"], "workshop_prompt")
        self.play()
        self.send("quiet_on")
        self.sensor("behavior_start", behavior="hands_up")
        self.assertNotIn("offer", self.state["workshop"])
        self.send("quiet_off")
        self.sensor("speech_start", speech_id=9)
        self.sensor("behavior_start", behavior="hand_raise")
        self.assertNotIn("offer", self.state["workshop"])
        self.sensor("speech_end", speech_id=9)
        self.sensor("behavior_start", behavior="hand_raise", confidence=.5)
        self.sensor("behavior_start", behavior="hand_raise", speaker="robot")
        self.assertNotIn("offer", self.state["workshop"])
        self.assertEqual(self.sensor("behavior_start", behavior="hands_up"), "hand_raise")
        self.assertIn("offer", self.state["workshop"])

    def test_preview_accept_help_and_cooldown_between_tasks(self):
        self.start("preview")
        self.sensor("behavior_start", behavior="hands_up")
        self.play()
        self.send("accept_help")
        self.assertEqual(self.state["scaffoldExposure"], 1)
        self.play()
        self.sensor("asr_final", speech_id=1, text=self.state["workshop"]["example"])
        self.play()
        self.assertEqual(self.state["workshop"]["key"], "distance")
        self.sensor("behavior_start", behavior="hand_raise")
        self.assertNotIn("offer", self.state["workshop"])
        with patch.object(speaking_api, "time") as clock:
            clock.time.return_value = self.state["workshop"]["lastOfferAt"] + 61
            self.sensor("behavior_start", behavior="hand_raise")
        self.assertIn("offer", self.state["workshop"])

    def test_read_only_profile_separates_sources_and_skips_preview(self):
        db.save_student_memory(self.student, {}, {"weakPoints": ["listening"]}, {"listen": {"mastery": .4}})
        db.save_student_memory("unit-3:" + self.student, {}, {"independentWins": ["revision"]}, {})
        with closing(db.get_connection()) as conn, conn:
            for i, (source, student, extra) in enumerate([
                ("real", self.student, {}), ("simulated", self.student, {}), ("real", self.student, {}),
                ("simulated", self.student, {"preview": True}), ("real", "other", {}),
                ("real", self.student, {"completed": False}), ("simulated", self.student, {"reflection": None}),
            ]):
                s = {"source": source, "completed": True, "reflection": {"weaknesses": [str(i)]}, **extra}
                conn.execute("INSERT INTO speaking_sessions VALUES(?,?,?,?,?,?,?)",
                             (str(i), student, UNIT, source, 1, json.dumps(s), str(i) if s["completed"] else None))
        response = self.client.get("/api/runtime/profile/" + self.student,headers=self.auth)
        self.assertEqual(response.headers["cache-control"], "no-store")
        units = response.json()["units"]
        self.assertEqual(units["unit-1"]["source"], "unknown")
        self.assertEqual(units["unit-1"]["weakPoints"], ["listening"])
        self.assertEqual(units["unit-3"]["independentWins"], ["revision"])
        self.assertEqual(units[UNIT]["real"]["reflection"]["weaknesses"], ["2"])
        self.assertEqual(units[UNIT]["simulated"]["reflection"]["weaknesses"], ["1"])

    def test_profile_access_requires_bound_teacher(self):
        url="/api/runtime/profile/"+self.student
        self.assertEqual(self.client.get(url).status_code,401)
        for key,code in ((self.other,404),(self.learner,403)):
            self.assertEqual(self.client.get(url,headers={"Authorization":"Bearer "+key}).status_code,code)
        with patch.dict(os.environ,WUKONG_LEGACY_OWNERS="{}"):
            self.assertEqual(self.client.get(url,headers=self.auth).status_code,404)
        self.assertEqual(self.client.post("/api/v1/sessions",headers=self.auth,
            json={"student":"unbound","use_legacy_profile":True}).status_code,403)

    def test_no_memory_is_initialized_by_profile(self):
        path = "/api/runtime/profile/"
        self.assertEqual(self.client.get(path + "unit-3:student",headers=self.auth).status_code, 422)
        units = self.client.get(path + "new",headers=self.auth).json()["units"]
        self.assertIsNone(units["unit-1"])
        self.assertIsNone(units["unit-3"])
        self.assertEqual(units[UNIT], {"real": None, "simulated": None})
        with closing(db.get_connection()) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM student_memory").fetchone()[0], 0)

    def test_missing_focus_does_not_break_terminal_receipt(self):
        self.start("preview")
        for _ in range(4):
            self.sensor("asr_final", speech_id=self.state["rounds"] + 1, text=self.state["workshop"]["example"])
            if self.state["currentDirective"]["intent"] != "workshop_finish":
                self.play()
        self.state["previousSessionId"] = "spk_old"
        self.state["practicePlan"]["focusKey"] = "retired"
        speaking_api.save(self.state, self.state["sessionVersion"], False)
        self.play()
        self.assertTrue(self.state["completed"])
        self.assertEqual(self.state["reflection"]["verificationZh"], "")
