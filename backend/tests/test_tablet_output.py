"""Offline P0 regression tests. No real pairing, playback or network."""

import io
import wave
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import call, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import audio_output, classroom_auth, wifi_robot
from app.agent.skills.adaptive import focus_upgrade, tablet_output, voice_bank
from app.agent.skills.adaptive.tracks import Courses
from tests.test_classroom_catalog import LISTEN, URL, ClassroomCase, app
from tests.test_classroom_narration import sample_wav

BASE = URL + "/output"
HEADERS = {"x-classroom": "learning", "origin": tablet_output.ORIGIN}


class TabletOutput(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.folder = self.path.parent / "voices"
        self.host = FastAPI()
        self.host.state.runtime = app.state.runtime
        self.host.include_router(classroom_auth.router)
        tablet_output.install(self.host, self.folder)
        self.pad = self.new_client()
        self.pairing = self.enterContext(
            patch.object(wifi_robot, "pairing", return_value=("192.168.0.9", "", ""))
        )
        self.responses = {
            "/health": {"ok": True, "service": "wukong-agent"},
            "/status": {"ok": True, "actionPlaying": False, "audioPlaying": False},
            "/battery": {"percent": 72},
        }
        self.exchange = self.enterContext(
            patch.object(wifi_robot, "exchange", side_effect=lambda path: self.responses[path])
        )

    def new_client(self, *, fresh=False):
        client = self.enterContext(
            TestClient(self.host, base_url=tablet_output.ORIGIN, headers=HEADERS)
        )
        if fresh:
            result = client.post(URL + "/login", json=self.credentials)
            self.assertEqual(result.status_code, 200)
        else:
            client.cookies.update(self.client.cookies)
        return client

    def file(self, voice, text, data=None, *, robot=False):
        path = self.folder / ("robot" if robot else "tablet") / voice_bank.clip_path(voice, text)
        path.parent.mkdir(parents=True, exist_ok=True)
        if data is None and not robot:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as stream:
                stream.setparams((1, 2, 24000, 0, "NONE", "NONE"))
                stream.writeframes(bytes(9600))
            data = buf.getvalue()
        path.write_bytes(sample_wav() if data is None else data)
        return path

    def pair(self):
        return self.pad.post(BASE + "/connect").json()

    def send(self, voice=None, **extra):
        return self.pad.post(
            BASE + "/lessons/" + self.lesson["id"] + "/send",
            json={"version": self.lesson["version"], "voice": voice, **extra},
        )

    def question(self, voice, version=None):
        return self.pad.get(
            BASE + "/clip/" + voice,
            params={"sid": self.lesson["id"], "version": version or self.lesson["version"]},
        )

    def test_routes_are_private_and_check_is_explicit_and_read_only(self):
        self.assertEqual(self.client.get(BASE + "/status").status_code, 404)
        self.assertEqual(self.pad.get(BASE + "/status").json(), {"state": "idle"})
        self.assertEqual(
            self.pad.post(BASE + "/connect", headers={"origin": "https://invalid.test"}).status_code, 403
        )
        self.exchange.assert_not_called()
        self.assertEqual(self.pair(), {"state": "ready", "battery": 72})
        self.assertEqual(self.exchange.call_args_list, [call("/health"), call("/status"), call("/battery")])
        self.assertEqual(self.pad.get(BASE + "/status").json()["state"], "ready")
        self.assertEqual(self.pad.post(BASE + "/disconnect").json()["state"], "idle")
        self.assertEqual(self.exchange.call_count, 3)
        self.assertEqual(self.pair()["state"], "ready")
        self.assertEqual(self.new_client(fresh=True).get(BASE + "/status").json()["state"], "idle")
        self.assertEqual(self.pad.get(BASE + "/status").status_code, 401)
        self.pad.cookies.clear()
        self.assertEqual(self.pad.get(BASE + "/clip/heart").status_code, 401)
        self.assertEqual(self.pad.post(BASE + "/connect").status_code, 401)
        self.robot.assert_not_called()

    def test_invalid_pairing_unknown_peer_and_failure_reset(self):
        self.assertEqual(self.pair()["state"], "ready")
        self.exchange.side_effect = HTTPException(502, "证书与配对记录不符")
        self.assertEqual(self.pair(), {"state": "certificate"})
        self.assertEqual(self.pad.get(BASE + "/status").json(), {"state": "idle"})
        self.exchange.side_effect = TimeoutError()
        self.assertEqual(self.pair(), {"state": "offline"})
        self.exchange.reset_mock()
        for host in ("127.0.0.1", "8.8.8.8", "not-an-ip"):
            self.pairing.return_value = (host, "", "")
            self.assertEqual(self.pair(), {"state": "unpaired"})
        self.pairing.side_effect = FileNotFoundError()
        self.assertEqual(self.pair(), {"state": "unpaired"})
        self.exchange.assert_not_called()

    def test_busy_unrecognized_and_battery_optional(self):
        self.responses["/status"]["audioPlaying"] = True
        self.assertEqual(self.pair(), {"state": "busy"})
        self.responses["/status"]["audioPlaying"] = False
        del self.responses["/battery"]
        self.assertEqual(self.pair(), {"state": "ready"})
        self.responses["/health"]["service"] = "unrelated"
        self.assertEqual(self.pair(), {"state": "unknown"})
        self.assertEqual(self.pad.get(BASE + "/status").json(), {"state": "idle"})

    def test_delayed_connection_cannot_undo_disconnect(self):
        entered, release = Event(), Event()

        def delayed():
            entered.set()
            release.wait(3)
            return {"state": "ready"}

        with patch.object(tablet_output, "probe", delayed), ThreadPoolExecutor() as pool:
            attempt = pool.submit(self.pad.post, BASE + "/connect")
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.pad.post(BASE + "/disconnect").status_code, 200)
            finally:
                release.set()
            self.assertEqual(attempt.result(5).status_code, 409)
        self.assertEqual(self.pad.get(BASE + "/status").json(), {"state": "idle"})

    def test_three_local_previews_no_remote_or_student_input(self):
        self.assertEqual(set(voice_bank.LANGUAGE), {"xiaoyu", "heart", "emma"})
        for removed in ("michael", "qinghe", "yunzhou"):
            self.assertEqual(self.pad.get(BASE + "/clip/" + removed).status_code, 422)
        for voice, lang in voice_bank.LANGUAGE.items():
            sample = self.file(voice, voice_bank.DEMO[lang])
            response = self.pad.get(BASE + "/clip/" + voice)
            self.assertEqual(response.content, sample.read_bytes())
            self.assertEqual(response.headers["content-type"], "audio/wav")
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.pad.get(BASE + "/clip/not-a-voice").status_code, 422)
        self.exchange.assert_not_called()
        self.robot.assert_not_called()

    def test_lesson_clip_is_local_versioned_and_quiet_aware(self):
        self.start()
        snap = self.snap()
        text = snap["exercise"]["passage"]
        self.file("heart", text, b"bad")
        self.assertEqual(self.question("heart").status_code, 404)
        self.file("heart", text)
        self.file("xiaoyu", snap["exercise"]["question"])
        self.assertEqual(self.question("heart").status_code, 200)
        self.assertEqual(self.question("xiaoyu").status_code, 200)
        self.assertEqual(self.question("heart", self.lesson["version"] + 1).status_code, 409)
        self.assertEqual(self.snap(), snap)
        self.turn("quiet_on")
        self.assertEqual(self.question("heart").status_code, 409)
        self.exchange.assert_not_called()
        self.robot.assert_not_called()

    def test_listening_has_chinese_prompts_keeps_original_exercise_audio(self):
        self.start(LISTEN)
        snap = self.snap()
        self.file("xiaoyu", snap["exercise"]["question"])
        self.assertEqual(self.question("xiaoyu").status_code, 200)
        self.assertEqual(self.question("emma").status_code, 404)
        self.assertIsNone(voice_bank.line_for({**snap, "required_id": None}, "xiaoyu"))
        self.robot.assert_not_called()

    def test_send_requires_connection_fixed_content_and_single_claim(self):
        self.start()
        self.assertEqual(self.send("emma").status_code, 409)
        self.assertEqual(self.pair()["state"], "ready")
        self.assertEqual(self.send("emma", text="private").status_code, 422)
        self.assertEqual(self.send("emma", expression="other").status_code, 422)
        self.assertEqual(self.send("emma").status_code, 404)
        self.robot.assert_not_called()
        self.file("emma", self.snap()["exercise"]["passage"], robot=True)

        def fake_bridge(path, body=None):
            if path in self.responses:
                return self.responses[path]
            if path == "/play-audio":
                self.assertEqual(body, audio_output.scale(sample_wav(), 18))
            elif path == "/command":
                self.assertEqual(body["action"], "none")
                self.assertEqual(body["expression"], "play_expression")
            else:
                self.fail("Unexpected robot request")
            return {"ok": True, "result": "completed"}

        self.exchange.side_effect = fake_bridge
        self.exchange.reset_mock()
        self.assertEqual(self.send("emma").json()["status"], "completed")
        self.assertCountEqual(
            [c.args[0] for c in self.exchange.call_args_list],
            ["/health", "/status", "/command", "/play-audio"],
        )
        self.assertEqual(self.send("emma").status_code, 409)
        self.assertEqual(self.send().status_code, 409)
        self.robot.assert_not_called()

    def test_failed_face_only_keeps_connection_no_automatic_retry(self):
        self.start()
        self.pair()
        self.exchange.reset_mock()

        def timeout(path, body=None):
            if path in self.responses:
                return self.responses[path]
            self.assertEqual(path, "/command")
            self.assertEqual(body["action"], "none")
            raise TimeoutError()

        self.exchange.side_effect = timeout
        self.assertEqual(self.send().json()["status"], "unconfirmed")
        self.assertEqual(self.receipt()["voice"], "silent")
        self.assertEqual(self.pad.get(BASE + "/status").json()["state"], "ready")
        self.assertEqual(self.send().status_code, 409)
        self.assertEqual([c.args[0] for c in self.exchange.call_args_list], ["/health", "/status", "/command"])
        self.correct()

    def test_busy_or_bad_clip_never_sends(self):
        self.start()
        self.pair()
        self.file("heart", self.snap()["exercise"]["passage"], data=b"bad", robot=True)
        self.exchange.reset_mock()
        self.assertEqual(self.send("heart").status_code, 404)
        self.exchange.assert_not_called()
        self.responses["/status"]["audioPlaying"] = True
        result = self.send().json()
        self.assertEqual(result["face"], "not_sent")
        self.assertEqual(result["status"], "unconfirmed")
        self.assertEqual(self.exchange.call_args_list, [call("/health"), call("/status")])

    def test_only_documented_media_endpoints_registered(self):
        declared = {r.path.removeprefix(BASE) for r in tablet_output.router.routes}
        self.assertEqual(declared, {
            "/status", "/capabilities", "/connect", "/disconnect", "/clip/{voice}",
            "/lessons/{sid}/send", "/lessons/{sid}/receipt",
        })

    def test_capabilities_do_not_probe_without_a_connected_native_host(self):
        self.assertEqual(self.pad.get(BASE + "/capabilities").status_code, 409)
        self.exchange.assert_not_called()
        self.assertEqual(self.pair()["state"], "ready")
        self.exchange.reset_mock()
        self.assertEqual(self.pad.get(BASE + "/capabilities").status_code, 404)
        self.exchange.assert_not_called()

    def action_url(self, endpoint):
        return BASE + "/lessons/" + self.lesson["id"] + "/" + endpoint

    def receipt(self):
        return self.pad.get(
            self.action_url("receipt"), params={"version": self.lesson["version"]}
        ).json()

    def test_claimed_receipt_and_same_question_recovery(self):
        self.start()
        self.pair()
        self.assertEqual(self.receipt(), {"status": "idle", "seq": 0, "voices": []})
        entered, release = Event(), Event()

        def lost(face, wav):
            entered.set()
            release.wait(8)
            raise TimeoutError()

        play = self.enterContext(patch.object(tablet_output, "_play", side_effect=lost))
        with ThreadPoolExecutor() as pool:
            attempt = pool.submit(self.send)
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.receipt()["status"], "claimed")
                self.assertEqual(self.send().status_code, 409)
            finally:
                release.set()
            self.assertEqual(attempt.result(5).json()["status"], "unconfirmed")
        prior = self.receipt()
        self.assertGreater(prior["seq"], 0)
        play.assert_called_once()

        play.side_effect = None
        play.return_value = {"face": "completed", "voice": "silent"}
        self.assertEqual(self.send(previous=prior["seq"]).json()["status"], "completed")
        self.assertEqual(self.receipt()["status"], "completed")
        self.assertEqual(self.send(previous=prior["seq"]).status_code, 409)
        self.assertEqual(self.send().status_code, 409)
        self.assertEqual(play.call_count, 2)
        self.assertEqual(self.receipt()["status"], "completed")
        self.correct()
        self.assertEqual(self.receipt()["status"], "idle")

    def test_partial_voice_is_not_reported_as_silent_and_recheck_is_read_only(self):
        self.start()
        self.pair()
        self.file("heart", self.snap()["exercise"]["passage"], robot=True)

        def partial(path, body=None):
            if path in self.responses:
                return self.responses[path]
            if path == "/command":
                raise TimeoutError()
            self.assertEqual(path, "/play-audio")
            return {"ok": True, "result": "completed"}

        self.exchange.side_effect = partial
        self.exchange.reset_mock()
        self.assertEqual(self.send("heart").json()["status"], "unconfirmed")
        self.assertEqual(self.receipt()["voice"], "completed")
        self.assertEqual(self.receipt()["face"], "unconfirmed")
        self.assertEqual(self.pad.get(BASE + "/status").json()["state"], "ready")
        self.assertEqual(self.exchange.call_count, 4)

    def test_first_listening_supplement_reads_prompt_without_credit_or_answer(self):
        self.start(LISTEN)
        for _ in range(2):
            if self.lesson["graded"]:
                break
            self.turn("answer", "B")
        self.turn("next")
        snap = self.snap()
        self.assertEqual(snap["extra_index"], 0)
        self.assertIsNone(snap["required_id"])
        self.assertTrue(snap["exercise"]["item"].startswith("transfer:story:"))
        for voice in ("xiaoyu", "heart", "emma"):
            line = voice_bank.line_for(snap, voice)
            self.assertEqual(line, "听录音，用两个英文单词写出故事的主题。" if voice == "xiaoyu"
                             else "Write the story topic in two words.")
            self.assertNotIn(snap["exercise"]["example"], line)
            self.file(voice, line)
            self.assertNotIn(voice, self.receipt()["voices"])
            self.file(voice, line, robot=True)
            self.assertEqual(self.question(voice).status_code, 200)
        self.assertCountEqual(self.receipt()["voices"], ["xiaoyu", "heart", "emma"])
        self.assertEqual(self.pair()["state"], "ready")

        play = self.enterContext(patch.object(
            tablet_output, "_play", return_value={"voice": "completed", "face": "completed"}
        ))
        self.assertEqual(self.send("heart").json()["status"], "completed")
        self.assertEqual(self.send("heart").status_code, 409)
        play.assert_called_once_with(snap["robot"]["expression"], audio_output.scale(sample_wav(), 18))
        self.assertEqual(self.snap(), snap)
        self.turn("quiet_on")
        self.assertEqual(self.question("heart").status_code, 409)
        self.assertEqual(self.send("heart").status_code, 409)
        play.assert_called_once()

    def test_upgrade_and_resume_keep_receipt_but_new_turn_starts_empty(self):
        self.start(LISTEN)
        self.pair()

        play = self.enterContext(patch.object(
            tablet_output, "_play", return_value={"voice": "silent", "face": "completed"}
        ))
        self.assertEqual(self.send().json()["status"], "completed")
        previous = self.receipt()
        self.turn("pause")
        old_version = self.lesson["version"]
        with self.host.state.runtime.store.transaction() as conn:
            conn.execute("UPDATE course_student SET progress=json_remove(progress,'$.track')")
            focus_upgrade.migrate(conn, Courses())
        self.lesson = self.client.get(self.url).json()
        self.assertEqual(self.lesson["version"], old_version + 1)
        self.assertEqual(self.receipt(), previous)
        self.turn("resume")
        self.assertEqual(self.receipt(), previous)
        self.assertEqual(self.send().status_code, 409)
        play.assert_called_once()
        self.assertEqual(self.send(previous=previous["seq"]).json()["status"], "completed")
        self.assertNotEqual(self.receipt()["seq"], previous["seq"])
        self.assertEqual(self.send(previous=previous["seq"]).status_code, 409)
        self.correct()
        self.turn("next")
        self.assertEqual(self.receipt()["status"], "idle")
