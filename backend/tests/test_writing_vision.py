import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app,headers={"Origin":"http://127.0.0.1:5173","X-Classroom":"social"})
        self.path="/api/social/vision/"
        self.obs=dict(signal="look_away",step=4,yaw=41,tilt=3,seconds=12,idle=15,
                      llmOverride=dict(apiKey="test-private"))

    @patch("app.usb_robot.camera_frame",return_value=b"jpeg")
    def test_frame(self, read):
        self.assertEqual(self.client.post(self.path+"frame",headers={"Origin":"https://example.org"}).status_code,403)
        read.assert_not_called()
        r=self.client.post(self.path+"frame")
        self.assertEqual(r.content,b"jpeg")
        self.assertEqual(r.headers["cache-control"],"no-store")
        read.side_effect=ConnectionError()
        self.assertEqual(self.client.post(self.path+"frame").status_code,503)

    @patch("app.llm_service.call_chat_completion")
    def test_gate_and_privacy(self,chat):
        def decide(**update):
            return self.client.post(self.path+"judge",json={**self.obs,**update})
        for data in (dict(seconds=7),dict(idle=1),dict(signal="posture_tilt",seconds=5)):
            self.assertEqual(decide(**data).json()["decision"],"wait")
        self.assertEqual(decide(signal="posture_close",seconds=8).status_code,422)
        chat.assert_not_called()
        for result in ("wait","remind"):
            chat.return_value=('{"decision":"'+result+'"}',10,"test")
            self.assertEqual(decide(photo="must-not-send").json()["decision"],result)
            messages=str(chat.await_args.args[0])
            self.assertNotIn("must-not-send",messages)
            self.assertNotIn("test-private",messages)
        chat.return_value=('{"decision":"play_action"}',10,"test")
        self.assertEqual(decide().status_code,502)

    @patch("app.llm_service.call_chat_completion")
    def test_learning_gates(self, chat):
        chat.return_value=('{"decision":"offer"}',10,"fixture")
        def decide(step,reason,idle,signal="unknown"):
            return self.client.post("/api/social/support",json={
                "step":step, "signal":signal, "seconds":0, "idle":idle,
                "learning":{"reason":reason,"idle":idle,"draft":"example","photo":"never-send"},
                "llmOverride":{"apiKey":"fixture-secret"},
            }).json()["decision"]
        for reason,step,delay in [("idle",0,20),("idle",11,20),("duplicate",1,6),("erased",0,6),("erased",7,6),("erased",11,6),("blank",8,20),("retry",1,15),("unanswered",3,20)]:
            self.assertEqual(decide(step,reason,delay-1),"wait")
            self.assertEqual(decide(step,reason,delay),"offer")
        self.assertEqual(chat.await_count,9)
        self.assertEqual(decide(7,"blank",46),"wait")
        self.assertEqual(decide(4,"retry",16),"wait")
        self.assertEqual(chat.await_count,9)
        messages=str(chat.await_args.args[0])
        self.assertNotIn("never-send",messages)
        self.assertNotIn("fixture-secret",messages)
        chat.return_value=('{"decision":"wait"}',10,"fixture")
        self.client.post(self.path+"judge", json={**self.obs, "learning":{"draft":"must-not-send"}})
        self.assertNotIn("must-not-send",str(chat.await_args.args[0]))
        self.assertNotIn("learning",str(chat.await_args.args[0]))
        chat.return_value=('{"decision":"offer"}',10,"fixture")
        self.assertEqual(self.client.post(self.path+"judge",json=self.obs).status_code,502)

    @patch("app.llm_service.call_chat_completion")
    def test_camera_before_help(self, chat):
        def decide(*replies, **changes):
            chat.reset_mock()
            chat.side_effect = [('{"decision":"'+s+'"}',10,"fixture") for s in replies]
            response = self.client.post(self.path+"judge",json={
                **self.obs,"step":7,"signal":"neutral","yaw":0,"seconds":4,"idle":26,
                "context":{"reason":"erased","idle":26,"draft":"private"},**changes})
            self.assertEqual(response.status_code,200)
            self.assertEqual(chat.await_count,len(replies))
            if replies:
                self.assertNotIn("private",str(chat.await_args_list[0].args[0]))
            return response.json()["decision"]
        self.assertEqual(decide("check","offer"),"offer")
        self.assertIn("private",str(chat.await_args_list[1].args[0]))
        self.assertEqual(decide("check","wait"),"wait")
        self.assertEqual(decide("wait"),"wait")
        self.assertEqual(decide("check",context={"reason":"draft","idle":22,"review":"resume"}),"wait")
        self.assertEqual(decide(signal="away",seconds=9),"wait")
        self.assertEqual(decide("remind",signal="away",seconds=9,tracked=True),"remind")
        self.assertEqual(decide("check",signal="look_away",yaw=39,seconds=9),"wait")
        self.assertEqual(decide(signal="unknown"),"wait")

class NaturalViewTests(unittest.TestCase):
    @patch("app.llm_service.call_chat_completion")
    def test_weak_evidence_no_interruption(self, chat):
        client = TestClient(app,headers={"Origin":"http://127.0.0.1:5173","X-Classroom":"social"})
        for mode in ("shoulders","inclined"):
            for decision in ("remind","check","uncertain"):
                chat.return_value = ('{"decision":"'+decision+'"}',2,"fixture")
                response = client.post("/api/social/vision/judge",json={
                    "signal":"neutral","seconds":4,"idle":25,"step":0,"evidenceMode":mode,
                    "context":{"reason":"idle","idle":25},"llmOverride":{"apiKey":"test"}})
                self.assertEqual(response.json()["decision"],"wait")
        self.assertEqual(chat.await_count,6)

    def test_current_model(self):
        from app.llm_service import resolve_llm_config
        from app.schemas import LlmOverride
        with patch.dict("os.environ",DEEPSEEK_BASE_URL="https://api.deepseek.com/v1",DEEPSEEK_MODEL="deepseek-chat"):
            self.assertEqual(resolve_llm_config()[2],"deepseek-flash")
            self.assertEqual(resolve_llm_config(LlmOverride(apiKey="test",model="deepseek-v4-pro"))[2],"deepseek-v4-pro")
            custom=LlmOverride(apiKey="test",apiBaseUrl="https://example.org/v1",model="deepseek-chat")
            self.assertEqual(resolve_llm_config(custom)[2],"deepseek-chat")

    @patch("app.llm_service.call_chat_completion")
    def test_raised_hands(self, chat):
        client = TestClient(app,headers={"Origin":"http://127.0.0.1:5173","X-Classroom":"social"})
        payload = dict(signal="hands_up",step=0,idle=29,seconds=3,bothHandFrames=7,
                       shoulderFrames=7,raisedFrames=7,frames=9,llmOverride={"apiKey":"test"},
                       context={"reason":"idle","idle":29,"draft":"private"})
        def decide(**changes):
            return client.post("/api/social/vision/judge",json={**payload,**changes}).json()["decision"]
        for changes in (dict(raisedFrames=4),dict(seconds=2),dict(shoulderFrames=1),dict(bothHandFrames=0)):
            self.assertEqual(decide(**changes),"wait")
        chat.assert_not_called()
        for result in ("offer","wait","remind"):
            chat.return_value=('{"decision":"'+result+'"}',1,"fixture")
            self.assertEqual(decide(), "offer")
            self.assertNotIn("private",str(chat.await_args.args[0]))
        self.assertEqual(chat.await_count,3)

class DirectImageTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app,headers={"Origin":"http://127.0.0.1:5173","X-Classroom":"social"})
        self.url="/api/social/vision/snapshots"
        self.headers={"X-Vision-Mode":"deepseek-images"}
        self.body=dict(step=0,idle=29,images=["/9j/2Q=="]*3,
                       llmOverride=dict(apiBaseUrl="https://api.deepseek.com/v1",model="deepseek-flash",apiKey="mock"),
                       context=dict(reason="idle",idle=29,draft="private-draft"))

    @patch("app.llm_service.call_chat_completion")
    def test_consent_and_destination(self,chat):
        self.assertEqual(self.client.post(self.url,json=self.body).status_code,403)
        self.assertEqual(self.client.post(self.url,headers=self.headers,json={**self.body,"images":["xyz"]*3}).status_code,400)
        self.body["llmOverride"]["apiBaseUrl"]="https://example.org"
        self.assertEqual(self.client.post(self.url,json=self.body,headers=self.headers).status_code,409)
        chat.assert_not_called()

    @patch("app.llm_service.call_chat_completion")
    def test_image_request(self,chat):
        chat.return_value=('{"scene":"desk","hands":["partial","raised","raised"],"decision":"offer"}',1,"deepseek-flash")
        r=self.client.post(self.url,headers=self.headers,json=self.body)
        self.assertEqual(r.json()["decision"],"offer")
        messages=chat.await_args.args[0]
        self.assertNotIn("private-draft",str(messages))
        self.assertEqual([v["type"] for v in messages[1]["content"]],["text"]+["image_url"]*3)
        self.assertNotIn("base64",r.text)
        chat.side_effect=[('{"scene":"desk","hands":["visible","visible","unknown"],"decision":"check"}',1,"deepseek-flash"),
                          ('{"decision":"wait"}',1,"deepseek-flash")]
        r=self.client.post(self.url,headers=self.headers,json=self.body)
        self.assertEqual(r.json()["decision"],"wait")
        self.assertIn("private-draft",str(chat.await_args.args[0]))
        self.assertNotIn("image_url",str(chat.await_args.args[0]))

    @patch("app.llm_service.call_chat_completion")
    def test_image_hand_evidence_overrides_generic_wait(self,chat):
        import json
        for hands, scene, decision in [
            (["visible","raised","raised"],"desk","offer"),
            (["raised","raised","raised"],"obscured","offer"),
            (["raised","partial","raised"],"desk","offer"),
            (["raised","raised","visible"],"desk","wait"),
            (["partial","visible","visible"],"turned","offer"),
            (["partial","clasped","clasped"],"desk","offer"),
            (["visible","clasped","clasped"],"paper","wait"),
            (["unknown","unknown","unknown"],"unclear","uncertain"),
            (["visible","raised","raised"],"multiple","wait"),
            (["visible","raised","raised"],"empty","wait"),
        ]:
            with self.subTest(hands=hands,scene=scene):
                chat.return_value=(json.dumps(dict(hands=hands,scene=scene,decision="wait")),1,"deepseek-flash")
                r=self.client.post(self.url,headers=self.headers,json=self.body)
                self.assertEqual(r.json()["decision"],decision)

    @patch("app.llm_service.call_chat_completion")
    def test_screenshot_pause_threshold(self,chat):
        chat.return_value=('{"hands":["partial","visible","visible"],"scene":"turned","decision":"wait"}',1,"deepseek-flash")
        for seconds in (19,20):
            self.body["context"]={"reason":"idle","idle":seconds,"draft":""}
            data=self.client.post(self.url,headers=self.headers,json=self.body).json()
            self.assertEqual(data["decision"],"offer" if seconds==20 else "wait")
            self.assertEqual(data["reason"],"turned" if seconds==20 else "inactive")
        self.assertEqual(chat.await_count,2)

    @patch("app.llm_service.call_chat_completion")
    def test_three_labels_required_without_resending_photos(self,chat):
        for raw,status in [('```json\n{"hands":[" Raised ","RAISED","raised"],"scene":" Desk "}\n```',200),
                           ('{"hands":["raised","raised"],"scene":"desk"}',502),
                           ('{"hands":["unknown","raised","yes"],"scene":"desk"}',502)]:
            chat.reset_mock()
            chat.return_value=(raw,1,"deepseek-flash")
            r=self.client.post(self.url,headers=self.headers,json=self.body)
            self.assertEqual(r.status_code,status)
            self.assertEqual(chat.await_count,1)
            if status == 200:
                self.assertEqual(r.json()["reason"],"raised")

    @patch("app.llm_service.call_chat_completion")
    def test_preserve_image_result_when_text_assessment_fails(self,chat):
        chat.side_effect=[('{"scene":"desk","hands":["visible","partial","visible"]}',1,"deepseek-flash"),
                          ('{}',1,"deepseek-flash")]
        data=self.client.post(self.url,headers=self.headers,json=self.body).json()
        self.assertEqual(data["decision"],"uncertain")
        self.assertEqual(data["reason"],"support_unavailable")
        self.assertEqual(data["scene"],"desk")
        self.assertNotIn("image_url",str(chat.await_args.args[0]))
