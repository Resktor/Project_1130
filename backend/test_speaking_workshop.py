import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from fastapi.testclient import TestClient
from app import db, speaking_robot, speaking_workshop as workshop
from app.main import app


class GuidedLesson(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(db, "DEFAULT_DB_PATH", Path(folder)/"course.db"))
        self.client = self.enterContext(TestClient(app))
        self.student = "solo"
        self.headers = {"Origin":"http://127.0.0.1:5173","X-Classroom":"speaking"}

    def start(self, scenario):
        self.state=self.client.post("/api/speaking/sessions",json=dict(studentId=self.student,scenarioId=scenario,lesson="workshop",agent=None)).json()
        self.path="/api/speaking/sessions/"+self.state["sessionId"]
        self.event(type="ready")

    def event(self, **fields):
        r=self.client.post(self.path+"/input",json=dict(studentId=self.student,version=self.state["sessionVersion"],**fields))
        self.assertEqual(r.status_code,200,r.text[:100])
        self.state=r.json()

    def answer(self,text):
        self.event(type="asr_final",text=text,speechId=uuid4().hex)

    def play(self,fail=False):
        d=self.state["currentDirective"]
        self.assertEqual(d["status"],"generated")
        result={"error":"offline"} if fail else {"voice":"completed","face":"completed","motion":"disabled"}
        with patch.object(speaking_robot,"perform",return_value=result):
            r=self.client.post(self.path+"/robot",headers=self.headers,json=dict(studentId=self.student,
                    version=self.state["sessionVersion"],directiveId=d["directiveId"]))
            self.assertEqual(r.status_code,200,r.text[:100])
            self.state=r.json()

    def test_both_preferences_and_final_receipt(self):
        for sc in "AB":
            self.start(sc)
            motions=set()
            for i,c in enumerate(workshop.cards(sc)):
                self.assertEqual(self.state["workshop"]["index"],i)
                motions.add(self.state["currentDirective"]["gesture"])
                self.play()
                if route:=workshop.target(self.state,c.key):
                    self.event(type="point",pointing=route)
                self.answer(c.example)
            self.assertFalse(self.state["completed"])
            self.assertEqual(self.state["currentDirective"]["gesture"],"nod")
            self.play(fail=True)
            self.assertFalse(self.state["completed"])
            self.event(type="receipt",status="retry",directiveId=self.state["currentDirective"]["directiveId"])
            self.play()
            self.assertTrue(self.state["completed"])
            self.assertEqual(self.state["confirmedRoute"],"H" if sc=="A" else "R")
            self.assertEqual(self.state["rounds"],20)
            self.assertTrue(all(v["performance"]=="independent" for v in self.state["learningEvidence"].values()))
            self.assertIn("left_invite",motions)

    def test_slow_help_and_repair_are_not_successes(self):
        self.start("B")
        for text in ("Could you speak more slowly?","Can you help me?","I like fruit."):
            self.play()
            self.answer(text)
            self.assertEqual(len(self.state["workshop"]["answers"]),0)
            self.assertEqual(self.state["currentDirective"]["gesture"],"rest")
        self.play()
        self.answer("Hey, where are you headed?")
        self.assertTrue(self.state["workshop"]["answers"][0]["assisted"])
        self.assertEqual(self.state["workshop"]["index"],1)

    def test_conflicting_answers(self):
        self.start("B")
        for key,wrong in (("choice","Market Ramp is faster."),("repair","Go left to Glass Hall."),
                          ("time","Glass Hall is twenty seconds faster than Market Ramp."),
                          ("impact","It costs forty seconds more."),("verify","No, that's wrong."),
                          ("point","Market Ramp is the middle path."),("detour","Take Market Ramp.")):
            self.assertFalse(workshop.matches(self.state,key,wrong),key)

    def go_to(self, key):
        self.start("A")
        for card in workshop.cards("A"):
            self.play()
            if key == card.key:
                return
            if point := workshop.target(self.state,card.key):
                self.event(type="point",pointing=point)
            self.answer(card.example)
        self.fail(key)

    def test_only_fill_missing_number_for_established_direction(self):
        self.go_to("time")
        self.answer("Ten seconds.")
        self.assertEqual(self.state["workshop"]["key"],"time")
        self.play()
        self.answer("Market Ramp is faster than Glass Hall.")
        self.play()
        self.answer("Ten seconds.")
        self.assertEqual(self.state["workshop"]["key"],"time")
        self.play()
        self.answer("Glass Hall is twenty seconds faster than Market Ramp.")
        self.assertEqual(self.state["currentDirective"]["feedback"]["kind"],"number")
        self.play()
        self.answer("10 meters")
        self.assertEqual(self.state["workshop"]["key"],"time")
        self.play()
        self.answer("Ten seconds.")
        self.assertEqual(self.state["workshop"]["key"],"distance")
        self.assertTrue(self.state["workshop"]["answers"][-1]["revised"])
        self.assertEqual(self.state["currentDirective"]["feedback"]["kind"],"guided")

    def test_partial_answer_help_and_replay(self):
        self.go_to("distance")
        self.answer("Glass Hall is longer than Market Ramp.")
        self.assertEqual(self.state["currentDirective"]["feedback"]["kind"],"partial")
        self.play()
        self.answer("Forty meters.")
        d=self.state["currentDirective"]
        self.assertEqual(d["feedback"]["kind"],"fixed")
        self.assertEqual(d["utteranceEn"],workshop.FIX_DISTANCE)
        self.assertEqual(self.state["workshop"]["answers"][-1]["note"],d["feedback"]["note"])
        self.play()
        self.answer("Could you say that again?")
        self.assertEqual(self.state["currentDirective"]["utteranceEn"],workshop.FIX_DISTANCE)
        self.assertEqual(self.state["currentDirective"]["gesture"],"rest")
        self.assertEqual(self.state["currentDirective"]["feedback"]["kind"],"repeat")

    def test_tap_is_not_completion_or_motor_command(self):
        self.go_to("detour")
        old=self.state["currentDirective"]["directiveId"]
        self.event(type="point",pointing="R")
        self.assertIn("维修",self.state["workshop"]["mapNote"]["note"])
        self.event(type="point",pointing="T")
        self.assertIn("台阶",self.state["workshop"]["mapNote"]["note"])
        self.event(type="point",pointing="H")
        self.assertTrue(self.state["workshop"]["mapNote"]["match"])
        self.assertEqual(self.state["currentDirective"]["directiveId"],old)
        self.assertEqual(len(self.state["workshop"]["answers"]),16)
        self.answer("Glass Hall is open.")
        self.assertIsNone(self.state["workshop"]["mapNote"])

    def test_retry_preserves_feedback_without_repeating_motion(self):
        self.go_to("time")
        self.answer("Glass Hall is twenty seconds faster than Market Ramp.")
        d=self.state["currentDirective"]
        self.assertEqual(d["gesture"],"tilt")
        self.play(fail=True)
        self.event(type="receipt",status="retry",directiveId=d["directiveId"])
        retry=self.state["currentDirective"]
        self.assertEqual(retry["feedback"],d["feedback"])
        self.assertEqual(retry["expression"],d["expression"])
        self.assertEqual(retry["gesture"],"rest")
