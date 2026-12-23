import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from app import db, llm_service
from app.main import app
from app.speaking_dialogue import UNIT
from fastapi.testclient import TestClient

FULL = (
    "From the Main Gate, go straight to Central Plaza. Library Terrace has stairs. "
    "Market Ramp and Glass Hall are step-free. Glass Hall is ten seconds faster "
    "but forty meters longer than Market Ramp. I'd take Market Ramp."
)


class WelcomeTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(db, "DEFAULT_DB_PATH", Path(folder) / "test.db"))
        self.enterContext(patch.object(llm_service, "is_server_llm_configured", return_value=False))
        self.client = self.enterContext(TestClient(app))
        self.student = "volunteer"
        self.start()

    def start(self, scenario=None):
        self.s = self.client.post(
            "/api/speaking/sessions", json={"studentId": self.student, "scenarioId": scenario}
        ).json()
        self.path = "/api/speaking/sessions/" + self.s["sessionId"] + "/input"

    def send(self, kind, **kw):
        res = self.client.post(
            self.path,
            json=dict(studentId=self.student, version=self.s["sessionVersion"], type=kind, **kw),
        )
        self.assertEqual(res.status_code, 200, res.text[:300])
        self.s = res.json()

    @property
    def d(self):
        return self.s["currentDirective"]

    def ack(self, status="completed", old=None):
        self.send("receipt", directiveId=old or self.d["directiveId"], status=status)

    def finish_lines(self):
        for _ in range(5):
            if self.s["floorOwner"] != "robot":
                return
            for status in ("sent", "running", "completed"):
                self.ack(status)
        self.fail("robot never returned the floor")

    def ready(self):
        self.send("ready")
        self.finish_lines()

    def say(self, text, **kw):
        self.send("asr_final", text=text, speechId=kw.pop("speechId", uuid4().hex), **kw)

    def dispatch(self):
        return self.client.post(
            self.path.replace("/input", "/robot"),
            headers={"Origin": "http://127.0.0.1:5173", "X-Classroom": "speaking"},
            json=dict(studentId=self.student, version=self.s["sessionVersion"], directiveId=self.d["directiveId"]),
        )

    def test_negated_routes_are_not_positive_evidence(self):
        self.ready()
        self.say("Glass Hall isn't step-free.")
        self.assertTrue(self.s["expressedFacts"]["H.stairs"]["value"])
        self.assertFalse(self.s["expressedFacts"]["H.stairs"]["correct"])
        self.assertEqual(self.s["pendingClarification"], "verify")
        self.start()
        self.ready()
        self.say("Market Ramp isn't any shorter than Glass Hall.")
        self.assertNotIn("farther", self.s["expressedFacts"])
        self.assertEqual(self.d["intent"], "ask_clarification")
        self.assertIsNone(self.s["chosenRoute"])

    def test_device_claim_and_duplicate(self):
        self.send("ready")
        def play(d):
            state = self.client.get(self.path[:-6], params={"studentId":self.student}).json()
            self.assertEqual(state["currentDirective"]["status"], "running")
            self.assertEqual(self.client.post(self.path, json=dict(
                studentId=self.student, version=state["sessionVersion"], type="receipt",
                directiveId=d["directiveId"], status="completed")).status_code, 409)
            return {"voice":"completed", "directiveId": d["directiveId"]}
        with patch("app.speaking_robot.perform", side_effect=play) as perform:
            result = self.dispatch()
            self.assertEqual(result.status_code, 200)
            self.assertEqual(self.dispatch().status_code, 409)
            perform.assert_called_once()
        self.assertEqual(result.json()["needsShown"], 1)
        self.assertEqual(result.json()["dialogue"][0]["id"], self.d["directiveId"])

    def test_device_failure_keeps_turn(self):
        self.send("ready")
        old = self.d["directiveId"]
        with patch("app.speaking_robot.perform", return_value={"error": "unconfirmed"}):
            self.s = self.dispatch().json()
        self.assertEqual(self.s["needsShown"], 0)
        self.assertFalse(self.s["dialogue"])
        self.assertEqual(self.d["status"], "failed")
        self.ack("retry")
        self.assertNotEqual(self.d["directiveId"], old)

    def test_device_silent_request_never_moves(self):
        self.ready()
        self.say("I'd take this one.")
        calls = []
        def bridge(path, body=None):
            calls.append((path, body))
            return {"service":"wukong-agent", "ok":True, "actionPlaying":False, "result":"completed"}
        with patch("app.usb_robot.selected", return_value=None), patch("app.wifi_robot.exchange", side_effect=bridge):
            self.s = self.dispatch().json()
        self.assertEqual(self.d["device"]["voice"], "silent")
        self.assertEqual([x[0] for x in calls], ["/health", "/status", "/command"])
        self.assertEqual(calls[-1][1]["action"], "none")
        self.assertEqual(self.s["floorOwner"], "student")

    def test_full_and_independent_choice(self):
        for scenario, route in [("A", "R"), ("B", "H")]:
            self.start(scenario)
            self.ready()
            self.say(FULL)
            self.assertEqual(self.s["chosenRoute"], route, self.s["issues"])
            self.assertEqual(self.s["recommendedRoute"], "R")
            self.assertNotIn("request_turn", [d["intent"] for d in self.s["trace"]])
            self.finish_lines()
            self.assertEqual(self.s["retellIndex"], 4)
            self.assertEqual([d["mapFocus"] for d in self.s["trace"][-3:]], ["P", route, "D"])
            self.assertIsNone(self.s["confirmedRoute"])
            self.say("That's right.")
            self.assertFalse(self.s["completed"])
            self.finish_lines()
            self.assertTrue(self.s["completed"])
            self.assertEqual(self.s["confirmedRoute"], route)
            self.ack()
        self.assertEqual(len(self.history()), 2)

    def history(self):
        return self.client.get("/api/speaking/history", params={"studentId": self.student}).json()

    def test_point_and_yield(self):
        for route, name in [("R", "Market Ramp"), ("H", "Glass Hall"), (None, "Which route")]:
            self.start()
            self.ready()
            self.send("point", pointing=route)
            self.say("I'd take this one.")
            self.assertEqual(self.d["intent"], "request_turn")
            self.assertFalse(self.d["allowSpeech"])
            self.assertIsNone(self.s["recommendedRoute"])
            self.say("Go ahead.")
            self.assertIn(name, self.d["utteranceEn"])
        self.finish_lines()
        self.send("point", pointing="H")
        self.say("I'd take this one via Market Ramp.")
        self.assertIsNone(self.s["candidate"])
        self.assertIsNone(self.s["recommendedRoute"])

    def test_retract_and_listen(self):
        self.ready()
        self.say("I'd take this one.")
        old = self.d["directiveId"]
        self.send("speech_start")
        self.assertFalse(self.d["allowSpeech"])
        self.say("I mean Market Ramp.", continuing=True)
        self.assertIsNone(self.s["pendingClarification"])
        self.say(FULL)
        self.ack(old=old)
        self.assertEqual(self.s["chosenRoute"], "R")
        self.assertFalse(any(d["intent"] == "ask_clarification" for d in self.s["trace"]))

    def test_invites(self):
        for line in [
            "Let's look at the map together.",
            "Let me show you the way.",
            "We can check the campus map here.",
        ]:
            self.start()
            self.ready()
            self.say(line)
            self.assertEqual(self.d["intent"], "accept_shared_map")

    def test_stairs(self):
        self.ready()
        self.say("The left path has stairs.")
        self.assertIn("顾虑", self.d["reason"])
        self.assertTrue(self.s["expressedFacts"]["T.stairs"]["correct"])
        self.say("I'd take the left path.")
        self.say("Go ahead.")
        self.assertIn("stairs", self.d["utteranceEn"])
        self.assertIsNone(self.s["chosenRoute"])

    def test_wrong_direction_gap_and_revision(self):
        for error in ["twenty seconds faster", "ten seconds slower"]:
            self.start()
            self.ready()
            self.say(FULL.replace("ten seconds faster", error))
            self.assertEqual(self.s["pendingClarification"], "verify")
            self.say("Go ahead.")
            self.assertNotIn("10", self.d["utteranceEn"])
            self.assertIn("times", self.d["utteranceEn"])
            self.finish_lines()
            self.say("Actually Glass Hall is ten seconds quicker than Market Ramp.")
            self.assertTrue(self.s["corrected"])
            self.assertEqual(self.s["chosenRoute"], "R")

    def test_retell_repair(self):
        self.ready()
        self.say(FULL)
        self.finish_lines()
        self.say("No, you missed Central Plaza.")
        self.assertEqual(self.s["phase"], "clarify")
        self.finish_lines()
        self.say("Go via Central Plaza then take the middle path through Market Ramp.")
        self.finish_lines()
        self.assertIsNone(self.s["confirmedRoute"])
        self.say("Yes, that's correct.")
        self.finish_lines()
        self.assertTrue(self.s["completed"])
        self.assertEqual(sum(d["intent"] == "decide_and_retell" for d in self.s["trace"]), 8)

    def test_original_pronouns(self):
        self.ready()
        self.say(
            "We're here at the Main Gate. Go straight to Central Plaza. The path on the left is the shortest, but it has stairs."
        )
        self.say("The middle path goes via Market Ramp. It's step-free and about three hundred metres.")
        self.say(
            "The path on the right goes through Glass Hall. It has no stairs either, but it's a longer walk."
        )
        self.send("point", pointing="R")
        self.say("Of the two, I'd take this one.")
        self.say("Go ahead.")
        self.finish_lines()
        self.say(
            "Yes. Take the middle path via Market Ramp. The route through Glass Hall is a bit quicker, though."
        )
        self.assertIn("time", self.d["utteranceEn"])
        self.finish_lines()
        self.say("It's only ten seconds quicker than the ramp route.")
        self.assertEqual(self.s["chosenRoute"], "R", self.s["issues"])
        self.finish_lines()
        self.say("Yes, that's right.")
        self.finish_lines()
        self.assertTrue(self.s["completed"])

    def test_distinct_missing_information_priorities(self):
        for scenario, key in [("A", "distance"), ("B", "time")]:
            self.start(scenario)
            self.ready()
            self.say(
                "Walk to Central Plaza. The left route has steps. The other two are step-free. I'd take Market Ramp."
            )
            self.assertEqual(self.s["pendingClarification"], key)
            self.assertIsNone(self.s["chosenRoute"])

    def test_interrupted_and_uncertain(self):
        self.send("ready")
        self.ack("sent")
        self.ack("running")
        self.ack("cancelled")
        self.ack()
        self.assertEqual(self.s["needsShown"], 0)
        self.ack("retry")
        self.finish_lines()
        self.say(FULL, confidence=0.2)
        self.assertFalse(self.s["expressedFacts"])
        self.say("Your turn.")
        self.assertIn("again", self.d["utteranceEn"])
        self.finish_lines()
        self.say(FULL)
        self.assertEqual(self.s["chosenRoute"], "R")

    def test_standard_case_history_and_scaffold(self):
        self.ready()
        self.say("Let's look at the map together.")
        self.finish_lines()
        self.say("Go straight to Central Plaza. The path on the left is the shortest but it has stairs.")
        self.say("The middle path via Market Ramp is step-free.")
        self.say("The right path through Glass Hall has no stairs either.")
        self.send("point", pointing="R")
        self.say("Of the two, I'd take this one.")
        self.say("Go ahead.")
        self.finish_lines()
        self.say("Yes. Take the middle path via Market Ramp.")
        self.assertIn("less walking", self.d["utteranceEn"])
        self.finish_lines()
        self.say("Glass Hall is forty meters farther but a bit quicker.")
        self.assertIn("time", self.d["utteranceEn"])
        self.finish_lines()
        self.send("pause")
        self.assertIsNone(self.s["hint"])
        self.say("Can you help me?")
        self.assertEqual(self.s["hint"], "… seconds quicker than …")
        self.say("It's only ten seconds quicker than the ramp route.")
        self.assertIsNone(self.s["hint"])
        self.finish_lines()
        self.say("That's right.")
        self.finish_lines()
        self.assertTrue(self.s["completed"], self.s["issues"])
        self.assertIn(self.s["rounds"], range(6, 9))
        self.assertEqual(self.s["scaffoldUsage"], 1)
        self.assertEqual(
            self.history()[0]["learningEvidence"]["time_comparison"]["performance"], "assisted"
        )
        self.start()
        self.assertTrue(self.s["advanced"])
        self.assertEqual(self.s["scenarioId"], "B")
        self.assertIn("先独立尝试", "".join(self.s["plan"]))
        self.ready()
        self.say(FULL)
        self.finish_lines()
        self.say("Exactly.")
        self.finish_lines()
        self.assertEqual(
            self.history()[0]["learningEvidence"]["time_comparison"]["performance"], "independent"
        )
        self.assertEqual(self.client.get("/api/memory/volunteer?unitId=" + UNIT).json()["history"], [])
        self.student = "other"
        self.assertFalse(self.history())

    def test_failed_duplicate_echo_and_late_receipts(self):
        self.send("ready")
        old = self.d["directiveId"]
        self.ack()
        self.ack("sent")
        self.ack("running")
        self.assertTrue(self.s["robotBusySpeaking"])
        self.say("That's right.", speechId=77)
        self.ack("failed")
        self.assertEqual(self.s["needsShown"], 0)
        self.ack("retry")
        self.assertNotEqual(old, self.d["directiveId"])
        self.ack(old=old)
        self.finish_lines()
        self.say(FULL, speechId=77)
        self.assertFalse(self.s["expressedFacts"])
        self.say("The left path has stairs.", speechId=2)
        version = self.s["sessionVersion"]
        self.say(FULL, speechId=2)
        self.assertEqual(version, self.s["sessionVersion"])
        stale = {"studentId": self.student, "type": "pause", "version": 0}
        self.assertEqual(self.client.post(self.path, json=stale).status_code, 409)
        self.assertEqual(
            self.client.post(self.path, json={**stale, "studentId": "other"}).status_code, 404
        )

    def test_public_events(self):
        self.ready()
        sid = self.s["sessionId"]

        def post(kind, student="volunteer", confidence=1, speech=1):
            r = self.client.post(
                "/api/events",
                json={
                    "type": kind,
                    "source": "audio",
                    "t": 0,
                    "detected_t": 0,
                    "studentId": student,
                    "sessionId": sid,
                    "confidence": confidence,
                    "data": {"text": FULL, "speech_id": speech},
                },
            )
            self.assertTrue(r.json()["ok"])
            self.s = self.client.get("/api/speaking/sessions/" + sid + "?studentId=volunteer").json()

        post("asr_final", "other")
        post("asr_partial", speech=2)
        post("asr_final", confidence=0.2, speech=2)
        self.assertFalse(self.s["expressedFacts"])
        post("asr_final", speech=3)
        self.assertEqual(self.s["chosenRoute"], "R")
        post("asr_final", speech=3)
        self.assertEqual(len(self.s["dialogue"]), 3)

    def test_model_and_fallback(self):
        self.ready()
        with (
            patch.object(llm_service, "is_server_llm_configured", return_value=True),
            patch.object(llm_service, "call_chat_completion") as call,
        ):
            call.return_value = ('{"invite":true}', 1, "fixture")
            self.say("Care to join me over here?")
            self.assertEqual(self.s["engine"], "model")
            self.finish_lines()
            call.return_value = ('{"html":"<script>"}', 1, "fixture")
            self.say(FULL)
            self.assertEqual(self.s["engine"], "rules_fallback")
            self.assertEqual(self.s["chosenRoute"], "R")

    def test_isolation(self):
        self.assertEqual(
            self.client.post(
                "/api/speaking/sessions", json={"studentId": self.student, "source": "real"}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/agent/next-step",
                json={"unitId": UNIT, "trigger": "initial", "studentId": self.student},
            ).status_code,
            422,
        )
        self.assertEqual(self.client.post("/api/memory/volunteer/reset?unitId=" + UNIT).status_code, 422)
        self.assertEqual(
            self.client.put(
                "/api/memory/volunteer?unitId=" + UNIT, json={"sharedContext": {}, "individualNotes": {}}
            ).status_code,
            422,
        )
        conn = db.get_connection()
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT count(*) FROM student_memory").fetchone()[0], 0)

    def test_listening_requests_preserve_state_without_irrelevant_scaffold(self):
        self.ready()
        # Invite to look at the map -> robot says "Sure." (minimal ack).
        # Asking to repeat after "Sure." must repeat the substantive need, not "Sure.".
        self.say("Let me show you the way.")
        self.finish_lines()
        # Student first shares part of the route explanation so we can verify facts are preserved.
        self.say("Go straight to Central Plaza. Library Terrace has stairs.")
        facts_before = dict(self.s["expressedFacts"])
        phase_before = self.s["phase"]

        cases = [
            ("Could you say that again?", "repeat_utterance", 1.0, "Student Center"),
            ("Could you repeat that?", "repeat_utterance", 1.0, "avoid stairs"),
            ("Sorry, I didn't catch that.", "repeat_utterance", 1.0, "shorter walk"),
            ("Could you speak more slowly?", "repeat_utterance", 0.78, "avoid stairs"),
            ("Where did you say you wanted to go?", "repeat_utterance", 0.88, "Student Center"),
            ("What do you mean by step-free?", "explain_meaning", 0.85, "no stairs or steps"),
        ]
        for utterance, expected_intent, expected_rate, expected_substr in cases:
            self.say(utterance)
            self.assertEqual(self.d["intent"], expected_intent, utterance)
            self.assertAlmostEqual(self.d["speechRate"], expected_rate, places=2)
            self.assertIn(expected_substr, self.d["utteranceEn"])
            self.assertIsNone(self.s["hint"])
            self.assertEqual(self.s["scaffoldExposure"], 0)
            self.assertEqual(self.s["expressedFacts"], facts_before)
            self.assertEqual(self.s["phase"], phase_before)
            self.finish_lines()

        # After listening repair, student can resume seamlessly and complete the route.
        self.say(
            "Market Ramp and Glass Hall are step-free. Glass Hall is ten seconds faster "
            "but forty meters longer than Market Ramp. I'd take Market Ramp."
        )
        self.assertEqual(self.s["chosenRoute"], "R", self.s["issues"])
        self.finish_lines()
        # Requesting repeat during retell confirmation keeps retellIndex == 4 and chosenRoute intact.
        self.say("Could you speak more slowly?")
        self.assertEqual(self.d["intent"], "repeat_utterance")
        self.assertAlmostEqual(self.d["speechRate"], 0.78, places=2)
        self.assertIn("Market Ramp", self.d["utteranceEn"])
        self.assertEqual(self.s["retellIndex"], 4)
        self.assertEqual(self.s["chosenRoute"], "R")
        self.finish_lines()
        self.assertEqual(self.d["expectedNext"], ["confirm_or_correct"])
        self.say("That's right.")
        self.finish_lines()
        self.assertTrue(self.s["completed"])

    def test_listening_p2_avoid_destination_and_clarification_rephrase(self):
        self.ready()
        # 1. "What do you need to avoid?" -> repeat_part / avoid
        self.say("What do you need to avoid?")
        self.assertEqual(self.d["intent"], "repeat_utterance")
        self.assertIn("avoid stairs", self.d["utteranceEn"])
        self.assertIsNone(self.s["hint"])
        self.finish_lines()

        # 2. Both "What is your destination?" and "What's your destination?" -> repeat_part / destination (not explain_meaning)
        for q in ("What is your destination?", "What's your destination?"):
            self.say(q)
            self.assertEqual(self.d["intent"], "repeat_utterance", q)
            self.assertIn("Student Center", self.d["utteranceEn"], q)
            self.assertIsNone(self.s["hint"])
            self.finish_lines()

        # 3. During active clarification (verify time mismatch & reference), "rephrase" rephrases
        # the current clarification question instead of falling back to opening needs.
        self.say(
            "Go straight to Central Plaza. Library Terrace has stairs. "
            "Market Ramp and Glass Hall are step-free. "
            "Glass Hall is twenty seconds slower and forty meters farther than Market Ramp."
        )
        self.say("Go ahead.")
        self.finish_lines()
        self.assertEqual(self.s["asked"], "verify")
        self.say("Could you say that in another way?")
        self.assertEqual(self.d["intent"], "explain_meaning")
        self.assertIn("double-check", self.d["utteranceEn"].lower())
        self.assertNotIn("I want to go to the Student Center", self.d["utteranceEn"])
        self.finish_lines()

    def test_observation_events_during_playback_do_not_cause_409(self):
        self.send("ready")
        did = self.d["directiveId"]
        self.send("receipt", directiveId=did, status="sent")
        self.send("receipt", directiveId=did, status="running")
        version_before = self.s["sessionVersion"]

        sid = self.s["sessionId"]
        # Concurrent perception observation arrives mid-playback via /api/events
        for ev_type, data in [
            ("gaze_change", {"to": "pad"}),
            ("behavior_start", {"behavior": "looking_at_map"}),
        ]:
            res = self.client.post(
                "/api/events",
                json={
                    "studentId": self.student,
                    "sessionId": sid,
                    "type": ev_type,
                    "source": "video",
                    "t": 1.0,
                    "detected_t": 1.1,
                    "confidence": 0.9,
                    "data": data,
                },
            )
            self.assertEqual(res.status_code, 200)

        # Submitting completed receipt with the pre-observation version must NOT 409!
        r = self.client.post(
            f"/api/speaking/sessions/{sid}/input",
            json={
                "studentId": self.student,
                "version": version_before,
                "type": "receipt",
                "directiveId": did,
                "status": "completed",
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.s = r.json()
        self.assertEqual(self.s["needsShown"], 1)

    def test_llm_override_passthrough_and_fallback(self):
        self.ready()
        override = {
            "apiBaseUrl": "https://api.deepseek.com/v1",
            "apiKey": "sk-unit2-passthrough-test",
            "model": "deepseek-flash",
        }
        captured = {}

        async def fake_completion(messages, override=None, **kwargs):
            captured["override"] = override
            return '{"plaza": true, "named": ["R"]}', 12.0, "deepseek-flash"

        with (
            patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}, clear=False),
            patch.object(
                llm_service,
                "is_server_llm_configured",
                side_effect=lambda ov=None: bool(llm_service.resolve_llm_config(ov)[1]),
            ),
            patch.object(llm_service, "call_chat_completion", side_effect=fake_completion),
        ):
            self.say("Walk ahead to the square.", llmOverride=override)
            self.assertEqual(self.s["engine"], "model")
            self.assertIsNotNone(captured["override"])
            self.assertEqual(captured["override"].apiKey, "sk-unit2-passthrough-test")
            self.assertTrue(self.s["expressedFacts"]["plaza"]["value"])

        # Fallback when overridden LLM call fails
        with (
            patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}, clear=False),
            patch.object(
                llm_service,
                "is_server_llm_configured",
                side_effect=lambda ov=None: bool(llm_service.resolve_llm_config(ov)[1]),
            ),
            patch.object(llm_service, "call_chat_completion", side_effect=httpx.ConnectError("offline")),
        ):
            self.say("Library Terrace has stairs.", llmOverride=override)
            self.assertEqual(self.s["engine"], "rules_fallback")
            self.assertTrue(self.s["expressedFacts"]["T.stairs"]["value"])
