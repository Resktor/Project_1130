"""Caller owns the transaction. All learner operations require a full scope."""

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Literal, NamedTuple
from zoneinfo import ZoneInfo

from ..protocol import Strict
from .planner import TeachingPlanner
from .student import DAY, TTL, Assessment, Attempt, StudentModel

MIGRATIONS = ("001_learning.sql",)


class Scope(NamedTuple):
    owner: str
    student: str
    source: Literal["real", "simulated"]


class Preferences(Strict):
    proactive: bool = False
    preferred_format: Literal["text", "voice"] = "text"
    review_enabled: bool = False


def migrate(c):
    c.execute("BEGIN IMMEDIATE")
    c.execute("""CREATE TABLE IF NOT EXISTS agent_schema_migrations(
        version INTEGER PRIMARY KEY, checksum TEXT NOT NULL)""")
    applied = dict(c.execute("SELECT version, checksum FROM agent_schema_migrations"))
    if set(applied) != set(range(1, len(applied) + 1)) or len(applied) > len(
        MIGRATIONS
    ):
        raise RuntimeError("Unsupported learning schema")
    for version, filename in enumerate(MIGRATIONS, 1):
        sql = Path(__file__).with_name(filename).read_text(encoding="utf-8")
        digest = hashlib.sha256(sql.encode()).hexdigest()
        if version in applied:
            if digest != applied[version]:
                raise RuntimeError("Learning migration checksum mismatch")
            continue
        # executescript would implicitly commit before applying the changes.
        statement = ""
        for line in sql.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                c.execute(statement)
                statement = ""
        if statement.strip():
            raise RuntimeError("Incomplete migration")
        c.execute("INSERT INTO agent_schema_migrations VALUES(?,?)", (version, digest))


WHERE = "owner=? AND student=? AND source=?"
CONCEPT = WHERE + " AND skill='speaking' AND concept=?"


def save_state(c, scope, concept, facet, value, now, expires):
    c.execute(
        """INSERT INTO learner_state VALUES(?,?,?,'speaking',?,?,?,1,?,?)
        ON CONFLICT(owner,student,source,skill,concept,facet) DO UPDATE SET
        value_json=excluded.value_json,revision=revision+1,updated=excluded.updated,
        expires=excluded.expires""",
        (*scope, concept, facet, json.dumps(value, allow_nan=False), now, expires),
    )


def preferences(c, scope, now):
    row = c.execute(
        f"""SELECT value_json,revision,expires FROM learner_state WHERE {CONCEPT}
      AND facet='preference'""",
        (*scope, "_settings"),
    ).fetchone()
    value = (
        Preferences.model_validate_json(row[0])
        if row and row[2] > now
        else Preferences()
    )
    return dict(revision=row[1] if row else 0, **value.model_dump())


def history(c, scope, concept, now) -> list[Attempt]:
    rows = c.execute(
        f"""SELECT seq,sid,data_json,occurred,expires FROM learning_evidence
        WHERE {CONCEPT} AND kind='assessment' AND invalidated IS NULL AND expires>?
        ORDER BY occurred DESC,seq DESC LIMIT 50""",
        (*scope, concept, now),
    )
    return [
        Attempt(seq, sid, Assessment.model_validate_json(raw), ts, expires)
        for seq, sid, raw, ts, expires in rows
    ]


def review_zone():
    zone = os.getenv("WUKONG_REVIEW_TIMEZONE")
    return ZoneInfo(zone) if zone else None


def rebuild(c, scope, concept, now):
    params = (*scope, concept)
    rows = history(c, scope, concept, now)
    if not rows:
        c.execute(
            f"DELETE FROM learner_state WHERE {CONCEPT} AND facet='mastery'", params
        )
    else:
        state = StudentModel.evaluate(rows, now).state()
        save_state(
            c, scope, concept, "mastery", state, now, min(r.expires for r in rows)
        )
    review = TeachingPlanner.review(rows, review_zone())
    if review is None:
        c.execute(f"DELETE FROM review_plan WHERE {CONCEPT}", params)
    else:
        # Keep live reservations and explicit snoozes on an unchanged replay.
        c.execute(
            """INSERT INTO review_plan VALUES(?,?,?,'speaking',?,?,?,?,NULL,NULL,1)
            ON CONFLICT(owner,student,source,skill,concept) DO UPDATE SET
            due=excluded.due,stage=excluded.stage,state=excluded.state,
            offer_id=NULL,lease_until=NULL,revision=revision+1
            WHERE stage!=excluded.stage OR (state='done')!=(excluded.state='done')
               OR (due!=excluded.due AND (state!='snoozed' OR due<excluded.due))""",
            (*params, review.due, review.stage, review.state),
        )


def record(c, scope, sid, event_id, instance, concept, fact: Assessment, now):
    row = c.execute(
        """INSERT INTO learning_evidence
        (owner,student,source,sid,event_id,task_instance,skill,concept,kind,
         data_json,occurred,expires,extractor_version)
        VALUES(?,?,?,?,?,?,'speaking',?,'assessment',?,?,?,1)
        ON CONFLICT DO NOTHING RETURNING seq""",
        (
            *scope,
            sid,
            event_id,
            instance,
            concept,
            fact.model_dump_json(),
            now,
            now + TTL,
        ),
    ).fetchone()
    if row:
        rebuild(c, scope, concept, now)
        return row[0]


def invalidate(c, scope, seq, now):
    row = c.execute(
        f"""SELECT concept,invalidated FROM learning_evidence
      WHERE {WHERE} AND seq=? AND expires>?""",
        (*scope, seq, now),
    ).fetchone()
    if not row:
        raise LookupError("evidence")
    if row[1] is None:
        c.execute("UPDATE learning_evidence SET invalidated=? WHERE seq=?", (now, seq))
        rebuild(c, scope, row[0], now)
    return row[0]


def cleanup(c, now):
    expired = c.execute(
        """SELECT DISTINCT owner,student,source,concept
        FROM learning_evidence WHERE expires<=?""",
        (now,),
    ).fetchall()
    c.execute("DELETE FROM learning_evidence WHERE expires<=?", (now,))
    for owner, student, source, concept in expired:
        rebuild(c, Scope(owner, student, source), concept, now)
    c.execute("DELETE FROM learner_state WHERE expires<=?", (now,))
    c.execute("DELETE FROM coach_offer WHERE created<=?", (now - TTL,))


def concepts(c, scope, now):
    cleanup(c, now)
    # Refresh decayed scores once per day, even without new answers.
    for (concept,) in c.execute(
        f"""SELECT concept FROM learner_state WHERE {WHERE}
        AND facet='mastery' AND updated<=?""",
        (*scope, now - DAY),
    ).fetchall():
        rebuild(c, scope, concept, now)
    rows = c.execute(
        """SELECT s.concept,s.value_json,s.revision,r.due,r.state
        FROM learner_state s LEFT JOIN review_plan r USING(owner,student,source,skill,concept)
        WHERE s.owner=? AND s.student=? AND s.source=? AND s.facet='mastery'
        ORDER BY s.concept""",
        scope,
    )
    return [
        dict(
            concept=k,
            revision=rev,
            **json.loads(v),
            review_due=due,
            review_state=status,
        )
        for k, v, rev, due, status in rows
    ]


def evidence(c, scope, now, before, limit):
    rows = c.execute(
        f"""SELECT seq,concept,occurred,data_json FROM learning_evidence
      WHERE {WHERE} AND invalidated IS NULL AND expires>? AND seq<?
      ORDER BY seq DESC LIMIT ?""",
        (*scope, now, before, limit),
    )
    return [
        dict(seq=i, concept=k, occurred=ts, **json.loads(data))
        for i, k, ts, data in rows
    ]


def forget(c, owner, student):
    return sum(
        c.execute(
            f"DELETE FROM {table} WHERE owner=? AND student=?", (owner, student)
        ).rowcount
        for table in (
            "learning_evidence",
            "learner_state",
            "review_plan",
            "coach_offer",
        )
    )
