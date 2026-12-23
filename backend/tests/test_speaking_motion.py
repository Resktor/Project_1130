"""Speaking gestures test against a strict, in-memory bridge. No real I/O."""
import os
import threading
import unittest
from unittest.mock import patch

from app import social, speaking_robot as robot


class SpeakingMotion(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, WUKONG_PAUSE_MOTION="0"))
        self.enterContext(patch.object(robot, "motion_fault", threading.Event()))
        self.enterContext(patch.object(robot.time, "sleep"))
        self.enterContext(patch.object(robot.usb_robot, "selected", return_value=None))
        self.enterContext(patch.object(robot.wifi_robot, "exchange", side_effect=self.exchange))
        self.power = dict(percent=60, charging=False)
        self.pose = dict(ok=True, posture="STAND", busy=False, blocked=False, cachedAngles=False,
                         lessonHeadV1=True, lessonArmsV2=True, armProfile="wide-v3", officialOkV6=True)
        self.moves = []
        self.reads = 0
        self.drift = {}
        self.fault = None

    def exchange(self, path, body=None):
        if path == "/health":
            return dict(ok=True, service="wukong-agent")
        if path == "/status":
            return dict(ok=True, actionPlaying=False)
        if path == "/battery":
            return self.power
        if path == "/capabilities":
            return dict(actions=[dict(id=k, unsafe=False) for k in ("011", "038", "037")])
        if path == "/classroom-pose":
            self.reads += 1
            angles = dict.fromkeys(social.JOINTS, 120)
            angles.update({"1": 150 + self.drift.get(self.reads, 0), "3": 90})
            return dict(self.pose, angles=angles)
        self.assertEqual(path, "/command")
        if body["action"] == "none":
            self.assertEqual(body["expression"], "play_expression")
        else:
            self.moves.append(body.get("actionId") or body.get("gesture"))
            if body.get("gesture") in ("left_invite", "both_cheer"):
                both = body["gesture"] == "both_cheer"
                return dict(ok=True,result="completed",gesture=body["gesture"],poseVerified=True,
                            peaks={} if self.fault else ({"1":115,"3":125} if both else {"3":130}),
                            returned={"1":150,"3":90})
            if self.fault == "timeout":
                raise TimeoutError
        return dict(ok=True, result="completed", gesture=body.get("gesture"), poseVerified=not self.fault,
                    home=150, returned=150, peak={"invite":114,"hello":86}.get(body.get("gesture"),102))

    def perform(self, cue="arm_invite", enabled=True):
        return robot.perform(dict(directiveId="test", gesture=cue, motionConfirmed=enabled,
                                  allowSpeech=False, expression="thinking"))

    def test_four_cues_and_return(self):
        for cue in ("nod", "tilt", "arm_invite", "arm_praise"):
            result = self.perform(cue)
            self.assertEqual(result["motion"], "completed")
            self.assertTrue(result["poseVerified"])
            self.assertEqual(result["bodyMaxDelta"], 0)
            if cue.startswith("arm"):
                self.assertIn("shoulderDegrees", result)
        self.assertEqual(self.moves, ["011", "038", "invite", "praise"])
        self.assertEqual(self.reads, 16)

    def test_greeting(self):
        self.assertEqual(self.perform("arm_hello")["motion"],"completed")
        self.assertEqual(self.moves,["hello"])

    def test_default_and_rest(self):
        self.assertEqual(self.perform(enabled=False)["motion"], "disabled")
        self.assertEqual(self.perform("rest")["motion"], "disabled")
        self.assertEqual(self.moves, [])

    def test_power_veto_preserves_faces(self):
        for power in (dict(percent=61, charging=True), dict(percent=19, charging=False), dict(percent=100)):
            self.power = power
            result = self.perform()
            self.assertEqual((result["motion"], result["face"], result["voice"]), ("paused", "completed", "silent"))
        self.assertEqual(self.moves, [])

    def test_bad_pose(self):
        for change in (dict(posture="SQUATDOWN"), dict(blocked=True), dict(cachedAngles=True),
                       dict(busy=True), dict(lessonArmsV2=False), dict(officialOkV6=False)):
            with patch.dict(self.pose, change):
                self.assertEqual(self.perform()["motion"], "paused")
        self.reads = 0
        self.drift = {2: 3}
        self.assertEqual(self.perform("nod")["motion"], "paused")
        self.assertEqual(self.moves, [])

    def test_unconfirmed_motor_locks_subsequent_turns(self):
        for fault in ("timeout", "missing_return", None):
            robot.motion_fault.clear()
            self.reads = 0
            self.moves.clear()
            self.fault = fault
            self.drift = {4: 6}
            self.assertEqual(self.perform()["motion"], "paused")
            self.assertTrue(robot.motion_fault.is_set())
            self.assertEqual(self.perform("nod")["motion"], "paused")
            self.assertEqual(self.moves, ["invite"])

    def test_fall_quarantine_rejects_stale_cue_before_io(self):
        result = self.perform("both_cheer")
        self.assertEqual((result["motion"], result["face"]), ("disabled", "completed"))
        with self.assertRaises(social.HTTPException):
            social.execute("both_cheer", self.exchange, profile="shoulder")
        self.assertEqual(self.moves, [])

    def test_hardware_lock_is_distinct_from_charging(self):
        self.pose["blocked"] = True
        self.assertIn("锁定", self.perform()["motionIssue"])
        self.power["charging"] = True
        self.assertIn("充电", self.perform()["motionIssue"])
        self.assertEqual(self.moves, [])

    def test_new_cues(self):
        for cue in ("shake", "left_invite"):
            result = self.perform(cue)
            self.assertEqual(result["motion"], "completed")
            if cue != "shake":
                self.assertEqual(result["shoulders"]["3"]["returned"],90)
        self.assertEqual(self.moves, ["037", "left_invite"])

    def test_missing_peak_locks(self):
        self.fault = "missing_peak"
        self.assertEqual(self.perform("left_invite")["motion"], "paused")
        self.assertTrue(robot.motion_fault.is_set())

    def test_all_channels_start_after_both_samples(self):
        played = threading.Event()
        face = threading.Event()
        idle = threading.Event()
        original = self.exchange
        def bridge(path, body=None):
            if path == "/status":
                idle.set()
            if path == "/play-audio":
                self.assertTrue(idle.is_set())
                self.assertFalse(played.is_set())
                played.set()
                return dict(ok=True,result="completed")
            if path == "/command" and body["action"] == "none":
                self.assertTrue(idle.is_set())
                face.set()
            if path in ("/battery", "/classroom-pose") and self.reads < 2:
                self.assertFalse(played.is_set())
                self.assertFalse(face.is_set())
            if path == "/command" and body["action"] != "none":
                self.assertEqual(self.reads,2)
                self.assertTrue(played.wait(2))
                self.assertTrue(face.wait(2))
            return original(path,body)
        with patch.object(robot.wifi_robot, "exchange",side_effect=bridge), patch.object(
                robot, "online_ava",return_value=bytes(32044)),patch.object(robot.audio_output,"scale",return_value=bytes(32044)):
            res=robot.perform(dict(directiveId="v",gesture="nod",motionConfirmed=True,expression="smile",
                                   allowSpeech=True,utteranceEn="Hi",speechRate=.9))
        self.assertEqual((res["motion"],res["voice"],res["face"]), ("completed",)*3)

    def test_no_output_to_busy_robot(self):
        def busy(path,body=None):
            if path == "/status":
                return dict(ok=True,actionPlaying=False,audioPlaying=True)
            self.assertNotIn(path,("/command","/play-audio"))
            return self.exchange(path,body)
        with patch.object(robot.wifi_robot,"exchange",side_effect=busy):
            self.assertIn("error",self.perform("nod"))
        self.assertEqual(self.moves,[])

    def test_charging_keeps_voice_and_face_but_never_moves(self):
        self.power["charging"]=True
        played=[]
        def bridge(path,body=None):
            if path=="/play-audio":
                played.append(path)
                return dict(ok=True,result="completed")
            return self.exchange(path,body)
        with patch.object(robot.wifi_robot,"exchange",side_effect=bridge),patch.object(
                robot,"online_ava",return_value=bytes(32044)),patch.object(robot.audio_output,"scale",return_value=bytes(32044)):
            res=robot.perform(dict(directiveId="v",gesture="arm_invite",motionConfirmed=True,expression="smile",
                                   allowSpeech=True,utteranceEn="Hi",speechRate=.9))
        self.assertEqual((res["motion"],res["voice"],res["face"]),("paused","completed","completed"))
        self.assertEqual(played,["/play-audio"])
        self.assertEqual(self.moves,[])

    def test_fixed_lines_and_free_replies_use_native_ava_rates(self):
        with patch("edge_tts.Communicate") as voice, patch.object(
                robot.transport, "_to_wav_16k_mono",return_value=b"wav") as convert:
            from unittest.mock import AsyncMock
            voice.return_value.save = AsyncMock()
            for text,rate,speed in (("Right, Glass Hall is faster. By how many seconds?",.9,"-10%"),
                                    ("A fresh English question?",.86,"-14%"),("Try again?",.78,"-22%")):
                self.assertEqual(robot.online_ava(text,rate),b"wav")
                voice.assert_called_with(text,"en-US-AvaNeural",rate=speed,pitch="+2Hz")
                self.assertEqual(len(convert.call_args.args),1)
            self.assertEqual(voice.return_value.save.await_count,3)

    def test_outage_retries_synthesis_only_and_sends_nothing(self):
        from unittest.mock import AsyncMock
        with patch("edge_tts.Communicate") as voice:
            voice.return_value.save = AsyncMock(side_effect=TimeoutError)
            result = robot.perform(dict(directiveId="v",gesture="nod",motionConfirmed=True,expression="smile",
                                        allowSpeech=True,utteranceEn="Hi!",speechRate=.9))
            self.assertEqual(voice.return_value.save.await_count,2)
            self.assertIn("在线合成失败",result["error"])
            self.assertEqual(result["voice"],"not_sent")
            robot.wifi_robot.exchange.assert_not_called()
            robot.usb_robot.selected.assert_not_called()

    def test_speculation_is_exact_ephemeral_and_never_controls_robot(self):
        slot = robot.NextVoice()
        self.addCleanup(slot.pool.shutdown)
        with patch.object(robot, "online_ava",return_value=bytes(32044)) as online:
            slot.prepare("class-A", "Main line")
            slot.pending[2].result(2)
            slot.prepare("class-A", "Main line")
            self.assertIsNone(slot.take("class-B", "Main line", .9))
            self.assertIsNone(slot.take("class-A", "Free reply", .9))
            self.assertIsNone(slot.take("class-A", "Main line", .78))
            self.assertEqual(slot.take("class-A", "Main line", .9)[0], bytes(32044))
            self.assertIsNone(slot.take("class-A", "Main line", .9))
            online.assert_called_once_with("Main line", .9)
            slot.prepare("class-A", "Next")
            slot.pending[2].result(2)
            with patch.object(robot.time,"monotonic",return_value=slot.pending[1]+1):
                self.assertIsNone(slot.take("class-A","Next",.9))
            robot.wifi_robot.exchange.assert_not_called()

    def test_failed_prediction_never_replaces_live_voice(self):
        slot = robot.NextVoice()
        self.addCleanup(slot.pool.shutdown)
        with patch.object(robot,"online_ava",side_effect=ValueError):
            slot.prepare("class-A","Question")
            self.assertIsInstance(slot.pending[2].exception(2),ValueError)
            self.assertIsNone(slot.take("class-A","Question",.9))
