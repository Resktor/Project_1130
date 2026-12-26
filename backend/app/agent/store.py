"""Single-process writer. No transaction spans network or device I/O."""

import json
import sqlite3
import time
from collections.abc import Callable
from contextlib import AbstractContextManager, closing, contextmanager
from typing import Protocol

from .. import db


class MemoryRepository(Protocol):
    def transaction(self) -> AbstractContextManager[sqlite3.Connection]: ...
    def retrieve(self, owner, student) -> dict: ...
    def get(self, conn, owner, student, key): ...
    def put(self, conn, owner, student, key, value, ttl=90 * 86400): ...
    def delete(self, conn, owner, student, key=None) -> int: ...


class RuntimeRepository(MemoryRepository, Protocol):
    """One transactional SQL store for the runtime, its skills and student accounts."""

    def initialize(self) -> None: ...
    def session(self, sid, owner) -> dict: ...
    def job(self, jid, owner) -> dict: ...
    def history(
        self, sid, after=0, trace_id=None, event_id=None, tool_call_id=None
    ) -> list[dict]: ...


@contextmanager
def transaction(connect: Callable[[], sqlite3.Connection] | None = None):
    with closing((connect or db.get_connection)()) as conn, conn:
        yield conn


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class Store:
    """SQLite connection factory must return a fresh connection with sqlite3.Row."""

    def __init__(self, connect: Callable[[], sqlite3.Connection] | None = None):
        self._connect = connect

    def transaction(self):
        return transaction(self._connect)

    def initialize(self):
        with self.transaction() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS agent_session(
                id TEXT PRIMARY KEY, owner TEXT, student TEXT, status TEXT,
                version INTEGER, config TEXT, snapshot TEXT);
            CREATE TABLE IF NOT EXISTS agent_job(
                id TEXT PRIMARY KEY, sid TEXT, event TEXT, status TEXT, result TEXT,
                UNIQUE(sid,event));
            CREATE TABLE IF NOT EXISTS agent_trace(
                seq INTEGER PRIMARY KEY, sid TEXT, kind TEXT, ts REAL,
                trace_id TEXT, event_id TEXT, tool_call_id TEXT, detail TEXT);
            CREATE INDEX IF NOT EXISTS agent_timeline ON agent_trace(sid,seq);
            CREATE TABLE IF NOT EXISTS agent_memory(
                owner TEXT, student TEXT, key TEXT, value TEXT, expires REAL,
                PRIMARY KEY(owner,student,key));
            UPDATE agent_session SET status='paused' WHERE status='running';
            UPDATE agent_job SET status='interrupted' WHERE status IN ('pending','running');
            """)
            c.execute("DELETE FROM agent_memory WHERE expires<=?", (time.time(),))

    def session(self, sid, owner):
        with self.transaction() as c:
            row = c.execute(
                "SELECT * FROM agent_session WHERE id=? AND owner=?", (sid, owner)
            ).fetchone()
        if not row:
            raise LookupError("session")
        return {
            **dict(row),
            "config": json.loads(row["config"]),
            "snapshot": json.loads(row["snapshot"]),
        }

    def job(self, jid, owner):
        with self.transaction() as c:
            row = c.execute(
                """SELECT j.* FROM agent_job j JOIN agent_session s ON s.id=j.sid
                            WHERE j.id=? AND s.owner=?""",
                (jid, owner),
            ).fetchone()
        if not row:
            raise LookupError("job")
        return {**dict(row), "result": json.loads(row["result"] or "null")}

    def retrieve(self, owner, student):
        with self.transaction() as c:
            c.execute("DELETE FROM agent_memory WHERE expires<=?", (time.time(),))
            return {
                k: json.loads(v)
                for k, v in c.execute(
                    "SELECT key,value FROM agent_memory WHERE owner=? AND student=?",
                    (owner, student),
                )
            }

    def get(self, c, owner, student, key):
        row = c.execute(
            "SELECT value FROM agent_memory WHERE owner=? AND student=? AND key=? AND expires>?",
            (owner, student, key, time.time()),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def delete(self, c, owner, student, key=None):
        if key is None:
            return c.execute(
                "DELETE FROM agent_memory WHERE owner=? AND student=?", (owner, student)
            ).rowcount
        return c.execute(
            "DELETE FROM agent_memory WHERE owner=? AND student=? AND key=?",
            (owner, student, key),
        ).rowcount

    def put(self, c, owner, student, key, value, ttl=90 * 86400):
        c.execute(
            "INSERT OR REPLACE INTO agent_memory VALUES(?,?,?,?,?)",
            (owner, student, key, dump(value), time.time() + ttl),
        )

    def history(self, sid, after=0, trace_id=None, event_id=None, tool_call_id=None):
        with self.transaction() as c:
            rows = c.execute(
                """SELECT * FROM agent_trace WHERE sid=? AND seq>?
            AND (? IS NULL OR trace_id=?) AND (? IS NULL OR event_id=?)
            AND (? IS NULL OR tool_call_id=?) ORDER BY seq LIMIT 200""",
                (
                    sid,
                    after,
                    trace_id,
                    trace_id,
                    event_id,
                    event_id,
                    tool_call_id,
                    tool_call_id,
                ),
            )
            return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]
