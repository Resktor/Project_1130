"""Single writer for simulated inputs and matching public perception events."""

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import db, speaking_mic, speaking_robot, speaking_workshop, speaking_agent
from . import speaking_dialogue as policy
from .schemas import LlmOverride
from .speaking_language import Route

router = APIRouter(prefix="/api/speaking")


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    studentId: str = Field(min_length=1, max_length=100)
    scenarioId: str | None = None
    agent: Literal["deepseek"] | None = "deepseek"
    demo: bool = False
    lesson: Literal["quick","workshop"] = "quick"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    studentId: str
    version: int = Field(ge=0)
    type: Literal[
        "ready",
        "offer_help", "accept_help", "dismiss_help",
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
    trigger: Literal["idle", "edits", "map", "retry", "hands"] | None = None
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
        if self.type in ("offer_help", "dismiss_help", "accept_help"):
            if self.text or self.continuing or (self.type == "offer_help") != bool(self.trigger):
                raise ValueError("Only a trigger name is expected with a help offer")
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


def build_session(req, prior):
    s = policy.new_session(req.studentId, req.scenarioId, prior)
    if req.lesson == "workshop":
        if req.agent and prior:
            s["previousPractice"] = {key: value["performance"] for key,value in prior[0]["learningEvidence"].items()}
        s["workshop"] = dict(answers=[], repairs=0, attempted=False, attempts=0, memory=[],
                             extensions=[], practice=[], agent=req.agent, demo=req.demo)
        s["plan"] = ["约十分钟，五个情境，每段四次回应", "根据偏好选择路线，交换角色后独立改道"]
    return s


@router.post("/sessions")
def create(req: Create):
    if req.scenarioId is not None and req.scenarioId not in policy.KB["scenarios"]:
        raise HTTPException(422, "未知情境")
    prior = history(req.studentId, "simulated")
    s = build_session(req, prior)
    with closing(db.get_connection()) as conn, conn:
        conn.execute(
            "INSERT INTO speaking_sessions VALUES(?,?,?,?,?,?,NULL)",
            (s["sessionId"], req.studentId, policy.UNIT, s["source"], 0, json.dumps(s)),
        )
    return s


@router.post("/agent/check")
async def check_agent(request: Request, config: LlmOverride):
    check_origin(request)
    return await speaking_agent.check(config)


@router.get("/map")
def materials():
    return {k: policy.KB[k] for k in ("routes", "nodes", "evidence", "scenarios")}


@router.get("/sessions/{sid}")
def read(sid: str, studentId: str):
    return lookup(sid, studentId)


async def reduce(s, e, decide=None, *, local_practice=False):
    if s["completed"]:
        return False
    if e.type == "receipt":
        return policy.receipt(s, e)
    if s["phase"] == "align":
        if e.type != "ready":
            return False
        if "workshop" in s:
            speaking_workshop.prompt(s, policy.emit)
            return True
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
    w = s.get("workshop")
    if e.type in ("offer_help", "accept_help", "dismiss_help"):
        if (not w or not w.get("agent") or s["floorOwner"] != "student" or s.get("speaking")
                or s["currentDirective"]["status"] != "completed"):
            raise HTTPException(409, "请先等当前话轮完成。")
        if e.type == "offer_help":
            return speaking_workshop.offer_help(s, e.trigger, policy.emit)
        if not w.get("offer"):
            raise HTTPException(409, "已处理本次提醒。")
        if e.type == "accept_help":
            await speaking_agent.respond(s, e, decide)
        w.pop("offer", None)
        return True
    if w and e.type in ("point", "asr_final", "speech_start"):
        w.pop("offer", None)
    if e.type == "point":
        s["activePointing"] = e.pointing if e.confidence >= 0.75 else None
        speaking_workshop.map_feedback(s)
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
            if s.get("workshop",{}).get("agent"):
                await speaking_agent.respond(s, e, decide)
            elif "workshop" in s:
                speaking_workshop.respond(s, e, policy.emit, policy.sample)
            elif local_practice:
                await policy.student_turn(s, e, local_practice=True)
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
async def simulate(sid: str, event: Input, request: Request):
    s = lookup(sid, event.studentId)
    if event.type in ("offer_help", "dismiss_help", "accept_help") or (event.type == "asr_final" and s.get("workshop",{}).get("agent")):
        check_origin(request)
    if s["source"] != "simulated":
        raise HTTPException(403, "不能向正式会话注入模拟输入")
    d = s["currentDirective"]
    if event.type == "receipt" and d.get("device") and d["status"] in ("sent", "running"):
        raise HTTPException(409, "正在等待悟空回执")
    from . import transfer
    if not transfer.tablet:
        return await request.app.state.runtime.classroom.dispatch("lesson.speaking_input", (s, event))
    return await apply(s, event)


class Dispatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    studentId: str
    version: int = Field(ge=0)
    directiveId: str
    motionConfirmed: bool = False
    onlineVoice: bool = True


def check_origin(request):
    origins = {f"http://{host}:{port}" for host in ("127.0.0.1", "localhost") for port in (5173, 8000)}
    if request.headers.get("origin") not in origins or request.headers.get("x-classroom") != "speaking":
        raise HTTPException(403, "请从本机口语课堂发起")


class Listen(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    studentId: str
    version: int = Field(ge=0)


@router.post("/sessions/{sid}/microphone")
def listen(sid: str, req: Listen, request: Request):
    check_origin(request)

    def current():
        s = lookup(sid, req.studentId)
        lesson = s.get("workshop") or {}
        return (s["sessionVersion"] == req.version and lesson.get("agent") == "deepseek"
                and s["phase"] not in ("done","align") and not s.get("completed")
                and s["floorOwner"] == "student" and s["currentDirective"]["status"] == "completed"
                and (not lesson.get("pointRequired") or s.get("activePointing") or lesson.get("offer")))

    from . import transfer
    if transfer.tablet:
        return speaking_mic.microphone(current)
    from .agent.adapters import WukongRobotAdapter
    return WukongRobotAdapter.listen(current)


@router.post("/sessions/{sid}/robot")
async def execute(sid: str, req: Dispatch, request: Request):
    check_origin(request)
    s = lookup(sid, req.studentId)
    d = s["currentDirective"]
    if (s["sessionVersion"] != req.version or d["directiveId"] != req.directiveId
            or d["status"] != "generated" or s["phase"] in ("align", "done")):
        raise HTTPException(409, "仅执行当前未发送的指令")

    if d["allowSpeech"] and not req.onlineVoice:
        raise HTTPException(409, "悟空外放已改为 Ava 在线合成，请刷新课堂后重试。")

    async def acknowledge(state, status):
        return await apply(state, Input(studentId=req.studentId, version=state["sessionVersion"],
                                        type="receipt", directiveId=req.directiveId, status=status))

    # The versioned write claims this ID before any I/O. Only the server owns terminal receipts.
    if d["allowSpeech"]:
        d["speechRate"] = min(0.90, d["speechRate"])
    d["motionConfirmed"] = req.motionConfirmed and not any(
        item.get("device", {}).get("motion") == "paused" for item in s["trace"]
    ) and not d["reason"].startswith("重新尝试")
    d["device"] = {"directiveId": req.directiveId}
    await acknowledge(s, "sent")
    await acknowledge(s, "running")
    if d["allowSpeech"] and s.get("workshop", {}).get("agent") == "deepseek" and d["intent"] != "workshop_finish":
        # Never attach speculative text to the transcript or authorize an action.
        d = {**d, "upcomingLine": speaking_workshop.upcoming_line(s)}
    from . import transfer
    if transfer.tablet:
        result = await asyncio.to_thread(speaking_robot.perform, d)
    else:
        result = await request.app.state.runtime.classroom.dispatch("robot.perform_claimed", d)
    # Perception can update the session while the speaker is active. Reconcile only
    # the receipt, never resend audio or overwrite a newer student turn.
    for _ in range(3):
        current = lookup(sid, req.studentId)
        active = current["currentDirective"]
        if active["directiveId"] != req.directiveId or active["status"] != "running":
            return current
        active["device"] = result
        try:
            return await acknowledge(current, "failed" if result.get("error") else "completed")
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
    raise HTTPException(409, "请刷新核对回执，未重复播报")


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
    # Public perception has no user-supplied model configuration or browser consent.
    if s.get("workshop",{}).get("agent") and req.type == "asr_final":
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
