"""Offline only. No microphone, cloud request or robot transport."""

import asyncio
import json
import os
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import db
from app import speaking_workshop as course
from app.agent import create_runtime
from app.agent.adapters import (
    RestBackend,
    ServiceRequest,
    SimulatorAdapter,
    WukongRobotAdapter,
)
from app.agent.protocol import Action, Event, Settings
from app.agent.store import transaction
from app.agent.tools import Gesture, Tool
from app.main import app


class Fixture:
    name = "offline-fixture"

    def __init__(self, *steps):
        self.steps = list(steps)
        self.prompts = []

    def get_usage(self):
        return {"total_tokens": 10}

    async def structured_output(self, messages, schema):
        self.prompts.append(messages)
        choice = self.steps.pop(0)
        if choice == "slow":
            await asyncio.sleep(10)
        if choice == "error":
            raise ConnectionError()
        if choice == "format":
            return schema.model_validate({"code": "invalid"})
        if choice == "tool":
            return schema(
                goal="goal",
                decision="use_tool",
                actions=[{"tool": "lesson.get_progress"}],
                reason_summary="progress",
                expected_result="data",
                next_state="replan",
            )
        intervention = {
            "action": choice,
            "face": "smile",
            "gesture": "nod",
            "feedback": "问到了目的地",
            "reply": "Try asking where I'm going." if choice != "advance" else "",
            "memory": "目的地",
        }
        return schema(
            goal="goal",
            decision=choice,
            reason_summary="assessment",
            expected_result="student",
            next_state="waiting_for_student",
            intervention=intervention,
        )


class Sandbox(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.object(db, "DEFAULT_DB_PATH", Path(directory) / "test.db")
        )
        self.enterContext(
            patch.dict(os.environ, DEEPSEEK_API_KEY="", WUKONG_SPEAKING_KEYCHAIN="0")
        )


class Turns(Sandbox, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.r = create_runtime()
        self.r.initialize()
        self.addAsyncCleanup(self.r.shutdown)
        self.fixture()

    def fixture(self, *steps):
        self.model = Fixture(*steps)
        self.r.model = lambda: self.model

    async def wait(self, j, status="completed"):
        if self.sid in self.r.bus.workers:
            await self.r.bus.workers[self.sid]
        info = self.r.store.job(j["id"], "a")
        self.assertEqual(info["status"], status, info)
        return info

    async def start(self, skill="speaking", mode="demo", **kw):
        cfg = Settings(student="s", skill=skill, mode=mode, **kw)
        self.sid = self.r.create_session("a", cfg)["id"]
        await self.wait(self.r.start(self.sid, "a"))

    def send(self, kind="text", text="", **kw):
        return self.r.submit_event(self.sid, "a", Event(type=kind, text=text, **kw))

    async def answer(self, text, status="completed"):
        return await self.wait(self.send(text=text), status)

    def snap(self):
        return self.r.get_state(self.sid, "a")["snapshot"]

    async def test_shadow_capture_and_no_model_only_grades(self):
        from app.agent.personalization import repository as repo

        scope = repo.Scope("a", "s", "simulated")
        self.enterContext(patch.dict(os.environ, PERSONALIZATION_MODE="shadow"))
        self.fixture("advance", "advance")
        await self.start(mode="full")
        await self.answer("Where are you going?")
        await self.start(mode="full")
        await self.answer("Hello!")
        with transaction() as c:
            rows = repo.evidence(c, scope, int(time.time()), 100, 10)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["concept"], "destination.ask")
            self.assertNotIn("Where", json.dumps(rows))
            self.assertEqual(
                repo.concepts(c, scope._replace(source="real"), int(time.time())), []
            )

    async def test_focus_round_trip(self):
        self.fixture("probe", "probe", "advance", "advance")
        await self.start(mode="full")
        for _ in range(2):
            await self.answer("When do you want to go?")

        def focus():
            return self.snap()["lesson"]["workshop"]["focus"]

        self.assertEqual(focus()["card"]["concept"], "destination")
        for choice in ("Where", "When"):
            version = self.r.get_state(self.sid, "a")["version"]
            await self.wait(self.send("focus_answer", choice, version=version))
            if choice == "Where":
                await self.answer("Where are you going?")
        self.assertEqual(focus()["items"]["destination"]["status"], "verify")
        self.r.stop(self.sid, "a")
        await self.start(mode="full")
        await self.answer("Where are you going?")
        self.assertEqual(focus()["items"]["destination"]["status"], "mastered")
        self.assertNotIn("card", focus())

    async def test_stale_practice_refreshes_without_grading_then_forget(self):
        from fastapi import HTTPException

        self.fixture("probe", "probe")
        await self.start(mode="full")
        for _ in range(2):
            await self.answer("When do you want to go?")
        first = self.sid
        self.assertEqual(
            (await self.wait(self.send("silence")))["result"], {"suppressed": True}
        )
        await self.start(mode="full")
        second = self.sid
        stale = self.r.get_state(second, "a")
        old_dialogue = self.snap()["dialogue"]

        self.sid = first
        version = self.r.get_state(first, "a")["version"]
        await self.wait(self.send("focus_answer", "Where", version=version))
        self.sid = second
        job = await self.wait(
            self.send("focus_answer", "Where", version=stale["version"])
        )
        self.assertEqual(job["result"], {"practice": False, "reason": "focus_changed"})
        self.assertEqual(self.snap()["dialogue"], old_dialogue)
        focus = self.snap()["lesson"]["workshop"]["focus"]
        self.assertEqual(focus["items"]["destination"]["streak"], 1)

        self.r.pause(first, "a")
        with self.assertRaises(HTTPException) as error:
            self.r.memory.forget("a", "s")
        self.assertEqual(error.exception.status_code, 409)
        self.r.pause(second, "a")
        self.assertGreater(self.r.memory.forget("a", "s"), 0)
        for sid in (first, second):
            snap = self.r.get_state(sid, "a")["snapshot"]
            self.assertNotIn("focus", snap["lesson"]["workshop"])
        await self.start(mode="full")
        self.assertNotIn("focus", self.snap()["lesson"]["workshop"])

    async def test_rollback_after_focus_and_evidence_writes(self):
        from app import speaking_focus
        from app.agent.personalization import repository as repo

        self.enterContext(patch.dict(os.environ, PERSONALIZATION_MODE="shadow"))
        self.fixture("probe", "probe", "advance", "advance")
        await self.start(mode="full")
        await self.answer("When do you want to go?")
        scope = repo.Scope("a", "s", "simulated")
        state = self.r.get_state(self.sid, "a")
        memory = self.r.memory.retrieve("a", "s")
        with transaction() as c:
            prior = speaking_focus.load(c, *scope)
        self.assertEqual(prior[1]["destination"]["errors"], 1)
        # The course has written to SQLite when the generic progress write fails.
        with patch.object(self.r.store, "put", side_effect=RuntimeError("abort")):
            await self.answer("When do you want to go?", "failed")
            await self.answer("Where are you going?", "failed")
        self.assertEqual(self.r.get_state(self.sid, "a"), state)
        self.assertEqual(self.r.memory.retrieve("a", "s"), memory)
        with transaction() as c:
            self.assertEqual(speaking_focus.load(c, *scope), prior)
            self.assertEqual(repo.evidence(c, scope, int(time.time()), 100, 10), [])
        await self.answer("Where are you going?")
        with transaction() as c:
            self.assertEqual(len(repo.evidence(c, scope, int(time.time()), 100, 10)), 1)

    async def test_writing_prompt_and_model_tools_are_scoped_to_writing(self):
        self.fixture()

        async def decide(messages, schema):
            self.model.prompts.append(messages)
            read = len(self.model.prompts) == 1
            return schema(
                goal="write",
                decision="use_tool" if read else "coach",
                actions=[{"tool": "memory.get_learning_history"}] if read else [],
                reason_summary="writing history",
                expected_result="progress",
                next_state="replan" if read else "waiting_for_student",
            )

        self.model.structured_output = decide
        await self.start("writing", mode="full")
        await self.wait(self.send("click"))
        rows = [
            {"task": "unknown-legacy"},
            {"skill": "speaking", "task": "private-speaking-task"},
            *[{"skill": "writing", "task": str(i)} for i in range(5)],
        ]
        with transaction() as c:
            for key, value in {
                "last_speaking": {"weaknesses": ["private-weakness"]},
                "progress": {"skill": "speaking", "task": "private-progress"},
                "profile": {"level": "B1"},
                "note_grammar": "plural",
                "episodes": rows,
            }.items():
                self.r.store.put(c, "a", "s", key, value)
        await self.answer("I use social media to keep in touch with my friends.")
        self.assertEqual(len(self.model.prompts), 2)
        text = json.dumps(self.model.prompts)
        self.assertNotIn("private-", text)
        self.assertNotIn("unknown-legacy", text)
        payload = json.loads(self.model.prompts[-1][-1]["content"])
        self.assertNotIn("previous_speaking_weaknesses", payload)
        self.assertIsNone(payload["previous"])
        self.assertEqual(payload["episodes"], rows[-3:])
        self.assertEqual(payload["notes"], {"note_grammar": "plural"})
        self.assertEqual(payload["profile"], {"level": "B1"})
        self.assertEqual(payload["results"][0]["result"]["data"]["episodes"], rows[2:])
        self.assertEqual(self.r.memory.retrieve("a", "s")["episodes"], rows)

    async def test_speaking_context_is_available_in_its_own_course(self):
        self.fixture("advance")
        with transaction() as c:
            self.r.store.put(
                c,
                "a",
                "s",
                "last_speaking",
                {
                    "weaknesses": ["echo"],
                    "learningEvidence": {},
                    "hadReference": False,
                    "scenarioId": "B",
                    "nextPractice": "echo",
                },
            )
        await self.start(mode="full")
        await self.answer("Where are you going?")
        payload = json.loads(self.model.prompts[0][-1]["content"])
        self.assertEqual(payload["previous_speaking_weaknesses"], ["echo"])

    async def test_lifecycle(self):
        await self.start()
        r = self.r
        r.pause(self.sid, "a")
        self.assertEqual(r.resume(self.sid, "a")["status"], "running")
        r.stop(self.sid, "a")
        self.assertEqual(r.reset(self.sid, "a")["snapshot"], {})

    async def test_complete_speaking_and_cross_session(self):
        await self.start(scenario="A")
        for card in course.cards("A"):
            s = self.snap()["lesson"]
            if route := course.target(s, card.key):
                await self.wait(self.send("point", pointing=route))
            await self.answer(card.example)
        self.assertTrue(self.snap()["completed"])
        await self.start()
        self.assertIn("最近", self.snap()["lesson"]["plan"][0])

    async def test_review_to_followup_and_scope(self):
        from fastapi import HTTPException

        await self.start(scenario="A")
        previous = self.sid
        for card in course.cards("A"):
            lesson = self.snap()["lesson"]
            if route := course.target(lesson, card.key):
                await self.wait(self.send("point", pointing=route))
            if card.key == "time":
                await self.answer(
                    "Glass Hall is twenty seconds faster than Market Ramp."
                )
            await self.answer(card.example)
        plan = self.snap()["lesson"]["reflection"]["nextSessionPlan"]
        self.assertEqual(plan["focusKey"], "time")
        for owner, student in (("b", "s"), ("a", "other")):
            with self.assertRaises(HTTPException) as err:
                self.r.create_session(
                    owner,
                    Settings(
                        student=student, mode="demo", previous_session_id=previous
                    ),
                )
            self.assertEqual(err.exception.status_code, 404)
        await self.start(previous_session_id=previous)
        self.assertEqual(self.snap()["lesson"]["scenarioId"], "B")
        cards = course.steps_for(self.snap()["lesson"])
        self.assertEqual(len(cards), 4)
        for card in cards:
            if route := course.target(self.snap()["lesson"], card.key):
                await self.wait(self.send("point", pointing=route))
            await self.answer(card.example)
        self.assertIn(
            "首次独立完成", self.snap()["lesson"]["reflection"]["verificationZh"]
        )

    async def test_profile_opt_in_only_exports_known_keys(self):
        db.init_db()
        db.save_student_memory(
            "s",
            {},
            {
                "weakPoints": [
                    {"anchor": "kp_time_place", "reason": "private-comment"},
                    {"anchor": "kp_club_vocab", "status": "mastered"},
                    "private-key",
                ]
            },
            {},
        )
        self.fixture("advance", "advance")
        with patch.dict(os.environ, WUKONG_LEGACY_OWNERS='{"s":"a"}'):
            for consent in (False, True):
                await self.start(mode="full", use_legacy_profile=consent)
                await self.answer("Where are you going?")
                payload = self.model.prompts[-1][-1]["content"]
                self.assertEqual("kp_time_place" in payload, consent)
                self.assertNotIn("private", payload)
                self.assertNotIn("kp_club_vocab", payload)

    async def test_review_focus_is_bounded_by_current_evidence(self):
        from app import speaking_review

        state = {
            "reflection": {
                "weaknesses": ["time", "distance"],
                "nextSessionPlan": speaking_review.plan_for("B", "time", "test"),
            },
            "reviewFocus": "untrusted",
        }
        speaking_review.personalize(state, ["distance"])
        self.assertEqual(state["reflection"]["nextSessionPlan"]["focusKey"], "distance")
        state["reviewFocus"] = "time"
        speaking_review.personalize(state, ["distance"])
        self.assertEqual(state["reflection"]["nextSessionPlan"]["focusKey"], "time")

    async def test_complete_writing(self):
        await self.start("writing")
        await self.answer("社交媒体|学生|考试成绩|100-150")
        self.assertIn("scope", self.snap()["evidence"])
        await self.answer("社交媒体|大学生|人际交往|100-150")
        essay = "\n\n".join(
            ["My friends talk to each other online every single day. " * 3] * 4
        )
        for answer in [
            "We chat about lunch.",
            "I think social media helps friends.",
            "College students use social media to chat.",
            "3",
            "Social media helps communication.",
            "Last week I sent a message in a group chat.",
            "This helps us stay closer.",
            "Social media can hurt friendships. For example, we text at dinner. As a result, we talk less.",
            "P,Ev,Ex",
            "We should talk more with friends.",
            essay,
        ]:
            await self.answer(answer)
        self.assertTrue(self.snap()["completed"], self.snap()["task"])

    async def test_feedback_driven_replan_and_equivalent(self):
        self.fixture("tool", "advance")
        await self.start(mode="full")
        await self.answer("Hi! What's your destination?")
        self.assertEqual(len(self.model.prompts), 2)
        self.assertIn(
            "meet",
            json.loads(self.model.prompts[1][-1]["content"])["results"][0]["result"][
                "data"
            ]["task"],
        )
        self.assertNotEqual(self.snap()["task"], "meet")

    async def test_interruption_coaching_and_return(self):
        self.fixture("answer", "probe", "probe", "coach", "advance")
        await self.start(mode="full")
        for text in ["What does destination mean?", "Hmm", "Why?", "Help"]:
            await self.answer(text)
            self.assertEqual(self.snap()["task"], "meet")
        self.assertTrue(self.snap()["lesson"]["workshop"]["assistance"])
        await self.answer("Where are you going?")
        self.assertNotEqual(self.snap()["task"], "meet")

    async def test_model_failure_format_timeout_and_retry(self):
        self.fixture("error", "format", "slow", "advance")
        await self.start(mode="full")
        old = self.snap()
        for timeout in (2, 2, 0.035):
            self.r.timeout = timeout
            await self.answer("Where are you going?", "failed")
            self.assertEqual(old, self.snap())
        self.r.timeout = 2
        await self.answer("Where are you going?")
        self.assertNotEqual(old, self.snap())

    async def test_cost_rejection_before_provider(self):
        self.fixture("advance")
        await self.start(mode="full")
        with patch.dict(
            os.environ,
            WUKONG_TURN_COST_LIMIT="0.0001",
            WUKONG_INPUT_PER_MILLION="1",
            WUKONG_OUTPUT_PER_MILLION="2",
        ):
            await self.answer("Where are you going?", "failed")
        self.assertEqual(self.model.prompts, [])

    async def test_complete_with_fixture_provider(self):
        self.fixture(*(["advance"] * 20))
        await self.start(mode="full", scenario="B")
        for card in course.cards("B"):
            state = self.snap()["lesson"]
            if route := course.target(state, card.key):
                await self.wait(self.send("point", pointing=route))
            await self.answer(card.example)
        self.assertTrue(self.snap()["completed"])
        self.assertEqual(len(self.model.prompts), 20)

    async def test_budget(self):
        self.fixture(*(["tool"] * 8))
        await self.start(mode="full")
        await self.answer("Hello?", "failed")
        self.assertEqual(len(self.model.prompts), 4)

    async def test_fifo_concurrency_dedup_and_conflict(self):
        await self.start()
        ids = [self.send("point", pointing=r, event_id=r)["id"] for r in "THR"]
        self.assertEqual(self.send("point", pointing="T", event_id="R")["id"], ids[-1])
        await self.r.bus.workers[self.sid]
        traces = self.r.store.history(self.sid)
        self.assertEqual(
            [t["trace_id"] for t in traces if t["kind"] == "student.input.received"],
            ids,
        )
        self.assertEqual(self.snap()["lesson"]["activePointing"], "R")
        await self.wait(self.send("point", pointing="H", version=0), "failed")

    async def test_cancel(self):
        self.fixture("slow")
        await self.start(mode="full")
        j = self.send(text="hello")
        await asyncio.sleep(0.02)
        self.r.cancel_task(j["id"], "a")
        await self.wait(j, "cancelled")
        self.assertEqual(self.snap()["task"], "meet")

    async def test_silent_protection_and_dedup(self):
        await self.start(mode="full")
        await self.wait(self.send("speech_start"))
        await self.wait(self.send("silence"))
        self.assertFalse(self.snap().get("offered"))
        await self.wait(self.send("speech_end"))
        await self.wait(self.send("silence"))
        self.assertTrue(self.snap()["lesson"]["workshop"]["offer"])
        await self.wait(self.send("silence"))
        self.assertEqual(len(self.model.prompts), 0)

    async def test_robot_disconnect_and_failed_voice(self):
        await self.start()
        old = self.snap()
        self.r.device(self.sid).connected = False
        await self.answer("Where are you going?", "failed")
        self.assertEqual(old, self.snap())

    async def test_adapter_motion_failure(self):
        class BrokenArm(SimulatorAdapter):
            async def execute(self, name, params):
                if name == "gesture":
                    raise ConnectionError()
                return await super().execute(name, params)

        await self.start(motion="preview")
        self.r.devices[self.sid] = BrokenArm()
        await self.answer(course.cards("A")[0].example)
        self.assertIn(
            "channel.degraded", [t["kind"] for t in self.r.store.history(self.sid)]
        )

    async def test_new_tool_validation_and_permissions(self):
        await self.start()

        async def handle(p, ctx):
            return {"data": {"name": p.name}}

        t = Tool("demo.cue", "cue", handle, Gesture, permissions=("teacher",))
        self.r.engine.registry.register(t)
        with self.assertRaises(ValueError):
            self.r.engine.registry.register(t)
        for role, args, status in [
            ("student", {"name": "nod"}, "failed"),
            ("teacher", {"angle": 90}, "failed"),
            ("teacher", {"name": "nod"}, "completed"),
        ]:
            await self.wait(
                self.r.submit_event(
                    self.sid,
                    "a",
                    Event(type="external"),
                    Action(tool=t.name, arguments=args),
                    role,
                ),
                status,
            )

    async def test_physical_lock(self):
        await self.start()
        self.r.devices[self.sid] = WukongRobotAdapter()
        with patch("app.speaking_robot.perform") as transport:
            await self.wait(
                self.r.submit_event(
                    self.sid,
                    "a",
                    Event(type="external"),
                    Action(tool="robot.motion", arguments={"name": "step"}),
                    "teacher",
                ),
                "failed",
            )
            transport.assert_not_called()

    async def test_memory_expiry_isolation(self):
        with transaction() as c:
            self.r.store.put(c, "a", "s", "profile", {"level": "B1"}, 1)
        self.assertEqual(self.r.store.retrieve("b", "s"), {})
        self.assertEqual(self.r.store.retrieve("a", "other"), {})
        with patch("app.agent.store.time.time", return_value=time.time() + 2):
            self.assertEqual(self.r.store.retrieve("a", "s"), {})

    async def test_restore_restart(self):
        await self.start()
        old = self.snap()
        self.assertEqual(self.r.restore_session(self.sid, "a")["status"], "paused")
        self.r.resume(self.sid, "a")
        self.assertGreaterEqual(self.snap()["deadline"], old["deadline"])
        old = self.snap()
        await self.r.shutdown()
        new = create_runtime()
        new.initialize()
        self.assertEqual(new.get_state(self.sid, "a")["snapshot"], old)
        self.assertEqual(new.get_state(self.sid, "a")["status"], "paused")
        self.assertFalse(new.timers)
        await new.shutdown()

    async def test_new_skill(self):
        from app.agent.skills import Writing

        class Intro(Writing):
            skill_id = "intro"

            async def run(self, ctx):
                ctx.snapshot.update(task="hello", feedback="Hello")
                await ctx.call("tablet.show_content", {"text": "Hello"})
                return ctx.progress()

        self.r.skills.register(Intro())
        await self.start("intro")
        self.assertEqual(self.snap()["tablet"]["text"], "Hello")

    async def test_memory_tools(self):
        await self.start()
        for name, value in [("store", "first"), ("update", "edited"), ("forget", None)]:
            args = {"key": "grammar"}
            if value:
                args["note"] = value
            action = Action(tool="memory." + name, arguments=args)
            await self.wait(
                self.r.submit_event(
                    self.sid, "a", Event(type="external"), action, "teacher"
                )
            )
            self.assertEqual(self.r.store.retrieve("a", "s").get("note_grammar"), value)

    async def test_incomplete_voice_receipt(self):
        class Missing(SimulatorAdapter):
            async def execute(self, name, params):
                if name == "speak":
                    return {"status": "unconfirmed"}
                return await super().execute(name, params)

        await self.start()
        self.r.devices[self.sid] = Missing()
        old = self.snap()
        await self.answer(course.cards("A")[0].example, "failed")
        self.assertEqual(self.snap(), old)

    async def test_timer_and_resume(self):
        await self.start()
        await self.wait(self.send("timer"))
        self.assertEqual(self.r.get_state(self.sid, "a")["status"], "paused")
        self.r.resume(self.sid, "a")
        self.assertGreater(self.snap()["deadline"], time.time())

    async def test_backend_is_explicit_and_scoped(self):
        from app.agent.adapters import MockBackend
        from app.agent.tools import build_registry

        seen = []

        async def save(data):
            seen.append(data)
            return {"saved": True}

        self.r.engine.registry = build_registry(
            MockBackend({("LearningRecordService", "save_progress"): save})
        )
        await self.start()
        action = Action(tool="backend.save_progress")
        for role, status in [("student", "failed"), ("teacher", "completed")]:
            job = await self.wait(
                self.r.submit_event(
                    self.sid, "a", Event(type="external"), action, role
                ),
                status,
            )
        self.assertEqual(job["result"]["data"]["mode"], "mock")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["student"], "s")
        self.assertNotIn("dialogue", seen[0])

    async def test_no_backend(self):
        result = await RestBackend({}, None).call(
            ServiceRequest("StudentService", "get", {})
        )
        self.assertEqual(result["error"], "not_configured")


class Http(Sandbox):
    def setUp(self):
        super().setUp()
        self.tokens = [secrets.token_hex(32) for _ in range(3)]
        accounts = [
            {"owner": o, "role": r, "student": s, "token": k}
            for (o, r, s), k in zip(
                [
                    ("a", "teacher", None),
                    ("a", "student", "other"),
                    ("b", "teacher", None),
                ],
                self.tokens,
            )
        ]
        self.enterContext(patch.dict(os.environ, WUKONG_ACCOUNTS=json.dumps(accounts)))
        self.c = self.enterContext(
            TestClient(app, base_url="http://testserver/api/v1/")
        )

    def auth(self, n=0):
        self.c.headers["Authorization"] = "Bearer " + self.tokens[n]

    def test_auth_scope_and_tools(self):
        self.assertEqual(self.c.get("tools").status_code, 401)
        self.auth()
        sid = self.c.post("sessions", json={"student": "s"}).json()["id"]
        self.c.post(f"agents/{sid}/start")
        body = {"session_id": sid, "arguments": {"angle": 99}}
        for name, status in [
            ("robot.motion", 422),
            ("lesson.start", 403),
            ("robot.listen", 501),
        ]:
            self.assertEqual(
                self.c.post("tools/" + name + "/execute", json=body).status_code, status
            )
        for n in (1, 2):
            self.auth(n)
            self.assertEqual(self.c.get("sessions/" + sid).status_code, 404)
            self.assertEqual(self.c.get("traces/" + sid).status_code, 404)
        self.assertEqual(self.c.get("devices").json(), [])

    def test_learning_routes(self):
        from app.agent.personalization import repository as repo

        scope = repo.Scope("a", "s", "simulated")
        with transaction() as c:
            seq = repo.record(
                c,
                scope,
                "sid",
                "e",
                "task",
                "route.via",
                repo.Assessment(
                    item_id="A_echo", result="assisted_correct", revised=False
                ),
                int(time.time()),
            )
        path = "students/s/"
        self.auth()
        self.assertEqual(self.c.get(path + "concepts").json()["concepts"], [])
        self.assertEqual(len(self.c.get(path + "evidence?source=simulated").json()), 1)
        body = {"expected_revision": 0, "review_enabled": True}
        self.assertEqual(
            self.c.put(path + "preferences", json=body).json()["revision"], 1
        )
        self.assertEqual(self.c.put(path + "preferences", json=body).status_code, 409)
        endpoint = path + f"evidence/{seq}/invalidate?source=simulated"
        self.auth(1)
        self.assertEqual(self.c.get(path + "concepts").status_code, 404)
        self.assertEqual(self.c.post(endpoint).status_code, 403)
        self.auth(2)
        self.assertEqual(self.c.post(endpoint).status_code, 404)
        self.auth()
        self.assertTrue(self.c.post(endpoint).json()["invalidated"])
        self.assertEqual(self.c.delete(path + "memory").status_code, 200)
        self.assertEqual(self.c.get(path + "preferences").json()["revision"], 0)

    def test_profile_and_delete(self):
        self.auth()
        self.c.put("students/s/profile", json={"level": "A2"})
        self.assertEqual(self.c.get("students/s/profile").json()["level"], "A2")
        self.c.delete("students/s/memory")
        self.assertEqual(self.c.get("students/s/memory").json(), {})
