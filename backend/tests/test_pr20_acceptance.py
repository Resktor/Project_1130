"""PR 20 acceptance scenarios. Run in the project's backend test environment.

Uses temporary accounts, a separate SQLite per test and mocked devices and models.
"""

import concurrent.futures
import threading
import unittest
from unittest.mock import patch

from app.agent.store import transaction
from tests.test_classroom_catalog import SPEAK, URL, WRITE, ClassroomCase, app, uid


class BeforeMerge(ClassroomCase):
    def memory(self, unit=SPEAK):
        response = self.client.get(f"{URL}/memory/{unit}")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def reach(self, key):
        for _ in range(28):
            if self.lesson["required_id"] == key and not self.lesson["graded"]:
                return self.snap()["exercise"]
            if not self.lesson["graded"]:
                self.correct()
            if self.lesson["status"] == "completed":
                break
            self.turn("next")
        self.fail(f"Missing required task {key}")

    def fail_destination(self):
        self.start()
        self.turn("answer", "When are you leaving?")
        self.turn("answer", "When will you arrive?")
        self.assertEqual(self.lesson.get("outcome"), "failed")
        self.assertIn("询问目的地", self.memory()["learning"]["priorities"])

    def test_01_old_clear_cannot_remove_a_new_essay(self):
        self.start(WRITE)
        self.complete()
        old_sid = self.lesson["id"]
        old = self.memory(WRITE)
        address = f"{URL}/memory/{WRITE}/clear"
        request = {
            "scope": "chapter",
            "password": self.password,
            "revision": old["revision"],
        }
        self.assertEqual(self.client.post(address, json=request).status_code, 200)
        self.start(WRITE)
        self.complete()
        self.assertNotEqual(old_sid, self.lesson["id"])
        new = self.memory(WRITE)
        self.assertEqual(len(new["records"]), 12)
        essay = self.lesson["essay"]
        self.assertTrue(essay)
        stale = self.client.post(address, json=request)
        view = self.client.get(self.url)
        results = self.memory(WRITE)
        self.assertEqual(
            (stale.status_code, view.status_code, len(results["records"])),
            (409, 200, 12),
            "An old confirmation must not clear the new lesson or its 12 grades.",
        )
        self.assertEqual(view.json()["essay"], essay)
        self.assertEqual(results["revision"], new["revision"])

    def check_time(self, sentence):
        self.start()
        item = self.reach("time")
        times = {r["name"]: r["seconds"] for r in item["facts"]["routes"]}
        self.assertEqual(times["Market Ramp"] - times["Glass Hall"], 10)
        self.turn("answer", sentence, pointing=item["facts"]["point"])
        self.assertEqual(
            self.lesson.get("outcome"), "independent", self.lesson["feedback"]
        )
        self.assertEqual(self.lesson["attempts"], 0)
        self.assertEqual(self.lesson["extra_total"], 0)
        self.assertNotIn("时间与距离单位", self.memory()["learning"]["priorities"])

    def test_02_time_longer(self):
        self.check_time("Market Ramp takes 10 seconds longer than Glass Hall.")

    def test_02_time_fewer(self):
        self.check_time(
            "It takes ten fewer seconds to go through Glass Hall than via Market Ramp."
        )

    def test_02_time_control(self):
        self.check_time("Glass Hall is ten seconds faster than Market Ramp.")

    def test_02_uncertain_comparison_has_no_learning_evidence(self):
        self.start()
        self.reach("time")
        before = self.memory()
        self.turn("answer", "Is Glass Hall 10 seconds faster?")
        self.assertFalse(self.lesson["graded"])
        self.assertEqual(self.lesson["attempts"], 0)
        self.assertIn("不计入", self.lesson["feedback"])
        after = self.memory()
        self.assertEqual(before["records"], after["records"])
        self.assertEqual(before["learning"], after["learning"])

    def check_contradiction(self, task, text):
        self.start()
        self.reach(task)
        prior = self.memory()["learning"]["independent"]
        self.turn("answer", text)
        self.assertNotEqual(
            self.lesson.get("outcome"), "independent", self.lesson["feedback"]
        )
        self.assertEqual(self.memory()["learning"]["independent"], prior)

    def test_02_zero_stairs(self):
        self.check_contradiction("stairs", "Library Terrace has zero stairs.")

    def test_02_neither_route(self):
        self.check_contradiction(
            "options", "Neither Glass Hall nor Market Ramp is step-free."
        )

    def check_assistance(self, *, manual):
        self.fail_destination()
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        item = self.snap()["exercise"]
        exposed = (
            item["hint"] in item["instruction"]
            or "where" in item["instruction"].casefold()
        )
        if manual:
            self.turn("help")
        self.turn("answer", "Where would you like to go?")
        grade = self.lesson.get("outcome")
        independent = self.memory()["review"]["independent"]
        while self.lesson["status"] != "completed":
            self.turn("next")
            if self.lesson["required_id"] is None:
                self.turn("skip")
            else:
                self.correct()
        self.start()
        self.correct()
        if manual or exposed:
            self.assertEqual(
                (
                    grade,
                    independent,
                    "询问目的地" in self.lesson["learning"]["mastered"],
                ),
                ("assisted", 0, False),
                "Seeing an answer clue cannot qualify as independent transfer.",
            )
            self.assertGreaterEqual(self.lesson["extra_total"], 1)
        else:
            self.assertEqual((grade, independent), ("independent", 1))

    def test_03_automatic_clue(self):
        self.check_assistance(manual=False)

    def test_03_explicit_help_control(self):
        self.check_assistance(manual=True)

    def test_03_pre_upgrade_clue_survives_pause_without_independent_credit(self):
        self.fail_destination()
        self.turn("next")
        self.turn("pause")
        with transaction() as c:
            c.execute(
                """UPDATE agent_session SET snapshot=json_set(snapshot,'$.exercise.instruction',
                   '请用英文回答。 ' || json_extract(snapshot,'$.exercise.hint'))
                   WHERE id=?""",
                (self.lesson["id"],),
            )
        self.turn("resume")
        self.correct()
        self.assertTrue(self.lesson["assisted"])
        self.assertEqual(self.lesson["outcome"], "assisted")
        self.assertEqual(self.memory()["review"]["independent"], 0)

    def test_04_pause_cannot_overwrite_exclusion(self):
        self.check_concurrent_correction("pause")

    def test_04_resume_cannot_overwrite_exclusion(self):
        self.check_concurrent_correction("resume")

    def test_04_stop_cannot_overwrite_exclusion(self):
        self.check_concurrent_correction("stop")

    def test_04_correction_after_request_check_before_runtime_check(self):
        self.check_concurrent_correction("pause", hold_read=1)

    def check_concurrent_correction(self, action, hold_read=2):
        self.fail_destination()
        if action == "resume":
            self.turn("pause")
        runtime = app.state.runtime
        memory = runtime.skills["textbook"].memory
        entry = self.memory()
        record = entry["records"][0]
        request = {
            "event_id": uid(),
            "action": action,
            "version": self.lesson["version"],
        }
        correction = {
            "sid": record["sid"],
            "instance": record["instance"],
            "revision": entry["revision"],
            "reason": "grading",
        }
        entered, ready, finished = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        orig_exclude, orig_get = memory.exclude, runtime.get_state
        reads = []

        def exclude(*args, **kwargs):
            entered.set()
            self.assertTrue(ready.wait(5), "The transition did not read its snapshot.")
            try:
                return orig_exclude(*args, **kwargs)
            finally:
                finished.set()

        def read(*args, **kwargs):
            state = orig_get(*args, **kwargs)
            reads.append(state["version"])
            if len(reads) == hold_read:
                ready.set()
                self.assertTrue(
                    finished.wait(5),
                    "Correction did not commit before the transition.",
                )
            return state

        with (
            concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool,
            patch.object(memory, "exclude", exclude),
            patch.object(runtime, "get_state", read),
        ):
            future = pool.submit(
                self.client.post, f"{URL}/memory/{SPEAK}/exclude", json=correction
            )
            self.assertTrue(entered.wait(5))
            transition = self.client.post(self.url + "/turns", json=request)
            self.assertTrue(
                ready.is_set(),
                "Update the barrier if the transition read path has changed.",
            )
            self.assertEqual(future.result(timeout=7).status_code, 200)
        self.assertEqual(transition.status_code, 409)
        original_status = self.lesson["status"]
        self.lesson = self.client.get(self.url).json()
        self.assertEqual(self.lesson["status"], original_status)
        data = self.memory()
        self.assertTrue(data["records"][0]["excluded_at"])
        self.assertEqual(data["learning"]["priorities"], [])
        self.assertEqual(self.lesson["rounds"][0]["outcome"], "withdrawn")
        self.assertEqual(self.lesson["learning"]["priorities"], [])
        self.assertEqual(self.lesson["extra_total"], 0)
        if self.lesson["status"] == "paused":
            self.turn("resume")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "access")


if __name__ == "__main__":
    unittest.main(verbosity=2)
