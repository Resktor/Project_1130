"""Authenticated speech preparation using synthetic WAV data, never a live voice."""

import io
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, call, patch

from fastapi import HTTPException

from app import speaking_cache, speaking_robot, speaking_workshop
from app.agent.store import transaction
from tests.test_classroom_catalog import LISTEN, URL, WRITE, ClassroomCase


def sample_wav():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(6400))
    return stream.getvalue()


def narration_app():
    """Test-only Uvicorn factory. No access to online TTS or shared audio."""
    import classroom

    folder = Path(os.environ["DB_PATH"]).parent

    def fake_voice(text, rate):
        if (text, rate) not in speaking_cache.lesson_prompts():
            raise AssertionError("not public dialogue")
        with (folder / "calls").open("a") as f:
            f.write("line\n")
        if (folder / "offline").exists():
            raise ValueError("offline")
        deadline = time.monotonic() + 8
        while (folder / "hold").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        return sample_wav()

    speaking_robot.online_ava = fake_voice
    return classroom.app


class Narration(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.folder = self.path.parent / "ava"
        self.enterContext(patch.dict(os.environ, WUKONG_AVA_CACHE=str(self.folder)))
        self.wav = sample_wav()
        self.speech = self.enterContext(
            patch.object(speaking_robot, "online_ava", return_value=self.wav)
        )
        self.lines = [c.line for c in speaking_workshop.cards("A")]

    def prepare(self, status=200, **options):
        result = self.client.post(
            self.url + "/prepare-voice",
            json={"version": self.lesson["version"], "online_voice": True, **options},
        )
        self.assertEqual(result.status_code, status, result.text)
        return result.json()

    def test_consent_only_for_active_speaking_and_no_client_text(self):
        self.chapters()
        self.start()
        self.prepare(403, online_voice=False)
        self.prepare(422, text="private input")
        self.prepare(422, online_voice=1)
        self.prepare(409, version=self.lesson["version"] - 1)
        self.turn("quiet_on")
        self.prepare(409)
        self.turn("quiet_off")
        self.turn("pause")
        self.prepare(409)
        self.turn("stop")
        self.prepare(409)
        self.start(LISTEN)
        self.prepare(403)
        self.start(WRITE)
        self.prepare(403)
        self.speech.assert_not_called()
        self.robot.assert_not_called()
        self.assertFalse(self.folder.exists())

    def test_selected_branch_only_and_one_new_line_per_step(self):
        first = self.start()
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.prepare(), {"ready": 4, "total": 4, "stopped": False})
        self.assertEqual(
            self.speech.call_args_list, [call(line, 0.85) for line in self.lines[:4]]
        )
        self.assertEqual(self.client.get(self.url).json(), first)
        self.assertEqual(self.prepare()["ready"], 4)
        self.assertEqual(self.speech.call_count, 4)
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT count(*) FROM course_dispatch").fetchone()[0], 0
            )
        self.robot.assert_not_called()
        self.correct()
        self.turn("next")
        self.prepare()
        self.assertEqual(
            self.speech.call_args_list, [call(line, 0.85) for line in self.lines[:5]]
        )
        self.complete()
        self.prepare(409)
        self.start()
        self.assertEqual(self.snap()["scenario"], "B")
        self.prepare()
        self.speech.assert_called_with(speaking_workshop.cards("B")[3].line, 0.85)
        self.assertEqual(self.speech.call_count, 6)

    def test_prepared_wav_reaches_the_actual_playback_path(self):
        self.start()
        self.prepare()
        self.speech.reset_mock()

        async def play(_, directive):
            raw, elapsed = speaking_robot.synthesize(
                directive["utteranceEn"], directive["speechRate"]
            )
            self.assertEqual((raw, elapsed), (self.wav, 0))
            return {
                "directiveId": directive["directiveId"],
                "face": "completed",
                "voice": "completed",
            }

        self.robot.side_effect = play
        response = self.client.post(
            self.url + "/robot",
            headers={"x-classroom": "speaking"},
            json={
                "version": self.lesson["version"],
                "channel": "voice",
                "online_voice": True,
            },
        )
        self.assertEqual(response.json()["status"], "completed")
        self.speech.assert_not_called()
        speaking_cache.filename(self.lines[0], 0.85).write_bytes(b"partial")
        self.prepare()
        self.speech.assert_called_once_with(self.lines[0], 0.85)
        self.assertEqual(speaking_cache.read(self.lines[0], 0.85), self.wav)

    def test_outage_does_not_advance_or_block_learning_and_only_missing_retried(self):
        first = self.start()
        self.speech.side_effect = [self.wav, ValueError("provider down")]
        self.assertEqual(self.prepare(), {"ready": 1, "total": 4, "stopped": False})
        self.assertEqual(self.client.get(self.url).json(), first)
        self.speech.side_effect = None
        self.assertEqual(self.prepare()["ready"], 4)
        self.assertEqual(self.speech.call_count, 5)
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")
        self.robot.assert_not_called()

    def test_invalid_audio_or_disk_failure_leaves_no_partial_clip(self):
        self.start()
        self.speech.return_value = b"invalid"
        self.assertEqual(self.prepare()["ready"], 0)
        self.assertFalse(self.folder.exists())
        self.speech.return_value = self.wav
        with patch.object(speaking_cache, "_save", side_effect=PermissionError):
            self.assertEqual(self.prepare()["ready"], 0)
            data, elapsed = speaking_robot.synthesize(self.lines[0], 0.85)
            self.assertEqual(data, self.wav)
            self.assertGreater(elapsed, 0)
        self.assertFalse(self.folder.exists())
        self.correct()
        self.assertEqual(self.lesson["mandatory_done"], 1)

    def test_another_account_cannot_prepare_the_original_lesson(self):
        self.start()
        self.client.post(URL + "/logout")
        self.credentials = {**self.credentials, "alias": "新学员"}
        self.login(register=True)
        self.prepare(404)
        self.speech.assert_not_called()
        self.start()
        self.assertEqual(self.prepare()["ready"], 4)

    def test_no_generated_context_extra_or_student_text_is_prepared(self):
        self.start()
        for _ in range(2):
            self.turn("answer", "When are you leaving?")
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        self.prepare()
        self.assertEqual(
            self.speech.call_args_list, [call(line, 0.85) for line in self.lines[1:5]]
        )
        self.assertFalse(
            speaking_cache.filename(self.lesson["exercise"]["passage"], 0.85).exists()
        )
        with self.assertRaises(ValueError):
            speaking_cache.lesson_audio(("When are you leaving?", 0.85), self.speech)

    def hold_first_call(self, action):
        started, release = threading.Event(), threading.Event()

        def hold(*_):
            started.set()
            self.assertTrue(release.wait(5))
            return self.wav

        self.speech.side_effect = hold
        self.start()
        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(self.prepare)
            try:
                self.assertTrue(started.wait(5))
                other = action(pool)
            finally:
                release.set()
            result = future.result(timeout=5)
            if other:
                self.assertEqual(other.result(timeout=5), (self.wav, 0))
        return result

    def test_live_read_can_join_the_in_flight_preparation(self):
        result = self.hold_first_call(
            lambda pool: pool.submit(speaking_robot.synthesize, self.lines[0], 0.85)
        )
        self.assertEqual(result["ready"], 4)
        self.assertEqual(self.speech.call_count, 4)

    def test_quiet_stops_remaining_calls_without_blocking_the_turn(self):
        def quiet(_):
            self.turn("quiet_on")

        result = self.hold_first_call(quiet)
        self.assertTrue(result["stopped"])
        self.assertTrue(self.lesson["quiet"])
        self.speech.assert_called_once_with(self.lines[0], 0.85)

    def test_pausing_cancels_the_window_and_resume_reuses_the_first_clip(self):
        def pause(_):
            self.turn("pause")

        self.assertTrue(self.hold_first_call(pause)["stopped"])
        self.speech.assert_called_once_with(self.lines[0], 0.85)
        self.turn("resume")
        self.speech.side_effect = None
        self.assertEqual(self.prepare()["ready"], 4)
        self.assertEqual(self.speech.call_count, 4)

    def test_logout_revokes_remaining_calls(self):
        def logout(_):
            self.assertEqual(self.client.post(URL + "/logout").status_code, 200)

        result = self.hold_first_call(logout)
        self.assertTrue(result["stopped"])
        self.speech.assert_called_once_with(self.lines[0], 0.85)
        self.prepare(401)


class AudioConversion(unittest.TestCase):
    @unittest.skipUnless(
        sys.platform == "darwin" and Path("/usr/bin/afconvert").is_file(),
        "macOS native audio converter",
    )
    def test_ava_mp3_can_be_prepared_and_reused_on_mac_without_ffmpeg(self):
        # A real local 24 kHz speech clip replaces the network response only.
        source = (
            Path(__file__).resolve().parents[2]
            / "frontend/public/audio/unit1/word_near.mp3"
        )
        pair = (speaking_workshop.cards("A")[0].line, speaking_cache.LESSON_RATE)

        async def deliver(path):
            shutil.copyfile(source, path)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, WUKONG_AVA_CACHE=tmp, PATH=""),
            patch("edge_tts.Communicate") as provider,
        ):
            provider.return_value.save = AsyncMock(side_effect=deliver)
            data, cached = speaking_cache.lesson_audio(pair, speaking_robot.online_ava)
            self.assertFalse(cached)
            self.assertEqual(speaking_cache.validate(data), data)
            self.assertGreater(len(data), 3200)
            self.assertEqual(speaking_robot.synthesize(*pair), (data, 0))
            provider.assert_called_once()
            self.assertEqual(provider.call_args.kwargs["rate"], "-15%")

    def test_missing_tempo_filter_never_silently_changes_requested_speed(self):
        with patch.dict(os.environ, PATH=""), self.assertRaises(HTTPException):
            speaking_robot.transport._to_wav_16k_mono(Path("source.mp3"), rate=0.7)
