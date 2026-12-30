"""Local-device classroom facade. No teacher tokens or answer keys in the browser."""

import asyncio
import os
import time
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import Field, SecretStr, model_validator

from .... import llm_service, speaking_api, speaking_cache
from ....classroom_auth import PREFIX, ClassroomRoute, Owner, confirm_password
from ....privacy import clean
from ....schemas import LlmOverride
from ...course_protocol import (
    ErasureResult,
    EvidenceChange,
    EvidenceExclusion,
    EvidencePage,
)
from ...models import CompatibleProvider
from ...protocol import (
    CourseOptions,
    Event,
    Id,
    Settings,
    Strict,
    uid,
)
from . import catalog, coaching, evidence, focus, narration, records, voice
from .curriculum import Exercise

router = APIRouter(
    prefix=PREFIX, tags=["Personalized classroom"], route_class=ClassroomRoute
)
STUDENT = "learner"


class Connection(Strict):
    apiBaseUrl: str = Field(max_length=240)
    apiKey: SecretStr
    model: str = Field(min_length=1, max_length=80)


class Generation(Strict):
    use_model: bool = False
    connection: Connection | None = None


class Start(Generation):
    course: CourseOptions


class Turn(Generation):
    event_id: Id
    version: int = Field(ge=0)
    action: Literal[
        "answer",
        "help",
        "ask",
        "invite",
        "dismiss",
        "next",
        "repeat",
        "change",
        "skip",
        "quiet_on",
        "quiet_off",
        "pause",
        "resume",
        "stop",
    ]
    answer: str = Field(default="", max_length=3000)
    pointing: Literal["T", "R", "H"] | None = None
    recognition: voice.Recognition | None = None
    played_task: Id | None = Field(
        default=None,
        description="Current task with full listening playback or playback of an answer clue before submission.",
    )

    @model_validator(mode="after")
    def check_answer(self):
        if self.played_task and (self.action != "answer" or self.recognition):
            raise ValueError("playback requires a typed answer or a selection")
        if self.recognition and self.action != "answer":
            raise ValueError("speech recognition is only valid for an answer")
        if self.pointing and self.action != "answer":
            raise ValueError("route only with an answer")
        if (self.action in ("answer", "ask")) != bool(self.answer):
            raise ValueError("answer required only for a submission")
        return self


class ClassroomModel(CompatibleProvider):
    """A per-turn provider. Never store client configuration on the session."""

    max_output_tokens = 480

    def __init__(self, request):
        if not request.use_model:
            raise RuntimeError("model disabled")
        super().__init__(
            "https://api.deepseek.com/v1",
            None,
            "classroom",
            {"chat", "structured_output"},
        )
        self.override = None
        if cfg := request.connection:
            base = cfg.apiBaseUrl.strip().rstrip("/")
            server = (
                os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
                .strip()
                .rstrip("/")
            )
            if base not in {
                "https://api.deepseek.com",
                "https://api.deepseek.com/v1",
                server,
            }:
                raise ValueError("provider is not configured by the operator")
            self.override = LlmOverride(
                apiBaseUrl=base, apiKey=cfg.apiKey.get_secret_value(), model=cfg.model
            )

    async def chat(self, messages, **options):
        self.usage = {}
        text, _, _ = await llm_service.call_chat_completion(
            messages,
            self.override,
            json_mode=bool(options.get("response_format")),
            max_tokens=self.max_output_tokens,
            temperature=0.65,
            usage=self.usage,
        )
        return text

    def get_usage(self):
        return dict(self.usage) or {"reported": False}


def lesson_provider(runtime, body):
    # A host-injected provider never receives browser credentials. Preserve
    # explicit per-turn opt-out even if the lesson originally used a model.
    if body.use_model and body.connection is None and runtime.classroom.model_factory:
        return runtime.classroom.model_factory
    return lambda: ClassroomModel(body)


def lookup(runtime, sid, owner):
    try:
        state = runtime.get_state(sid, owner)
    except LookupError:
        raise HTTPException(404, "课堂不存在") from None
    if state["config"]["skill"] != "textbook" or state["student"] != STUDENT:
        raise HTTPException(404, "课堂不存在")
    return state


def can_read(snap):
    """Only speak a public dialogue line. Audio exercises and drafts stay local."""
    item = snap["exercise"]
    return (
        snap["track"] == "speaking"
        and item["response"] == "text"
        and not item.get("audio")
        and not item["facts"].get("gap_fill")
    )


def visible(state):
    snap = state["snapshot"]
    view = {key: state[key] for key in ("id", "version", "status")}
    view["course"] = state["config"]["course"]
    view["use_model"] = state["config"]["mode"] == "full"
    if not snap:
        return view
    for key in (
        "title",
        "book_title",
        "track",
        "number",
        "total",
        "mandatory_done",
        "mandatory_total",
        "extra_total",
        "required_id",
        "book_revision",
        "reason",
        "target",
        "feedback",
        "invitation",
        "clarification",
        "attempts",
        "learning",
        "level",
        "assisted",
        "graded",
        "example",
        "outcome",
        "quiet",
        "robot",
        "task",
    ):
        if key in snap:
            view[key] = snap[key]
    view["invite_after"] = (
        coaching.delay(snap, view["course"]) if state["status"] == "running" else None
    )
    if snap.get("invitation"):
        view["invitation_text"] = coaching.offer(snap)
    item = Exercise.model_validate(snap["exercise"])
    view["exercise"] = {
        **item.public(),
        **{
            key: item.facts[key]
            for key in (
                "original",
                "routes",
                "practice_conditions",
                "map",
                "closed",
                "scene",
                "prompt",
                "draft",
                "select_count",
            )
            if key in item.facts
        },
    }
    view["exercise"]["can_read"] = can_read(snap)
    if item.audio and (
        kind := evidence.playback_kind(snap["track"], item.target, item.item)
    ):
        view["exercise"][kind] = True
    view["exercise"]["can_listen"] = state["status"] == "running" and voice.available(
        snap
    )
    if view["exercise"]["can_listen"]:
        view["exercise"]["auto_submit_confidence"] = voice.AUTO_CONFIDENCE
    if state["status"] == "completed" and (
        essay := snap.get("portfolio", {}).get("revise")
    ):
        view["essay"] = essay
        view["essay_is_draft"] = snap.get("essay_is_draft", False)
    view["rounds"] = [
        {
            "label": evidence.label(
                r["label"],
                r["target"],
                r["item"],
                r["outcome"],
                r["issue"],
                snap["track"],
            ),
            "outcome": "withdrawn" if r.get("excluded") else r["outcome"],
            "required_id": r["required_id"],
        }
        for r in snap["rounds"]
    ]
    focus.hide_clue(view, snap)
    return view


async def finish(runtime, sid, owner, job):
    if "event" in job:
        # One queue per session. Disconnecting a client must not cancel a
        # transaction that may already have committed.
        task = runtime.bus.workers.get(sid)
        if task:
            await asyncio.shield(task)
        try:
            current = runtime.store.job(job["id"], owner)
        except LookupError:
            raise HTTPException(404, "课堂已清除") from None
        if current["status"] != "completed":
            raise HTTPException(409, "课堂已更新或本次操作未完成，请重新获取进度。")
    return visible(lookup(runtime, sid, owner))


@router.get("/courses")
async def courses(owner: Owner, request: Request):
    memory = request.app.state.runtime.skills["textbook"].memory
    return {
        "books": catalog.directory(owner, STUDENT, memory),
        "notices": memory.notices,
    }


def notify_output(request, owner, view, event):
    """Optional local host hook, only after a committed event. Never on a GET."""
    link = getattr(getattr(request.app.state, "tablet_output", None), "link", None)
    if link is not None:
        try:
            link.after(request, owner, view, event)
        except Exception as exc:
            # A device fault must not turn a committed answer into a failed HTTP request.
            import logging
            logging.getLogger(__name__).warning("Tablet output skipped: %s", type(exc).__name__)
    return view


@router.post("/lessons")
async def start(body: Start, owner: Owner, request: Request):
    runtime = request.app.state.runtime
    with runtime.store.transaction() as c:
        try:
            _, _, book = catalog.book(c, body.course.unit)
        except LookupError:
            raise HTTPException(404, "教材不存在") from None
        existing = catalog.sessions(c, owner, STUDENT).get(body.course.unit)
    if existing:
        raise HTTPException(409, "这门课有未完成的课堂，请先继续或结束该课堂。")
    config = Settings(
        student=STUDENT,
        skill="textbook",
        course=body.course,
        goal=book["catalog"]["title"][:160],
        mode="full" if body.use_model else "demo",
        minutes=body.course.minutes,
        motion="preview",
    )
    sid = runtime.create_session(owner, config)["id"]
    try:
        job = runtime.start(sid, owner, model_factory=lesson_provider(runtime, body))
        return notify_output(request, owner, await finish(runtime, sid, owner, job), "start")
    except HTTPException:
        state = lookup(runtime, sid, owner)
        if not state["snapshot"] and state["status"] in (
            "created",
            "running",
            "paused",
        ):
            runtime.stop(sid, owner)
        raise


@router.get("/lessons/{sid}")
async def read(sid: Id, owner: Owner, request: Request):
    runtime = request.app.state.runtime
    view = visible(lookup(runtime, sid, owner))
    if view["status"] == "completed":
        # The next lesson recommendation reflects later evidence and exclusions.
        scope = (owner, STUDENT, view["course"]["unit"])
        with runtime.store.transaction() as c:
            _, _, progress = catalog.learner(c, scope)
        definition = runtime.skills["textbook"].courses.by_key.get(view["track"])
        if definition:
            view["learning"] = catalog.summary(progress, definition.targets)
    return view


def validate_answer(item, body):
    response = item["response"]
    choices = {r["id"] for r in item["choices"]}
    values = body.answer.split(",")
    if bool(body.pointing) != item["pointing"]:
        raise HTTPException(422, "请先选择地图路线")
    invalid = False
    if response in ("sequence", "select", "stress"):
        invalid = (
            len(values) != item["facts"].get("select_count", 1)
            or len(values) != len(set(values))
            or not set(values) <= choices
        )
    elif response == "fields":
        parts = body.answer.splitlines()
        invalid = (
            len(parts) != len(item["fields"])
            or any(not s.strip() or len(s) > 160 for s in parts)
            or bool(choices and parts[0] not in choices)
        )
    elif response == "roles":
        invalid = len(values) != len(item["fields"]) or not set(values) <= choices
    if invalid:
        raise HTTPException(422, "请按题目要求完成选项或输入")


@router.post("/lessons/{sid}/turns")
async def submit(sid: Id, body: Turn, owner: Owner, request: Request):
    runtime = request.app.state.runtime
    state = lookup(runtime, sid, owner)
    await voice.await_release(runtime.store, sid, body.action)
    if body.recognition:
        if await request.is_disconnected():
            raise HTTPException(409, "学生话轮已结束")
        runtime.skills["textbook"].voice_turns.authorize(state, body)
    if body.action in ("pause", "resume", "stop"):
        if state["version"] != body.version:
            raise HTTPException(409, "课堂已更新")
        if body.action == "resume" and not state["snapshot"]:
            raise HTTPException(409, "请重新选择课程")
        result = getattr(runtime, body.action)(
            sid, owner, expected_version=body.version
        )
    else:
        kind = {"answer": "text", "help": "help"}.get(body.action, "click")
        text = ""
        if body.action == "answer":
            if state["version"] == body.version and state["snapshot"]:
                snap = state["snapshot"]
                evidence.check_playback(
                    snap["task"], snap["exercise"], body.played_task, snap["track"]
                )
                validate_answer(snap["exercise"], body)
            text = clean(body.answer, limit=3000)
        elif body.action == "ask":
            text = ("consult " if body.use_model else "ask ") + clean(
                body.answer, limit=160
            )
        elif kind == "click":
            text = body.action
        event = Event(
            event_id=body.event_id,
            version=body.version,
            type="voice" if body.recognition else kind,
            confidence=body.recognition.confidence if body.recognition else 1,
            text=text,
            pointing=body.pointing,
            played_task=body.played_task,
        )
        result = runtime.submit_event(
            sid, owner, event, model_factory=lesson_provider(runtime, body)
        )
    return notify_output(request, owner, await finish(runtime, sid, owner, result), body.action)


@router.post(
    "/lessons/{sid}/microphone",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "One consented PCM16LE 16 kHz mono turn, at most 35 seconds",
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            },
        }
    },
)
def microphone(sid: Id, body: voice.Listen, owner: Owner, request: Request):
    speaking_api.check_origin(request)
    return voice.capture(request, lookup(request.app.state.runtime, sid, owner), body)


@router.post("/lessons/{sid}/prepare-voice")
async def prepare_voice(
    sid: Id, body: narration.Preparation, owner: Owner, request: Request
) -> narration.Prepared:
    """Pre-synthesize upcoming textbook lines. Does not claim or play a device."""
    state = lookup(request.app.state.runtime, sid, owner)
    return await narration.prepare(request, state, body)


class RobotRequest(Strict):
    version: int = Field(ge=0)
    channel: Literal["face", "voice"]
    online_voice: bool = False


@router.post("/lessons/{sid}/robot")
async def interact(sid: Id, body: RobotRequest, owner: Owner, request: Request):
    """One explicit action per version. No joints, client text or model-selected commands."""
    speaking_api.check_origin(request)
    runtime = request.app.state.runtime
    state = lookup(runtime, sid, owner)
    snap = state["snapshot"]
    if (
        state["version"] != body.version
        or state["status"] != "running"
        or not snap
        or time.time() >= snap["deadline"]
        or snap["quiet"]
        or snap.get("speaking")
    ):
        raise HTTPException(409, "当前话轮不可执行")
    speak = body.channel == "voice"
    if speak and (not body.online_voice or not can_read(snap)):
        raise HTTPException(403, "只有授权过的口语对话可以在线朗读")
    face = snap["robot"]["expression"]
    if face not in ("smile", "grin", "thinking"):
        raise HTTPException(409, "未确认表情")
    with runtime.store.transaction() as c:
        if not c.execute(
            """INSERT OR IGNORE INTO course_dispatch
               SELECT id, version, 'claimed' FROM agent_session
               WHERE id=? AND version=? AND status='running'
               AND NOT EXISTS(SELECT 1 FROM course_capture WHERE sid=? AND active=1)""",
            (sid, body.version, sid),
        ).rowcount:
            raise HTTPException(409, "本轮已有真机操作，请勿重复发送")
    identifier = uid()
    directive = {
        "status": "running",
        "device": {"directiveId": identifier},
        "directiveId": identifier,
        "sessionId": sid,
        "allowSpeech": speak,
        "utteranceEn": snap["exercise"]["passage"] if speak else "",
        "speechRate": speaking_cache.LESSON_RATE,
        "expression": face,
        "gesture": "rest",
        "motionConfirmed": False,
    }
    status = "unconfirmed"
    try:
        async with asyncio.timeout(60):
            result = await runtime.classroom.dispatch(
                "robot.perform_claimed", directive
            )
        if (
            isinstance(result, dict)
            and not result.get("error")
            and result.get("directiveId") == identifier
            and result.get("face") == "completed"
            and (not speak or result.get("voice") == "completed")
        ):
            status = "completed"
    except (
        OSError,
        RuntimeError,
        ValueError,
        TypeError,
        LookupError,
        HTTPException,
        httpx.HTTPError,
    ):
        # The device may already have acted. Do not expose adapter payloads,
        # retry, or turn an uncertain result into a new classroom action.
        status = "unconfirmed"
    finally:
        # Only the original claim can receive a result. Erasing the chapter
        # also retires pending claims, so late I/O must not re-create a trace.
        with runtime.store.transaction() as c:
            c.execute("BEGIN IMMEDIATE")
            current = c.execute(
                "SELECT 1 FROM agent_session WHERE id=? AND version=? AND status='running'",
                (sid, body.version),
            ).fetchone()
            if not current:
                status = "unconfirmed"
            changed = c.execute(
                "UPDATE course_dispatch SET status=? WHERE sid=? AND version=? AND status='claimed'",
                (status, sid, body.version),
            )
            if changed.rowcount:
                runtime.trace(
                    sid,
                    "robot.receipt",
                    {
                        "status": status,
                        "mode": "physical",
                        "channel": body.channel,
                        "version": body.version,
                        "late": not bool(current),
                    },
                    conn=c,
                )
            else:
                status = "unconfirmed"
    return {"status": status, "mode": "physical"}


@router.get("/memory/{unit}", response_model=EvidencePage)
def chapter_memory(
    unit: Id,
    owner: Owner,
    request: Request,
    before: int = Query(default=2**63 - 1, ge=1, le=2**63 - 1),
    limit: int = Query(default=40, ge=1, le=100),
):
    memory = request.app.state.runtime.skills["textbook"].memory
    return memory.records((owner, STUDENT, unit), before, limit)


@router.post("/memory/{unit}/exclude", response_model=EvidenceChange)
def exclude_grade(unit: Id, body: EvidenceExclusion, owner: Owner, request: Request):
    memory = request.app.state.runtime.skills["textbook"].memory
    return memory.exclude((owner, STUDENT, unit), body, "learner")


class Erase(Strict):
    revision: int = Field(ge=0)
    scope: Literal["learning", "chapter"]
    password: SecretStr = Field(min_length=8, max_length=128)


@router.post("/memory/{unit}/clear", response_model=ErasureResult)
def clear_records(unit: Id, body: Erase, owner: Owner, request: Request):
    confirm_password(request, owner, body.password)
    return records.clear(
        request.app.state.runtime.skills["textbook"].memory,
        (owner, STUDENT, unit),
        body.revision,
        include_work=body.scope == "chapter",
    )
