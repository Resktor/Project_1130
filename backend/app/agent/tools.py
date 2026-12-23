import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from .protocol import Strict, uid


class Empty(Strict):
    pass


class Result(Strict):
    data: dict


class Content(Strict):
    text: str = Field(min_length=1, max_length=500)


class MemoryKey(Strict):
    key: Literal["preference", "review", "grammar", "weakness", "mastery"]


class MemoryNote(MemoryKey):
    note: str = Field(min_length=1, max_length=180)


class Speech(Content):
    rate: float = Field(default=0.9, ge=0.7, le=1)


class Gesture(Strict):
    name: Literal[
        "greeting",
        "nod",
        "encourage",
        "thinking",
        "point_left",
        "point_right",
        "listening",
        "celebrate",
        "rest",
        "tilt",
        "shake",
        "arm_invite",
        "arm_praise",
        "left_invite",
        "arm_hello",
        "both_cheer",
        "step",
    ]


class Expression(Strict):
    name: str = Field(pattern="^[a-z_]{1,32}$")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    handler: Callable | None
    input_schema: type = Empty
    output_schema: type = Result
    permissions: tuple = ("skill",)
    risk_level: str = "low"
    timeout: float = 5
    retry_policy: int = 0
    idempotency: bool = False
    capabilities: tuple = ()
    version: str = "1.0"
    resource: str = ""
    mode: str = "local"

    def describe(self):
        return {
            **{k: v for k, v in vars(self).items() if k != "handler"},
            "input_schema": self.input_schema.model_json_schema(),
            "output_schema": self.output_schema.model_json_schema(),
        }


class Registry(dict):
    def register(self, tool):
        if tool.name in self or (
            tool.retry_policy and (not tool.idempotency or tool.risk_level != "low")
        ):
            raise ValueError(tool.name)
        self[tool.name] = tool

    def available(self, role):
        return {k: v for k, v in self.items() if v.handler and role in v.permissions}


class Policy:
    def validate(self, tool, arguments, ctx, role):
        if not tool.handler:
            raise NotImplementedError(tool.mode)
        if role not in tool.permissions or tool.risk_level == "high":
            raise PermissionError(tool.name)
        if tool.mode == "simulated" and not ctx.robot.simulated:
            raise PermissionError("physical")
        if tool.resource == "motion" and ctx.config["motion"] != "preview":
            raise PermissionError("motion")
        if ctx.snapshot.get("speaking") and tool.resource in ("voice", "motion"):
            raise PermissionError("busy")
        return tool.input_schema.model_validate(arguments)


class Engine:
    def __init__(self, registry, policy=None):
        self.registry = registry
        self.policy = policy or Policy()
        self.locks = defaultdict(asyncio.Lock)

    async def execute(self, name, args, ctx, role):
        ctx.calls += 1
        if ctx.calls > 16:
            raise RuntimeError("tool_limit")
        tool = self.registry[name]
        call = uid()
        ctx.log(
            "tool.execution.started",
            {
                "tool": name,
                "fields": list(args.keys() & tool.input_schema.model_fields.keys()),
                "mode": tool.mode,
            },
            call,
        )
        try:
            params = self.policy.validate(tool, args, ctx, role)
            async with asyncio.timeout(tool.timeout):

                async def invoke():
                    for attempt in range(tool.retry_policy + 1):
                        try:
                            value = await tool.handler(params, ctx)
                            return tool.output_schema.model_validate(value).model_dump(
                                mode="json"
                            )
                        except ConnectionError:
                            if attempt == tool.retry_policy:
                                raise

                if tool.resource:
                    async with self.locks[tool.resource]:
                        result = await invoke()
                else:
                    result = await invoke()
        except (Exception, asyncio.CancelledError) as exc:
            ctx.log(
                "tool.execution.failed",
                {"tool": name, "error": type(exc).__name__},
                call,
            )
            raise
        ctx.log(
            "tool.execution.completed",
            {"tool": name, "fields": list(result), "mode": tool.mode},
            call,
        )
        return result


CATALOG = {
    "robot": "get_state get_battery get_posture speak stop_speaking listen stop_listening expression gesture motion light stop_motion get_capabilities",
    "perception": "observe get_presence get_activity detect_silence get_attention get_audio_level",
    "lesson": "start pause resume restart get_progress generate_task evaluate_answer provide_hint correct_expression adjust_difficulty extend_practice finish",
    "memory": "retrieve store update forget get_student_profile get_learning_history",
    "tablet": "show_content update_map highlight show_feedback show_question wait_for_input",
    "backend": "get_student get_course get_material save_progress submit_assessment generate_report",
}


def build_registry(backend=None):
    registry = Registry()
    readers = ("teacher", "model", "skill", "student")

    def bind(name, fn, schema=Empty, **kwargs):
        registry.register(
            Tool(name, name.replace(".", " · ").replace("_", " "), fn, schema, **kwargs)
        )

    def read(fn):
        async def handler(_, ctx):
            return {"data": fn(ctx)}

        return handler

    async def run_skill(_, ctx):
        return {"data": await ctx.skill.run(ctx)}

    for name in ("start", "generate_task", "evaluate_answer", "provide_hint"):
        bind("lesson." + name, run_skill, timeout=35)
    bind("lesson.get_progress", read(lambda c: c.progress()), permissions=readers)
    bind(
        "memory.get_student_profile",
        read(lambda c: c.memories.get("profile", {})),
        permissions=readers,
    )
    bind(
        "memory.get_learning_history",
        read(lambda c: {"episodes": c.memories.get("episodes", [])}),
        permissions=readers,
    )
    bind(
        "memory.retrieve", read(lambda c: c.memories), permissions=("teacher", "skill")
    )

    def change_memory(operation):
        async def handler(args, ctx):
            from ..speaking_agent import clean

            key = "note_" + args.key
            if operation == "store" and key in ctx.memories:
                raise FileExistsError(key)
            if operation == "update" and key not in ctx.memories:
                raise KeyError(key)
            ctx.changes[key] = None if operation == "forget" else clean(args.note)
            return {"data": {"operation": operation, "key": args.key}}

        return handler

    for op in ("store", "update", "forget"):
        bind(
            "memory." + op,
            change_memory(op),
            MemoryKey if op == "forget" else MemoryNote,
            permissions=("teacher",),
        )
    bind(
        "perception.detect_silence",
        read(lambda c: {"silent": c.event.type == "silence"}),
        permissions=readers,
    )
    bind(
        "perception.get_activity",
        read(lambda c: {"speaking": c.snapshot.get("speaking", False)}),
        permissions=readers,
    )
    bind(
        "backend.get_course",
        read(
            lambda c: {
                "id": c.skill.skill_id,
                "description": c.skill.description,
                "goal": c.skill.learning_objectives,
                "criteria": c.skill.success_criteria,
            }
        ),
        permissions=readers,
    )
    bind(
        "backend.get_material",
        read(lambda c: c.skill.material()),
        permissions=("teacher", "student", "skill"),
    )

    def display(name):
        async def handler(args, ctx):
            ctx.snapshot["tablet"] = {"type": name, "text": args.text}
            return {"data": ctx.snapshot["tablet"]}

        return handler

    for name in (
        "show_content",
        "show_feedback",
        "show_question",
        "highlight",
        "update_map",
    ):
        bind(
            "tablet." + name,
            display(name),
            Content,
            permissions=("teacher", "skill", "model"),
        )

    def device(name):
        async def handler(args, ctx):
            value = await ctx.robot.execute(name, args.model_dump())
            if (
                name not in ("get_state", "get_capabilities")
                and value.get("status") != "completed"
            ):
                raise ConnectionError("missing receipt")
            ctx.log("robot.state.changed", value)
            return {"data": value}

        return handler

    for name, schema, resource in [
        ("get_state", Empty, ""),
        ("get_capabilities", Empty, ""),
        ("speak", Speech, "voice"),
        ("expression", Expression, "face"),
        ("gesture", Gesture, "motion"),
        ("motion", Gesture, "motion"),
        ("stop_motion", Empty, "stop"),
        ("stop_speaking", Empty, "stop"),
    ]:
        bind(
            "robot." + name,
            device(name),
            schema,
            mode="simulated",
            resource=resource,
            permissions=readers if not resource else ("teacher", "skill", "model"),
            capabilities=(name,),
        )
    if backend is not None:
        from .adapters import ServiceRequest

        def endpoint(service, operation):
            async def request(_, ctx):
                # Never accept an endpoint, student ID or raw transcript from the caller.
                payload = {
                    "owner": ctx.state["owner"],
                    "student": ctx.state["student"],
                    "skill": ctx.skill.skill_id,
                }
                if operation in ("save_progress", "submit_assessment"):
                    payload.update(
                        task=ctx.snapshot["task"],
                        completed=ctx.snapshot["completed"],
                        version=ctx.state["version"],
                        session_id=ctx.state["id"],
                    )
                response = await backend.call(
                    ServiceRequest(service, operation, payload)
                )
                if "error" in response:
                    raise ConnectionError(response["error"])
                return {"data": response}

            return request

        for service, operation in [
            ("StudentService", "get_student"),
            ("LearningRecordService", "save_progress"),
            ("AssessmentService", "submit_assessment"),
            ("ReportService", "generate_report"),
        ]:
            bind(
                "backend." + operation,
                endpoint(service, operation),
                mode=backend.mode,
                timeout=7,
                permissions=("teacher",),
                risk_level="private",
            )

    for prefix, names in CATALOG.items():
        for name in names.split():
            key = prefix + "." + name
            if key not in registry:
                bind(
                    key,
                    None,
                    mode="not_configured" if prefix == "backend" else "unsupported",
                    permissions=(),
                )
    return registry
