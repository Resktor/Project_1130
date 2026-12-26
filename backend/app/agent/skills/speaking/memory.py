"""Unit 2 focus and verified evidence. All writes participate in the caller's transaction."""

import time

from fastapi import HTTPException

from .... import speaking_focus
from ...personalization import repository as learning
from ...store import Store
from . import evidence


class SpeakingMemory:
    def __init__(self, *, store=None):
        self.store = Store() if store is None else store

    def initialize(self, c):
        learning.migrate(c)
        speaking_focus.initialize(c)
        learning.cleanup(c, int(time.time()))

    def restore(self, c, ctx):
        ctx.local["answer_count"] = len(evidence.answers(ctx.state))
        lesson = ctx.snapshot.get("lesson", {})
        return bool(speaking_focus.restore(c, ctx.state["owner"], lesson))

    def commit(self, c, ctx):
        speaking_focus.persist(c, ctx.state["owner"], ctx.snapshot["lesson"])
        seq = evidence.capture(
            c, ctx.state, ctx.event, ctx.local["answer_count"], int(time.time())
        )
        if seq:
            ctx.committed_events.append(("learning.updated", {"seq": seq}))

    def forget(self, c, owner, student):
        total = learning.forget(c, owner, student)
        total += c.execute(
            "DELETE FROM speaking_focus_memory WHERE owner=? AND student=?",
            (owner, student),
        ).rowcount
        # Paused and stopped sessions must not reintroduce a forgotten card.
        c.execute(
            """UPDATE agent_session SET snapshot=json_remove(snapshot,'$.lesson.workshop.focus','$.coach'),
            version=version+1 WHERE owner=? AND student=? AND json_extract(config,'$.skill')='speaking'
            AND (json_type(snapshot,'$.lesson.workshop.focus') IS NOT NULL
            OR json_type(snapshot,'$.coach') IS NOT NULL)""",
            (owner, student),
        )
        return total

    def concepts(self, scope):
        with self.store.transaction() as c:
            concepts = learning.concepts(c, scope, int(time.time()))
            _, items = speaking_focus.load(c, *scope)
        return {"source": scope.source, "concepts": concepts, "focus": items}

    def evidence(self, scope, before, limit):
        with self.store.transaction() as c:
            return learning.evidence(c, scope, int(time.time()), before, limit)

    def invalidate(self, scope, seq):
        with self.store.transaction() as c:
            c.execute("BEGIN IMMEDIATE")
            return learning.invalidate(c, scope, seq, int(time.time()))

    def preferences(self, scope):
        with self.store.transaction() as c:
            return learning.preferences(c, scope, int(time.time()))

    def update_preferences(self, scope, body):
        now = int(time.time())
        with self.store.transaction() as c:
            c.execute("BEGIN IMMEDIATE")
            if (
                learning.preferences(c, scope, now)["revision"]
                != body.expected_revision
            ):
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
