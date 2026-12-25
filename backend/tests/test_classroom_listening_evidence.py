"""Playback is evidence for the current item only. It cannot be inferred from a typed answer."""

import json
import unittest
from pathlib import Path

from app import kb_service
from app.agent.protocol import uid
from app.agent.skills.adaptive import curriculum, focus, materials, planner
from app.agent.store import dump, transaction
from tests.test_classroom_catalog import LISTEN, URL, ClassroomCase

SUBJECT = "听写学科名称"


class ListeningVariants(unittest.TestCase):
    def test_changing_only_the_lead_in_does_not_establish_transfer(self):
        profile = {}
        for sid, item in enumerate(
            ("transfer:subject:audio0", "transfer:subject:audio1", "lis-q3")
        ):
            planner.learn(
                profile,
                {
                    "target": focus.DETAIL,
                    "item": item,
                    "issue": "audio_verified",
                    "outcome": "independent",
                },
                str(sid),
            )
            self.assertEqual(
                focus.get(profile, focus.DETAIL, "subject")["mastered"], sid == 2
            )

    def test_each_listening_objective_uses_the_pinned_voice_and_a_new_prompt(self):
        book = kb_service.load_kb(LISTEN)
        for key in (
            "story",
            "equipment",
            "subject",
            "notebook",
            "tablet",
            "headphones",
            "travel",
        ):
            with self.subTest(key=key):
                plan = planner.Plan(focus.POINTS[key].group, "normal", "", point=key)
                previous = []
                for _ in range(2):
                    item = materials.supplement(
                        "listening", book, plan, {"interest": "arts"}, previous
                    )
                    self.assertIsNotNone(item.audio)
                    self.assertNotIn(item.item, previous)
                    previous.append(item.item)
                    clip = item.audio
                    path = (
                        Path(__file__).resolve().parents[2]
                        / "frontend/public"
                        / clip["url"].lstrip("/")
                    )
                    self.assertTrue(path.is_file())
                    if clip["end"] is None:
                        text = next(
                            t for t, u in book["audioIndex"].items() if u == clip["url"]
                        )
                    else:
                        lesson = next(
                            l for l in book["lessons"] if l["audioUrl"] == clip["url"]
                        )
                        text = " ".join(
                            r["textEn"]
                            for r in lesson["sentences"]
                            if r["startMs"] >= clip["start"]
                            and r["endMs"] <= clip["end"]
                        )
                    self.assertTrue(curriculum.contains(text, item.example))
                    self.assertFalse(curriculum.contains(item.passage, item.example))
                    self.assertTrue(
                        curriculum.assess(item, plan.level, item.example).passed
                    )


class ListeningEvidence(ClassroomCase):
    def subject(self):
        self.start(LISTEN)
        for _ in range(10):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "lis-q3")

    def fail_subject(self):
        self.subject()
        self.turn("answer", "history")
        self.turn("answer", "history")
        self.assertIn(SUBJECT, self.lesson["learning"]["priorities"])
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        self.assertEqual(self.lesson["target"], SUBJECT)

    def answer_with_audio(self):
        self.turn("answer", "math", played_task=self.lesson["task"])

    def records(self):
        return self.client.get(f"{URL}/memory/{LISTEN}").json()

    def test_text_completion_preserves_priority_and_does_not_count_as_retest(self):
        self.fail_subject()
        self.correct()
        self.assertEqual(self.lesson["status"], "completed")
        self.assertEqual(self.lesson["outcome"], "independent")
        self.assertIn("文字", self.lesson["feedback"])
        self.assertIn("文字", self.lesson["rounds"][-1]["label"])
        self.assertEqual(self.records()["records"][0]["issue"], "text_only")
        self.assertEqual(self.records()["review"]["reviewed"], 0)
        self.subject()
        self.correct()
        self.assertIn(SUBJECT, self.lesson["learning"]["priorities"])
        self.assertNotIn(SUBJECT, self.lesson["learning"]["mastered"])
        self.assertEqual(self.lesson["mandatory_done"], 11)
        self.assertEqual(self.lesson["extra_total"], 1)
        self.assertEqual(self.records()["review"]["independent"], 0)
        self.turn("next")
        self.answer_with_audio()
        self.assertNotIn(SUBJECT, self.lesson["learning"]["mastered"])
        self.assertEqual(self.records()["review"]["independent"], 1)

    def test_text_only_help_and_retries_are_not_listening_coverage(self):
        self.fail_subject()
        self.turn("help")
        self.correct()
        self.assertEqual(self.records()["review"]["reviewed"], 0)
        self.turn("next")
        self.turn("answer", "history")
        self.turn("answer", "history")
        self.assertEqual(self.records()["review"]["reviewed"], 0)
        self.assertIn(SUBJECT, self.records()["learning"]["priorities"])

    def test_two_heard_independent_tests_master_then_excluding_one_undoes_it(self):
        self.fail_subject()
        self.answer_with_audio()
        earned = self.records()["records"][0]
        self.assertEqual(earned["issue"], "audio_verified")
        self.subject()
        self.answer_with_audio()
        self.assertIn(SUBJECT, self.lesson["learning"]["mastered"])
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertEqual(self.lesson["status"], "completed")
        self.service.close()
        self.connect()
        data = self.records()
        self.assertIn(SUBJECT, data["learning"]["mastered"])
        result = self.client.post(
            f"{URL}/memory/{LISTEN}/exclude",
            json={
                "sid": earned["sid"],
                "instance": earned["instance"],
                "revision": data["revision"],
                "reason": "device",
            },
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertNotIn(SUBJECT, self.records()["learning"]["mastered"])
        self.assertIn(SUBJECT, self.records()["learning"]["priorities"])

    def test_unrelated_or_stale_playback_cannot_be_reused(self):
        self.start(LISTEN)
        former = self.lesson["task"]
        self.turn("help", played_task=former, expected=422)
        self.turn("answer", "A", played_task=former)
        self.turn("next")
        self.turn("answer", "B", played_task=former, expected=409)
        self.assertEqual(self.records()["learning"]["attempts"], 1)
        self.correct()
        self.assertEqual(self.records()["records"][0]["issue"], "text_only")
        self.turn("next")
        self.turn("answer", "A", played_task=self.lesson["task"], expected=422)
        self.assertEqual(self.records()["learning"]["attempts"], 2)

    def test_a_helped_listen_is_not_proof_and_replayed_submission_is_idempotent(self):
        self.fail_subject()
        self.turn("help")
        payload = {
            "action": "answer",
            "event_id": uid(),
            "version": self.lesson["version"],
            "answer": "math",
            "played_task": self.lesson["task"],
        }
        for _ in range(2):
            r = self.client.post(self.url + "/turns", json=payload)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["outcome"], "assisted")
        self.assertEqual(self.records()["learning"]["attempts"], 12)
        self.lesson = r.json()
        self.turn("next")
        self.turn("skip")
        self.assertEqual(self.lesson["status"], "completed")
        self.subject()
        self.answer_with_audio()
        self.assertIn(SUBJECT, self.lesson["learning"]["priorities"])
        self.assertNotIn(SUBJECT, self.lesson["learning"]["mastered"])

    def test_an_old_text_only_mastery_is_rebuilt_without_regrading(self):
        self.fail_subject()
        self.answer_with_audio()
        self.subject()
        self.answer_with_audio()
        with transaction() as c:
            c.execute(
                "UPDATE course_evidence SET issue='verified' WHERE issue='audio_verified'"
            )
            profile = json.loads(
                c.execute("SELECT progress FROM course_student").fetchone()[0]
            )
            state = focus.get(profile, focus.DETAIL, "subject")
            self.assertTrue(state["mastered"])
            state["last_success"] = {
                k: state["last_success"][k] for k in ("sid", "item")
            }
            c.execute("UPDATE course_student SET progress=?", (dump(profile),))
            before = [
                tuple(r)
                for r in c.execute("SELECT * FROM course_evidence ORDER BY rowid")
            ]
        self.service.close()
        self.connect()
        data = self.records()
        self.assertEqual(data["learning"]["attempts"], 23)
        self.assertEqual(data["learning"]["independent"], 22)
        self.assertIn(SUBJECT, data["learning"]["priorities"])
        self.assertNotIn(SUBJECT, data["learning"]["mastered"])
        with transaction() as c:
            self.assertEqual(
                [
                    tuple(r)
                    for r in c.execute("SELECT * FROM course_evidence ORDER BY rowid")
                ],
                before,
            )
        self.service.close()
        self.connect()
        self.assertEqual(self.records(), data)
