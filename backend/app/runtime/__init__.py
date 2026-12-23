"""Shared lifecycle for one versioned classroom event. Courses own their policies."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Generic, Literal, Protocol, TypeVar


class RuntimeEvent(Protocol):
    @property
    def studentId(self) -> str: ...

    @property
    def version(self) -> int: ...

    @property
    def type(self) -> str: ...


Event = TypeVar("Event", bound=RuntimeEvent)
Outcome = bool | Literal["observed"]


class StaleEvent(Exception):
    """The caller must reload the session before sending a new event."""


@dataclass(frozen=True)
class AgentRuntime(Generic[Event]):
    decide: Callable[[dict, Event], Awaitable[Outcome]]
    receipt: Callable[[dict, Event], bool]
    reflect: Callable[[dict], None]
    save: Callable[[dict, int, bool], None]

    async def reduce(self, state: dict, event: Event) -> Outcome:
        if state["completed"]:
            return False
        if event.type != "receipt":
            return await self.decide(state, event)
        changed = self.receipt(state, event)
        if changed and state["completed"]:
            # Finalize in the same write as the successful terminal receipt.
            self.reflect(state)
        return changed

    async def apply(self, state: dict, event: Event) -> dict:
        version = state["sessionVersion"]
        if event.studentId != state["studentId"] or event.version != version:
            raise StaleEvent
        outcome = await self.reduce(state, event)
        if outcome:
            observation = outcome == "observed"
            if not observation:
                state["sessionVersion"] += 1
            self.save(state, version, observation)
        return state
