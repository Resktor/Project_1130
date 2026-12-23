"""Model contract tests. No network or real hardware."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from app import db, speaking_agent as agent, speaking_workshop as lesson
from app.main import app


class AgentContract(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(db,"DEFAULT_DB_PATH",Path(tmp)/"agent.db"))
        self.enterContext(patch.dict(os.environ,DEEPSEEK_API_KEY="test-credential",WUKONG_SPEAKING_KEYCHAIN="0"))
        self.client=self.enterContext(TestClient(app))
        self.model=self.enterContext(patch.object(agent.llm,"call_chat_completion"))
        self.headers={"Origin":"http://127.0.0.1:5173","X-Classroom":"speaking"}
        self.student="private-learner-id"
        self.s=self.client.post('/api/speaking/sessions',json=dict(studentId=self.student,lesson="workshop",scenarioId="A")).json()
        self.path='/api/speaking/sessions/'+self.s["sessionId"]
        self.event(type="ready")
        self.play()

    def event(self,status_code=200,headers=None,**event):
        res=self.client.post(self.path+"/input",headers=self.headers if headers is None else headers,
                json=dict(studentId=self.student,version=self.s["sessionVersion"],**event))
        self.assertEqual(res.status_code,status_code,res.text[:90])
        self.assertNotIn("test-credential",res.text)
        if status_code==200:
            self.s=res.json()

    def play(self):
        for status in ("sent","running","completed"):
            self.event(type="receipt",directiveId=self.s["currentDirective"]["directiveId"],status=status)

    def say(self,text,**kw):
        self.event(type="asr_final",speechId=uuid4().hex,text=text,**kw)

    def plan(self,action="advance",**kwargs):
        data=dict(action=action,feedback="你说清楚了目的地。",memory="练习礼貌问句",face="curious",gesture="nod")
        data.update(kwargs)
        self.model.return_value=(json.dumps(data),521,"deepseek-flash")

    def test_semantic_branch_question_and_extension(self):
        text="Hi there! What's your final stop?"
        self.assertFalse(lesson.matches(self.s,"meet",text))
        self.plan(gesture="arm_hello")
        self.say(text)
        self.assertEqual(self.s["currentDirective"]["gesture"],"arm_hello")
        self.assertEqual(self.s["workshop"]["key"],"access")
        self.play()
        self.plan("answer",reply="A suitcase is a bag for travel. Can you ask about the stairs?",gesture="both_cheer")
        self.say("What's a suitcase?")
        self.assertEqual(self.s["currentDirective"]["gesture"],"rest")
        self.assertEqual(self.s["workshop"]["key"],"access")
        self.assertEqual(len(self.s["workshop"]["answers"]),1)
        self.play()
        self.plan("extend",task="polite",gesture="left_invite")
        self.say("Would the steps be a problem with that bag?")
        self.assertEqual(self.s["workshop"]["bonus"],"polite")
        self.assertEqual(self.s["currentDirective"]["gesture"],"left_invite")
        data=self.model.call_args.args[0][-1]["content"]
        self.assertNotIn(self.student,data)
        self.assertNotIn(self.s["sessionId"],data)
        self.assertIn("练习礼貌问句",data)
        self.assertIn("What's a suitcase?",data)
        self.play()
        self.plan()
        self.say("No rush, I can take your suitcase.")
        self.assertNotIn("bonus",self.s["workshop"])
        self.assertEqual(self.s["workshop"]["key"],"priority")
        self.assertEqual(len(self.s["workshop"]["answers"]),2)
        self.assertEqual(self.s["workshop"]["practice"][0]["task"],"polite")

    def test_model_cannot_skip_a_map_tap_or_wrong_number(self):
        self.plan()
        for card in lesson.cards("A"):
            if card.key=="point":
                self.event(type="point",pointing="T")
                self.say(card.example)
                self.assertEqual(self.s["currentDirective"]["agent"]["action"],"map")
                self.play()
            if card.key=="time":
                self.say("Glass Hall is twenty seconds faster.")
                self.assertEqual(self.s["currentDirective"]["agent"]["action"],"number")
                self.play()
            if route:=lesson.target(self.s,card.key):
                self.event(type="point",pointing=route)
            # A stale model response cannot re-enable the quarantined gesture.
            if card.key in ("verify", "repair"):
                self.plan(gesture="both_cheer")
            else:
                self.plan()
            self.say(card.example)
            d = self.s["currentDirective"]
            self.assertNotEqual(d["gesture"], "both_cheer")
            if card.key in ("point","time"):
                self.assertEqual(d["gesture"],"left_invite" if card.key=="point" else "arm_invite")
            if card.key == "verify":
                self.assertEqual((d["gesture"],d["expression"]), ("nod","heart"))
            self.assertEqual(self.s["engine"],"model")
            self.assertFalse(self.s["completed"])
            self.play()
        self.assertTrue(self.s["completed"])
        self.assertEqual(len(self.s["workshop"]["answers"]),20)
        self.assertEqual(self.model.await_count,22)
        review = self.s["reflection"]
        self.assertEqual(review["weaknesses"], ["point", "time"])
        self.assertEqual(review["nextSessionPlan"]["focusKey"], "point")
        self.assertEqual([x["originalEn"] for x in review["optimizations"]], ["Glass Hall is twenty seconds faster."])
        self.s = self.client.post("/api/speaking/sessions", json=dict(
            lesson="followup", studentId=self.student, previousSessionId=self.s["sessionId"])).json()
        self.path = "/api/speaking/sessions/" + self.s["sessionId"]
        self.assertEqual(self.s["workshop"]["agent"], "deepseek")
        self.event(type="ready")
        self.play()
        for card in lesson.cards("B")[4:8]:
            if card.key == "point":
                self.event(type="point", pointing="R")
            self.plan("extend", task="rain")
            self.say(card.example)
            self.play()
        self.assertEqual(self.s["workshop"]["extensions"], [])
        self.assertIn("首次独立完成", self.s["reflection"]["verificationZh"])
        self.assertEqual(self.model.await_count, 26)

    def test_recommendation_does_not_require_repeating_the_comparison(self):
        self.plan()
        for card in lesson.cards("A")[:10]:
            if route := lesson.target(self.s,card.key):
                self.event(type="point", pointing=route)
            self.say(card.example)
            self.play()
        self.assertEqual(self.s["workshop"]["key"], "choice")
        self.plan("probe",reply="Which route is shorter?")
        self.say("I would take the ramp.")
        self.assertEqual(self.s["workshop"]["key"], "choice")
        self.play()
        self.say("I'd take Market Ramp because you want to walk less.")
        self.assertEqual(self.s["workshop"]["key"], "repair")
        self.assertEqual(self.s["currentDirective"]["agent"]["action"], "advance")

    def test_provider_retry_advances_exactly_once(self):
        self.plan()
        self.model.side_effect = [httpx.ConnectError("offline"), self.model.return_value]
        self.say("Where would you like to go?")
        self.assertEqual(self.model.await_count, 2)
        self.assertEqual(len(self.s["workshop"]["answers"]), 1)
        self.assertEqual(self.s["workshop"]["key"], "access")

    def test_demo_examples_are_assisted(self):
        self.s=self.client.post('/api/speaking/sessions',json=dict(studentId=self.student,
            lesson="workshop",scenarioId="B",demo=True)).json()
        self.path='/api/speaking/sessions/'+self.s["sessionId"]
        self.event(type="ready")
        self.play()
        self.plan()
        self.say(self.s["workshop"]["example"])
        self.assertTrue(self.s["workshop"]["answers"][0]["assisted"])

    def test_invalid_model_no_match_or_device_fallback(self):
        self.plan(gesture="stand_up")
        self.say(lesson.cards("A")[0].example,status_code=503)
        self.plan("probe",reply="[[rate 800]]")
        self.say("wait",status_code=503)
        saved=self.client.get(self.path,params={"studentId":self.student}).json()
        self.assertEqual(saved,self.s)
        self.plan("probe",reply="Could you ask where I'm headed?",gesture="tilt")
        self.say("wait")
        self.assertEqual(self.s["currentDirective"]["gesture"],"tilt")
        self.play()
        self.say("repeat")
        self.assertEqual(self.model.await_count,3)
        self.assertEqual(self.s["currentDirective"]["gesture"],"rest")
        self.assertEqual(self.s["currentDirective"]["utteranceEn"],"Could you ask where I'm headed?")

    def test_remote_origin_and_override_rejected_no_cloud_request(self):
        self.say("Hi",headers={},status_code=403)
        self.say("Hi",llmOverride={"apiBaseUrl":"https://example.org"},status_code=400)
        self.model.assert_not_called()

    def test_only_known_json_marker_is_ignored(self):
        self.plan(type="json_object", command="stand")
        self.say("Hi there! What's your final stop?",status_code=503)
        self.plan(type="json_object")
        self.say("Hi there! What's your final stop?")
        self.assertEqual(self.s["workshop"]["key"],"access")

    def test_unauthorized_recover_without_double_grading(self):
        self.model.side_effect=httpx.HTTPStatusError("private",request=httpx.Request("POST",agent.BASE),
                response=httpx.Response(401))
        self.say("Welcome! Where would you like to go?",status_code=401)
        self.model.side_effect=None
        self.plan()
        self.say("Welcome! Where would you like to go?")
        self.assertEqual(self.s["rounds"],1)
        self.assertEqual(self.s["workshop"]["key"],"access")

    def test_tutor_speaks_its_answer_without_clip_substitution(self):
        line = "Bulky means big and awkward to carry. Think of this heavy suitcase!"
        self.plan("answer",reply=line)
        self.say("What does bulky mean when we talk about a suitcase?")
        self.assertNotIn("clips",json.loads(self.model.call_args.args[0][-1]["content"]))
        self.assertEqual(self.s["currentDirective"]["utteranceEn"],line)
        self.assertEqual(self.s["workshop"]["key"],"meet")
        self.play()
        self.say("Slow down")
        self.assertEqual(self.s["currentDirective"]["utteranceEn"],line)
        self.assertEqual(self.s["currentDirective"]["speechRate"],.78)

    def test_model_cannot_replace_answer_with_clip(self):
        self.plan("answer",clip="suitcase")
        self.say("What does bulky mean?",status_code=503)

    def test_no_learner_quotes_online_or_on_repeat(self):
        state = dict(dialogue=[dict(role="student",text="I live at West Gate.")])
        self.assertTrue(agent.can_voice_reply(state,"A gate is an entrance."))
        for line in ("You said I live at West Gate.", "Here is 12345678.", "Try user@example.org."):
            self.assertFalse(agent.can_voice_reply(state,line))
        self.plan("answer",reply="You said I live at West Gate.")
        self.say("I live at West Gate.")
        self.assertNotIn("West Gate", self.s["currentDirective"]["utteranceEn"])
        self.play()
        self.say("Slow down")
        self.assertNotIn("West Gate", self.s["currentDirective"]["utteranceEn"])

    def test_synthesis_failed_then_retry_same_reply_without_motion(self):
        self.plan("answer",reply="A gate is an entrance.")
        self.say("What does gate mean?")
        def dispatch():
            d = self.s["currentDirective"]
            res = self.client.post(self.path+"/robot",headers=self.headers,json=dict(studentId=self.student,
                version=self.s["sessionVersion"],directiveId=d["directiveId"],motionConfirmed=True))
            self.assertEqual(res.status_code,200)
            self.s=res.json()
        with patch("app.speaking_robot.online_ava",side_effect=ValueError) as synth:
            dispatch()
            synth.assert_called_once_with("A gate is an entrance.",.86)
        failed=self.s["currentDirective"]
        self.assertEqual(failed["status"],"failed")
        self.event(type="receipt",directiveId=failed["directiveId"],status="retry")
        with patch("app.speaking_robot.perform",return_value={"voice":"completed"}) as perform:
            dispatch()
            retry=perform.call_args.args[0]
            self.assertEqual(retry["utteranceEn"],failed["utteranceEn"])
            self.assertFalse(retry["motionConfirmed"])
        self.assertEqual(self.s["floorOwner"],"student")
        self.model.assert_called_once()

    def test_offer_decline_and_thinking_time_preserve_task(self):
        w=self.s["workshop"]
        self.event(type="offer_help",trigger="map")
        self.assertEqual(w,self.s["workshop"])
        self.event(type="offer_help",trigger="idle",headers={},status_code=403)
        self.event(type="offer_help",trigger="idle")
        self.assertEqual(self.s["currentDirective"]["gesture"],"rest")
        self.event(type="accept_help",status_code=409)
        self.play()
        self.event(type="dismiss_help")
        self.assertNotIn("offer",self.s["workshop"])
        version=self.s["sessionVersion"]
        self.event(type="offer_help",trigger="edits")
        self.assertEqual(version,self.s["sessionVersion"])
        self.assertEqual(w["line"],self.s["workshop"]["line"])
        self.assertEqual(self.s["rounds"],0)
        self.assertEqual(self.s["scaffoldExposure"],0)
        self.model.assert_not_called()

    def test_proactive_help_never_grades_or_advances(self):
        self.event(type="offer_help",trigger="hands")
        self.play()
        self.plan("advance")
        self.event(type="accept_help",status_code=503)
        self.assertIn("offer",self.s["workshop"])
        self.plan("coach",reply="Try starting with Welcome! Then ask where I'm going.")
        self.event(type="accept_help")
        self.assertNotIn("offer",self.s["workshop"])
        self.assertEqual(self.s["rounds"],0)
        self.assertEqual(self.s["workshop"]["answers"],[])
        self.assertEqual(self.s["currentDirective"]["gesture"],"rest")
        self.assertEqual(self.s["workshop"]["attempts"],0)
        self.play()
        self.plan()
        self.say("Hi! Where are you going?")
        self.assertTrue(self.s["workshop"]["answers"][0]["assisted"])
        self.assertEqual(self.s["scaffoldUsage"],1)

    def test_repeated_attempts_and_no_unsent_draft_in_offer(self):
        self.event(type="offer_help",trigger="edits",text="private draft",status_code=422)
        self.event(type="offer_help",trigger="retry")
        self.assertNotIn("offer",self.s["workshop"])
        for line in ["Hello there!", "Good morning!"]:
            self.plan("probe",reply="Can you ask me a question about my destination?")
            self.say(line)
            self.play()
        self.event(type="offer_help",trigger="retry")
        self.assertEqual(self.s["workshop"]["offer"]["trigger"],"retry")
        self.assertEqual(self.s["rounds"],2)
        self.assertEqual(self.model.await_count,2)
