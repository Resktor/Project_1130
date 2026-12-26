import asyncio
import time
from collections import defaultdict

from fastapi import HTTPException

from .context import ContextManager
from .memory import MemoryManager
from .practice import PracticeSessions
from .proactive import ProactivePolicy
from .protocol import Event, Settings, uid
from .store import RuntimeRepository, Store, dump


class EventBus:
    """Bounded FIFO per session, one consumer per active queue."""

    def __init__(self):
        self.queues = {}
        self.workers = {}
        self.listeners = defaultdict(set)

    def notify(self, sid):
        for wake in self.listeners.get(sid, ()):
            wake.set()

    def publish(self, sid, item, consume):
        queue = self.queues.setdefault(sid, asyncio.Queue(32))
        queue.put_nowait(item)

        async def drain():
            try:
                while not queue.empty():
                    await consume(*queue.get_nowait())
            finally:
                self.workers.pop(sid, None)
                self.queues.pop(sid, None)

        if sid not in self.workers:
            self.workers[sid] = asyncio.create_task(drain())


class AgentRuntime:
    timeout = 40

    def __init__(
        self,
        skills,
        engine,
        model,
        store: RuntimeRepository | None = None,
        *,
        device_factory=None,
    ):
        self.skills, self.engine, self.model = skills, engine, model
        self.store = Store() if store is None else store
        self.memory = MemoryManager(self.store, skills)
        self.context = ContextManager(self.memory)
        self.practice = PracticeSessions(self.skills, self.store, self.trace)
        self.bus = EventBus()
        self.active = {}
        self.timers = {}
        self.slots = asyncio.Semaphore(8)
        self.closing = False
        self.devices = {}
        self.device_factory = device_factory

    def device(self, sid):
        from .adapters import SimulatorAdapter

        if sid not in self.devices:
            self.devices[sid] = (
                self.device_factory(sid) if self.device_factory else SimulatorAdapter()
            )
        return self.devices[sid]

    def initialize(self):
        self.store.initialize()
        self.memory.initialize()
        self.practice.recover()

    def refresh_practice(self, scope):
        if scope.source == "simulated":
            for session in self.practice.refresh(scope.owner, scope.student):
                self.schedule(session)

    def trace(
        self,
        sid,
        kind,
        detail,
        trace_id=None,
        event_id=None,
        tool_call_id=None,
        conn=None,
    ):
        def insert(c):
            # A device or cancelled task can finish after its session was erased.
            c.execute(
                """INSERT INTO agent_trace
                   SELECT NULL,id,?,?,?,?,?,? FROM agent_session WHERE id=?""",
                (
                    kind,
                    time.time(),
                    trace_id,
                    event_id,
                    tool_call_id,
                    dump(detail),
                    sid,
                ),
            )

        if conn is None:
            with self.store.transaction() as c:
                insert(c)
        else:
            insert(conn)
        self.bus.notify(sid)

    def create_session(self, owner, settings: Settings):
        if settings.skill not in self.skills:
            raise HTTPException(422, "unsupported skill")
        self.skills[settings.skill].validate_settings(settings)
        self.practice.validate(settings)
        if settings.use_legacy_profile:
            from .profile import linked

            if not linked(owner, settings.student):
                raise HTTPException(403, "unlinked legacy student")
        if settings.previous_session_id:
            self.previous_lesson(owner, settings.model_dump())
        sid = uid()
        with self.store.transaction() as c:
            c.execute(
                "INSERT INTO agent_session VALUES(?,?,?,'created',0,?,?)",
                (sid, owner, settings.student, settings.model_dump_json(), "{}"),
            )
        return self.get_state(sid, owner)

    def previous_lesson(self, owner, config):
        try:
            previous = self.get_state(config["previous_session_id"], owner)
        except LookupError:
            raise HTTPException(404, "session") from None
        if previous["student"] != config["student"]:
            raise HTTPException(404, "session")
        if (
            previous["status"] != "completed"
            or previous["config"]["skill"] != config["skill"]
            or previous["config"]["mode"] != config["mode"]
        ):
            raise HTTPException(409, "incompatible previous session")
        skill = self.skills[config["skill"]]
        if skill.followup is None:
            raise HTTPException(422, "followup unsupported")
        return skill.followup(previous["snapshot"], config)

    def get_state(self, sid, owner):
        return self.store.session(sid, owner)

    def _transition(
        self, sid, owner, status, allowed, reset=False, *, expected_version=None
    ):
        state = self.get_state(sid, owner)
        if expected_version is not None and state["version"] != expected_version:
            raise HTTPException(409, "课堂已更新，请重新同步")
        if state["status"] not in allowed:
            raise HTTPException(409, "invalid transition")
        snap = state["snapshot"]
        if snap and status == "paused":
            snap["remaining"] = max(0, snap["deadline"] - time.time())
        if snap and status == "running":
            remaining = snap.pop("remaining", snap["deadline"] - time.time())
            snap.update(
                deadline=time.time()
                + (remaining if remaining > 0 else state["config"]["minutes"] * 60),
                speaking=False,
            )
        with self.store.transaction() as c:
            self.practice.transition(c, state, status)
            # A correction can commit on a worker thread after the snapshot read.
            # Losing the race must also roll back practice changes and keep jobs alive.
            updated = c.execute(
                """UPDATE agent_session SET status=?,snapshot=?,version=version+1
                   WHERE id=? AND owner=? AND version=? AND status=?""",
                (
                    status,
                    "{}" if reset else dump(snap),
                    sid,
                    owner,
                    state["version"],
                    state["status"],
                ),
            )
            if not updated.rowcount:
                raise HTTPException(409, "课堂已更新，请重新同步")
            if status == "running":
                self.skills[state["config"]["skill"]].validate_activation(c, state)
            c.execute(
                "UPDATE agent_job SET status='cancelled' WHERE sid=? AND status IN ('pending','running')",
                (sid,),
            )
            self.trace(sid, "agent.state.changed", {"status": status}, conn=c)
        self.unschedule(sid)
        for target, task in list(self.active.values()):
            if target == sid:
                task.cancel()
        return self.get_state(sid, owner)

    def start(self, sid, owner, *, model_factory=None):
        self._transition(sid, owner, "running", ["created"])
        return self.submit_event(
            sid, owner, Event(type="ready"), model_factory=model_factory
        )

    def pause(self, sid, owner, *, expected_version=None):
        return self._transition(
            sid, owner, "paused", ["running"], expected_version=expected_version
        )

    def resume(self, sid, owner, *, expected_version=None):
        state = self._transition(
            sid, owner, "running", ["paused"], expected_version=expected_version
        )
        if not state["snapshot"]:
            return self.submit_event(sid, owner, Event(type="ready"))
        self.schedule(state)
        return state

    def stop(self, sid, owner, *, expected_version=None):
        return self._transition(
            sid,
            owner,
            "stopped",
            ["created", "paused", "running"],
            expected_version=expected_version,
        )

    def reset(self, sid, owner):
        return self._transition(
            sid,
            owner,
            "created",
            ["created", "paused", "running", "stopped", "completed"],
            True,
        )

    def restore_session(self, sid, owner):
        state = self.get_state(sid, owner)
        return self.pause(sid, owner) if state["status"] == "running" else state

    def unschedule(self, sid):
        for handle in self.timers.pop(sid, []):
            handle.cancel()

    def schedule(self, state):
        sid, owner = state["id"], state["owner"]
        self.unschedule(sid)
        if state["status"] != "running" or self.closing:
            return
        snap = state["snapshot"]
        if not snap:
            return
        loop = asyncio.get_running_loop()

        def fire(kind):
            try:
                self.submit_event(
                    sid, owner, Event(type=kind, version=state["version"])
                )
            except (LookupError, HTTPException):
                pass

        delay = snap.get("deadline", time.time() + 60) - time.time()
        self.timers[sid] = [loop.call_later(max(0, delay), fire, "timer")]
        now = time.time()
        check_at = ProactivePolicy.wake_at(state, now)
        if check_at is not None and check_at < snap["deadline"]:
            self.timers[sid].append(
                loop.call_later(max(0.05, check_at - now), fire, "silence")
            )

    def submit_event(
        self, sid, owner, event, action=None, role="student", *, model_factory=None
    ):
        state = self.get_state(sid, owner)
        if event.type == "interrupt":
            return self.pause(sid, owner, expected_version=event.version)
        with self.store.transaction() as c:
            row = c.execute(
                "SELECT id FROM agent_job WHERE sid=? AND event=?",
                (sid, event.event_id),
            ).fetchone()
            if row:
                return self.store.job(row[0], owner)
            if event.type in self.skills[state["config"]["skill"]].versioned_events:
                if event.version is None:
                    raise HTTPException(422, "请附上当前课堂版本")
                if event.version != state["version"]:
                    raise HTTPException(409, "课堂已更新，请重新同步")
            if state["status"] != "running" or self.closing:
                raise HTTPException(409, "not running")
            if sid in self.bus.queues and self.bus.queues[sid].full():
                raise HTTPException(429, "queue full")
            jid = uid()
            c.execute(
                "INSERT INTO agent_job VALUES(?,?,?,'pending',NULL)",
                (jid, sid, event.event_id),
            )
        if event.type in (
            "speech_start",
            "voice",
            "text",
            "point",
            "activity",
            "offer_response",
            "review_answer",
            "focus_answer",
            "help",
        ):
            for target, task in self.active.values():
                if target == sid and task.get_name() == "silence":
                    task.cancel()
        self.bus.publish(
            sid, (sid, owner, event, jid, action, role, model_factory), self.consume
        )
        return self.store.job(jid, owner)

    async def consume(self, sid, owner, event, jid, action, role, model_factory=None):
        from .loop import run_turn

        with self.store.transaction() as c:
            if not c.execute(
                "UPDATE agent_job SET status='running' WHERE id=? AND status='pending'",
                (jid,),
            ).rowcount:
                return
        state = self.get_state(sid, owner)

        async def work():
            async with asyncio.timeout(self.timeout), self.slots:
                if event.version is not None and state["version"] != event.version:
                    raise HTTPException(409, "stale input")
                ctx = self.context.build(
                    self,
                    state,
                    event,
                    jid,
                    human=action is not None and role in ("teacher", "student"),
                )
                # Credentials supplied for one request must not survive the turn.
                if model_factory is not None:
                    ctx.model_factory = model_factory
                return await run_turn(ctx, action, role), ctx

        task = asyncio.create_task(work(), name=event.type)
        self.active[jid] = (sid, task)
        try:
            result, ctx = await task
            with self.store.transaction() as c:
                if not c.execute(
                    """UPDATE agent_job SET status='completed',result=?
                        WHERE id=? AND status='running'""",
                    (dump(result), jid),
                ).rowcount:
                    return
                updated_keys = self.memory.commit(c, ctx)
                if ctx.practice and not action:
                    ctx.practice.commit(c, ctx, time.time())
                if not c.execute(
                    """UPDATE agent_session SET version=version+1,snapshot=?,status=?,config=?
                    WHERE id=? AND version=? AND status='running'""",
                    (
                        self.context.serialize(ctx),
                        state["status"],
                        dump(state["config"]),
                        sid,
                        state["version"],
                    ),
                ).rowcount:
                    raise RuntimeError("version")
                for kind, data in [
                    *ctx.committed_events,
                    (
                        "lesson.progress.updated",
                        result if not action else {"tool": action.tool},
                    ),
                    ("memory.updated", updated_keys),
                    (
                        "agent.state.changed",
                        {"status": state["status"], "version": state["version"] + 1},
                    ),
                ]:
                    self.trace(sid, kind, data, jid, event.event_id, conn=c)
        except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001 - isolate each job
            status = (
                "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed"
            )
            error = {
                "code": type(exc).__name__,
                "status": getattr(exc, "status_code", None),
                "recovery": "progress_preserved",
            }
            with self.store.transaction() as c:
                c.execute(
                    "UPDATE agent_job SET status=?,result=? WHERE id=? AND status='running'",
                    (status, dump(error), jid),
                )
                self.trace(sid, "system.error", error, jid, event.event_id, conn=c)
        finally:
            self.active.pop(jid, None)
            try:
                current = self.get_state(sid, owner)
            except LookupError:
                current = None
            if current and current["status"] == "running":
                self.schedule(current)
            else:
                self.unschedule(sid)
                with self.store.transaction() as c:
                    c.execute(
                        "UPDATE agent_job SET status='cancelled' WHERE sid=? AND status='pending'",
                        (sid,),
                    )

    def cancel_task(self, jid, owner):
        info = self.store.job(jid, owner)
        if jid in self.active:
            self.active[jid][1].cancel()
        with self.store.transaction() as c:
            c.execute(
                "UPDATE agent_job SET status='cancelled' WHERE id=? AND status IN ('pending','running')",
                (jid,),
            )
        self.trace(info["sid"], "task.cancel.requested", {}, jid, info["event"])
        return self.store.job(jid, owner)

    async def shutdown(self):
        self.closing = True
        for sid in list(self.timers):
            self.unschedule(sid)
        for sid, owner in self.practice.running():
            self.pause(sid, owner)
        with self.store.transaction() as c:
            # Freeze the same budget as manual pause using the latest committed
            # snapshot. A lesson still being prepared may have no deadline yet.
            c.execute(
                """UPDATE agent_session SET status='paused', snapshot=CASE
                     WHEN json_extract(config,'$.skill')='textbook'
                       AND json_type(snapshot,'$.deadline') IN ('integer','real')
                     THEN json_set(snapshot,'$.remaining',
                          max(0, json_extract(snapshot,'$.deadline') - ?))
                     ELSE snapshot END
                   WHERE status='running'""",
                (time.time(),),
            )
            c.execute(
                "UPDATE agent_job SET status='interrupted' WHERE status IN ('pending','running')"
            )
        for watchers in self.bus.listeners.values():
            for wake in watchers:
                wake.set()
        for _, task in self.active.values():
            task.cancel()
        await asyncio.gather(*self.bus.workers.values(), return_exceptions=True)
