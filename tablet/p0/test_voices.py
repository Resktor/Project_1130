"""Test pronunciation hints and public prompt coverage without audio models."""
import unittest

from readings import phonemes
from voice_lines import PROFILES, prompts, spoken, voice_bank
from bank_tasks import tasks


class Prompts(unittest.TestCase):
    def test_pronunciation_and_mixed_language(self):
        self.assertEqual(phonemes("重说，重音，重读。", {}), "ㄔ中2ㄕ我1 , ㄓ中4阴1 , ㄓ中4ㄉㄨ2 .")
        self.assertEqual(phonemes("悟空、填空", {}), "ㄨ4ㄎ中1 , ㄊ言2ㄎ中4")
        self.assertEqual(phonemes("图书馆。", {}), "ㄊㄨ2ㄕㄨ1ㄍ万3 .")
        self.assertEqual(phonemes("多长时间", {"时间": "t"}), "ㄉ我1ㄔㄤ2 t")
        self.assertEqual(phonemes("Glass Hall", {"glass": "a", "hall": "b"}), "a b")
        self.assertEqual(spoken("Lesson 1，第 10 句，4:30"), "Lesson One，第十句，四点半")
        with self.assertRaises(KeyError):
            phonemes("unknown", {})

    def test_all_chapters_and_two_scenarios_use_matching_sets(self):
        lines = prompts()
        self.assertEqual(set(PROFILES), set(voice_bank.LANGUAGE))
        self.assertEqual(set(PROFILES), {"xiaoyu", "heart", "emma"})
        self.assertEqual(len({line["path"] for line in lines}), len(lines))
        for language, expected in [("en", 198), ("zh", 104)]:
            variants = [name for name, lang in voice_bank.LANGUAGE.items() if lang == language]
            self.assertEqual(len(variants), 2 if language == "en" else 1)
            copies = [{line["text"] for line in lines if line["voice"] == name} for name in variants]
            self.assertEqual(len(copies[0]), expected)
            self.assertIn(voice_bank.DEMO[language], copies[0])
            self.assertTrue(all(texts == copies[0] for texts in copies))

    def test_practice_prompts_resolve_for_all_profiles_without_student_text(self):
        catalog = {(p["voice"], p["text"]) for p in prompts()}
        for track, exercise in tasks():
            data = exercise.model_dump()
            if track != "speaking":
                data["passage"] = "private draft"
            snap = {"track": track, "extra_index": 0, "exercise": data}
            for voice in PROFILES:
                text = voice_bank.line_for(snap, voice)
                self.assertIn((voice, text), catalog, exercise.item)
                self.assertNotIn("private draft", text)
                self.assertNotIn("______", text)

    def test_no_paths_outside_the_voice_bank(self):
        with self.assertRaises(ValueError):
            voice_bank.clip_path("../secret", "Hello")
        self.assertRegex(voice_bank.clip_path("heart", "../secret").as_posix(), "^heart/[0-9a-f]{64}[.]wav$")
