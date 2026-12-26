"""Course extension contract. Instances are shared, all mutable lesson data lives in the turn."""

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Mapping
from inspect import iscoroutinefunction
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from fastapi import HTTPException
from pydantic import BaseModel, TypeAdapter

from .protocol import Event, Id

if TYPE_CHECKING:
    from .context import Context


class LessonState(BaseModel):
    task: str
    completed: bool
    attempts: int


@runtime_checkable
class SkillMemory(Protocol):
    """Optional course persistence, using the caller's SQLite transaction."""

    def initialize(self, c) -> None: ...
    def restore(self, c, ctx: "Context") -> bool: ...
    def commit(self, c, ctx: "Context") -> None: ...
    def forget(self, c, owner: str, student: str) -> int: ...


@runtime_checkable
class Practice(Protocol):
    """Optional local coaching. Writes use the same transaction as the lesson."""

    def intercept(self, ctx: "Context") -> bool: ...
    def commit(self, c, ctx: "Context", now: float) -> None: ...
    def transition(self, c, state: dict, status: str, now: float) -> None: ...


class Skill(ABC):
    skill_id: str
    description: str
    learning_objectives: str
    success_criteria: str
    prompts: str
    assessment_policy: Callable
    completion_conditions: str
    required_tools: tuple[str, ...] = ()
    versioned_events: frozenset[str] = frozenset()
    retain_dialogue: bool = True
    memory: SkillMemory | None = None
    practice: Practice | None = None
    followup: Callable | None = None
    input_schema: type[BaseModel] = Event
    state_schema: type[BaseModel] = LessonState

    @abstractmethod
    async def run(self, ctx: "Context") -> dict:
        """Process one lesson event using the turn's snapshot and policy-checked tools."""

    def validate_settings(self, settings):
        if settings.course is not None:
            raise HTTPException(422, "this skill does not accept a textbook")

    def validate_activation(self, c, state: dict) -> None:
        """Optional guard inside the start/resume write transaction. No external I/O."""

    def suppress_hint(self, ctx: "Context") -> bool:
        return False

    def handle_auxiliary(self, ctx: "Context") -> dict:
        """Handle a course-only event without advancing the main lesson."""
        raise HTTPException(409, "unsupported course event")

    def model_context(self, ctx: "Context") -> dict:
        return {}

    def material(self) -> dict:
        return {}

    def summary(self, ctx: "Context") -> dict:
        return ctx.progress()


class SkillRegistry(Mapping[str, Skill]):
    """Validate once at registration, before creating a session for a student."""

    def __init__(self):
        self._skills: dict[str, Skill] = {}

    def __getitem__(self, key: str) -> Skill:
        return self._skills[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._skills)

    def __len__(self) -> int:
        return len(self._skills)

    def register(self, skill: Skill) -> None:
        if not isinstance(skill, Skill) or not iscoroutinefunction(skill.run):
            raise TypeError("expected a Skill with async run")
        key = TypeAdapter(Id).validate_python(getattr(skill, "skill_id", None))
        if key in self:
            raise ValueError(f"duplicate skill: {key}")
        for field in (
            "description",
            "learning_objectives",
            "success_criteria",
            "prompts",
            "completion_conditions",
        ):
            value = getattr(skill, field, None)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key} requires {field}")
        if not callable(getattr(skill, "assessment_policy", None)):
            raise TypeError(f"{key} requires an assessment policy")
        for schema in (skill.input_schema, skill.state_schema):
            if not isinstance(schema, type) or not issubclass(schema, BaseModel):
                raise TypeError(f"{key} requires Pydantic schemas")
        if not isinstance(skill.required_tools, tuple) or not all(
            isinstance(tool, str) and tool.strip() for tool in skill.required_tools
        ):
            raise TypeError(f"{key} requires a tuple of tool names")
        if skill.memory is not None and not isinstance(skill.memory, SkillMemory):
            raise TypeError(f"{key} requires a complete skill memory adapter")
        if skill.practice is not None and not isinstance(skill.practice, Practice):
            raise TypeError(f"{key} requires a complete practice adapter")
        if skill.followup is not None and not callable(skill.followup):
            raise TypeError(f"{key} requires a callable followup")
        self._skills[key] = skill
