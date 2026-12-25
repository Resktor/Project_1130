"""Half-duplex Wukong microphone turns. Never persist audio or ASR permissions."""

import asyncio
import time
from threading import Lock
from time import monotonic
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from .... import classroom_auth
from ...adapters import WukongRobotAdapter
from ...protocol import Id, Strict

SCHEMA = """
CREATE TABLE IF NOT EXISTS course_capture(
  sid TEXT NOT NULL, event_id TEXT NOT NULL, started INTEGER NOT NULL, active INTEGER NOT NULL,
  PRIMARY KEY(sid,event_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS course_one_mic_per_lesson ON course_capture(sid) WHERE active=1;
UPDATE course_capture SET active=0 WHERE active=1;
"""


AUTO_CONFIDENCE = 0.90


class Recognition(Strict):
    task: Id
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)


class Listen(Strict):
    version: int = Field(ge=0)
    task: Id
    event_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    consent: bool
    auto_submit: bool = False
    pointing: Literal["T", "R", "H"] | None = None


class VoiceTurns:
    """One short-lived submission per successful, opted-in microphone request."""

    def __init__(self):
        self.lock = Lock()
        self.pending: dict[str, tuple[float, Listen]] = {}

    def begin(self, sid, body):
        with self.lock:
            now = monotonic()
            self.pending = {
                k: v for k, v in self.pending.items() if k != sid and v[0] > now
            }
            # 35 s stream plus a short final-result / transport allowance.
            self.pending[sid] = (now + 40, body)

    def discard(self, sid):
        with self.lock:
            self.pending.pop(sid, None)

    async def stream(self, sid, body, chunks):
        # A successful HTTP handshake alone cannot authorize a voice answer.
        started = False
        async for chunk in chunks:
            if not started and chunk:
                self.begin(sid, body)
                started = True
            yield chunk

    def authorize(self, state, turn):
        sid, snap = state["id"], state["snapshot"]
        result = turn.recognition
        with self.lock:
            pending = self.pending.get(sid)
            if not pending or pending[1].event_id != turn.event_id:
                raise HTTPException(409, "本次收音已结束，请核对后手动提交")
            expires, mic = self.pending.pop(sid)
        if (
            monotonic() >= expires
            or state["status"] != "running"
            or not snap
            or not available(snap)
            or state["version"] != mic.version
            or turn.version != mic.version
            or snap["task"] != mic.task
            or result.task != mic.task
            or turn.pointing != mic.pointing
        ):
            raise HTTPException(409, "收音与当前题目不一致，请核对后手动提交")
        if result.confidence < AUTO_CONFIDENCE:
            raise HTTPException(422, "本次识别需要核对，不自动评分")


def available(snap):
    item = snap["exercise"]
    return (
        snap["track"] == "speaking"
        and item["response"] == "text"
        and not item.get("audio")
        and not snap["graded"]
        and not snap["quiet"]
        and not snap.get("speaking")
        and not snap.get("invitation")
        and time.time() < snap["deadline"]
    )


def confident(snap, event):
    if event.type != "voice" or snap["track"] != "speaking":
        return event.confidence >= 0.7
    # Generic v1 events default confidence to 1 for text. That default
    # does not count as an actual recognition score.
    return (
        "confidence" in event.model_fields_set
        and event.confidence >= AUTO_CONFIDENCE
        and available(snap)
    )


def in_use(store, sid):
    with store.transaction() as c:
        return bool(
            c.execute(
                "SELECT 1 FROM course_capture WHERE sid=? AND active=1", (sid,)
            ).fetchone()
        )


async def await_release(store, sid, action):
    # A final transcript or explicit request for help may arrive before
    # the previous HTTP stream finishes closing. Only its owner can unlock it.
    if action in ("pause", "stop", "quiet_on") or not in_use(store, sid):
        return
    if action in ("answer", "help", "ask", "change", "skip"):
        for _ in range(25):
            await asyncio.sleep(0.04)
            if not in_use(store, sid):
                return
    raise HTTPException(409, "请先停止收音")


def capture(request, state, body):
    """The original transport owns the device lock, PCM checks and 35s cap."""
    snap = state["snapshot"]
    if not body.consent:
        raise HTTPException(403, "本次收音需要明确授权")
    if (
        state["status"] != "running"
        or state["version"] != body.version
        or not snap
        or body.task != snap["task"]
        or not available(snap)
        or snap["exercise"]["pointing"] != bool(body.pointing)
    ):
        raise HTTPException(409, "当前任务不允许收音")
    sid = state["id"]
    runtime = request.app.state.runtime
    store = runtime.store
    turns = runtime.skills["textbook"].voice_turns
    with store.transaction() as c:
        if not c.execute(
            """
                INSERT OR IGNORE INTO course_capture
                SELECT id,?,?,1 FROM agent_session
                WHERE id=? AND version=? AND status='running'
                AND NOT EXISTS(SELECT 1 FROM course_dispatch WHERE sid=? AND status='claimed')
                AND NOT EXISTS(SELECT 1 FROM agent_job WHERE sid=? AND status IN ('pending','running'))""",
            (body.event_id, int(time.time()), sid, body.version, sid, sid),
        ).rowcount:
            raise HTTPException(409, "本次收音已处理或悟空正在回应")

    def current():
        user = classroom_auth.current(request)
        if (
            not user
            or user["owner"] != state["owner"]
            or time.time() >= snap["deadline"]
        ):
            return False
        with store.transaction() as c:
            return bool(
                c.execute(
                    """
                SELECT 1 FROM agent_session s JOIN course_capture m ON s.id=m.sid
                WHERE s.id=? AND s.status='running' AND s.version=? AND m.event_id=? AND m.active=1""",
                    (sid, body.version, body.event_id),
                ).fetchone()
            )

    def release():
        with store.transaction() as c:
            c.execute(
                "UPDATE course_capture SET active=0 WHERE sid=? AND event_id=?",
                (sid, body.event_id),
            )

    turns.discard(sid)
    attached = False
    try:
        response = WukongRobotAdapter.listen(current)
        # MicResponse closes its ExitStack on stream end and client disconnect.
        response.resources.callback(release)
        attached = True
        if body.auto_submit:
            response.body_iterator = turns.stream(sid, body, response.body_iterator)
        return response
    except (OSError, RuntimeError, ValueError):
        raise HTTPException(503, "悟空麦克风暂时不可用，当前题目已保留") from None
    finally:
        if not attached:
            release()
