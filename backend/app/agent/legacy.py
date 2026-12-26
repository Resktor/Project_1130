"""Trusted classroom bindings. The API and planner cannot construct this context."""

from collections import deque

from .. import agent_engine, speaking_api
from .adapters import WukongRobotAdapter
from .protocol import uid
from .tools import Empty, Result, Tool


class ClassroomContext:
    def __init__(self, payload, history):
        self.payload = payload
        self.history = history
        self.calls = 0
        self.snapshot = {}
        self.trace_id = uid()

    def log(self, kind, detail, call):
        # Never log requests, student IDs or browser credentials.
        self.history.append(
            {
                "trace_id": self.trace_id,
                "kind": kind,
                "detail": detail,
                "tool_call_id": call,
            }
        )


class Classroom:
    def __init__(self, engine, *, model_factory=None):
        self.engine = engine
        self.model_factory = model_factory
        self.history = deque(maxlen=512)
        for name, handler in [
            ("lesson.speaking_input", self.speaking),
            ("lesson.writing_step", self.writing),
            ("robot.perform_claimed", self.perform),
        ]:
            engine.registry.register(
                Tool(
                    name,
                    "仅原课堂内部调用",
                    handler,
                    Empty,
                    Result,
                    permissions=("classroom",),
                    mode="supervised" if name.startswith("robot.") else "local",
                    timeout=120,
                    idempotency=False,
                )
            )

    async def dispatch(self, name, payload):
        ctx = ClassroomContext(payload, self.history)
        result = await self.engine.execute(name, {}, ctx, "classroom")
        return result["data"]

    @staticmethod
    async def speaking(_, ctx):
        state, event = ctx.payload
        return {"data": await speaking_api.apply(state, event)}

    @staticmethod
    async def writing(_, ctx):
        response = await agent_engine.plan_next_step(ctx.payload)
        return {"data": response.model_dump(mode="json")}

    @staticmethod
    async def perform(_, ctx):
        return {"data": await WukongRobotAdapter.perform_claimed(ctx.payload)}
