"""Lifecycle of explicitly enabled practice sessions. No course-specific imports."""

import time

from fastapi import HTTPException

from .proactive import sandbox
from .store import dump


class PracticeSessions:
    def __init__(self, skills, store, trace):
        self.skills, self.store, self.trace = skills, store, trace

    def validate(self, settings):
        if settings.mode != "practice":
            return
        if not sandbox():
            raise HTTPException(403, "practice disabled")
        if (
            not self.skills[settings.skill].practice
            or settings.use_legacy_profile
            or settings.previous_session_id
        ):
            raise HTTPException(422, "incompatible practice settings")

    def transition(self, c, state, status):
        if state["config"]["mode"] != "practice":
            return
        c.execute("BEGIN IMMEDIATE")
        adapter = self.skills[state["config"]["skill"]].practice
        if status == "running":
            if not sandbox() or not adapter:
                raise HTTPException(403, "practice disabled")
            if c.execute(
                """SELECT 1 FROM agent_session WHERE owner=? AND student=?
                AND status='running' AND json_extract(config,'$.mode')='practice'""",
                (state["owner"], state["student"]),
            ).fetchone():
                raise HTTPException(409, "practice already running")
        if adapter and state["snapshot"]:
            adapter.transition(c, state, status, time.time())

    def running(self, owner=None, student=None):
        with self.store.transaction() as c:
            return c.execute(
                """SELECT id,owner FROM agent_session WHERE status='running'
                AND json_extract(config,'$.mode')='practice'
                AND (? IS NULL OR (owner=? AND student=?))""",
                (owner, owner, student),
            ).fetchall()

    def recover(self):
        # Store.initialize has just paused interrupted sessions.
        with self.store.transaction() as c:
            rows = c.execute(
                """SELECT id,owner FROM agent_session WHERE status='paused'
                AND json_extract(config,'$.mode')='practice'
                AND (json_type(snapshot,'$.coach.offer')='object'
                OR json_extract(snapshot,'$.coach.next_check_at') IS NOT NULL
                OR json_extract(snapshot,'$.coach.prompt_at') IS NOT NULL)"""
            ).fetchall()
        for sid, owner in rows:
            self._sync(sid, owner, "paused")

    def refresh(self, owner, student):
        """Reevaluate an open practice after the learner changes a preference or grade."""
        for sid, namespace in self.running(owner, student):
            if self._sync(sid, namespace, "refresh"):
                yield self.store.session(sid, namespace)

    def _sync(self, sid, owner, status):
        state = self.store.session(sid, owner)
        skill = self.skills.get(state["config"]["skill"])
        if not skill or not skill.practice or not state["snapshot"]:
            return False
        with self.store.transaction() as c:
            before = dump(state["snapshot"])
            skill.practice.transition(c, state, status, time.time())
            after = dump(state["snapshot"])
            if before == after:
                return False
            if not c.execute(
                "UPDATE agent_session SET snapshot=?,version=version+1 WHERE id=? AND version=?",
                (after, sid, state["version"]),
            ).rowcount:
                raise RuntimeError("version")
            self.trace(sid, "coach.updated", {"status": state["status"]}, conn=c)
            return True
