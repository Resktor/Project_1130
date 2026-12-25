"""One explicitly authorized remote microphone turn. No transcript or PCM storage."""

import time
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


class Listen(Strict):
    version: int = Field(ge=0)
    task: Id
    event_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    consent: bool
    pointing: Literal["T", "R", "H"] | None = None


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


def in_use(store, sid):
    with store.transaction() as c:
        return bool(
            c.execute(
                "SELECT 1 FROM course_capture WHERE sid=? AND active=1", (sid,)
            ).fetchone()
        )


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
    store = request.app.state.runtime.store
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

    attached = False
    try:
        response = WukongRobotAdapter.listen(current)
        # MicResponse closes its ExitStack on stream end and client disconnect.
        response.resources.callback(release)
        attached = True
        return response
    except (OSError, RuntimeError, ValueError):
        raise HTTPException(503, "悟空麦克风暂时不可用，当前题目已保留") from None
    finally:
        if not attached:
            release()
