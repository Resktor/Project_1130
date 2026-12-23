from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app import social

class Opening(TestCase):
    def setUp(self):
        self.client = TestClient(app, headers={"X-Classroom":"social"})
        self.enterContext(patch.dict("os.environ", {"WUKONG_PAUSE_MOTION":"0"}))
        self.enterContext(patch("app.usb_robot.selected", return_value=None))
        self.enterContext(patch("app.social.exchange", side_effect=self.device))
        self.addCleanup(setattr,social,"pending_stand",None)
        self.pose="SQUATDOWN"
        self.moved=[]
        self.stands=True
        self.waist=120

    def device(self,path,body):
        if path=="/play-audio":
            self.assertEqual(body[:4],b"RIFF")
            self.moved.append("speaker")
            return {"ok":True,"result":"completed"}
        if path=="/classroom-pose":
            return {"posture":self.pose,"angles":{str(i):self.waist if i==14 else 120 for i in range(1,15)}}
        if path=="/status":return {"ok":True,"actionPlaying":False}
        if path=="/health":return {"ok":True,"service":"wukong-agent"}
        if path=="/capabilities":return {"expressions":[{"id":"emo_007"}]}
        if path=="/operator-stand" or body.get("action")=="operator_stand":
            self.moved.append("stand")
            if self.stands:self.pose="STAND"
        else:self.moved.append(body.get("gesture") or body["expressionId"])
        return {"ok":True,"result":"completed","poseVerified":True,"gesture":body.get("gesture")}

    def send(self,choice=None,token=""):
        return self.client.post("/api/social/robot/teach-start?volume=0",headers={} if not choice else
                                {"X-Opening-Choice":choice,"X-Opening-Token":token})

    def test_wifi_once(self):
        token=self.send().json()["openingToken"]
        self.assertEqual(self.moved,[])
        self.assertEqual(self.send("stand",token).json()["finished"],["arm_hello","smile","muted"])
        self.assertEqual(self.send("stand",token).status_code,409)
        self.assertEqual(self.moved,["stand","hello","emo_007"])

    def test_skip(self):
        token=self.send().json()["openingToken"]
        self.assertEqual(self.send("skip",token).json()["finished"],["smile","muted"])
        self.assertEqual(self.moved,["emo_007"])

    def test_failed_pose(self):
        self.stands=False
        token=self.send().json()["openingToken"]
        self.assertEqual(self.send("stand",token).json()["state"],"stand_failed")
        self.assertEqual(self.moved,["stand"])

    def bluetooth_opening(self):
        token=self.send().json()["openingToken"]
        with patch.object(social.audio_output,"output",return_value={"uid":"buds"}), patch.object(social.audio_output,"bluetooth") as play:
            result=self.client.post("/api/social/robot/teach-start?volume=54&output=bluetooth",
                headers={"X-Opening-Choice":"stand","X-Opening-Token":token}).json()
            play.assert_called_once()
            self.assertEqual(play.call_args.args[1:],(54,"buds"))
            self.assertEqual(self.send("stand",token).status_code,409)
            return result

    def test_standing_with_waist_offset(self):
        self.waist=131
        result=self.bluetooth_opening()
        self.assertTrue(result["motionPaused"])
        self.assertEqual(result["finished"],["smile","headphones"])
        self.assertEqual(self.moved,["stand","emo_007"])

    def test_still_squatting_uses_headphones_only(self):
        self.stands=False
        result=self.bluetooth_opening()
        self.assertEqual(result["state"],"stand_failed")
        self.assertEqual(result["finished"],["headphones"])
        self.assertEqual(self.moved,["stand"])

    def test_offset_with_robot_audio(self):
        self.waist=131
        token=self.send().json()["openingToken"]
        result=self.client.post("/api/social/robot/teach-start?output=robot",
            headers={"X-Opening-Choice":"stand","X-Opening-Token":token}).json()
        self.assertEqual(result["finished"],["smile","start"])
        self.assertEqual(self.moved,["stand","emo_007","speaker"])

    def test_offset_without_bluetooth_never_switches_to_speaker(self):
        self.waist=131
        token=self.send().json()["openingToken"]
        with patch.object(social.audio_output,"output",return_value=None):
            result=self.client.post("/api/social/robot/teach-start?output=bluetooth",
                headers={"X-Opening-Choice":"stand","X-Opening-Token":token}).json()
        self.assertEqual(result["finished"],["smile","unavailable"])
        self.assertEqual(self.moved,["stand","emo_007"])

    def test_manual_wave_checks_pose_again_without_standing(self):
        self.pose="STAND"
        path="/api/social/robot/"
        self.assertFalse(self.client.post(path+"connect").json()["motionPaused"])
        self.waist=107
        result=self.client.post(path+"arm_hello").json()
        self.assertEqual(result["finished"],[])
        self.assertIn("107°",result["poseIssue"])
        self.pose="SQUATDOWN"
        self.assertTrue(self.client.post(path+"arm_hello").json()["motionPaused"])
        self.assertEqual(self.moved,[])
        self.pose="STAND"
        self.waist=120
        self.assertEqual(self.client.post(path+"arm_hello").json()["finished"],["arm_hello"])
        self.assertEqual(self.moved,["hello"])

    def test_usb(self):
        with patch("app.usb_robot.selected", return_value=123),patch("app.usb_robot.exchange",side_effect=lambda port,path,body:self.device(path,body)):
            token=self.send().json()["openingToken"]
            self.send("stand",token)
            self.assertEqual(self.moved,["stand","hello","emo_007"])

    def test_stood_up_while_choosing(self):
        token=self.send().json()["openingToken"]
        self.pose="STAND"
        self.send("stand",token)
        self.assertEqual(self.moved,["hello","emo_007"])

    def test_no_confirm(self):
        self.assertEqual(self.send("stand","fake").status_code,409)
        self.assertEqual(self.moved,[])
