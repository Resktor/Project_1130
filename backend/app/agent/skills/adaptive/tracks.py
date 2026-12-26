"""Host-registered textbook formats. Catalog data cannot import code or name a handler."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import partial

from pydantic import TypeAdapter

from ...protocol import Id
from .curriculum import TARGETS, Exercise, Grade, Target, assess
from .mandatory import textbook_task
from .materials import supplement
from .planner import Plan
from .syllabus import pin, required
from .writing import record_work


@dataclass(frozen=True)
class CourseDefinition:
    """One textbook format. All callbacks are local and shared between learners."""

    key: str
    module_type: str
    label: str
    targets: Mapping[str, Target]
    freeze: Callable[[dict], dict]
    syllabus: Callable[[dict, str | None], list[dict]]
    task: Callable[[dict, str, dict, dict], Exercise]
    practice: Callable[[dict, Plan, dict, list], Exercise]
    assess: Callable[[Exercise, str, str, str | None], Grade]
    scenario: Callable[[dict], str | None] | None = None
    record: Callable[[dict, str, Grade], None] | None = None
    legacy_entry: bool = False
    allow_free_context: bool = False
    prerequisites: Mapping[str, tuple[tuple[str, str], ...]] = field(
        default_factory=dict
    )

    def prepare(self, content):
        book = self.freeze(content)
        rows = self.syllabus(book, self.scenario({}) if self.scenario else None)
        if (
            not rows
            or len({r["id"] for r in rows}) != len(rows)
            or any(not r["id"] or r["target"] not in self.targets for r in rows)
        ):
            raise ValueError("incomplete chapter")
        book["required_count"] = len(rows)
        return book


class Courses:
    def __init__(self, extensions=()):
        self.by_key = {}
        self.by_type = {}
        for definition in (*defaults(), *extensions):
            self.register(definition)

    def register(self, definition: CourseDefinition):
        if not isinstance(definition, CourseDefinition):
            raise TypeError("expected CourseDefinition")
        adapter = TypeAdapter(Id)
        key, module = (
            adapter.validate_python(definition.key),
            adapter.validate_python(definition.module_type),
        )
        if key in self.by_key or module in self.by_type:
            raise ValueError("duplicate course definition")
        if (
            not definition.label.strip()
            or not definition.targets
            or any(
                not isinstance(t, Target) or not t.label
                for t in definition.targets.values()
            )
            or not all(
                callable(f)
                for f in (
                    definition.freeze,
                    definition.syllabus,
                    definition.task,
                    definition.practice,
                    definition.assess,
                )
            )
            or any(
                f is not None and not callable(f)
                for f in (definition.scenario, definition.record)
            )
        ):
            raise ValueError("incomplete course definition")
        self.by_key[key] = definition
        self.by_type[module] = definition


def alternate(progress):
    return "B" if progress.get("last_scenario") == "A" else "A"


FOUNDATIONS = {
    "speaking": {
        "comparison": (("units", "时间与距离单位"),),
        "detour": (("via", "路线与方向"), ("access", "无障碍需求")),
    },
    "writing": {
        "writing_explain": (("writing_example", "举例支持"),),
        "writing_ending": (("writing_opinion", "表达立场"),),
    },
}


def defaults():
    for key, module, label in (
        ("speaking", "speaking_dialogue", "口语"),
        ("listening", "listening_speaking", "听说"),
        ("writing", "writing", "写作"),
    ):
        yield CourseDefinition(
            key,
            module,
            label,
            TARGETS,
            partial(pin, track=key),
            partial(_required, key),
            partial(textbook_task, key),
            partial(supplement, key),
            assess,
            scenario=alternate if key == "speaking" else None,
            record=record_work if key == "writing" else None,
            legacy_entry=True,
            allow_free_context=True,
            prerequisites=FOUNDATIONS.get(key, {}),
        )


def _required(track, book, scenario):
    return required(book, track, scenario)
