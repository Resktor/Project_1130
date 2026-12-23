import base64
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import db, llm_service, social, wukong_transport
from app.main import app
from app.schemas import LlmOverride


class UnifiedMergeTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.student_id = "stu_merge_test_tmp"
        self.dummy_audio = base64.b64encode(b"RIFF" + b"\x00" * 512).decode()
        self.client.post(f"/api/memory/{self.student_id}/reset")

    def tearDown(self):
        conn = db.get_connection()
        try:
            for tbl in ("student_memory", "speech_attempts", "events", "latency_metrics", "step_history"):
                conn.execute(
                    f"DELETE FROM {tbl} WHERE student_id IN (?, ?)",
                    (self.student_id, f"unit-3:{self.student_id}"),
                )
            conn.commit()
        finally:
            conn.close()

    def test_units_registry_endpoint(self):
        res = self.client.get("/api/units")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["defaultUnitId"], "unit-3")
        by_id = {u["unitId"]: u for u in data["units"]}
        self.assertEqual(by_id["unit-3"]["moduleType"], "writing")
        self.assertTrue(by_id["unit-3"]["isDefault"])
        self.assertEqual(by_id["unit-1"]["moduleType"], "listening_speaking")

    def test_shared_device_lock_and_wukong_status(self):
        self.assertIs(social.lock, wukong_transport.device_lock)
        with patch.object(wukong_transport, "_exchange", side_effect=FileNotFoundError()):
            res = self.client.get("/api/wukong/status")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["connected"], False)
            self.assertEqual(res.json()["transport"], "virtual")

    def test_local_llm_placeholder_key_without_affecting_cloud(self):
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "", "DEEPSEEK_BASE_URL": "https://api.deepseek.com/v1"}, clear=False):
            self.assertFalse(llm_service.is_server_llm_configured())
            # Local/LAN custom URL without API key auto-uses placeholder key
            local_override = LlmOverride(apiBaseUrl="http://127.0.0.1:11434/v1", model="qwen2.5:14b")
            self.assertTrue(llm_service.is_server_llm_configured(local_override))
            lan_override = LlmOverride(apiBaseUrl="http://192.168.1.50:8000/v1", model="local-llm")
            self.assertTrue(llm_service.is_server_llm_configured(lan_override))
            # Public custom URL without API key still does not leak or fake key
            public_override = LlmOverride(apiBaseUrl="https://example.org/v1", model="custom")
            self.assertFalse(llm_service.is_server_llm_configured(public_override))

    def test_unit1_shadowing_loop_and_no_double_counting(self):
        # Missing/silent audio must not score
        bad = self.client.post("/api/speech/attempts", json={
            "studentId": self.student_id, "sessionId": "m1", "taskId": "chk-3", "chunkId": "chk-3",
            "round": 1, "attemptNonce": "m_bad_1", "scaffoldActive": True, "playbackRate": 1.0,
            "durationMs": 1500, "peakRms": 0.004, "speechDetected": False, "audioBase64": self.dummy_audio,
        }).json()
        self.assertEqual(bad["audioQuality"], "unusable")
        self.assertIsNone(bad["score"])

        # 3-round loop
        for rnd, expected_score, expected_decision in [
            (1, 82, "practice_target"),
            (2, 86, "verify_independent"),
            (3, 84, "completed_independent"),
        ]:
            res = self.client.post("/api/speech/attempts", json={
                "studentId": self.student_id, "sessionId": "m1", "taskId": "chk-3", "chunkId": "chk-3",
                "round": rnd, "attemptNonce": f"m_r{rnd}", "scaffoldActive": rnd < 3, "playbackRate": 1.0,
                "durationMs": 2200, "peakRms": 0.14, "speechDetected": True, "audioBase64": self.dummy_audio,
            }).json()
            self.assertEqual(res["score"]["total"], expected_score)
            self.assertEqual(res["decision"], expected_decision)
            self.assertTrue(res["robotPlan"]["steps"])

        mem_before = self.client.get(f"/api/memory/{self.student_id}").json()["kpMastery"]["kp_chunks_invite"]
        self.assertEqual(mem_before["attempts"], 3)

        # shadowing_complete advances step without double-counting attempts/mastery
        nxt = self.client.post("/api/agent/next-step", json={
            "studentId": self.student_id, "sessionId": "m1", "unitId": "unit-1",
            "trigger": "shadowing_complete",
            "lastOutcome": {"score": 84, "chunkId": "chk-3", "targetKnowledgeIds": ["kp_chunks_invite"]},
        }).json()
        self.assertIsNotNone(nxt["robotPlan"])
        mem_after = self.client.get(f"/api/memory/{self.student_id}").json()["kpMastery"]["kp_chunks_invite"]
        self.assertEqual(mem_after["attempts"], 3)
        self.assertEqual(mem_after["mastery"], mem_before["mastery"])

    def test_unit1_non_hardcoded_lesson_and_chunk(self):
        l2 = self.client.post("/api/agent/next-step", json={
            "studentId": self.student_id, "unitId": "unit-1", "trigger": "jump_kp",
            "focusKpId": "kp_club_vocab", "focusLessonId": "u1-l2", "focusWidgetType": "listening_card",
        }).json()
        self.assertEqual(l2["widgetProps"]["lessonId"], "u1-l2")
        self.assertEqual(l2["widgetProps"]["audioUrl"], "/audio/unit1-lesson2.wav")

        c1 = self.client.post("/api/agent/next-step", json={
            "studentId": self.student_id, "unitId": "unit-1", "trigger": "jump_kp",
            "focusKpId": "kp_chunks_invite", "focusChunkId": "chk-1", "focusWidgetType": "shadowing_card",
        }).json()
        self.assertEqual(c1["widgetProps"]["chunk"]["id"], "chk-1")
        self.assertEqual(len(c1["widgetProps"]["availableChunks"]), 4)

    def test_writing_step0_local_rule_check_without_ai(self):
        wrong = self.client.post("/api/agent/next-step", json={
            "studentId": self.student_id, "sessionId": "w-local", "unitId": "unit-3",
            "trigger": "writing_review", "writingAi": False,
            "writing": {
                "phase": "read", "marks": [],
                "reading": {"topic": "社交媒体", "people": "学生", "scope": "社交生活", "length": "100-150词"},
            },
        })
        self.assertEqual(wrong.status_code, 200)
        wp = wrong.json()["widgetProps"]
        self.assertEqual(wp["phase"], 0)
        self.assertIsNone(wp["passCue"])
        self.assertEqual(wp["readingEvidence"], {"people": "college students"})
        self.assertTrue(wp["readingFeedback"]["people"])
        self.assertEqual(wp["readingFeedback"]["topic"], "")

        good = self.client.post("/api/agent/next-step", json={
            "studentId": self.student_id, "sessionId": "w-local", "unitId": "unit-3",
            "trigger": "writing_review", "writingAi": False,
            "writing": {
                "phase": "read", "marks": [],
                "reading": {"topic": "social media", "people": "college students", "scope": "社交生活", "length": "100到150词"},
            },
        })
        self.assertEqual(good.status_code, 200)
        wp2 = good.json()["widgetProps"]
        self.assertEqual(wp2["phase"], 1)
        self.assertEqual(wp2["passCue"], "pass_story")
        self.assertEqual(wp2["guidedMarks"], [1, 3, 7, 9])

    def test_writing_virtual_plan_reuses_teaching_response(self):
        r1 = self.client.get("/api/social/virtual-plan/teach-start")
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        self.assertEqual(d1["motion"], "arm_hello")
        self.assertEqual(d1["motionPart"], "arm")
        self.assertEqual(d1["face"], "smile")
        self.assertEqual(d1["audioUrl"], "/social/start.wav")

        r2 = self.client.get("/api/social/virtual-plan/teach-pass_identify", params={"event": "first"})
        self.assertEqual(r2.status_code, 200)
        d2 = r2.json()
        self.assertEqual(d2["actions"], social.teaching_response("pass_identify", "first"))
        self.assertEqual(d2["motion"], "thumbs_up")
        self.assertEqual(d2["face"], "cool")
        self.assertEqual(d2["audioUrl"], "/social/pass_identify.wav")

    def test_perception_real_jsonl_camera_gaze_and_late_asr_partial(self):
        # Real sample: gaze_change to="camera" maps to focus_restored
        gaze_res = self.client.post(
            "/api/events",
            params={"studentId": self.student_id, "sessionId": "real_jsonl_sess"},
            json={
                "type": "gaze_change",
                "t": 0.0,
                "source": "video",
                "start": None,
                "end": None,
                "detected_t": 0.667,
                "confidence": 1.0,
                "data": {"from": "unknown", "to": "camera", "direction": None},
            },
        )
        self.assertEqual(gaze_res.status_code, 200)
        self.assertEqual(gaze_res.json()["mappedSignal"], "focus_restored")

        # Real sample: asr_final arrives before late asr_partial with same speech_id
        final_res = self.client.post(
            "/api/events",
            params={"studentId": self.student_id, "sessionId": "real_jsonl_sess"},
            json={
                "type": "asr_final",
                "t": 0.992,
                "source": "audio",
                "start": 0.48,
                "end": 0.992,
                "detected_t": 2.4,
                "confidence": 1.0,
                "data": {
                    "speech_id": 1,
                    "text": "Rhythm.",
                    "language": "en",
                    "asr_elapsed": 0.179,
                    "emotion": "EMO_UNKNOWN",
                },
            },
        )
        self.assertEqual(final_res.status_code, 200)
        self.assertEqual(final_res.json()["mappedSignal"], "asr_final")

        late_partial = self.client.post(
            "/api/events",
            params={"studentId": self.student_id, "sessionId": "real_jsonl_sess"},
            json={
                "type": "asr_partial",
                "t": 1.056,
                "source": "audio",
                "start": 0.48,
                "end": None,
                "detected_t": 2.0,
                "confidence": 1.0,
                "data": {"speech_id": 1, "text": "R"},
            },
        )
        self.assertEqual(late_partial.status_code, 200)
        body = late_partial.json()
        self.assertTrue(body.get("ignored"))
        self.assertEqual(body.get("reason"), "stale_asr_partial")
