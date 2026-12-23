"""v1 is opt-in. A bearer grants access to a single operator namespace."""

import asyncio
import json
import os
import secrets
import time
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field, SecretStr

from .. import speaking_focus
from ..speaking_agent import clean
from .personalization import repository as learning
from .protocol import Action, Event, Id, Settings, Strict, uid
from .store import transaction


class SessionView(Strict):
    id: Id
    owner: Id
    student: Id
    status: Literal["created", "running", "paused", "stopped", "completed"]
    version: int
    config: Settings
    snapshot: dict


class Execution(Strict):
    id: Id
    sid: Id
    event: Id
    status: Literal[
        "pending", "running", "completed", "failed", "cancelled", "interrupted"
    ]
    result: dict | None


class Record(Strict):
    seq: int
    sid: Id
    kind: str
    ts: float
    trace_id: str | None
    event_id: str | None
    tool_call_id: str | None
    detail: dict | list


class Account(Strict):
    owner: Id
    role: Literal["teacher", "student"]
    token: SecretStr
    student: Id | None = None


def authenticate(
    auth: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
):
    if auth:
        for record in json.loads(os.getenv("WUKONG_ACCOUNTS", "[]")):
            user = Account.model_validate(record)
            token = user.token.get_secret_value()
            if (
                len(token) >= 32
                and secrets.compare_digest(token.encode(), auth.credentials.encode())
                and (user.role == "teacher" or user.student)
            ):
                return user
    raise HTTPException(401, "unauthorized", headers={"WWW-Authenticate": "Bearer"})


class Access:
    def __init__(
        self, request: Request, user: Annotated[Account, Depends(authenticate)]
    ):
        self.user = user
        self.owner = user.owner
        self.r = request.app.state.runtime

    def teacher(self):
        if self.user.role != "teacher":
            raise HTTPException(403, "teacher required")

    def student(self, student):
        if self.user.role != "teacher" and student != self.user.student:
            raise HTTPException(404, "student")

    def state(self, sid):
        try:
            s = self.r.get_state(sid, self.owner)
        except LookupError:
            raise HTTPException(404, "session") from None
        self.student(s["student"])
        return s

    def job(self, jid):
        try:
            j = self.r.store.job(jid, self.owner)
        except LookupError:
            raise HTTPException(404, "job") from None
        self.state(j["sid"])
        return j


A = Annotated[Access, Depends()]
router = APIRouter(
    prefix="/api/v1",
    tags=["Agent"],
    responses={
        401: {"description": "Missing or invalid bearer token"},
        403: {"description": "Insufficient permission or consent"},
        404: {"description": "Resource outside this scope or unknown"},
        409: {"description": "Session state conflict"},
        429: {"description": "Session queue full"},
        501: {"description": "Unsupported or unconfigured capability"},
    },
)


@router.get("/health")
async def health() -> dict:
    return {"ok": True, "device": "simulated", "provider": "DeepSeek"}


@router.get("/debug", include_in_schema=False)
async def debug():
    return FileResponse(
        Path(__file__).with_name("debug.html"), headers={"Cache-Control": "no-store"}
    )


@router.post("/sessions")
@router.post("/agents")
async def create(config: Settings, a: A) -> SessionView:
    a.teacher()
    config.goal = clean(config.goal)
    return a.r.create_session(a.owner, config)


@router.get("/sessions/{sid}")
@router.get("/agents/{sid}")
@router.get("/agents/{sid}/state")
async def state(sid: Id, a: A) -> SessionView:
    return a.state(sid)


def lifecycle(op):
    async def transition(sid: Id, a: A) -> SessionView | Execution:
        a.teacher()
        a.state(sid)
        return getattr(a.r, op)(sid, a.owner)

    return transition


for op in ("start", "pause", "resume", "stop", "reset"):
    router.add_api_route(
        "/agents/{sid}/" + op, lifecycle(op), methods=["POST"], name=op
    )


@router.post("/sessions/{sid}/restore")
async def restore(sid: Id, a: A) -> SessionView:
    a.state(sid)
    return a.r.restore_session(sid, a.owner)


@router.post("/sessions/{sid}/events")
async def submit(sid: Id, event: Event, a: A) -> SessionView | Execution:
    state = a.state(sid)
    if event.type in (
        "robot",
        "receipt",
        "teacher",
        "timer",
        "external",
        "tool_failure",
        "ready",
    ):
        a.teacher()
    if event.type == "camera" and not state["config"]["visual_consent"]:
        raise HTTPException(403, "consent")
    if event.type == "teacher" and len(event.text) > 160:
        raise HTTPException(422, "goal")
    if event.text:
        event.text = "".join(
            clean(event.text[i : i + 500]) for i in range(0, len(event.text), 500)
        )
    return a.r.submit_event(sid, a.owner, event, role=a.user.role)


@router.get("/sessions/{sid}/history")
@router.get("/traces/{sid}")
async def history(
    sid: Id,
    a: A,
    after: int = 0,
    trace_id: str | None = None,
    event_id: str | None = None,
    tool_call_id: str | None = None,
) -> list[Record]:
    a.state(sid)
    return a.r.store.history(sid, after, trace_id, event_id, tool_call_id)


@router.get(
    "/sessions/{sid}/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def stream(sid: Id, a: A, after: int = Query(default=0, ge=0)):
    a.state(sid)

    async def events(cursor):
        wake = asyncio.Event()
        watchers = a.r.bus.listeners[sid]
        watchers.add(wake)
        try:
            while not a.r.closing:
                wake.clear()
                rows = a.r.store.history(sid, cursor)
                for row in rows:
                    cursor = row["seq"]
                    yield f"id: {cursor}\nevent: {row['kind']}\ndata: {json.dumps(row)}\n\n"
                if len(rows) == 200:
                    continue
                try:
                    await asyncio.wait_for(wake.wait(), 15)
                except TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            watchers.discard(wake)
            if not watchers:
                a.r.bus.listeners.pop(sid, None)

    return StreamingResponse(
        events(after),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/tools")
async def tools(a: A) -> list[dict]:
    return [
        {**t.describe(), "allowed": a.user.role in t.permissions}
        for t in a.r.engine.registry.values()
    ]


@router.get("/tools/{name}")
async def tool(name: str, a: A) -> dict:
    if name not in a.r.engine.registry:
        raise HTTPException(404, "tool")
    return a.r.engine.registry[name].describe()


class Invocation(Strict):
    session_id: Id
    event_id: Id = Field(default_factory=uid)
    arguments: dict = Field(default_factory=dict)


@router.post("/tools/{name}/execute")
async def execute(name: str, body: Invocation, a: A) -> Execution:
    a.state(body.session_id)
    t = a.r.engine.registry.get(name)
    if not t:
        raise HTTPException(404, "tool")
    if not t.handler:
        raise HTTPException(501, t.mode)
    if a.user.role not in t.permissions:
        raise HTTPException(403, "forbidden")
    try:
        t.input_schema.model_validate(body.arguments)
    except ValueError:
        raise HTTPException(422, "invalid arguments") from None
    return a.r.submit_event(
        body.session_id,
        a.owner,
        Event(type="external", event_id=body.event_id),
        Action(tool=name, arguments=body.arguments),
        a.user.role,
    )


@router.get("/executions/{jid}")
async def job(jid: Id, a: A) -> Execution:
    return a.job(jid)


@router.post("/executions/{jid}/cancel")
async def cancel(jid: Id, a: A) -> Execution:
    a.teacher()
    a.job(jid)
    return a.r.cancel_task(jid, a.owner)


Source = Literal["real", "simulated"]


@router.get("/students/{student}/concepts")
async def learning_concepts(student: Id, a: A, source: Source = "real") -> dict:
    a.student(student)
    scope = learning.Scope(a.owner, student, source)
    with transaction() as c:
        concepts = learning.concepts(c, scope, int(time.time()))
        _, items = speaking_focus.load(c, *scope)
    return {"source": source, "concepts": concepts, "focus": items}


@router.get("/students/{student}/evidence")
async def learning_evidence(
    student: Id,
    a: A,
    source: Source = "real",
    before: int = Query(default=2**63 - 1, ge=1, le=2**63 - 1),
    limit: int = Query(default=30, ge=1, le=100),
) -> list[dict]:
    a.student(student)
    with transaction() as c:
        return learning.evidence(
            c, learning.Scope(a.owner, student, source), int(time.time()), before, limit
        )


@router.post("/students/{student}/evidence/{seq}/invalidate")
async def invalidate_evidence(
    student: Id,
    seq: Annotated[int, PathParam(ge=1, le=2**63 - 1)],
    a: A,
    source: Source = "real",
) -> dict:
    a.teacher()
    with transaction() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            concept = learning.invalidate(
                c, learning.Scope(a.owner, student, source), seq, int(time.time())
            )
        except LookupError:
            raise HTTPException(404, "evidence") from None
    return {"concept": concept, "invalidated": True}


class PreferenceUpdate(learning.Preferences):
    expected_revision: int = Field(ge=0)


@router.get("/students/{student}/preferences")
async def get_preferences(student: Id, a: A, source: Source = "real") -> dict:
    a.student(student)
    with transaction() as c:
        return learning.preferences(
            c, learning.Scope(a.owner, student, source), int(time.time())
        )


@router.put("/students/{student}/preferences")
async def update_preferences(
    student: Id, body: PreferenceUpdate, a: A, source: Source = "real"
) -> dict:
    a.student(student)
    scope = learning.Scope(a.owner, student, source)
    now = int(time.time())
    with transaction() as c:
        c.execute("BEGIN IMMEDIATE")
        if learning.preferences(c, scope, now)["revision"] != body.expected_revision:
            raise HTTPException(409, "stale preferences")
        learning.save_state(
            c,
            scope,
            "_settings",
            "preference",
            body.model_dump(exclude={"expected_revision"}),
            now,
            now + learning.TTL,
        )
        return learning.preferences(c, scope, now)


@router.get("/students/{student}/memory")
async def memory(student: Id, a: A) -> dict:
    a.student(student)
    return a.r.store.retrieve(a.owner, student)


@router.get("/students/{student}/profile")
async def profile(student: Id, a: A) -> dict:
    return (await memory(student, a)).get("profile", {})


@router.get("/students/{student}/progress")
async def progress(student: Id, a: A) -> dict:
    return (await memory(student, a)).get("progress", {})


class Profile(Strict):
    level: str = Field(default="", max_length=24)
    mastered: list[Id] = Field(default_factory=list, max_length=50)
    weaknesses: list[Id] = Field(default_factory=list, max_length=50)
    grammar: list[Id] = Field(default_factory=list, max_length=50)
    pronunciation: float | None = Field(default=None, ge=0, le=100)
    preference: str = Field(default="", max_length=100)
    review: str = Field(default="", max_length=100)


@router.put("/students/{student}/profile")
async def update(
    student: Id,
    body: Profile,
    a: A,
    ttl: int = Query(default=7776000, ge=1, le=31536000),
) -> Profile:
    a.teacher()
    data = {
        k: clean(v) if isinstance(v, str) else v for k, v in body.model_dump().items()
    }
    with transaction() as c:
        a.r.store.put(c, a.owner, student, "profile", data, ttl)
    return data


@router.delete("/students/{student}/memory")
async def forget(student: Id, a: A) -> dict[str, int]:
    a.teacher()
    with transaction() as c:
        if c.execute(
            "SELECT 1 FROM agent_session WHERE owner=? AND student=? AND status='running'",
            (a.owner, student),
        ).fetchone():
            raise HTTPException(409, "pause sessions first")
        total = learning.forget(c, a.owner, student)
        total += c.execute(
            "DELETE FROM speaking_focus_memory WHERE owner=? AND student=?",
            (a.owner, student),
        ).rowcount
        # A paused session must not restore or resubmit a forgotten focus card.
        c.execute(
            """UPDATE agent_session SET snapshot=json_remove(snapshot,'$.lesson.workshop.focus'),
            version=version+1 WHERE owner=? AND student=? AND json_type(snapshot,'$.lesson.workshop.focus') IS NOT NULL""",
            (a.owner, student),
        )
        return {
            "deleted": total
            + c.execute(
                "DELETE FROM agent_memory WHERE owner=? AND student=?",
                (a.owner, student),
            ).rowcount
        }


@router.get("/devices")
async def devices(a: A) -> list[dict]:
    a.teacher()
    with transaction() as c:
        return [
            {"id": sid, **a.r.device(sid).state()}
            for (sid,) in c.execute(
                "SELECT id FROM agent_session WHERE owner=?", (a.owner,)
            )
        ]


@router.get("/devices/{sid}/state")
async def device(sid: Id, a: A) -> dict:
    a.state(sid)
    return a.r.device(sid).state()


@router.get("/devices/{sid}/capabilities")
async def capabilities(sid: Id, a: A) -> dict:
    a.state(sid)
    return await a.r.device(sid).execute("get_capabilities", {})


@router.post("/devices/{sid}/disconnect")
@router.post("/devices/{sid}/connect")
async def connection(sid: Id, a: A, request: Request) -> dict:
    a.teacher()
    a.state(sid)
    d = a.r.device(sid)
    d.connected = request.url.path.endswith("/connect")
    a.r.trace(sid, "robot.state.changed", d.state())
    return d.state()


@router.get("/metrics")
async def metrics(a: A) -> dict[str, int]:
    a.teacher()
    with transaction() as c:
        return dict(
            c.execute(
                """SELECT kind,count(*) FROM agent_trace JOIN agent_session ON sid=id
                             WHERE owner=? GROUP BY kind""",
                (a.owner,),
            )
        )


async def legacy_profile(student_id: Id, response: Response, a: A) -> dict:
    from .profile import build_student_profile, linked

    a.teacher()
    if not linked(a.owner, student_id):
        raise HTTPException(404, "student")
    response.headers["Cache-Control"] = "no-store"
    return build_student_profile(student_id)
