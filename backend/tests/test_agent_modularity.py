"""Offline extension and isolation contracts for the reusable teaching runtime."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import db
from app.agent.protocol import Event, Settings
from app.agent.runtime import AgentRuntime
from app.agent.skill import Skill, SkillRegistry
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
        self.runtime = AgentRuntime(skills, Engine(registry), object)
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
