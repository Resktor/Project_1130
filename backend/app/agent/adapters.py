"""Device capabilities are bound by the host, never chosen by an LLM."""

import asyncio
import re
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx


class RobotAdapter(Protocol):
    """The host uses execute even for state. Unsupported requests raise NotImplementedError."""

    simulated: bool

    async def execute(self, name, params) -> dict: ...


async def preview(adapter: RobotAdapter, name: str, params: dict) -> dict:
    """Enforce preview mode and receipt attribution for every adapter implementation."""
    if adapter.simulated is not True:
        raise PermissionError("supervised device required")
    try:
        result = await adapter.execute(name, params)
    except (NotImplementedError, PermissionError, TimeoutError):
        raise
    except (ValueError, OSError, RuntimeError, LookupError, TypeError) as exc:
        raise ConnectionError("device unavailable") from exc
    if (
        not isinstance(result, dict)
        or result.get("mode", "simulated") != "simulated"
        or result.get("action", name) != name
        or (
            name in {"connect", "disconnect", "get_state"}
            and type(result.get("connected")) is not bool
        )
        or (
            name == "get_capabilities"
            and not isinstance(result.get("capabilities"), (list, tuple))
        )
        or (
            name not in {"connect", "disconnect", "get_state", "get_capabilities"}
            and result.get("status") != "completed"
        )
    ):
        raise ConnectionError("invalid device receipt")
    return {**result, "mode": "simulated"}


class SimulatorAdapter:
    simulated = True
    capabilities = (
        "get_state",
        "get_capabilities",
        "speak",
        "stop_speaking",
        "gesture",
        "motion",
        "stop_motion",
        "expression",
    )

    def __init__(self):
        self.connected = True
        self.voice = "idle"

    def state(self):
        return {
            "name": "悟空",
            "mode": "simulated",
            "connected": self.connected,
            "voice": self.voice,
        }

    async def execute(self, name, params):
        if name in {"connect", "disconnect"}:
            self.connected = name == "connect"
            return self.state()
        if name == "get_state":
            return self.state()
        if name == "get_capabilities":
            return {"capabilities": self.capabilities, "mode": "simulated"}
        if name not in self.capabilities:
            raise NotImplementedError(name)
        if not self.connected:
            raise ConnectionError("offline")
        if name == "speak":
            self.voice = "simulating"
        try:
            await asyncio.sleep(0)
            return {
                "mode": "simulated",
                "action": name,
                "cue": params.get("name"),
                "status": "completed",
            }
        finally:
            if name in ("speak", "stop_speaking"):
                self.voice = "idle"


class MockRobotAdapter(SimulatorAdapter):
    """Script device receipts or a disconnect without touching a real driver."""

    def __init__(self, overrides):
        super().__init__()
        self.overrides = overrides
        self.calls = []

    async def execute(self, name, params):
        self.calls.append(name)
        if name in self.overrides:
            reply = self.overrides[name]
            if isinstance(reply, Exception):
                raise reply
            return dict(reply)
        return await super().execute(name, params)


class FutureRobotAdapter(SimulatorAdapter):
    """Preview a new robot's declared semantic cues before writing a hardware driver."""

    def __init__(self, model: str, *, gestures=None, expressions=None, speech=True):
        super().__init__()
        self.model = model
        self.clips = {
            "gesture": dict(gestures or {}),
            "expression": dict(expressions or {}),
        }
        if not model.strip() or any(
            not isinstance(value, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", value)
            for mapping in self.clips.values()
            for pair in mapping.items()
            for value in pair
        ):
            raise ValueError("only semantic cue identifiers are supported")
        self.capabilities = (
            "get_state",
            "get_capabilities",
            "stop_motion",
            "stop_speaking",
        )
        if speech:
            self.capabilities += ("speak",)
        self.capabilities += tuple(key for key, clips in self.clips.items() if clips)

    def state(self):
        return {**super().state(), "name": self.model}

    async def execute(self, name, params):
        if name == "get_capabilities":
            return {
                **await super().execute(name, params),
                "cues": {
                    channel: sorted(mapping) for channel, mapping in self.clips.items()
                },
            }
        if name in self.clips:
            clip = self.clips[name].get(params.get("name"))
            if not clip:
                raise NotImplementedError(name)
            return {**await super().execute(name, params), "preview_clip": clip}
        return await super().execute(name, params)


class WukongRobotAdapter:
    """Only used by the existing same-origin, version-claimed classroom paths."""

    simulated = False

    @staticmethod
    async def perform_claimed(directive):
        if (
            directive.get("status") != "running"
            or not directive.get("device")
            or directive["device"].get("directiveId") != directive["directiveId"]
        ):
            raise PermissionError("missing claim")
        from .. import speaking_robot

        return await asyncio.to_thread(speaking_robot.perform, directive)

    @staticmethod
    def listen(current):
        from .. import speaking_mic

        return speaking_mic.microphone(current)

    async def execute(self, name, params):
        raise PermissionError("use supervised classroom")


Service = Literal[
    "StudentService",
    "CourseService",
    "MaterialService",
    "AssessmentService",
    "LearningRecordService",
    "ReportService",
    "AuthService",
    "DeviceService",
    "KnowledgeService",
]


@dataclass(frozen=True)
class ServiceRequest:
    service: Service
    operation: str
    payload: dict


class BackendAdapter(Protocol):
    mode: str

    async def call(self, request: ServiceRequest) -> dict: ...


class LocalBackend:
    mode = "local"

    def __init__(self, handlers):
        self.handlers = handlers

    async def call(self, request):
        handler = self.handlers.get((request.service, request.operation))
        if not handler:
            return {"mode": self.mode, "error": "not_configured"}
        return {"mode": self.mode, "data": await handler(request.payload)}


class MockBackend(LocalBackend):
    mode = "mock"


class RestBackend:
    """Only pre-bound HTTPS endpoints, no redirects or automatic write retries."""

    mode = "http"

    def __init__(self, endpoints, token):
        self.endpoints, self.token = endpoints, token

    async def call(self, request):
        url = self.endpoints.get((request.service, request.operation))
        if not url or not url.startswith("https://") or not self.token:
            return {"mode": "http", "error": "not_configured"}
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            try:
                r = await client.post(
                    url,
                    json=request.payload,
                    headers={"Authorization": "Bearer " + self.token},
                )
                r.raise_for_status()
                return {"mode": "http", "data": r.json()}
            except (httpx.HTTPError, ValueError) as exc:
                return {"mode": "http", "error": type(exc).__name__}
