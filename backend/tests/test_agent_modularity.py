"""Offline extension and isolation contracts for the reusable teaching runtime."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import db
from app.agent.protocol import Event, Settings
from app.agent.runtime import AgentRuntime
from app.agent.skill import Skill, SkillRegistry
from app.agent.store import transaction
from app.agent.tools import Engine, Tool, build_registry


async def get_word(_, ctx):
    return {"data": {"word": "north"}}


class Vocabulary(Skill):
    """A complete third skill. No dependency on either built-in course."""

    skill_id = "vocabulary"
    description = "Direction vocabulary"
    learning_objectives = "Recall the opposite of south"
    required_tools = ("vocabulary.draw", "tablet.show_question")
    prompts = "What is the opposite of south?"
    success_criteria = "Match the target word"
    assessment_policy = staticmethod(lambda text, target: text.casefold() == target)
    completion_conditions = "One correct answer"

    async def run(self, ctx):
        snap = ctx.snapshot
        if ctx.event.type == "ready":
            card = await ctx.call("vocabulary.draw")
            snap.update(task="opposite", target=card["data"]["word"])
            await ctx.call("tablet.show_question", {"text": self.prompts})
        elif self.assessment_policy(ctx.event.text, snap["target"]):
            snap.update(task="done", completed=True, feedback="Correct")
        else:
            snap["attempts"] += 1
            snap["feedback"] = "Try again"
        return ctx.progress()


class Registration(unittest.TestCase):
    def test_independent_skill_process_does_not_load_classroom_or_hardware(self):
        # Use a clean interpreter. Other tests also exercise the combined classroom.
        child = subprocess.run(
            [
                sys.executable,
                "-c",
                """
import json, sys, unittest
from tests.test_agent_modularity import Extension
case = Extension("test_new_skill_and_tool_without_builtin_courses")
result = unittest.TextTestRunner().run(case)
if not result.wasSuccessful():
    raise SystemExit(1)
print(json.dumps([name for name in sys.modules if name.startswith("app.")]))
""",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            check=True,
            text=True,
            timeout=20,
        )
        modules = json.loads(child.stdout)
        self.assertIn("app.agent.loop", modules)
        self.assertIn("app.agent.adapters", modules)
        forbidden = (
            "app.speaking_",
            "app.writing_",
            "app.social",
            "app.workshop",
            "app.agent.skills.speaking",
            "app.agent.skills.writing",
            "app.usb_robot",
            "app.wifi_robot",
            "app.wukong_transport",
        )
        self.assertEqual([name for name in modules if name.startswith(forbidden)], [])

    def test_reject_duplicates_and_invalid_metadata_before_session(self):
        skills = SkillRegistry()
        skills.register(Vocabulary())
        with self.assertRaises(ValueError):
            skills.register(Vocabulary())
        for key, value, error in (
            ("skill_id", "../new", ValueError),
            ("prompts", "", ValueError),
            ("state_schema", dict, TypeError),
            ("required_tools", "a.tool", TypeError),
            ("assessment_policy", None, TypeError),
            ("memory", object(), TypeError),
            ("followup", "invalid", TypeError),
            ("run", lambda ctx: {}, TypeError),
        ):
            with self.subTest(key=key):
                skill = Vocabulary()
                skill.skill_id = "new"
                setattr(skill, key, value)
                with self.assertRaises(error):
                    skills.register(skill)
        self.assertEqual(list(skills), ["vocabulary"])


class Extension(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.object(db, "DEFAULT_DB_PATH", Path(directory) / "test.db")
        )
        skills = SkillRegistry()
        skills.register(Vocabulary())
        registry = build_registry()
        registry.register(Tool("vocabulary.draw", "Draw a word", get_word))
        self.model = Mock(
            side_effect=AssertionError("rule-only skill requested a model")
        )
        self.runtime = AgentRuntime(skills, Engine(registry), self.model)
        self.runtime.initialize()
        self.addAsyncCleanup(self.runtime.shutdown)

    async def wait(self, job, status="completed"):
        await self.runtime.bus.workers[job["sid"]]
        result = self.runtime.store.job(job["id"], "owner")
        self.assertEqual(result["status"], status, result)
        return result["result"]

    async def test_new_skill_and_tool_without_builtin_courses(self):
        runtime = self.runtime
        settings = Settings(skill="vocabulary", student="one")
        sid = runtime.create_session("owner", settings)["id"]
        await self.wait(runtime.start(sid, "owner"))
        snap = runtime.get_state(sid, "owner")["snapshot"]
        self.assertEqual(snap["tablet"]["text"], Vocabulary.prompts)
        for word in ("east", "NORTH"):
            await self.wait(
                runtime.submit_event(sid, "owner", Event(type="text", text=word))
            )
        self.assertEqual(runtime.get_state(sid, "owner")["status"], "completed")
        memory = runtime.store.retrieve("owner", "one")
        self.assertTrue(memory["last_vocabulary"]["completed"])
        self.assertEqual(memory["episodes"][0]["task"], "opposite")
        self.assertEqual(memory["progress"]["skill"], "vocabulary")
        self.model.assert_not_called()

    async def test_concurrent_sessions_append_to_latest_history(self):
        runtime = self.runtime
        settings = Settings(skill="vocabulary", student="one")
        sessions = [runtime.create_session("owner", settings)["id"] for _ in range(2)]
        for sid in sessions:
            await self.wait(runtime.start(sid, "owner"))
            await self.wait(
                runtime.submit_event(sid, "owner", Event(type="text", text="east"))
            )
        previous = [{"task": str(i)} for i in range(29)]
        with transaction() as c:
            runtime.store.put(c, "owner", "one", "episodes", previous)
        skill = runtime.skills["vocabulary"]
        run = skill.run
        gate = asyncio.Barrier(2)

        async def overlap(ctx):
            async with asyncio.timeout(3):
                await gate.wait()
            return await run(ctx)

        with patch.object(skill, "run", overlap):
            jobs = [
                runtime.submit_event(sid, "owner", Event(type="text", text="north"))
                for sid in sessions
            ]
            await asyncio.gather(*(self.wait(job) for job in jobs))
        rows = runtime.memory.retrieve("owner", "one")["episodes"]
        self.assertEqual(len(rows), 30)
        self.assertEqual(rows[:-2], previous[1:])
        for row in rows[-2:]:
            self.assertEqual(row["skill"], "vocabulary")
            self.assertEqual(row["task"], "opposite")
            self.assertEqual(row["attempts"], 1)

    async def test_bounded_dialogue_and_failed_commit_leave_state_intact(self):
        runtime = self.runtime
        runtime.context.max_dialogue = 2
        settings = Settings(skill="vocabulary", student="one")
        sid = runtime.create_session("owner", settings)["id"]
        await self.wait(runtime.start(sid, "owner"))
        for word in ("west", "south", "east"):
            await self.wait(
                runtime.submit_event(sid, "owner", Event(type="text", text=word))
            )
        state = runtime.get_state(sid, "owner")
        history = state["snapshot"]["dialogue"]
        self.assertEqual([row["text"] for row in history], ["south", "east"])
        memory = runtime.memory.retrieve("owner", "one")
        runtime.context.max_snapshot_chars = 1
        await self.wait(
            runtime.submit_event(sid, "owner", Event(type="text", text="north")),
            "failed",
        )
        self.assertEqual(runtime.get_state(sid, "owner"), state)
        self.assertEqual(runtime.memory.retrieve("owner", "one"), memory)

    async def test_late_skill_memory_uses_the_same_transaction_and_student_scope(self):
        class PracticeMemory:
            def initialize(self, c):
                c.execute("CREATE TABLE word_practice(owner, student, task)")

            def restore(self, c, ctx):
                ctx.local["task_before"] = ctx.snapshot["task"]
                return False

            def commit(self, c, ctx):
                if ctx.snapshot["completed"]:
                    c.execute(
                        "INSERT INTO word_practice VALUES (?,?,?)",
                        (
                            ctx.state["owner"],
                            ctx.state["student"],
                            ctx.local["task_before"],
                        ),
                    )

            def forget(self, c, owner, student):
                return c.execute(
                    "DELETE FROM word_practice WHERE owner=? AND student=?",
                    (owner, student),
                ).rowcount

        class Practice(Vocabulary):
            skill_id = "practice"
            memory = PracticeMemory()

        runtime = self.runtime
        runtime.skills.register(Practice())
        for student in ("one", "two"):
            settings = Settings(skill="practice", student=student)
            sid = runtime.create_session("owner", settings)["id"]
            await self.wait(runtime.start(sid, "owner"))
            with patch.object(runtime.context, "serialize", side_effect=ValueError):
                await self.wait(
                    runtime.submit_event(
                        sid, "owner", Event(type="text", text="north")
                    ),
                    "failed",
                )
            await self.wait(
                runtime.submit_event(sid, "owner", Event(type="text", text="north"))
            )
        runtime.memory.forget("owner", "one")
        with transaction() as c:
            rows = c.execute("SELECT owner,student,task FROM word_practice").fetchall()
        self.assertEqual([tuple(row) for row in rows], [("owner", "two", "opposite")])

    async def test_unsupported_course_event_does_not_advance_lesson(self):
        runtime = self.runtime
        settings = Settings(skill="vocabulary", student="one")
        sid = runtime.create_session("owner", settings)["id"]
        await self.wait(runtime.start(sid, "owner"))
        state = runtime.get_state(sid, "owner")
        choice = Event(type="focus_answer", version=state["version"], text="north")
        error = await self.wait(runtime.submit_event(sid, "owner", choice), "failed")
        self.assertEqual(error["status"], 409)
        self.assertEqual(runtime.get_state(sid, "owner"), state)


class SharedConfiguration(unittest.IsolatedAsyncioTestCase):
    async def test_runtime_and_original_classroom_share_the_same_provider_settings(
        self,
    ):
        from fastapi import HTTPException

        from app import deepseek, speaking_agent
        from app.agent.models import DeepSeek
        from app.schemas import LlmOverride

        self.assertIs(speaking_agent.credentials, deepseek.credentials)
        provider = DeepSeek()
        self.assertEqual(provider.url, speaking_agent.BASE)
        self.assertEqual(provider.name, speaking_agent.MODELS[0])
        with patch.dict(
            os.environ,
            WUKONG_SPEAKING_KEYCHAIN="0",
            DEEPSEEK_API_KEY="offline-fixture",
            DEEPSEEK_BASE_URL=deepseek.BASE,
        ):
            with patch("app.deepseek.subprocess.run") as helper:
                self.assertEqual(
                    await provider.headers(),
                    {"Authorization": "Bearer offline-fixture"},
                )
                helper.assert_not_called()
            override = LlmOverride(apiBaseUrl="https://invalid.example")
            with self.assertRaises(HTTPException) as denied:
                await speaking_agent.credentials(override)
            self.assertEqual(denied.exception.status_code, 400)
