"""Student memory. A turn stages changes until the runtime accepts its version."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from fastapi import HTTPException

from ..privacy import clean
from .store import MemoryRepository, transaction

if TYPE_CHECKING:
    from .context import Context
    from .skill import SkillRegistry


@dataclass
class TurnMemory:
    """Session-local view and proposed writes. Neither survives a failed turn."""

    values: dict
    changes: dict = field(default_factory=dict)
    episode: dict | None = None
    refreshed: bool | None = None

    def change_note(self, operation, key, note=None):
        key = "note_" + key
        if operation == "store" and key in self.values:
            raise FileExistsError(key)
        if operation == "update" and key not in self.values:
            raise KeyError(key)
        self.changes[key] = None if operation == "forget" else clean(note)

    def stage_progress(self, ctx: "Context", before: dict, now: float):
        after = ctx.progress()
        skill = ctx.skill.skill_id
        self.changes["progress"] = dict(skill=skill, **after)
        if before["attempts"] and before["task"] != after["task"]:
            self.episode = {
                "skill": skill,
                "task": before["task"],
                "attempts": before["attempts"],
                "ts": now,
            }
        if after["completed"]:
            self.changes["last_" + skill] = ctx.skill.summary(ctx)


class MemoryManager:
    def __init__(self, store: MemoryRepository, skills: "SkillRegistry"):
        self.store = store
        self.skills = skills

    def initialize(self):
        for skill in self.skills.values():
            if skill.memory is not None:
                with transaction() as c:
                    skill.memory.initialize(c)

    def for_skill(self, skill_id):
        skill = self.skills.get(skill_id)
        if skill is None or skill.memory is None:
            raise HTTPException(404, "course memory unavailable")
        return skill.memory

    def retrieve(self, owner, student):
        """Full student record for authorized human readers, including older formats."""
        return self.store.retrieve(owner, student)

    def recall(self, state, *, human=False) -> TurnMemory:
        values = self.retrieve(state["owner"], state["student"])
        if human:
            return TurnMemory(values)
        skill = state["config"]["skill"]
        scoped = {
            k: v
            for k, v in values.items()
            if k in ("profile", "last_" + skill) or k.startswith("note_")
        }
        if values.get("progress", {}).get("skill") == skill:
            scoped["progress"] = values["progress"]
        # Older episodes lack provenance. Keep them for the teacher only.
        if "episodes" in values:
            scoped["episodes"] = [
                row for row in values["episodes"] if row.get("skill") == skill
            ]
        return TurnMemory(scoped)

    def restore(self, ctx: "Context"):
        """Refresh a course snapshot before grading or just after creating it."""
        if ctx.skill.memory is not None:
            with transaction() as c:
                ctx.memory.refreshed = ctx.skill.memory.restore(c, ctx)

    def commit(self, c, ctx: "Context") -> list[str]:
        """Runs within the guarded job/session transaction. No await or external I/O."""
        owner, student = ctx.state["owner"], ctx.state["student"]
        pending = ctx.memory
        if ctx.skill.memory is not None and pending.refreshed is not None:
            ctx.skill.memory.commit(c, ctx)
        if pending.episode is not None:
            # A different session may have appended an episode during model I/O.
            latest = self.store.get(c, owner, student, "episodes") or []
            pending.changes["episodes"] = (latest + [pending.episode])[-30:]
        for key, value in pending.changes.items():
            if value is None:
                self.store.delete(c, owner, student, key)
            else:
                self.store.put(c, owner, student, key, value)
        return list(pending.changes)

    def save_profile(self, owner, student, profile, ttl):
        data = {k: clean(v) if isinstance(v, str) else v for k, v in profile.items()}
        with transaction() as c:
            self.store.put(c, owner, student, "profile", data, ttl)
        return data

    def forget(self, owner, student):
        with transaction() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute(
                "SELECT 1 FROM agent_session WHERE owner=? AND student=? AND status='running'",
                (owner, student),
            ).fetchone():
                raise HTTPException(409, "pause sessions first")
            count = self.store.delete(c, owner, student)
            for skill in self.skills.values():
                if skill.memory is not None:
                    count += skill.memory.forget(c, owner, student)
            return count
