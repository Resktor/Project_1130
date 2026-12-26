"""One speculative turn per job. No learner data is kept on a shared skill instance."""

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from .memory import MemoryManager, TurnMemory
from .models import Planner
from .protocol import Event
from .skill import Skill
from .store import dump
from .tools import Engine


@dataclass
class Context:
    state: dict
    event: Event
    jid: str
    skill: Skill
    engine: Engine
    robot: Any
    trace: Callable
    model_factory: Callable
    memory: TurnMemory
    manager: "ContextManager"
    followup: Any = None
    calls: int = 0
    local: dict = field(default_factory=dict)
    committed_events: list[tuple[str, dict]] = field(default_factory=list)

    @property
    def config(self):
        return self.state["config"]

    @property
    def practice(self):
        return self.skill.practice if self.config["mode"] == "practice" else None

    @property
    def snapshot(self):
        return self.state["snapshot"]

    @property
    def memories(self):
        return self.memory.values

    @cached_property
    def planner(self):
        # Rule-only lessons and device events never need a model.
        return Planner(self.model_factory(), self)

    def log(self, kind, detail, call=None):
        self.trace(self.state["id"], kind, detail, self.jid, self.event.event_id, call)

    async def call(self, name, args=None, role="skill"):
        return await self.engine.execute(name, args or {}, self, role)

    def progress(self):
        return {
            k: self.snapshot.get(k)
            for k in ("goal", "task", "completed", "attempts", "feedback")
        }


class ContextManager:
    max_dialogue = 80
    max_snapshot_chars = 1_000_000

    def __init__(self, memory: MemoryManager):
        self.memory = memory

    def build(self, runtime, state, event, jid, *, human=False) -> Context:
        config = state["config"]
        followup = None
        if event.type == "ready" and config.get("previous_session_id"):
            followup = runtime.previous_lesson(state["owner"], config)
        return Context(
            state=state,
            event=event,
            jid=jid,
            skill=runtime.skills[config["skill"]],
            engine=runtime.engine,
            robot=runtime.device(state["id"]),
            trace=runtime.trace,
            model_factory=runtime.model,
            memory=self.memory.recall(state, human=human),
            manager=self,
            followup=followup,
        )

    def record(self, ctx: Context, before, now):
        if not ctx.skill.retain_dialogue:
            ctx.memory.stage_progress(ctx, before, now)
            return
        ctx.snapshot["dialogue"] = (
            ctx.snapshot["dialogue"]
            + [
                {
                    "type": ctx.event.type,
                    "text": ctx.event.text,
                    "task": before["task"],
                    "feedback": ctx.snapshot.get("feedback"),
                }
            ]
        )[-self.max_dialogue :]
        ctx.memory.stage_progress(ctx, before, now)

    def model_context(self, ctx: Context):
        """Only a bounded, skill-scoped view reaches the planner."""
        cross_course = {}
        if ctx.config.get("use_legacy_profile"):
            from .profile import learning_context

            cross_course = learning_context(ctx.state["owner"], ctx.state["student"])
        return {
            **ctx.skill.model_context(ctx),
            "profile": ctx.memories.get("profile"),
            "cross_course": cross_course,
            "previous": ctx.memories.get("progress"),
            "notes": {k: v for k, v in ctx.memories.items() if k.startswith("note_")},
            "episodes": ctx.memories.get("episodes", [])[-3:],
            "settings": {k: ctx.config[k] for k in ("difficulty", "goal", "minutes")},
        }

    def serialize(self, ctx: Context) -> str:
        snapshot = dump(ctx.snapshot)
        # Keep the original serialized-character limit for existing multilingual lessons.
        if len(snapshot) > self.max_snapshot_chars:
            raise ValueError("snapshot_limit")
        return snapshot
