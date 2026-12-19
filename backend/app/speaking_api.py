"""Single writer for simulated inputs and matching public perception events."""

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import db
from . import speaking_dialogue as policy
from .schemas import LlmOverride
from .speaking_language import Route

router = APIRouter(prefix="/api/speaking")


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    studentId: str = Field(min_length=1, max_length=100)
    scenarioId: str | None = None


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    studentId: str
    version: int = Field(ge=0)
    type: Literal[
        "ready",
        "point",
        "pause",
        "speech_start",
        "speech_end",
        "asr_partial",
        "asr_final",
        "receipt",
        "gaze_change",
        "behavior_start",
        "behavior_end",
    ]
    text: str = Field(default="", max_length=2000)
    speechId: str | int | None = None
    confidence: float = Field(default=1, ge=0, le=1)
    pointing: Route | None = None
    continuing: bool = False
    directiveId: str | None = None
    status: Literal["sent", "running", "completed", "failed", "cancelled", "retry"] | None = None
    llmOverride: LlmOverride | None = None

    @model_validator(mode="after")
    def validate_event(self):
        if self.type == "receipt" and not (self.directiveId and self.status):
            raise ValueError("Missing directive or receipt status")
        if self.type == "asr_final" and (self.speechId in (None, "") or not self.text):
            raise ValueError("Missing speech ID or text")
        return self


def lookup(sid, student):
    with closing(db.get_connection()) as conn:
        row = conn.execute(
            "SELECT state FROM speaking_sessions WHERE id=? AND student=? AND unit=?",
            (sid, student, policy.UNIT),
        ).fetchone()
    if not row:
        raise HTTPException(404, "找不到匹配的口语会话")
    s = json.loads(row["state"])
    s["currentDirective"] = s["trace"][-1]
    return s


def history(student, source):
    with closing(db.get_connection()) as conn:
        rows = conn.execute(
            """SELECT state,completed_at FROM speaking_sessions
            WHERE student=? AND unit=? AND source=? AND completed_at IS NOT NULL
            ORDER BY completed_at DESC LIMIT 10""",
            (student, policy.UNIT, source),
        ).fetchall()
    keys = (
        "sessionId",
        "scenarioId",
        "source",
        "confirmedRoute",
        "learningEvidence",
        "scaffoldExposure",
        "scaffoldUsage",
        "hadReference",
        "corrected",
        "nextPractice",
        "rounds",
        "completed",
    )
    return [
        {**{k: s[k] for k in keys}, "completedAt": row["completed_at"]}
        for row in rows
        for s in [json.loads(row["state"])]
    ]


@router.get("/history")
def simulated_history(studentId: str):
    return history(studentId, "simulated")


@router.post("/sessions")
def create(req: Create):
    if req.scenarioId is not None and req.scenarioId not in policy.KB["scenarios"]:
        raise HTTPException(422, "未知情境")
    s = policy.new_session(req.studentId, req.scenarioId, history(req.studentId, "simulated"))
    with closing(db.get_connection()) as conn, conn:
        conn.execute(
            "INSERT INTO speaking_sessions VALUES(?,?,?,?,?,?,NULL)",
            (s["sessionId"], req.studentId, policy.UNIT, s["source"], 0, json.dumps(s)),
        )
    return s


@router.get("/map")
def materials():
    return {k: policy.KB[k] for k in ("routes", "nodes", "evidence", "scenarios")}


@router.get("/sessions/{sid}")
def read(sid: str, studentId: str):
    return lookup(sid, studentId)


async def reduce(s, e):
    if s["completed"]:
        return False
    if e.type == "receipt":
        return policy.receipt(s, e)
    if s["phase"] == "align":
        if e.type != "ready":
            return False
        s["phase"] = "role_open"
        destination = policy.NAMES[policy.KB["destination"]]
        policy.emit(
            s,
            "greet_and_state_need",
            "T02",
            "学生已准备好，新生问路",
            f"Hi! I'm new here. How do I get to the {destination}?",
        )
        return True
    if e.type == "ready":
        return False
    if e.type == "point":
        s["activePointing"] = e.pointing if e.confidence >= 0.75 else None
        return True
    if e.type in ("gaze_change", "behavior_start", "behavior_end"):
        s["observation"] = e.type + " " + e.text
        return "observed"
    if e.speechId is not None and (e.speechId in s["speechIds"] or e.speechId in s["blocked"]):
        return False
    if s["floorOwner"] == "robot":
        if e.speechId is not None:
            s["blocked"].append(e.speechId)
            return True
        return False
    if e.type in ("speech_start", "asr_partial"):
        s.update(speaking=True, observation="正在倾听")
        if s["currentDirective"]["intent"] == "request_turn":
            policy.emit(s, "listen_and_react", "T07", "学生继续表达，撤回举手")
            return True
        if e.type == "asr_partial":
            return "observed"
    elif e.type in ("pause", "speech_end"):
        s.update(speaking=False, observation="等待完整表达")
    elif e.type == "asr_final":
        s["speechIds"].append(e.speechId)
        s["speaking"] = e.continuing
        if e.confidence < 0.7:
            s["activePointing"] = None
            if e.continuing:
                policy.emit(s, "listen_and_react", "T07", "转写不确定，等学生继续")
            else:
                policy.clarify(s, "repeat")
        else:
            await policy.student_turn(s, e)
    return True


async def apply(s, event):
    version = s["sessionVersion"]
    if event.version != version:
        raise HTTPException(409, "会话已更新，请刷新后再操作")
    outcome = await reduce(s, event)
    if not outcome:
        return s
    if outcome == "observed":
        # Pure observation updates do not alter state-machine decisions or bump sessionVersion,
        # preventing 409 conflicts with concurrent audio playback receipts.
        with closing(db.get_connection()) as conn, conn:
            conn.execute(
                """UPDATE speaking_sessions SET state=?
                WHERE id=? AND version=? AND completed_at IS NULL""",
                (json.dumps(s, ensure_ascii=False), s["sessionId"], version),
            )
        return s
    s["sessionVersion"] += 1
    s["issues"] = [policy.LABELS[k] for k in policy.gaps(s)]
    at = datetime.now(UTC).isoformat() if s["completed"] else None
    with closing(db.get_connection()) as conn, conn:
        rows = conn.execute(
            """UPDATE speaking_sessions SET state=?,version=?,completed_at=?
            WHERE id=? AND version=? AND completed_at IS NULL""",
            (json.dumps(s, ensure_ascii=False), version + 1, at, s["sessionId"], version),
        ).rowcount
        if not rows:
            raise HTTPException(409, "并发输入，请重新读取状态")
    return s


@router.post("/sessions/{sid}/input")
async def simulate(sid: str, event: Input):
    s = lookup(sid, event.studentId)
    if s["source"] != "simulated":
        raise HTTPException(403, "不能向正式会话注入模拟输入")
    return await apply(s, event)


async def perception(sid, student, req):
    """SSE is notification-only. There is no second consumer in the browser."""
    if not sid.startswith("spk_"):
        return
    try:
        s = lookup(sid, student)
    except HTTPException as error:
        if error.status_code != 404:
            raise
        return
    if req.type not in (
        "speech_start",
        "speech_end",
        "asr_partial",
        "asr_final",
        "gaze_change",
        "behavior_start",
        "behavior_end",
    ):
        return
    data = req.data
    if data.get("speaker", "student") != "student":
        return
    try:
        event = Input(
            studentId=student,
            version=s["sessionVersion"],
            type=req.type,
            speechId=data.get("speech_id", data.get("speechId")),
            confidence=req.confidence,
            continuing=data.get("continuing", False),
            text=data.get("text", data.get("behavior", data.get("to", ""))),
        )
    except ValidationError:
        # Incomplete public observations remain available in the event log only.
        return
    await apply(s, event)
