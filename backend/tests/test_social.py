import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import social
from app.main import app


class Writing(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"WUKONG_PAUSE_MOTION": "0"}))
        self.client = TestClient(app, headers={"X-Classroom":"social"})
        self.sent = []
        self.busy = False
        self.pending = False
        self.unsafe = False
        for target, kw in [("usb_robot.selected", {"return_value":12345}),
                           ("usb_robot.exchange", {"side_effect":lambda port,path,body:self.device(path,body)}),
                           ("exchange", {"side_effect":self.device})]:
            mock = patch("app.social." + target, **kw)
            mock.start()
            self.addCleanup(mock.stop)

    def device(self, path, body):
        if path == "/classroom-pose":
            return {"posture":"STAND","angles": {str(i):120 for i in range(1,15)}}
        if path == "/health":
            return {"ok":True, "service":"wukong-agent"}
        if path == "/capabilities":
            return {"actions":[{"id":v, "unsafe":self.unsafe} for v in [*social.ACTIONS.values(), *social.SDK_GESTURES.values()]],
                    "expressions":[{"id":v} for v in social.EXPRESSIONS.values()]}
        if path == "/status":
            return {"ok":True,"actionPlaying":self.busy}
        if path == "/play-audio":
            self.assertEqual(body[:4], b"RIFF")
            self.sent.append("audio")
        else:
            self.assertEqual(path, "/command")
            if body.get("action") == "classroom_arm":
                self.sent.append(body["gesture"])
                return {"ok":True, "gesture":body["gesture"], "result":"completed", "poseVerified": not self.pending}
            self.sent.append(body.get("actionId") or body["expressionId"])
        return {"ok":True, "result":"pending" if self.pending else "completed"}

    def teach(self, cue):
        return self.client.post("/api/social/robot/teach-"+cue)

    def reset_pose(self):
        return dict(ok=True, posture="STAND", armProfile="wide-v3", blocked=False, busy=False,
                    angles={**dict.fromkeys(social.JOINTS,120), **social.RESET_ARMS})

    def test_audio_preflight_requires_two_fresh_stable_home_samples_after_drift(self):
        pose = dict(self.reset_pose(), officialOkV6=True, lessonArmsV2=True, cachedAngles=False)
        pose["angles"].update({"1":150, "2":120, "3":90, "4":120})
        shifted = dict(pose, angles={**pose["angles"], "14":117})
        with patch("app.social.time.sleep"):
            samples = iter([shifted, shifted, shifted])
            self.assertEqual(social.narration_pose(pose, "shoulder", lambda _: next(samples)), (shifted,""))
            self.assertEqual(list(samples), [])
            for bad in (pose, dict(shifted, blocked=True), dict(shifted, cachedAngles=True),
                        dict(shifted, angles={**shifted["angles"], "14":103})):
                samples = iter([shifted, bad])
                self.assertTrue(social.narration_pose(pose, "shoulder", lambda _: next(samples))[1])

    def test_v2_expression_and_voice_do_not_wait_for_arm_return(self):
        from threading import Event
        pose = dict(self.reset_pose(), officialOkV6=True, lessonArmsV2=True, boundedPraise=True,
                    lessonHeadV1=True, lessonFacesV1=True, cachedAngles=False)
        pose["angles"].update({"1":150, "2":120, "3":90, "4":120})
        voice, face, arm = Event(), Event(), Event()
        original = self.device
        def exchange(path, body):
            if path == "/classroom-pose":
                return pose
            if path == "/play-audio" or (path == "/command" and body.get("expressionId")):
                (voice if path == "/play-audio" else face).set()
                self.assertTrue(arm.wait(2))
            if path == "/command" and body.get("gesture") == "praise":
                self.assertTrue(voice.wait(1) and face.wait(1))
                arm.set()
            return original(path, body)
        with patch.object(self, "device", side_effect=exchange):
            self.assertEqual(self.teach("pass_identify").json()["state"], "completed")
            self.assertTrue(arm.is_set())

    def test_single_arm_feedback_requires_live_pose_and_three_receipts(self):
        pose = dict(self.reset_pose(), boundedPraise=True, officialOkV6=True,
                    lessonFacesV1=True, lessonHeadV1=True, lessonArmsV2=True, cachedAngles=False)
        pose["angles"].update({"1":150,"2":120,"3":90,"4":119,"14":117})
        original = self.device
        def exchange(path, body):
            return pose if path == "/classroom-pose" else original(path, body)
        with patch.object(self, "device", side_effect=exchange), patch("app.social.time.sleep"):
            for cue,event,gesture,face in [
                ("pass_point","revised","left_invite","clever"),
                ("pass_explain","first","left_invite","curious"),
                ("pass_identify","first","arm_praise","cool"),
                ("pass_solo","breakthrough","arm_praise","surprise"),
                ("pass_revise","first","left_invite","proofread"),
            ]:
                self.sent.clear()
                result = self.client.post("/api/social/robot/teach-"+cue,
                    headers={"X-Writing-Feedback":event}).json()
                self.assertEqual(result["state"], "completed", result)
                self.assertEqual(result["motions"], [gesture])
                self.assertCountEqual(self.sent, [social.ACTIONS[gesture], social.EXPRESSIONS[face], "audio"])
            for flag in ("lessonArmsV2", "cachedAngles"):
                with patch.dict(pose, {flag:not pose[flag]}):
                    self.assertFalse(social.accent_ready(pose))
            pose["angles"]["14"] = 116
            self.assertFalse(social.accent_ready(pose))
            pose["angles"]["14"] = 103
            self.sent.clear()
            result = self.teach("pass_identify").json()
            self.assertTrue(result["motionPaused"])
            self.assertEqual(result["motions"], [])
            self.assertIn("audio", self.sent)

    def test_lesson_gestures_with_receipts(self):
        original = self.device
        def exchange(path, body):
            return self.reset_pose() if path == "/classroom-pose" else original(path,body)
        with patch.object(self,"device",side_effect=exchange), patch("app.social.time.sleep"), patch(
                "app.social.verified_sdk_arm",side_effect=lambda tr,b,a:tr("/command",b)) as monitor:
            for prompt,event,action,face in [
                ("pass_story","first","011","smile"),
                ("pass_story","breakthrough","011","clever"),
                ("pass_ready","first","011","clever"),
                ("pass_ending","first","011","clever"),
                ("pass_example","guided","action_014","reflect"),
                ("pass_example","first","action_014","reflect"),
                ("pass_solo","first","action_005","grin"),
                ("pass_solo","breakthrough","action_004","energized"),
                ("finish","first","action_016","grin")]:
                self.sent.clear()
                monitor.reset_mock()
                r=self.client.post("/api/social/robot/teach-"+prompt,headers={"X-Writing-Feedback":event}).json()
                self.assertEqual(r["state"],"completed",r)
                self.assertCountEqual(self.sent,[action,social.EXPRESSIONS[face],"audio"])
                self.assertEqual(monitor.call_count,int(action!="011"))
            self.sent.clear()
            monitor.reset_mock()
            monitor.side_effect=social.HTTPException(409,"未收到回位确认")
            r=self.teach("finish").json()
            monitor.assert_called_once()
            self.assertEqual(r["state"],"partial")
            self.assertEqual(self.sent,["emo_016","audio"])
            self.assertIsNone(r["channels"]["motion"])

    def test_legacy_wireless_and_unsafe_actions(self):
        for actions in ([],[{"id":v,"unsafe":True} for v in social.LESSON_GESTURES.values()]):
            for prompt,event in [("pass_example","first"),("pass_solo","breakthrough"),("finish","first")]:
                pair=social.lesson_response(prompt,event,self.reset_pose(),"sdk",lambda path:dict(actions=actions))
                self.assertEqual(pair,social.teaching_response(prompt,event))
        self.assertEqual(social.lesson_response("pass_ready","first",self.reset_pose(),None,None),["nod","smile"])

    def ok_pose(self):
        pose = dict(self.reset_pose(), officialOkV6=True, okPhase="verified")
        return pose

    def test_operator_recovery_requires_confirmation_and_verification(self):
        pose=dict(self.reset_pose(),officialOkV6=True,recoverForLesson=True,recovered=False)
        pose["angles"]=dict.fromkeys(social.JOINTS,120)
        original=self.device
        def device(path,body):
            if path=="/classroom-pose":return pose.copy()
            if path=="/command" and body.get("action")=="operator_recover":
                self.sent.append("recover")
                pose["recovered"]=True
                pose["angles"]=self.reset_pose()["angles"]
                return dict(ok=True,result="completed",poseVerified=True)
            return original(path,body)
        path="/api/social/robot/recover-gestures?volume=0"
        with patch.object(self,"device",side_effect=device), patch("app.social.time.sleep"):
            self.assertEqual(self.client.post(path).status_code,409)
            self.assertEqual(self.sent,[])
            self.assertFalse(social.supports_ok(pose))
            result=self.client.post(path,headers={"X-Recovery-Confirm":"clear-floor"}).json()
            self.assertTrue(result["okReady"])
            self.assertEqual(self.sent,["recover"])
            self.assertEqual(social.lesson_response("pass_ready","first",pose,"sdk",None),["ok_sign","clever","nod"])
            pose["blocked"]=True
            self.assertFalse(social.supports_ok(pose))

    def test_in_progress_reset_is_not_a_latched_fault(self):
        pose = dict(self.reset_pose(), busy=True, cachedAngles=True, blocked=True)
        profile, reason = social.arm_profile(pose)
        self.assertIsNone(profile)
        self.assertIn("回位", reason)
        pose.update(busy=False, cachedAngles=False)
        self.assertIn("保护已锁定", social.arm_profile(pose)[1])

    def test_drift_after_wave_and_return_to_lesson(self):
        pose = dict(self.reset_pose(), officialOkV6=True, recoverForLesson=True,
                    recoveryPreflightV2=True, boundedPraise=True, cachedAngles=False)
        pose["angles"].update(dict(zip(map(str, range(1,11)), [123,120,89,119,122,119,121,113,115,120])))
        pose["angles"]["14"] = 128
        original = self.device
        def device(path, body):
            return pose if path == "/classroom-pose" else original(path, body)
        with patch.object(self, "device", side_effect=device), patch("app.social.time.sleep"):
            r = self.client.post("/api/social/robot/recover-gestures?volume=0", headers={"X-Recovery-Confirm":"clear-floor"})
            self.assertEqual(r.status_code, 409)
            self.assertIn("113°", r.json()["detail"])
            self.assertEqual(self.sent, [])
            path = "/api/social/robot/reading-passed"
            feedback = self.client.post(path).json()
            self.assertEqual(feedback["motions"], [])
            self.assertTrue(feedback["channels"]["voice"] and feedback["channels"]["face"])
            pose["angles"] = self.reset_pose()["angles"]
            self.assertEqual(self.client.post(path).json()["motions"], ["nod"])
        pose["angles"].update({"5":113,"8":127})
        self.assertTrue(social.recovery_legs_allowed(pose["angles"]))
        self.assertIsNone(social.arm_profile(pose)[0])

    def test_official_ok_home(self):
        pose=self.ok_pose()
        pose.pop("officialOkV6")
        pose.update(neutralOk=True,shoulderOkV3=True,officialOkV4=True)
        self.assertFalse(social.supports_ok(pose))
        pose["officialOkV6"]=True
        self.assertTrue(social.supports_ok(pose))
        self.assertEqual(social.lesson_response("pass_ready","first",pose,"sdk",None),["ok_sign","clever","nod"])
        pose["angles"]["3"]=125
        self.assertFalse(social.supports_ok(pose))
        pose["angles"]["3"]=110
        pose["blocked"]=True
        self.assertFalse(social.supports_ok(pose))

    def test_both_verified_returns_and_no_hybrid(self):
        pose=self.ok_pose()
        for angles,valid in [((130,169,109,70),True),((150,123,91,117),True),
                             ((150,169,91,70),False),((107,91,133,151),False)]:
            pose["angles"].update(dict(zip("1234",angles)))
            self.assertEqual(social.supports_ok(pose),valid)

    def test_no_ok_at_reset_even_on_v4(self):
        pose=dict(self.reset_pose(),officialOkV4=True)
        pose["angles"]["1"]=129
        self.assertFalse(social.supports_ok(pose))
        self.assertEqual(social.lesson_response("pass_ready","first",pose,"sdk",None),["nod","clever"])
        self.assertEqual(social.lesson_response("pass_ending","first",pose,"sdk",None),["nod","clever"])

    def test_verified_combinations(self):
        original=self.device
        pose=self.ok_pose()
        def exchange(path,body):
            return pose if path=="/classroom-pose" else original(path,body)
        def checked(tr,b,a):
            r=tr("/command",b)
            if b.get("gesture")=="ok_home":
                r.update(poseVerified=True,gesture="ok_home")
            return r
        with patch.object(self,"device",side_effect=exchange),patch("app.social.time.sleep"),patch(
                "app.social.verified_sdk_arm",side_effect=checked) as monitor:
            for prompt,event,seq in [
                ("pass_ready","first",["ok_sign","nod"]),
                ("pass_ending","first",["ok_sign"]),
                ("pass_example","guided",["invite_example","tilt"]),
                ("pass_solo","breakthrough",["wow","nod"])]:
                r=self.client.post("/api/social/robot/teach-"+prompt,headers={"X-Writing-Feedback":event}).json()
                self.assertEqual(r.get("motions"),seq,r)
                self.assertEqual(r["state"],"completed")
            self.sent.clear()
            monitor.side_effect=social.HTTPException(409,"手势回位未确认")
            r=self.client.post("/api/social/robot/teach-pass_ready",headers={"X-Writing-Feedback":"first"}).json()
            self.assertEqual(r["motions"],[])
            self.assertEqual(r["state"],"partial")
            self.assertEqual(self.sent,["audio","emo_029"])

    def test_writing_milestone_combinations(self):
        original=self.device
        def exchange(path,body):
            return self.ok_pose() if path=="/classroom-pose" else original(path,body)
        with patch.object(self,"device",side_effect=exchange),patch("app.social.time.sleep"),patch(
                "app.social.verified_sdk_arm",side_effect=lambda tr,b,a:tr("/command",b)):
            for prompt,event,first,face,last in [
                ("pass_draft","guided","nod","reflect","tilt"),
                ("pass_explain","first","nod","curious","invite_example"),
                ("pass_identify","first","thumbs_up","cool","nod"),
                ("finish","revised","nod","grin","goodbye")]:
                self.sent.clear()
                r=self.client.post("/api/social/robot/teach-"+prompt,headers={"X-Writing-Feedback":event}).json()
                self.assertEqual(r["state"],"completed",r)
                self.assertEqual(r["motions"],[first,last])
                self.assertEqual(r["channels"]["face"],face)
                self.assertEqual(self.sent.count("audio"),1)
                self.assertEqual([x for x in self.sent if x!="audio"],
                    [social.SDK_GESTURES[first],social.EXPRESSIONS[face],social.SDK_GESTURES[last]])

    def test_shortened_combinations(self):
        pose=self.ok_pose()
        for key,seq in social.COMBINATIONS.items():
            def caps(path):
                return dict(actions=[dict(id=social.SDK_GESTURES[seq[0]],unsafe=False),
                                     dict(id=social.SDK_GESTURES[seq[2]],unsafe=True)])
            self.assertEqual(social.lesson_response(*key,pose,"sdk",caps),list(seq[:2]))
            self.assertEqual(social.lesson_response(*key,pose,"sdk",lambda path:dict(actions=[])),[seq[1]])
            self.assertEqual(social.lesson_response(key[0],"chest",pose,"sdk",None),
                             [social.reader_face(key[0])])

    def test_failed_nod_never_starts_farewell(self):
        original=self.device
        def exchange(path,body):
            if path=="/classroom-pose":return self.ok_pose()
            result=original(path,body)
            if path=="/command" and body.get("actionId")=="011":
                result["result"]="pending"
            return result
        with patch.object(self,"device",side_effect=exchange),patch("app.social.time.sleep"):
            r=self.client.post("/api/social/robot/teach-finish",headers={"X-Writing-Feedback":"first"}).json()
        self.assertTrue(r["headError"])
        self.assertEqual(r["motions"],[])
        self.assertNotIn("action_016",self.sent)
        self.assertEqual(self.sent.count("011"),1)

    def test_ok_home_telemetry(self):
        from threading import Event
        original = self.device
        for failed in (False, True):
            started, sampled = Event(), Event()
            self.sent.clear()
            def device(path, body):
                if path == "/classroom-pose":
                    pose = self.ok_pose()
                    if started.is_set() and not sampled.is_set():
                        pose.update(busy=True, blocked=True)
                        for j, delta in enumerate((-30,0,30,0), 1):
                            pose["angles"][str(j)] += delta
                        sampled.set()
                    elif sampled.is_set():
                        pose["angles"].update({"1":150,"2":123,"3":91,"4":117})
                        pose.update(busy=False, blocked=failed)
                    return pose
                if path == "/command" and body.get("gesture") == "ok_home":
                    started.set()
                    self.assertTrue(sampled.wait(3))
                return original(path, body)
            with patch.object(self,"device",side_effect=device):
                r=self.client.post("/api/social/robot/teach-pass_ready",
                    headers={"X-Writing-Feedback":"first"}).json()
            self.assertEqual(self.sent.count("ok_home"),1)
            self.assertNotIn("action_006",self.sent)
            self.assertEqual(self.sent.count("011"),0 if failed else 1)
            self.assertEqual(r["state"],"partial" if failed else "completed")
            self.assertEqual(r["motions"],[] if failed else ["ok_sign","nod"])
            self.assertEqual(r["motionPaused"],failed)

    def test_ok_failure_retains_stage_and_does_not_retry(self):
        for stage, reason, expected in [("peak","gesture not confirmed","抬臂幅度"),
                                        ("home","return mismatch","回位偏差")]:
            sent=[]
            def transport(path,body):
                sent.append(path)
                return dict(ok=False,phase=stage,message=reason)
            with self.assertRaises(social.HTTPException) as exc:
                social.verified_sdk_arm(transport,{"gesture":"ok_home"},self.reset_pose()["angles"])
            self.assertIn(expected,exc.exception.detail)
            self.assertEqual(sent,["/command"])

    def test_legacy_ok_never_replayed(self):
        old=dict(self.reset_pose(),okReturn=True,pairedOkV2=True)
        self.assertEqual(social.lesson_response("pass_ready","first",old,"sdk",None),["nod","clever"])
        self.assertFalse(social.supports_ok(old))
        old["shoulderOkV3"]=True
        old["angles"].update({"1":97,"2":77,"3":148,"4":164})
        self.assertFalse(social.supports_ok(old))

    def test_second_motion_cancelled_when_pose_drifts_after_face(self):
        pose=self.ok_pose()
        original=self.device
        def exchange(path,body):
            if path=="/classroom-pose":
                return {**pose,"angles":pose["angles"].copy()}
            result=original(path,body)
            if path=="/command" and body.get("expressionId"):
                pose["angles"]["1"]-=8
            return result
        with patch.object(self,"device",side_effect=exchange),patch("app.social.time.sleep"),patch(
                "app.social.verified_sdk_arm",return_value=dict(ok=True,result="completed",
                gesture="ok_home",poseVerified=True)):
            r=self.client.post("/api/social/robot/teach-pass_ready",headers={"X-Writing-Feedback":"first"}).json()
        self.assertEqual(r["plannedMotions"],["ok_sign","nod"])
        self.assertEqual(r["motions"],["ok_sign"])
        self.assertEqual(r["state"],"partial")
        self.assertNotIn("011",self.sent)

    def test_failed_ok_pose_stops_following_motion(self):
        self.assertNotIn("action_006",social.SDK_GESTURES.values())
        pose=self.reset_pose()
        pose["angles"].update({"1":115,"2":92,"3":125,"4":148,"14":118})
        original=self.device
        with patch.object(self,"device",side_effect=lambda path,body:pose if path=="/classroom-pose" else original(path,body)):
            r=self.teach("pass_ready").json()
            self.assertIsNone(r["channels"]["motion"])
            self.assertTrue(r["motionPaused"])
            self.assertEqual(self.sent,["audio","emo_007"])

    def test_reset_gestures(self):
        original = self.device
        def exchange(path,body):
            return self.reset_pose() if path=="/classroom-pose" else original(path,body)
        with patch.object(self,"device",side_effect=exchange), patch("app.social.time.sleep"), patch(
                "app.social.verified_sdk_arm",side_effect=lambda tr,b,a:tr("/command",b)):
            for cue,expected in [("start","random_short4"),("pass_example","011"),("explain?event=question","011"),("pass_solo?event=breakthrough","action_005")]:
                self.sent.clear()
                result = self.teach(cue).json()
                self.assertIn(expected,self.sent,result)
                self.assertEqual(result["state"],"completed")
            self.sent.clear()
            self.unsafe=True
            self.assertTrue(self.teach("start").json()["armError"])
            self.assertEqual(len(self.sent),2)
            self.assertNotIn("hello",self.sent)

    def test_no_followup_after_017_end_pose(self):
        pose=self.reset_pose()
        pose["angles"].update({"1":118,"2":165,"3":120,"4":73,"14":119})
        original=self.device
        with patch.object(self,"device",side_effect=lambda path,body:pose if path=="/classroom-pose" else original(path,body)):
            result=self.teach("start").json()
            self.assertTrue(result["motionPaused"])
            self.assertIn("手臂未回",result["poseIssue"])
            self.assertEqual(result["finished"],["smile","start"])
            self.assertEqual(len(self.sent),2)

    def test_reset_stability(self):
        for joint,angle in [("3",90),("14",106),("2",165),("7",100)]:
            second=self.reset_pose()
            second["angles"][joint]=angle
            with patch("app.social.time.sleep"):
                self.assertIsNone(social.stable_profile(self.reset_pose(),lambda path:second)[0])

    def test_help_voice_one_reply_per_spoken_offer(self):
        original = self.device
        for choice in ("yes","no","unknown"):
            calls = []
            def device(path,body):
                if path == "/help-answer":
                    calls.append(body)
                    return {"choice":choice}
                return original(path,body)
            with patch.object(self,"device",side_effect=device):
                offer = self.teach("offer").json()
                headers = {"Origin":"http://127.0.0.1:5173","X-Help-Ticket":offer["helpTicket"]}
                url = "/api/social/help-voice"
                self.assertEqual(self.client.post(url,headers=headers).json(),{"choice":choice})
                self.assertEqual(self.client.post(url,headers=headers).status_code,409)
                self.assertEqual(calls,[{"intent":"help"}])
        self.assertNotIn("helpTicket",self.client.post("/api/social/robot/teach-offer?volume=0").json())

    def test_greeting_rest_requires_specific_receipt(self):
        from threading import Event
        for phase,action,offset,valid in [
            ("waveVerified","random_short4",0,True),
            ("waveHome","random_short4",0,False),
            ("waveVerified","017",0,False),
            ("waveVerified","random_short4",6,False)]:
            release=Event()
            def exchange(path,body=None):
                if path=="/command":
                    release.wait(2)
                    return {"ok":True,"result":"completed"}
                pose=self.reset_pose()
                if not release.is_set():
                    pose["angles"]["1"]-=28
                    release.set()
                else:
                    pose.update(greetingRestV7=True,cachedAngles=False,okPhase=phase)
                    pose["angles"].update(dict.fromkeys(social.JOINTS,120))
                    pose["angles"]["3"]=94+offset
                return pose
            with patch("app.social.time.sleep"):
                args=(exchange,{"actionId":action},self.reset_pose()["angles"])
                if valid:
                    self.assertTrue(social.verified_sdk_arm(*args)["ok"])
                else:
                    with self.assertRaises(social.HTTPException):
                        social.verified_sdk_arm(*args)

    def test_bounded_classroom_map(self):
        for profile in ("sdk","shoulder"):
            d = dict(self.reset_pose(),boundedPraise=True)
            if profile=="shoulder":
                d["angles"].update({"1":150,"2":120,"3":90,"4":120})
            for cue in [*social.PRAISE,"review_task","offer","label_fix","look_away","story"]:
                for event in ("first","guided","breakthrough","revised","mistake","question","retry"):
                    plan=social.lesson_response(cue,event,d,profile,None)
                    with self.subTest(profile=profile,cue=cue,event=event):
                        self.assertIn(plan[1],social.EXPRESSIONS)
                        self.assertTrue(set(plan[::2]) <= ({"nod","tilt","short_wave"} if profile=="sdk" else {"nod","tilt","arm_invite","arm_praise","arm_hello"}))
        d["angles"].update({"1":159,"2":120,"3":124,"4":112,"14":127})
        self.assertIsNone(social.arm_profile(d)[0])

    def test_bounded_speech_and_movement_overlap(self):
        from threading import Event
        pose = dict(self.reset_pose(), boundedPraise=True, officialOkV6=True)
        pose["angles"].update({"1":150,"2":120,"3":90,"4":120})
        original = self.device
        started, moved = Event(), Event()
        def device(path, body):
            if path == "/classroom-pose":
                return pose
            if path == "/play-audio":
                started.set()
                self.assertTrue(moved.wait(2), "Audio finished before movement request")
            if path == "/command" and body["action"] != "none":
                self.assertTrue(started.wait(1))
                moved.set()
            return original(path, body)
        with patch.object(self,"device", side_effect=device), patch("app.social.time.sleep"):
            for cue, event, expected in [
                ("start", "first", ["arm_hello"]),
                ("pass_story", "first", ["nod"]),
                ("pass_point", "first", ["arm_invite","nod"]),
                ("pass_ready", "revised", ["nod","arm_praise"]),
                ("pass_ending", "first", ["arm_praise"]),
                ("label_fix", "mistake", ["tilt","arm_invite"]),
                ("pass_explain", "first", ["nod","arm_invite"]),
                ("pass_solo", "breakthrough", ["arm_praise","nod"]),
                ("pass_revise", "first", ["nod","arm_invite"]),
                ("review_topic", "retry", ["tilt"]),
            ]:
                self.sent.clear()
                started.clear()
                moved.clear()
                result = self.client.post("/api/social/robot/teach-"+cue,
                    headers={"X-Writing-Feedback":event}).json()
                self.assertEqual(result["motions"],expected,result)
                self.assertEqual(result["state"],"completed")
                self.assertEqual(self.sent.count("audio"),1)

    def test_lesson_faces_preserve_gestures(self):
        pose = dict(self.reset_pose(), lessonFacesV1=True, boundedPraise=True, lessonHeadV1=True)
        for cue, event, face in [
            ("offer","","listening_blink"), ("pass_example","first","expectant"),
            ("pass_ready","revised","determined"), ("pass_solo","breakthrough","surprise"),
            ("pass_revise","first","proofread"), ("finish","first","heart")]:
            plan = social.lesson_response(cue,event,pose,"sdk",None)
            old = social.movement_response(cue,event,pose,"sdk",None)
            self.assertEqual(plan[::2], old[::2])
            self.assertEqual(plan[1],face)
            self.assertIn(face,social.EXPRESSIONS)
            self.assertEqual(social.lesson_response(cue,event,pose,None,None)[1],face)
            for other in ("mistake","retry","draft"):
                self.assertIsNone(social.classroom_face(cue,other))
        self.assertEqual(len(social.lesson_response("story","chest",pose,"sdk",None)),1)

    def test_lesson_face_fallback_reports_actual_expression(self):
        original=self.device
        def device(path,body=None):
            if path=="/capabilities":
                return {"expressions":[{"id":"emo_016"}]}
            return original(path,body)
        result=social.execute("heart",device)
        self.assertEqual(result["performed"],"grin")
        self.assertEqual(self.sent,["emo_016"])

    def test_new_head_cues_and_sequence(self):
        pose = dict(self.reset_pose(), boundedPraise=True, officialOkV6=True, lessonHeadV1=True)
        pose["angles"].update({"1":150,"2":120,"3":90,"4":120})
        original = self.device
        def device(path,body):
            return pose if path == "/classroom-pose" else original(path,body)
        with patch.object(self,"device",side_effect=device), patch("app.social.time.sleep"):
            for prompt,event,moves in [
                ("people","mistake",["shake"]), ("people","retry",["listen_tilt"]),
                ("pass_fixed","first",["soft_nod"]), ("pass_story","first",["nod"]),
                ("offer","",["tilt"]), ("pass_explain","first",["nod","arm_invite"])]:
                result=self.client.post("/api/social/robot/teach-"+prompt+"?volume=0",
                    headers={"X-Writing-Feedback":event}).json()
                self.assertEqual(result["motions"],moves,result)
                self.assertEqual(result["finished"][:len(moves)],moves)
            pose["angles"]["14"]=103
            self.assertEqual(self.teach("pass_fixed").json()["motions"],[])

    def test_wifi_recovery_and_late_verification(self):
        pose = dict(self.ok_pose(), bodyResetV2=True, recoveryPreflightV2=True,
                    recoverForLesson=True, cachedAngles=False, lessonArmsV2=True)
        pose["angles"]["14"] = 112
        url = "/api/social/robot/recover-gestures"
        def request():
            return self.client.post(url, headers={"X-Recovery-Confirm":"clear-floor"})
        def exchange(path, body=None):
            if path == "/classroom-pose":
                return dict(pose,angles=pose["angles"].copy())
            if path == "/status":
                return dict(ok=True,actionPlaying=False)
            self.assertEqual(path,"/operator-recover")
            self.sent.append(body["mode"])
            if body["mode"] == "body-reset":
                pose.update(blocked=True,okPhase="verifyRecovery")
                return dict(ok=False)
            pose.update(blocked=False,okPhase="recovered",recovered=True)
            return dict(ok=True,result="completed",poseVerified=True,readOnly=True)
        with patch("app.social.usb_robot.selected",return_value=None), patch("app.social.exchange",side_effect=exchange), patch("app.social.time.sleep"):
            self.assertEqual(request().status_code,409)
            self.assertEqual(self.sent,["body-reset"])
            pose["angles"].update({"1":150,"2":120,"3":90,"4":120,"14":119})
            for change in [dict(okPhase="recoveryFailed"),dict(okPhase="recovering"),
                           dict(cachedAngles=True),dict(busy=True),dict(bodyResetV2=False)]:
                with patch.dict(pose,change):
                    self.assertEqual(request().status_code,409)
            self.assertTrue(request().json()["readOnly"])
            self.assertEqual(request().json()["state"],"ready")
            self.assertEqual(self.sent,["body-reset","verify-only"])

    def test_out_of_range_leg_is_never_recovered(self):
        pose = dict(self.ok_pose(), bodyResetV2=True,recoveryPreflightV2=True,
                    recoverForLesson=True,cachedAngles=False,lessonArmsV2=True)
        pose["angles"].update({"5":113,"6":117,"8":128,"9":124,"14":117})
        with patch.object(self,"device",return_value=pose) as device:
            result=self.client.post("/api/social/robot/recover-gestures",headers={"X-Recovery-Confirm":"clear-floor"})
            self.assertEqual(result.status_code,409)
            self.assertIn("128°",result.json()["detail"])
            device.assert_called_once_with("/classroom-pose",None)

    def test_operator_body_reset_isolated_and_opt_in(self):
        pose = dict(self.reset_pose(), boundedPraise=True, officialOkV6=True,
                    recoveryPreflightV2=True, recoverForLesson=True, cachedAngles=False)
        pose["angles"].update({"1":150, "2":120, "3":90, "4":120,"14":103})
        original = self.device
        def device(path, body):
            if path == "/classroom-pose":
                return pose
            if path == "/command":
                self.assertEqual(body, {"action":"operator_recover","mode":"body-reset","confirm":"clear-floor"})
                self.sent.append("reset")
                pose["angles"]["14"]=120
                pose["recovered"]=True
                return dict(ok=True,result="completed",poseVerified=True)
            return original(path,body)
        url="/api/social/robot/recover-gestures"
        with patch.object(self,"device",side_effect=device), patch("app.social.time.sleep"):
            def request():
                return self.client.post(url,headers={"X-Recovery-Confirm":"clear-floor"})
            self.assertEqual(request().status_code,409)
            pose["bodyResetV1"]=True
            self.assertEqual(self.client.post(url).status_code,409)
            for j in social.JOINTS:
                pose["angles"][j]+=2
                self.assertEqual(request().status_code,409)
                pose["angles"][j]-=2
            self.assertEqual(self.sent,[])
            self.assertTrue(request().json()["okReady"])
            self.assertEqual(self.sent,["reset"])

    def test_return_wait_and_waist_guard(self):
        pose = dict(self.reset_pose(), boundedPraise=True, cachedAngles=False)
        returning = dict(pose, busy=True, blocked=True, cachedAngles=True, okPhase="shoulderReturn")
        with patch("app.social.time.sleep"):
            samples = iter([returning, returning, pose])
            self.assertEqual(social.lesson_pose(lambda _:next(samples)),pose)
            stalled = iter([returning]*4)
            self.assertFalse(social.arm_profile(social.lesson_pose(lambda _:next(stalled)))[0])
        original = self.device
        pose["angles"]["14"] = 103
        def device(path, body):
            return pose if path == "/classroom-pose" else original(path,body)
        with patch.object(self, "device", side_effect=device), patch("app.social.time.sleep"):
            r = self.teach("pass_story").json()
            self.assertIn("103°", r["poseIssue"])
            self.assertEqual(r["motions"], [])
            self.assertCountEqual(self.sent, ["audio","emo_007"])
            pose["angles"]["14"] = 120
            self.assertEqual(self.teach("pass_story").json()["motions"], ["nod"])

    def test_bounded_submission_channels(self):
        original = self.device
        pose = dict(self.reset_pose(), boundedPraise=True)
        def exchange(path, body):
            return pose if path == "/classroom-pose" else original(path, body)
        # The separate greeting test exercises travel and return telemetry.
        with patch.object(self, "device", side_effect=exchange), patch("app.social.time.sleep"), patch(
            "app.social.verified_sdk_arm", side_effect=lambda transport, body, before: transport("/command", body)
        ):
            for profile in ("sdk", "shoulder"):
                if profile == "shoulder":
                    pose["angles"].update({"1":150,"2":120,"3":90,"4":120})
                for cue in [*social.PRAISE, "review_task", "review_logic", "label_fix", "tag_again", "revise_length", "offer"]:
                    with self.subTest(profile=profile, cue=cue):
                        self.sent.clear()
                        result = self.teach(cue).json()
                        self.assertTrue(all(result["channels"][k] for k in ("motion", "voice", "face")), result)
                        self.assertEqual(result["state"], "completed", result)
                        self.assertNotIn("action_005", self.sent)

    def test_submission_feedback_channels(self):
        for cue in [*social.PRAISE,"review_task","review_logic","label_fix","tag_again","revise_length","offer"]:
            with self.subTest(cue=cue):
                self.sent.clear()
                r=self.teach(cue).json()
                self.assertTrue(all(r["channels"].values()),r)

    def test_arm_requires_travel_and_return(self):
        from threading import Event
        for travel,offset in [(0,0),(25,8),(25,0)]:
            release=Event()
            calls=[]
            def transport(path,body=None):
                if path=="/command":
                    calls.append(body)
                    release.wait(2)
                    return dict(ok=True,result="completed")
                pose=self.reset_pose()
                pose["angles"]["1"]-=offset if release.is_set() else travel
                release.set()
                return pose
            with patch("app.social.time.sleep"):
                if travel and not offset:
                    self.assertTrue(social.verified_sdk_arm(transport,{},self.reset_pose()["angles"])["ok"])
                else:
                    with self.assertRaises(social.HTTPException):
                        social.verified_sdk_arm(transport,{},self.reset_pose()["angles"])
            self.assertEqual(len(calls),1)

    def test_writing_role_feedback(self):
        for cue, event, expected in [
            ("explain", "question", ["raise_hand","curious"]),
            ("explain", "chest", ["curious"]),
            ("review_task", "draft", ["tilt","thinking"]),
            ("look_away", "", ["short_wave","blink"]),
            ("pass_guide", "", ["nod","smile"]),
            ("pass_point", "first", ["nod","clever"]),
            ("pass_solo", "first", ["thumbs_up","grin"]),
            ("pass_identify", "guided", ["nod","smile"]),
            ("pass_identify", "revised", ["nod","clever"]),
            ("review_logic", "mistake", ["arm_invite","thinking"]),
            ("label_fix", "retry", ["tilt","blink"]),
            ("ending", "reader", ["tilt","blink"]),
            ("clue_topic", "reader", ["arm_invite","reader_glasses"]),
            ("clue_people", "reader", ["arm_invite","blink"]),
            ("clue_scope", "reader", ["arm_invite","curious"]),
            ("clue_length", "reader", ["arm_invite","reader_glasses"]),
            ("pass_ending", "first", ["nod","grin"]),
            ("explain", "reader", ["tilt","curious"]),
            ("pass_identify", "first", ["thumbs_up","cool"]),
            ("pass_solo", "breakthrough", ["arm_praise","energized"]),
            ("pass_example", "first", ["arm_invite","reflect"]),
            ("pass_revise", "first", ["arm_invite","reader_glasses"]),
            ("label_fix", "mistake", ["arm_invite","reader_glasses"]),
        ]:
            with self.subTest(cue=cue,event=event):
                r = self.client.post("/api/social/robot/teach-"+cue, headers={"X-Writing-Feedback":event})
                self.assertEqual(r.json()["finished"], [*expected, cue])

    def test_teaching_pairs(self):
        for prompt in social.lines.keys() - {"test_voice"}:
            for event in ("", "mistake", "retry", "reader", "first", "guided", "question"):
                with self.subTest(prompt=prompt, event=event):
                    motion, face = social.teaching_response(prompt, event)
                    self.assertIn(motion, social.MOTIONS)
                    self.assertIn(face, social.EXPRESSIONS)

    def test_optional_gesture_preflight_and_no_replay(self):
        self.unsafe=True
        self.assertEqual(self.teach("look_away").json()["finished"],["arm_invite","blink","look_away"])
        self.assertEqual(self.sent,["invite","codemao20","audio"])
        self.sent.clear()
        self.unsafe=False
        original=self.device
        def missing(path,body):
            result=original(path,body)
            if path=="/command" and body.get("actionId")=="017":
                return {"ok":True,"result":"pending"}
            return result
        with patch.object(self,"device",side_effect=missing):
            r=self.client.post("/api/social/robot/teach-explain",headers={"X-Writing-Feedback":"question"})
            self.assertTrue(r.json()["armError"])
            self.assertEqual(self.sent,["017","codemao13","audio"])

    def test_leg_guard_keeps_face_with_no_movement(self):
        original = self.device
        def unsteady(path, body):
            result = original(path, body)
            if path == "/classroom-pose":
                result["angles"].update({"8":132, "9":133})
            return result
        with patch.object(self, "device", side_effect=unsteady):
            result = self.client.post("/api/social/robot/teach-explain",
                                      headers={"X-Writing-Feedback":"question"}).json()
            self.assertTrue(result["motionPaused"])
            self.assertIn("腿部", result["poseIssue"])
            self.assertEqual(self.sent, ["codemao13", "audio"])

    def test_optional_face_falls_back_before_command(self):
        original=self.device
        def legacy(path,body):
            if path == "/capabilities":
                return {"expressions":[{"id":"thinking_2"},{"id":"emo_007"}]}
            return original(path,body)
        with patch.object(self,"device",side_effect=legacy):
            response=self.client.post("/api/social/robot/teach-explain",headers={"X-Writing-Feedback":"reader"})
            self.assertEqual(response.json()["finished"],["thinking","explain"])
            self.assertEqual(self.sent,["thinking_2","audio"])
            self.sent.clear()
            self.client.post("/api/social/robot/teach-label_fix",headers={"X-Writing-Feedback":"retry"})
            self.assertEqual(self.sent,["emo_007","audio"])

    def test_reader_key_is_paired_and_read_only(self):
        key = "/api/social/reader-key"
        self.assertEqual(self.client.post(key).status_code,403)
        headers={"Origin":"http://127.0.0.1:5173"}
        value={"session":"session1","press":12000,"ageMs":200}
        with patch("app.social.usb_robot.exchange",return_value=dict(value,ok=True)) as usb:
            self.assertEqual(self.client.post(key,headers=headers).json(),value)
            usb.assert_called_once_with(12345,"/reader-key",None)
        with patch("app.social.usb_robot.selected",return_value=None), patch("app.social.exchange",return_value=dict(value,ok=True)) as wifi:
            self.assertEqual(self.client.post(key,headers=headers).json(),value)
            wifi.assert_called_once_with("/reader-key")
            wifi.return_value = {"ok":False}
            self.assertEqual(self.client.post(key,headers=headers).status_code,503)

    def test_reader_uses_current_argument_and_returns_to_writing(self):
        import json
        data = {"section":7, "answer":"old", "dialogue":{
            "intent":"reader", "history":[{"question":"old", "answer":"old"}],
            "draft":{"point":"We stay close.", "example":"We share photos.",
                     "current":"Photos give us more to talk about."}}}
        with patch("app.llm_service.is_server_llm_configured",return_value=True), patch("app.llm_service.call_chat_completion") as chat:
            chat.return_value=(json.dumps({"action":"ask","feedback":"话题增加了",
                "question":"还分享了什么？","link":"give us more to talk about"}),12,"fixture")
            result = self.client.post("/api/social/guidance",json=data).json()
            self.assertEqual((result["action"],result["question"]),("resume",""))
            messages=chat.call_args.args[0]
            self.assertIn("第一位读者",messages[0]["content"])
            self.assertNotIn("old",messages[1]["content"])

    @patch("app.audio_output.teacher_voice", return_value=None)
    def test_voice_requires_opt_in_and_falls_back_to_lesson_clip(self, synth):
        path = "/api/social/robot/pass_explain"
        for enabled in (False, True):
            body = {"text": "接下来想想原因。"}
            if enabled:
                body["onlineVoice"] = True
            self.assertEqual(self.client.post(path, json=body).status_code, 200)
            self.assertEqual(synth.call_count, int(enabled))
        self.assertEqual(self.sent, ["audio", "audio"])

    def test_nonverbal_feedback_never_plays_audio(self):
        for reaction, expected in [("thinking", "thinking_2"), ("smile", "emo_007")]:
            self.sent.clear()
            response = self.client.post("/api/social/robot/" + reaction + "?output=bluetooth")
            self.assertEqual(response.json()["finished"], [reaction])
            self.assertEqual(self.sent, [expected])

    @patch.dict("os.environ", {"WUKONG_PAUSE_MOTION": "1"})
    def test_paused_joint_commands(self):
        for cue in ["teach-start", "nod", "reading-passed", "teach-offer", "teach-finish", "teach-pass_ready"]:
            r = self.client.post("/api/social/robot/" + cue)
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.json()["motionPaused"])
        self.assertFalse(set(self.sent) & set([*social.ACTIONS.values(),*social.SDK_GESTURES.values()]))
        self.assertIn("audio", self.sent)
        self.assertIn(social.EXPRESSIONS["smile"], self.sent)

    @patch("app.usb_robot.selected",return_value=None)
    def test_wifi_movement(self, selected):
        import os
        os.environ.pop("WUKONG_PAUSE_MOTION",None)
        for cue in ["start", "offer", *social.PRAISE]:
            self.assertFalse(self.teach(cue).json()["motionPaused"])
        self.assertTrue({"hello","invite","action_005"} <= set(self.sent))

    def test_restart_smiles_even_when_muted(self):
        for output in ("robot", "bluetooth"):
            self.sent.clear()
            response = self.client.post(f"/api/social/robot/teach-start?volume=0&output={output}")
            self.assertEqual(response.json()["finished"], ["arm_hello", "smile", "muted"])
            self.assertEqual(self.sent, ["hello", social.EXPRESSIONS["smile"]])

    def test_headphones_do_not_wait_for_wave_or_reader_expression(self):
        from threading import Event
        original = self.device
        for cue in ("teach-start", "teach-read_help"):
            started = Event()
            def device(path, body):
                if path == "/command":
                    self.assertTrue(started.wait(1), cue)
                return original(path, body)
            with patch.object(self, "device", side_effect=device), patch("app.audio_output.output", return_value={"uid":"buds"}), patch("app.audio_output.bluetooth", side_effect=lambda *args: started.set()) as play:
                result = self.client.post("/api/social/robot/" + cue + "?output=bluetooth",
                                          headers={"X-Writing-Feedback":"reader"}).json()
                self.assertIn("headphones", result["finished"])
                play.assert_called_once()
                if cue == "teach-start":
                    self.assertIn("arm_hello", result["finished"])

    def test_every_coaching_cue_has_three_receipts(self):
        for cue in social.lines:
            event = "first" if cue in social.PRAISE else ""
            with self.subTest(cue=cue):
                self.sent.clear()
                r=self.client.post("/api/social/robot/teach-"+cue,
                    headers={"X-Writing-Feedback":event}).json()
                self.assertEqual(r["state"],"completed")
                self.assertIn(r["channels"]["motion"],social.MOTIONS)
                self.assertIn(r["channels"]["face"],social.EXPRESSIONS)
                self.assertEqual(r["channels"]["voice"],cue)
                self.assertEqual(len(self.sent),3)
                self.assertEqual(self.sent.count("audio"),1)

    def test_four_correct_nods_once(self):
        with patch("app.audio_output.output",return_value={"uid":"buds"}), patch("app.audio_output.bluetooth") as audio:
            for event in ("first","guided","revised","breakthrough"):
                self.sent.clear()
                audio.reset_mock()
                r=self.client.post("/api/social/robot/reading-passed?output=bluetooth",
                    headers={"X-Writing-Feedback":event}).json()
                face="clever" if event in ("revised","breakthrough") else "smile"
                self.assertEqual(r["channels"],dict(motion="nod",face=face,voice="headphones"))
                self.assertEqual(self.sent,["011",social.EXPRESSIONS[face]])
                audio.assert_called_once()

    def test_missing_channel_reports_partial(self):
        with patch("app.audio_output.output",return_value=None):
            for params in ("?volume=0","?output=bluetooth"):
                r=self.client.post("/api/social/robot/reading-passed"+params).json()
                self.assertIsNone(r["channels"]["voice"])
                self.assertEqual(r["state"],"partial")
        with patch.dict("os.environ",{"WUKONG_PAUSE_MOTION":"1"}):
            r=self.client.post("/api/social/robot/reading-passed").json()
            self.assertEqual(r["channels"],dict(motion=None,face="smile",voice="pass_story"))
            self.assertEqual(r["state"],"partial")

    def test_reading_passed(self):
        result = self.client.post("/api/social/robot/reading-passed?volume=0")
        self.assertEqual(result.json()["finished"], ["nod", "smile", "muted"])
        self.assertEqual(self.sent, ["011","emo_007"])

    def test_transition_bluetooth_starts_before_pose_finishes(self):
        from threading import Event
        started, moved = Event(), Event()
        original = self.device
        def playback(*args):
            started.set()
            self.assertTrue(moved.wait(2))
        def device(path, body):
            if path == "/classroom-pose":
                self.assertTrue(started.wait(2))
            if path == "/command":
                moved.set()
            return original(path, body)
        with patch.object(self,"device",side_effect=device), patch("app.audio_output.output",return_value={"uid":"test"}), patch("app.audio_output.bluetooth",side_effect=playback) as play:
            result=self.client.post("/api/social/robot/teach-pass_ending?output=bluetooth").json()
            self.assertEqual(result["finished"],["thumbs_up","clever","headphones"])
            play.assert_called_once()
            self.assertNotIn("audio", self.sent)

    def test_structural_feedback(self):
        self.assertEqual(self.teach("label_fix").json()["finished"],["arm_invite","thinking","label_fix"])
        self.assertNotIn("action_005",self.sent)
        self.assertEqual(self.teach("pass_ending").json()["finished"],["thumbs_up","clever","pass_ending"])
        self.assertEqual(self.sent.count("action_005"),1)
        self.unsafe=True
        result=self.teach("pass_ending").json()
        self.assertEqual(result["finished"],["clever","pass_ending"])
        self.assertEqual(self.sent.count("action_005"),1)

    def test_greetings_and_encouragement_are_distinct(self):
        for prompt in ("start","finish","pass_ready","pass_point","pass_solo","pass_identify","pass_ending"):
            with self.subTest(prompt=prompt):
                self.sent.clear()
                result=self.teach(prompt).json()
                greeting=prompt in ("start","finish")
                self.assertEqual(self.sent.count("hello"),int(greeting))
                self.assertEqual(self.sent.count("action_005"),int(not greeting))
                self.assertNotIn("praise",self.sent)
                self.assertIn("arm_hello" if greeting else "thumbs_up",result["finished"])
        self.unsafe=True
        self.sent.clear()
        self.assertEqual(self.teach("pass_ready").json()["finished"],["smile","pass_ready"])
        self.assertEqual(self.sent,["audio","emo_007"])

    def test_stage_specific_praise(self):
        for prompt in ("story","draft","ready","model","point","example","explain","solo",
                       "identify","ending","revise","guide","fixed"):
            self.sent.clear()
            response = self.teach("pass_" + prompt)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(sum(x in [*social.ACTIONS.values(), *social.SDK_GESTURES.values()] for x in self.sent), 1)
            self.assertEqual(self.sent[-1 if prompt in ("guide","fixed") else 0], "audio")
            self.assertIn(self.sent[-2 if prompt in ("guide","fixed") else -1],social.EXPRESSIONS.values())
            self.assertEqual(response.json()["finished"][:-1],list(social.PRAISE["pass_"+prompt]))
        with patch("app.audio_output.output", return_value=None):
            self.sent.clear()
            response=self.client.post("/api/social/robot/teach-pass_ready?output=bluetooth")
            self.assertEqual(response.json()["finished"],["thumbs_up","smile","unavailable"])
            self.assertEqual(self.sent,["action_005","emo_007"])

    def test_gestures(self):
        for cue, seq in {"start":["audio","hello","emo_007"],"logic":["038","codemao13","audio"],"ending":["invite","codemao20","audio"],"scope":["invite","emo_032","audio"],"offer":["audio","038","codemao20"],
                         "story":["invite","w_basic_0010_1","audio"],"chat":["invite","codemao20","audio"],"return_ok":["011","emo_007","audio"],
                         "finish":["hello","emo_007","audio"]}.items():
            self.sent.clear()
            self.assertEqual(self.teach(cue).status_code,200)
            self.assertEqual(self.sent,seq)

    def test_smile_on_successful_retry(self):
        url="/api/social/robot/corrected-"
        self.assertEqual(self.client.post(url+"retell").status_code,422)
        self.assertEqual(self.client.post(url+"return_ok").status_code,200)
        self.assertEqual(self.sent,["011","emo_007","audio"])

    def test_head_actions_only_when_supported(self):
        self.unsafe=True
        for cue in ("reading-passed", "teach-offer", "corrected-return_ok"):
            self.assertTrue(self.client.post("/api/social/robot/"+cue).json()["headError"])
        self.assertTrue({"011", "038"}.isdisjoint(self.sent))

    def test_no_head_on_replay_or_observation_alert(self):
        for cue in ("pass_story", "offer", "teach-look_away", "logic"):
            self.client.post("/api/social/robot/"+cue)
        self.assertTrue({"011","038"}.isdisjoint(self.sent))

    def test_head_missing_receipt_is_not_retried(self):
        self.pending=True
        result=self.client.post("/api/social/robot/reading-passed?output=bluetooth&volume=0").json()
        self.assertTrue(result["headError"])
        self.assertEqual(self.sent.count("011"),1)

    def test_lan_classroom_actions(self):
        def limited(path, body):
            if path == "/classroom-pose":
                return {"angles": {str(i):20 for i in range(1,15)}}
            if path == "/capabilities":
                return {"actions": [{"id": x, "unsafe": False} for x in
                                    ("random_short4", "011", "017", "038", "action_005")],
                        "expressions": [{"id": "emo_007"}]}
            return self.device(path, body)
        with patch("app.usb_robot.selected",return_value=None), patch("app.social.exchange", side_effect=limited):
            for prompt in ["start", *social.PRAISE]:
                self.sent.clear()
                result = self.teach(prompt).json()
                self.assertTrue(result["motionPaused"])
                self.assertTrue(set(self.sent) <= {"audio","emo_007"})

    def test_wireless_catalog_fallback(self):
        original=self.device
        def limited(path,body):
            if path=="/capabilities":
                return {"actions":[],"expressions":[{"id":"emo_007"}]}
            return original(path,body)
        with patch("app.usb_robot.selected",return_value=None), patch("app.social.exchange",side_effect=limited):
            for cue in ("logic","ending"):
                expected = ["smile",cue] if cue == "logic" else ["arm_invite","smile",cue]
                self.assertEqual(self.teach(cue).json()["finished"], expected)
        self.assertEqual(self.sent,["emo_007","audio","invite","emo_007","audio"])

    def test_busy(self):
        self.busy=True
        self.assertEqual(self.teach("start").status_code,409)
        self.assertEqual(self.sent,[])

    def test_pending_stops_chain(self):
        self.pending=True
        self.assertEqual(self.teach("finish").status_code,502)
        self.assertEqual(self.sent,["hello","emo_007"])

    def test_unverified_arm_no_retry(self):
        original = self.device
        def failed(path,body):
            result = original(path,body)
            if "gesture" in result:
                result["poseVerified"] = False
            return result
        with patch.object(self,"device",side_effect=failed):
            r=self.teach("start").json()
        self.assertTrue(r["armError"])
        self.assertEqual(r["finished"],["smile","start"])
        self.assertEqual(self.sent,["audio","hello","emo_007"])

    def test_opening_lost_audio_receipt_preserves_wave(self):
        from threading import Event
        waved=Event()
        original=self.device
        def device(path,body):
            if path == "/classroom-pose":
                return dict(original(path,body), boundedPraise=True)
            if path == "/play-audio":
                self.assertTrue(waved.wait(2))
                raise ConnectionResetError()
            if path == "/command" and body.get("gesture") == "hello":
                waved.set()
            return original(path,body)
        with patch.object(self,"device",side_effect=device):
            result = self.teach("start").json()
        self.assertEqual(self.sent,["hello","emo_007"])
        self.assertEqual(result["channels"],dict(motion="arm_hello",face="smile",voice=None))
        self.assertTrue(result["deviceError"])
        self.assertEqual(result["state"],"partial")

    def test_failed_expression_does_not_silence_headphones(self):
        with patch("app.audio_output.output",return_value={"uid":"test"}),patch("app.audio_output.bluetooth") as play:
            self.pending=True
            response=self.client.post("/api/social/robot/teach-pass_explain?output=bluetooth").json()
            self.assertTrue(response["deviceError"])
            self.assertEqual(response["finished"],["headphones"])
            play.assert_called_once()
            self.pending=False
            next_step=self.client.post("/api/social/robot/teach-pass_solo?output=bluetooth").json()
            self.assertEqual(next_step["finished"],["thumbs_up","grin","headphones"])

    def test_offer_schedules_one_tilt_to_finish_after_voice(self):
        from threading import Event
        import io, wave
        release, started = Event(), Event()
        duration = []
        def audio(data, *args):
            with wave.open(io.BytesIO(data)) as clip:
                duration.append(clip.getnframes()/clip.getframerate())
            started.set()
            release.wait(2)
        def scheduled(futures, timeout):
            self.assertTrue(started.wait(1))
            self.assertNotIn("038",self.sent)
            self.assertGreater(timeout, 0)
            self.assertGreater(timeout + 3, duration[0])
            self.assertLess(timeout, duration[0])
            release.set()
        with patch("app.audio_output.output",return_value={"uid":"test"}), patch("app.audio_output.bluetooth",side_effect=audio), patch("concurrent.futures.wait",side_effect=scheduled) as pending:
            result=self.client.post("/api/social/robot/teach-offer?output=bluetooth").json()
            pending.assert_called_once()
            self.assertEqual(self.sent.count("038"),1)
            self.assertEqual(result["finished"],["tilt","blink","headphones"])

    def test_headphones_keep_expression_without_speaker(self):
        with patch("app.audio_output.output",return_value={"uid":"test"}),patch("app.audio_output.bluetooth") as play:
            result=self.client.post("/api/social/robot/teach-offer?output=bluetooth&volume=18")
            self.assertEqual(result.json()["finished"],["tilt","blink","headphones"])
            self.assertEqual(self.sent,["038","codemao20"])
            self.assertEqual(play.call_args.args[1:],(18,"test"))

    def test_disconnect_and_mute_never_call_speaker(self):
        with patch("app.audio_output.output",return_value=None):
            for query,expected in [("output=bluetooth","unavailable"),("volume=0","muted")]:
                r=self.client.post("/api/social/robot/test_voice?"+query)
                self.assertEqual(r.json()["finished"],[expected])
            self.assertFalse(self.sent)

    def test_wave_volume(self):
        from app.audio_output import scale
        import io,wave
        from array import array
        raw=(social.KB_PATH.parents[2]/"frontend/public/social/test_voice.wav").read_bytes()
        def peak(data):
            with wave.open(io.BytesIO(data)) as f:
                return max(map(abs,array("h",f.readframes(f.getnframes()))))
        self.assertGreater(peak(raw),0)
        self.assertEqual(peak(scale(raw,25)),peak(raw)//4)
        self.assertEqual(peak(scale(raw,0)),0)

    def test_origin(self):
        self.assertEqual(self.client.post("/api/social/robot/connect",
                         headers={"Origin":"https://example.com"}).status_code,403)

    def test_feedback(self):
        d=social.Draft(phase="story",marks={1,3,7,9},story="我们在群里聊天")
        self.assertEqual(social.suggestion(d),"chat")
        d.story="聚餐时朋友低头看手机"
        self.assertEqual(social.suggestion(d),"phone")
        d.phase="draft"
        d.effect="谈话变少"
        d.stance="negative"
        d.sentence="Social media reduces college students' study time."
        self.assertEqual(social.suggestion(d),"relation")
        d.sentence="Social media reduces face-to-face conversations among college students."
        self.assertEqual(social.suggestion(d),"ready")


class SharedAgent(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from app import db
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        database = patch.object(db, "DEFAULT_DB_PATH", Path(folder.name)/"test.db")
        database.start()
        self.addCleanup(database.stop)
        db.init_db()
        self.enterContext(patch.dict("os.environ", {"WUKONG_PAUSE_MOTION": "0"}))
        self.client = TestClient(app)
        self.draft = dict(phase="read",marks=[1,3,9])

    def step(self, trigger="writing_review", **kwargs):
        r=self.client.post("/api/agent/next-step",json=dict(unitId="unit-3",studentId="test",
            trigger=trigger, writing=self.draft, **kwargs))
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    @patch("app.llm_service.is_server_llm_configured",return_value=True)
    @patch("app.llm_service.call_chat_completion")
    def test_submissions(self, chat, configured):
        import json
        from app.writing_dialogue import SUBMISSION_GOALS
        from app.workshop import CUES
        for phase in SUBMISSION_GOALS:
            text = "My exam scores improved. I worked hard. I revised my notes."
            self.draft.update(phase="story" if phase==1 else "workshop",section=max(3,phase),
                story="群聊",effect="交流更多",marks=[1,3,7,9],text=text,
                previous=["Friends keep in touch.", "I shared photos."],sentence="Social media connects friends.")
            result=dict(kind="topic",quote="My exam scores",feedback="这是学习成绩，没有说明交流的变化。",question="和朋友的关系怎么变了？")
            if phase == 11:
                result["report"] = dict(thesis="偏题",argument1="没有社交经历",argument2="缺少另一角度",coherence="没有展开",ending="缺建议",language="时态一致")
            chat.return_value=(json.dumps(result),50,"fixture")
            wrong=self.step(writingAi=True)["widgetProps"]
            self.assertEqual(wrong["phase"],phase)
            self.assertIsNone(wrong["passCue"])
            self.assertEqual(wrong["submission"]["quote"],"" if phase==1 else "My exam scores")
            self.assertEqual(wrong["cue"],"review_topic")
            data=json.loads(chat.call_args.args[0][1]["content"])
            if phase==7:
                self.assertEqual(data["context"]["point"],self.draft["previous"][0])
                self.assertEqual(data["context"]["example"],self.draft["previous"][1])
            if phase==11:
                self.assertEqual(data["context"],{})
                self.assertEqual(data["format"]["paragraphs"],1)
                self.assertEqual(wrong["submission"]["report"],result["report"])
            result.update(kind="pass",quote="",feedback="写清了交流的变化。",question="")
            chat.return_value=(json.dumps(result),50,"fixture")
            if phase==11:
                self.assertEqual(self.step(writingAi=True)["widgetProps"]["cue"],"revise_length")
                self.draft["text"]="\n\n".join(["We talk with friends. "*7]*4)
            self.draft.update(text=self.draft["text"] if phase==11 else "Online groups connect classmates. We chat every week. Our friendship grows.")
            good=self.step(writingAi=True)["widgetProps"]
            self.assertEqual(good["phase"],phase+1)
            self.assertEqual(good["passCue"],"finish" if phase==11 else "pass_"+CUES[phase+1])
        chat.return_value=('{"kind":"pass"}',20,"fixture")
        response=self.client.post("/api/agent/next-step",json=dict(unitId="unit-3",studentId="test",trigger="writing_review",writing=self.draft,writingAi=True))
        self.assertEqual(response.status_code,502)

    def test_paragraph_quote_length_does_not_block_review(self):
        import json
        text = "However, my friends keep checking messages. " * 4
        self.draft.update(phase="workshop",section=8,text=text,marks=[1,3,7,9])
        with patch("app.llm_service.is_server_llm_configured",return_value=True), patch("app.llm_service.call_chat_completion") as chat:
            for kind in ("task", "pass"):
                chat.return_value=(json.dumps(dict(kind=kind,quote=text,feedback="有具体例子。",question="影响是什么？")),20,"fixture")
                review=self.step(writingAi=True)["widgetProps"]
                self.assertEqual(review["phase"],9 if kind=="pass" else 8)
                quote=review["submission"]["quote"]
                self.assertIn(quote,text)
                self.assertLessEqual(len(quote),100)
                self.assertEqual(bool(quote),kind=="task")

    def test_student_level_cannot_be_inferred_from_other_fields(self):
        answers=dict(topic="社交媒体", people="", scope="大学生社交生活", length="100–150词")
        self.draft.update(marks=[1,3,7,9], reading=answers)
        with patch("app.llm_service.is_server_llm_configured",return_value=True), patch("app.llm_service.call_chat_completion") as chat:
            chat.return_value=('{"topic":"","people":"","scope":"","length":""}',20,"test")
            for answer in ("students", "  Students. ", "ＳＴＵＤＥＮＴＳ", "学生", "在校学生", "high school students"):
                answers["people"]=answer
                props=self.step(writingAi=True)["widgetProps"]
                self.assertEqual(props["phase"],0, answer)
                self.assertIsNone(props["passCue"])
                self.assertEqual(props["readingEvidence"],{"people":"college students"})
                self.assertIn("college",props["readingFeedback"]["people"])
            for answer in ("university students","college students","大学生","students at university","undergraduates"):
                answers["people"]=answer
                self.assertEqual(self.step(writingAi=True)["widgetProps"]["phase"],1,answer)

    def test_reading_review(self):
        self.draft.update(marks=[1,3,7,9], story="unrelated draft",
            reading=dict(topic="社交平台", people="university students", scope="学业", length="100–150词"))
        with patch("app.llm_service.is_server_llm_configured",return_value=True), patch("app.llm_service.call_chat_completion") as chat:
            chat.return_value=('{"topic":"","people":"","scope":{"quote":"their social life","explanation":"social life 指社交生活，学业属于学习表现。"},"length":""}',20,"test")
            wrong=self.step(writingAi=True)
            self.assertEqual(wrong["widgetProps"]["phase"],0)
            self.assertIsNone(wrong["widgetProps"]["passCue"])
            self.assertEqual(wrong["widgetProps"]["readingFeedback"]["scope"],"social life 指社交生活，学业属于学习表现。")
            self.assertEqual(wrong["widgetProps"]["readingEvidence"],{"scope":"their social life"})
            chat.return_value=('{"topic":{"quote":"college students","explanation":"平台是举例。"},"people":{"quote":"invented","explanation":"注意限定词。"},"scope":"","length":{"quote":"150 words","explanation":"还有下限。"}}',20,"test")
            self.assertEqual(self.step(writingAi=True)["widgetProps"]["readingEvidence"],{
                "topic":"social media","people":"college students",
                "length":"at least 100 words but no more than 150 words"})
            self.assertNotIn("unrelated draft",str(chat.call_args))
            self.draft.update(marks=[])
            self.draft["reading"]["scope"]="人际交往"
            chat.return_value=('{"topic":"","people":"","scope":"","length":""}',20,"test")
            good=self.step(writingAi=True)
            self.assertEqual(good["widgetProps"]["phase"],1)
            self.assertEqual(good["widgetProps"]["passCue"],"pass_story")
            self.assertEqual(good["widgetProps"]["guidedMarks"],[1,3,7,9])
            self.assertEqual(good["metrics"]["source"],"llm")
            chat.return_value=('{}',20,"test")
            res=self.client.post("/api/agent/next-step",json=dict(unitId="unit-3",studentId="test",
                trigger="writing_review",writing=self.draft,writingAi=True))
            self.assertEqual(res.status_code,502)

    def test_adaptive_and_isolated(self):
        first=self.step()
        self.assertEqual(first["robotAction"]["deviceCue"],"scope")
        second=self.step()
        self.assertEqual(second["robotAction"]["deviceCue"],"scope_help")
        self.assertEqual(second["scaffoldLevel"],"high")
        self.assertEqual(second["widgetProps"]["cue"],second["robotAction"]["deviceCue"])
        self.draft["marks"].append(7)
        third=self.step()
        self.assertEqual(third["widgetProps"]["phase"],1)
        self.assertEqual(third["knowledgeProgress"][0]["attempts"],3)
        self.assertEqual(third["robotAction"]["action"],"idle")
        m=self.client.get("/api/memory/test?unitId=unit-3").json()
        self.assertEqual(m["knowledgeProgress"],third["knowledgeProgress"])
        self.assertNotIn("writing_scope",self.client.get("/api/memory/test").json()["kpMastery"])
        other=self.client.post("/api/agent/next-step",json={"unitId":"unit-1","studentId":"test"}).json()
        self.assertNotEqual(other["widgetType"],"writing_card")
        self.assertEqual(len(other["knowledgeProgress"]),6)

    def test_model_opt_in_and_constraint(self):
        self.draft.update(phase="draft",marks=[1,3,7,9],story="private example",effect="kept in touch",
                          stance="positive",sentence="Social media helps college students stay connected.")
        with patch("app.llm_service.is_server_llm_configured",return_value=True),patch("app.llm_service.call_chat_completion") as chat:
            self.assertEqual(self.step()["robotAction"]["deviceCue"],"ready")
            chat.assert_not_called()
            chat.return_value=("relation",12,"test")
            self.assertEqual(self.step(writingAi=True)["metrics"]["source"],"llm")
            self.assertNotIn("private example",str(chat.call_args))
            chat.return_value=("wave",1,"test")
            self.assertEqual(self.step(writingAi=True)["robotAction"]["deviceCue"],"ready")
            self.assertEqual(self.step("writing_confirm")["widgetProps"]["phase"],3)

    def test_guided_reading_is_not_independent_mastery(self):
        self.step()
        guided=self.step("writing_guide")
        self.assertEqual(guided["widgetProps"]["guidedMarks"],[1,3,7,9])
        self.assertEqual(guided["widgetProps"]["phase"],1)
        self.assertEqual(guided["knowledgeProgress"][0]["status"],"improving")
        self.assertEqual(guided["knowledgeProgress"][0]["attempts"],1)

    def test_guidance_requires_explanation_and_contrast(self):
        def ask(answer,first="",retry=False):
            r=self.client.post("/api/social/guidance",json=dict(
                section=7,answer=answer,first=first,retry=retry,
                context=["Online groups help friends stay close.","My friends and I shared photos."]))
            self.assertEqual(r.status_code,200)
            return r.json()
        self.assertEqual(ask("我们分享了照片")["cue"],"retell")
        self.assertEqual(ask("我们分享照片",retry=True)["cue"],"impact")
        self.assertEqual(ask("朋友的考试成绩更好了")["cue"],"off_topic")
        self.assertEqual(ask("不知道")["cue"],"vague")
        first="我们更了解彼此的生活，关系更亲近"
        self.assertTrue(ask(first)["accepted"])
        self.assertFalse(ask(first,first)["accepted"])
        self.assertFalse(ask("我们会更亲近",first)["accepted"])
        self.assertTrue(ask("我们会越来越疏远",first)["accepted"])

    def test_model_guidance_uses_context_without_rule_gate(self):
        import json
        dialogue = dict(intent="reply", question="在哪儿？", draft={"story":"我们约饭"},
                        history=[dict(question="和谁？", answer="室友")],
                        llmOverride={"apiKey":"fake-key"})
        payload = dict(section=1, answer="校", dialogue=dialogue)
        with patch("app.social.exchange") as device, patch("app.llm_service.call_chat_completion") as call:
            call.return_value = ('{"event":"","impact":"","action":"ask","feedback":"在校园里。","question":"怎么约的？"}', 1, "test")
            result = self.client.post("/api/social/guidance", json=payload).json()
            self.assertEqual(result["question"], "怎么约的？")
            body = call.await_args.args[0][1]["content"]
            self.assertNotIn("fake-key", body)
            self.assertEqual(json.loads(body)["history"], dialogue["history"])
            call.return_value = ('{"action":"execute","feedback":"无效"}', 1, "test")
            self.assertEqual(self.client.post("/api/social/guidance", json=payload).status_code, 502)
            device.assert_not_called()

    def test_explanation_stops_on_evidence_not_turn_count(self):
        import json
        question = "这件事怎样改变了你们的交流？"
        dialogue = dict(intent="reply", question=question, history=[],
                        llmOverride={"apiKey":"fake-key"})
        data = dict(section=7, answer="能发现共同兴趣", dialogue=dialogue)
        with patch("app.llm_service.call_chat_completion") as chat:
            def reply(**fields):
                result = dict(action="ask", feedback="把变化接在例子后面。", question="有什么具体兴趣？")
                chat.return_value = (json.dumps({**result, **fields}), 1, "test")
                return self.client.post("/api/social/guidance", json=data).json()
            self.assertEqual(reply(link="共同兴趣")["action"], "resume")
            self.assertEqual(reply(link="未提过的事")["action"], "ask")
            repeated = reply(question=question)
            self.assertTrue(repeated["stop"])
            self.assertEqual(repeated["question"], "")
            self.assertNotEqual(repeated["action"], "resume")
            dialogue["history"] = [dict(question=question,answer="又发了照片")]*3
            self.assertEqual(reply(question="聊天内容有何改变？")["action"], "ask")
            self.assertTrue(reply(action="correct",repeated=True)["stop"])

    def test_story_stops_with_grounded_event_and_impact(self):
        import json
        data = dict(section=1, answer="游戏里的趣事", dialogue=dict(intent="reply",
            history=[dict(question="做了什么", answer="分享食物的图片"), dict(question="影响", answer="频率变高然后话题也更多元")],
            llmOverride={"apiKey":"fake-key"}))
        decision = dict(event="分享食物的图片", impact="频率变高然后话题也更多元",
                        action="ask", feedback="还想了解细节", question="游戏里发生了什么？")
        with patch("app.llm_service.call_chat_completion") as call:
            for impact, action in [(decision["impact"], "resume"), ("没说过的内容", "ask"), ("", "ask")]:
                if action == "ask":
                    data["dialogue"]["history"] = data["dialogue"]["history"][:1]
                decision["impact"] = impact
                call.return_value = (json.dumps(decision), 1, "test")
                result = self.client.post("/api/social/guidance", json=data).json()
                self.assertEqual(result["action"], action)
                if action == "resume":
                    self.assertFalse(result["question"])
                    self.assertIn("话题", result["feedback"])

    def test_start_ignores_stale_answers(self):
        import json
        data = dict(section=1, answer="旧输入", dialogue=dict(intent="start",
            history=[dict(question="旧问题", answer="旧回答")], ideas=["旧想法"],
            llmOverride={"apiKey":"fake-key"}))
        with patch("app.llm_service.call_chat_completion") as call:
            call.return_value = ('{"action":"ask","feedback":"想一想","question":"做了什么？"}', 1, "test")
            self.assertEqual(self.client.post("/api/social/guidance", json=data).status_code, 200)
            body = json.loads(call.await_args.args[0][1]["content"])
            self.assertEqual(body["history"], [])
            self.assertNotIn("旧", str(body))

    @patch("app.llm_service.is_server_llm_configured",return_value=True)
    @patch("app.llm_service.call_chat_completion")
    def test_role_review(self,chat,configured):
        import json
        rows=["Phones can interrupt conversations.","My roommate watches videos.","She keeps scrolling.","We stop talking because nobody listens."]
        self.draft.update(phase="workshop",section=9,previous=[" ".join(rows)],text="P,Ex,Ev,Ev")
        roles=["P","Ev","Ev","Ex"]
        chat.return_value=(json.dumps({"rows":[dict(role=r,why="说明"+str(i)) for i,r in enumerate(roles)]}),5,"fixture")
        result=self.step(writingAi=True)["widgetProps"]
        self.assertEqual(result["phase"],9)
        self.assertIsNone(result["passCue"])
        self.assertEqual([i["index"] for i in result["roleIssues"]],[1,3])
        self.assertEqual(result["roleIssues"][1]["why"],"说明3")
        self.draft["text"]=",".join(roles)
        self.assertEqual(self.step(writingAi=True)["widgetProps"]["phase"],10)
        chat.return_value=('{"rows":[]}',5,"fixture")
        response=self.client.post("/api/agent/next-step",json=dict(unitId="unit-3",studentId="test",trigger="writing_review",writing=self.draft,writingAi=True))
        self.assertEqual(response.status_code,502)

    def test_workshop_revision(self):
        self.draft.update(phase="workshop",section=7,
            previous=["Social media brings friends together.","We send photos every week."],
            guidedEffect="我们更了解彼此的生活，关系更亲近")
        for text,cue in [
            ("We send photos every week.","repeat_example"),
            ("The exam was easy.","off_topic"),
            ("This makes friends drift apart.","conflict"),
            ("The photos help us understand each other better.","solo")]:
            self.draft["text"]=text
            result=self.step()
            self.assertEqual(result["robotAction"]["deviceCue"],cue)
            self.assertEqual(result["widgetProps"]["phase"],8 if cue=="solo" else 7)
