import io
import os
import tempfile
import unittest
import wave
from unittest.mock import patch

from app import speaking_cache as cache, speaking_robot as robot, speaking_workshop as lesson


class PublicAudio(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, WUKONG_AVA_CACHE=folder))
        self.text = lesson.cards('A')[0].line
        stream = io.BytesIO()
        with wave.open(stream, 'wb') as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(bytes(6400))
        self.wav = stream.getvalue()
        self.live = self.enterContext(patch.object(robot, 'online_ava', return_value=self.wav))

    def test_prepared_and_dynamic_are_separate(self):
        self.assertTrue(cache.prepare((self.text, .9)))
        self.assertEqual(robot.synthesize(self.text, .9), (self.wav, 0))
        self.live.assert_called_once()
        robot.synthesize(self.text, .78)
        self.assertEqual(self.live.call_count, 2)
        dynamic = 'An individual answer'
        with self.assertRaises(ValueError):
            cache.prepare((dynamic, .9))
        robot.synthesize(dynamic, .9)
        self.assertFalse(cache.filename(dynamic, .9).exists())

    def test_invalid_audio_rejected(self):
        cache.filename(self.text,.9).write_bytes(self.wav[:-20])
        self.assertIsNone(cache.read(self.text,.9))
        self.assertTrue(cache.prepare((self.text,.9)))
        self.assertEqual(cache.read(self.text,.9),self.wav)
