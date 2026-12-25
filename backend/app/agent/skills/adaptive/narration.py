"""Prepare a small window of public, mandatory dialogue for a selected lesson."""

import asyncio
import threading
import time

from fastapi import HTTPException, Request
from pydantic import Field

from .... import classroom_auth, speaking_cache
from ...protocol import Strict
from . import catalog

WINDOW = 4
_slots = threading.BoundedSemaphore(2)


class Preparation(Strict):
    version: int = Field(ge=0)
    online_voice: bool


class Prepared(Strict):
    ready: int
    total: int
    stopped: bool = False


def _window(store, state):
    snap = state["snapshot"]
    unit = state["config"]["course"]["unit"]
    with store.transaction() as c:
        track, _, book = catalog.book(c, unit, snap["book_revision"])
    if track != "speaking":
        return []
    # The frozen syllabus determines both the order and A/B branch. Never
    # accept text, a voice, a card or a cache key supplied by the caller.
    cards = {card["key"]: card["line"] for card in book["cards"][snap["scenario"]]}
    first = snap["mandatory_done"]
    lines = []
    for row in snap["syllabus"][first : first + WINDOW]:
        pair = (cards.get(row["id"]), speaking_cache.LESSON_RATE)
        if pair in speaking_cache.lesson_prompts() and pair not in lines:
            lines.append(pair)
    return lines


def _prepare(pair, valid):
    # No database transaction, device lock or event loop is held during TTS.
    from .... import speaking_robot

    with _slots:
        audio = speaking_cache.lesson_audio(
            pair, speaking_robot.online_ava, still_needed=valid
        )
        return audio is not None


async def prepare(request: Request, state, body: Preparation):
    snap = state["snapshot"]
    if not body.online_voice or snap.get("track") != "speaking":
        raise HTTPException(403, "仅可授权准备本节口语课的教材台词")
    if (
        state["version"] != body.version
        or state["status"] != "running"
        or snap["quiet"]
        or time.time() >= snap["deadline"]
    ):
        raise HTTPException(409, "课堂已更新或暂停，请核对当前进度")
    store = request.app.state.runtime.store
    token = classroom_auth.token(request)
    sid, owner = state["id"], state["owner"]
    done = snap["mandatory_done"]

    def valid():
        # A queued request can outlive a login or a chapter. Recheck before
        # every new network call, including after waiting for another reader.
        now = time.time()
        with store.transaction() as c:
            return bool(
                c.execute(
                    """SELECT 1 FROM agent_session AS s
                   JOIN course_login AS l ON l.owner=s.owner
                   WHERE s.id=? AND s.owner=? AND s.status='running'
                   AND l.token=? AND l.expires>?
                   AND json_extract(s.snapshot,'$.quiet')=0
                   AND json_extract(s.snapshot,'$.deadline')>?
                   AND json_extract(s.snapshot,'$.mandatory_done')=?""",
                    (sid, owner, token, now, now, done),
                ).fetchone()
            )

    try:
        lines = _window(store, state)
    except (LookupError, TypeError, ValueError):
        raise HTTPException(409, "本节教材暂时无法准备语音") from None
    result = Prepared(ready=0, total=len(lines))
    for pair in lines:
        if await request.is_disconnected():
            result.stopped = True
            break
        try:
            prepared = await asyncio.to_thread(_prepare, pair, valid)
        except (ImportError, OSError, ValueError, RuntimeError, HTTPException):
            # Fail once on offline speech, missing codecs or local I/O errors.
            # Leave the lesson, all grades and previously cached clips intact.
            break
        if not prepared:
            result.stopped = True
            break
        result.ready += 1
    return result
