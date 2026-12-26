"""Wire types shared by HTTP, scheduler and skills."""

from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


def uid():
    return uuid4().hex


Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class CourseOptions(Strict):
    book: Id
    unit: Id
    minutes: int = Field(default=45, ge=5, le=90)
    proactive: bool = False
    interest: Literal["campus", "sports", "arts", "technology"] = "campus"
    quiet: bool = False


class Settings(Strict):
    student: Id
    skill: Id = "speaking"
    mode: Literal["full", "quick", "demo", "practice"] = "full"
    scenario: Literal["A", "B"] | None = None
    goal: str = Field(default="", max_length=160)
    minutes: int = Field(default=20, ge=1, le=90)
    difficulty: Literal["easy", "normal", "hard"] = "normal"
    cooldown: int = Field(default=30, ge=12, le=300)
    motion: Literal["off", "preview"] = "off"
    visual_consent: bool = False
    use_legacy_profile: bool = False
    previous_session_id: Id | None = None
    course: CourseOptions | None = None


class Event(Strict):
    event_id: Id = Field(default_factory=uid)
    type: Literal[
        "text",
        "voice",
        "focus_answer",
        "activity",
        "offer_response",
        "review_answer",
        "speech_start",
        "speech_end",
        "click",
        "point",
        "camera",
        "silence",
        "robot",
        "receipt",
        "tool_failure",
        "timer",
        "teacher",
        "external",
        "interrupt",
        "asr_failure",
        "help",
        "ready",
    ]
    text: str = Field(default="", max_length=3000)
    pointing: Literal["T", "R", "H"] | None = None
    played_task: Id | None = Field(
        default=None,
        description="Current task with full listening playback or playback of an answer clue before submission.",
    )
    confidence: float = Field(default=1, ge=0, le=1)
    version: int | None = Field(
        default=None,
        ge=0,
        description="Current session version. Required for textbook text, voice, point, click and help events.",
    )
    activity: (
        Literal[
            "editing_start",
            "editing_end",
            "hidden",
            "foreground",
            "playback_start",
            "playback_end",
            "quiet_on",
            "quiet_off",
        ]
        | None
    ) = None
    offer_id: Id | None = None
    response: Literal["shown", "accepted", "dismissed", "quiet"] | None = None

    @model_validator(mode="after")
    def validate_payload(self):
        if self.played_task and (self.type != "text" or self.version is None):
            raise ValueError("playback requires a versioned text answer")
        offer = self.type in ("offer_response", "review_answer")
        if (
            (self.activity is not None) != (self.type == "activity")
            or (self.offer_id is not None) != offer
            or (self.response is not None) != (self.type == "offer_response")
        ):
            raise ValueError("invalid coaching payload")
        if offer or self.type == "activity":
            if (
                self.version is None
                or self.pointing is not None
                or self.confidence != 1
                or bool(self.text) != (self.type == "review_answer")
            ):
                raise ValueError("version and matching coaching data required")
            if len(self.text) > 100:
                raise ValueError("review answer too long")
        if self.type == "focus_answer" and (not self.text or self.version is None):
            raise ValueError("practice choice and version required")
        if self.type in ("text", "voice", "teacher") and not self.text:
            raise ValueError("missing text")
        if self.type == "point" and not self.pointing:
            raise ValueError("missing route")
        if self.type == "camera" and self.text not in ("hand", "away", "present"):
            raise ValueError("only classified observations")
        return self


class Action(Strict):
    tool: str = Field(min_length=1, max_length=80)
    arguments: dict = Field(default_factory=dict)


class AgentDecision(Strict):
    goal: str = Field(min_length=1, max_length=180)
    decision: Literal[
        "use_tool", "advance", "probe", "coach", "answer", "wait", "pause"
    ]
    reason_summary: str = Field(min_length=1, max_length=160)
    actions: list[Action] = Field(default_factory=list, max_length=1)
    expected_result: str = Field(max_length=160)
    next_state: Literal["replan", "waiting_for_student", "paused"]
    feedback: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def consistent(self):
        target = {"use_tool": "replan", "pause": "paused"}.get(
            self.decision, "waiting_for_student"
        )
        if self.next_state != target or bool(self.actions) != (target == "replan"):
            raise ValueError("inconsistent plan")
        return self
