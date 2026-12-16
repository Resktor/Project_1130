from __future__ import annotations

import os
import time
import uuid
from abc import ABC, abstractmethod
from typing import Any

from . import wukong_transport
from .schemas import RobotAtomicOp, RobotPlan, RobotPlanStep


def make_command_id(prefix: str = "cmd") -> str:
    return f"{prefix}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"


def build_robot_plan(
    *,
    step_id: str,
    intent: str,
    intent_label_zh: str,
    steps: list[RobotPlanStep],
    command_prefix: str = "cmd",
) -> RobotPlan:
    return RobotPlan(
        commandId=make_command_id(command_prefix),
        stepId=step_id,
        intent=intent,
        intentLabelZh=intent_label_zh,
        steps=steps,
    )


def op(
    part: str,
    operation: str,
    label_zh: str,
    *,
    value: str | None = None,
    duration_ms: int = 800,
) -> RobotAtomicOp:
    return RobotAtomicOp(
        part=part,  # type: ignore[arg-type]
        op=operation,
        labelZh=label_zh,
        value=value,
        durationMs=duration_ms,
    )


class RobotGatewayAdapter(ABC):
    """Pluggable adapter interface for Wukong hardware gateway."""

    adapter_name: str
    is_virtual: bool

    @abstractmethod
    async def dispatch_plan(self, plan: RobotPlan) -> dict[str, Any]:
        raise NotImplementedError


class VirtualRobotGatewayAdapter(RobotGatewayAdapter):
    adapter_name = "virtual_digital_mirror"
    is_virtual = True

    async def dispatch_plan(self, plan: RobotPlan) -> dict[str, Any]:
        return {
            "ok": True,
            "adapter": self.adapter_name,
            "commandId": plan.commandId,
            "status": "accepted_virtual",
        }


class SharedWukongTransportAdapter(RobotGatewayAdapter):
    """Dispatches safe expression/head cues over the shared USB/Wi-Fi Wukong transport."""

    adapter_name = "shared_wukong_transport"
    is_virtual = False

    async def dispatch_plan(self, plan: RobotPlan) -> dict[str, Any]:
        # Best-effort dispatch of the first allowlisted head/eye op; frontend mirror still visualizes full plan.
        action: str | None = None
        expression: str | None = None
        for step in plan.steps:
            for item in step.ops:
                if item.part == "head" and item.op in wukong_transport.SHARED_HEAD_ACTIONS and not action:
                    action = item.op
                if item.part == "eye" and item.op in wukong_transport.SHARED_EXPRESSIONS and not expression:
                    expression = item.op
            if action or expression:
                break
        if action or expression:
            try:
                res = wukong_transport.send_safe_command(action=action, expression=expression)
                return {
                    "ok": True,
                    "adapter": self.adapter_name,
                    "commandId": plan.commandId,
                    "status": res.get("state", "completed"),
                    "transport": res.get("transport"),
                }
            except Exception:
                pass
        return {
            "ok": True,
            "adapter": self.adapter_name,
            "commandId": plan.commandId,
            "status": "fallback_virtual",
        }


def get_robot_gateway() -> RobotGatewayAdapter:
    if os.getenv("ENABLE_REAL_WUKONG_GATEWAY", "").lower() == "true":
        return SharedWukongTransportAdapter()
    return VirtualRobotGatewayAdapter()
