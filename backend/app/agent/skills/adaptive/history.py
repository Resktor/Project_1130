"""Reversible learning evidence. Keep the original verdict and the reason for exclusion."""

import json
import time
from copy import deepcopy

from fastapi import HTTPException

from ...store import dump
from . import evidence, focus, planner

SCHEMA = """
CREATE TABLE IF NOT EXISTS course_checkpoint(
  owner TEXT NOT NULL, student TEXT NOT NULL, unit TEXT NOT NULL, sid TEXT NOT NULL,
  event_id TEXT NOT NULL, prior TEXT NOT NULL, excluded_at INTEGER,
  reason TEXT, actor TEXT,
  PRIMARY KEY(owner,student,unit,sid,event_id)
);
CREATE INDEX IF NOT EXISTS course_target_history ON course_evidence(owner,student,unit,target);
CREATE INDEX IF NOT EXISTS course_attempts ON course_evidence(owner,student,unit,sid,instance);
"""
SCOPE = "owner=? AND student=? AND unit=?"
EVIDENCE = """
SELECT e.rowid AS seq, e.*, p.prior, p.excluded_at, p.reason, p.actor
FROM course_evidence AS e LEFT JOIN course_checkpoint AS p
USING(owner, student, unit, sid, event_id)
WHERE owner=? AND student=? AND unit=?
"""
FINAL = {"independent", "failed", "assisted", "revised"}
INCOMPLETE = {"missing_attempt_history": True}
# The same predicate protects listing and correction. A real miss remains
# actionable after stopping, changing or skipping, but never duplicates a grade
# or detaches the first attempt from an ongoing retry.
DECISION = """
 AND (e.outcome IN ('independent','failed','assisted','revised') OR (
    e.outcome='miss' AND EXISTS (
        SELECT 1 FROM agent_session s
        WHERE s.id=e.sid AND s.owner=e.owner AND s.student=e.student
          AND json_extract(s.config,'$.skill')='textbook'
          AND json_extract(s.config,'$.course.unit')=e.unit
          AND (s.status IN ('stopped','completed') OR json_extract(s.snapshot,'$.task') IS NOT e.instance
               OR json_extract(s.snapshot,'$.graded')=1))
    AND NOT EXISTS (
        SELECT 1 FROM course_evidence g
        WHERE g.owner=e.owner AND g.student=e.student AND g.unit=e.unit
          AND g.sid=e.sid AND g.instance=e.instance
          AND g.outcome IN ('independent','failed','assisted','revised'))
 ))
"""


def expire(c, cutoff):
    # A task can straddle the expiry boundary, e.g. when resumed after a break.
    # Keep the state from *before* its first attempt, not a partly counted miss.
    pending = c.execute(
        """
        SELECT e.owner,e.student,e.unit,e.sid,e.instance
        FROM course_evidence e GROUP BY e.owner,e.student,e.unit,e.sid,e.instance
        HAVING min(created) < ? AND (max(created) >= ? OR EXISTS (
            SELECT 1 FROM agent_session s WHERE s.id=e.sid AND s.owner=e.owner
            AND s.student=e.student AND s.status IN ('running','paused')
            AND json_extract(s.config,'$.course.unit')=e.unit
            AND (
              (json_extract(s.snapshot,'$.task')=e.instance
               AND json_extract(s.snapshot,'$.graded')=0
               AND json_extract(s.snapshot,'$.attempts')>0)
              OR EXISTS (
                SELECT 1 FROM json_each(s.snapshot,'$.form_attempts') f
                WHERE json_extract(f.value,'$.task')=e.instance
                  AND json_extract(f.value,'$.attempts')>0
              )
            )
        ))""",
        (cutoff, cutoff),
    ).fetchall()
    for key in pending:
        attempts = c.execute(
            EVIDENCE + " AND sid=? AND instance=? ORDER BY e.rowid", tuple(key)
        ).fetchall()
        first = next((r for r in attempts if r["created"] >= cutoff), None)
        raw = attempts[0]["prior"]
        prior = json.loads(raw) if raw is not None else INCOMPLETE
        if first:
            # Moving the checkpoint past another decision would erase that
            # decision on exclusion, even if the other row still exists.
            if c.execute(
                EVIDENCE
                + """ AND target=? AND e.rowid>? AND e.rowid<?
                AND NOT (sid=? AND instance=?) AND p.excluded_at IS NULL
                AND outcome NOT IN ('support','skipped') LIMIT 1""",
                (*key[:3], first["target"], attempts[0]["seq"], first["seq"], *key[3:]),
            ).fetchone():
                prior = INCOMPLETE
            checkpoint(c, tuple(key[:3]), first["sid"], first["event_id"], prior)
        else:
            # No retained event to carry the checkpoint yet. Save just the
            # pre-attempt concept state with this resumable task, never its answer.
            session = (key["sid"], *key[:2])
            snap = json.loads(
                c.execute(
                    "SELECT snapshot FROM agent_session WHERE id=? AND owner=? AND student=?",
                    session,
                ).fetchone()[0]
            )
            for attempt in (snap, *snap.get("form_attempts", {}).values()):
                if attempt.get("task") == key["instance"]:
                    attempt["retry_prior"] = {"task": key["instance"], "prior": prior}
                    break
            c.execute(
                "UPDATE agent_session SET snapshot=? WHERE id=? AND owner=? AND student=?",
                (dump(snap), *session),
            )
    c.execute("DELETE FROM course_evidence WHERE created<?", (cutoff,))
    c.execute("""DELETE FROM course_checkpoint AS p WHERE NOT EXISTS(
        SELECT 1 FROM course_evidence e WHERE e.owner=p.owner AND e.student=p.student
        AND e.sid=p.sid AND e.event_id=p.event_id AND e.unit=p.unit)""")


def before_attempt(c, scope, sid, snap, evidence, previous):
    pending = snap.pop("retry_prior", None)
    if pending and pending["task"] == evidence["instance"]:
        prior = pending["prior"]
        if (
            snap.get("track") == "listening"
            and focus.identify(evidence["target"], evidence["item"], "listening")
            == "past"
        ):
            # Several sentences can be unfinished at once. Never rewind a
            # second sentence's mistake with the first sentence's checkpoint.
            before = (prior or {}).get("points", {}).get("past", {})
            after = (previous or {}).get("points", {}).get("past", {})
            if after.get("errors") != before.get("errors", 0) + 1:
                return INCOMPLETE
        return prior
    if (
        snap["attempts"]
        and evidence["outcome"] != "miss"
        and not c.execute(
            "SELECT 1 FROM course_evidence WHERE "
            + SCOPE
            + " AND sid=? AND instance=?",
            (*scope, sid, evidence["instance"]),
        ).fetchone()
    ):
        # A pre-upgrade purge has already lost the miss and its prior state.
        return INCOMPLETE
    return previous


def checkpoint(c, scope, sid, event_id, previous):
    c.execute(
        """INSERT INTO course_checkpoint(owner,student,unit,sid,event_id,prior)
        VALUES(?,?,?,?,?,?) ON CONFLICT(owner,student,unit,sid,event_id)
        DO UPDATE SET prior=excluded.prior""",
        (*scope, sid, event_id, dump(previous)),
    )


def apply(state, row, seen_misses):
    event = {
        "target": row["target"],
        "outcome": row["outcome"],
        "issue": row["issue"],
        "item": row["variant"],
    }
    key = row["sid"], row["instance"]
    if row["outcome"] == "miss":
        seen_misses.add(key)
    elif (
        row["outcome"] == "failed"
        and key not in seen_misses
        and row["prior"] is not None
        and json.loads(row["prior"]) != INCOMPLETE
    ):
        # The textbook skill only emits 'failed' on the second explicit error.
        # After expiry the checkpoint precedes BOTH attempts. Restore the
        # counter only, without creating an evidence row or a second grade.
        planner.learn(
            state, {**event, "outcome": "miss"}, row["sid"], now=row["created"]
        )
    planner.learn(state, event, row["sid"], now=row["created"])


def _legacy_start(rows, index, existing, track):
    # Pre-upgrade rows have no checkpoints. Only infer an empty starting state
    # when all counters and the last independent proof can be reproduced.
    replay = {"track": track, "targets": {}}
    seen_misses = set()
    before = None
    target = rows[index]["target"]
    for i, row in enumerate(rows):
        if i == index:
            before = deepcopy(replay["targets"].get(target))
        if not row["excluded_at"]:
            apply(replay, row, seen_misses)
    reconstructed = replay["targets"].get(target, {})
    for key in (
        "errors",
        "attempts",
        "independent",
        "mastered",
        "priority",
        "last_success",
        "points",
    ):
        if reconstructed.get(key) != existing.get(key):
            raise HTTPException(
                409, "该题缺少早期记录，无法安全重算。其他学习记录已保留。"
            )
    return before


def exclude(c, scope, progress, sid, instance, reason, actor):
    """Rewind exactly one target, exclude all attempts of one task, then replay newer facts."""
    selected = c.execute(
        EVIDENCE + " AND sid=? AND instance=? ORDER BY e.rowid", (*scope, sid, instance)
    ).fetchall()
    if not selected:
        raise HTTPException(404, "未找到这次作答")
    if (
        any(r["excluded_at"] for r in selected)
        or not c.execute(
            EVIDENCE + DECISION + " AND sid=? AND instance=? AND e.created>=?",
            (*scope, sid, instance, int(time.time()) - 90 * 86400),
        ).fetchone()
    ):
        raise HTTPException(409, "仅可排除保留期内已经结束且尚未排除的题次")
    target = selected[0]["target"]
    rows = c.execute(
        EVIDENCE + " AND target=? ORDER BY e.rowid", (*scope, target)
    ).fetchall()
    start = next(i for i, r in enumerate(rows) if r["seq"] == selected[0]["seq"])
    prior = selected[0]["prior"]
    base = json.loads(prior) if prior is not None else None
    if base == INCOMPLETE:
        raise HTTPException(
            409, "该题缺少首次作答前的记录，无法安全重算。其他学习记录已保留。"
        )
    track = progress.get("track")
    existing = progress["targets"].get(target, {})
    # An unresolved legacy group may still have an old checkpoint, including
    # a JSON null for the first item. Never restore that group over newer words.
    if prior is None or ("points" in existing and "points" not in (base or {})):
        base = _legacy_start(rows, start, existing, track)
    base = planner.revalidate(target, base, track)
    replay = {"track": track, "targets": {target: base} if base else {}}
    seen_misses = set()
    now = int(time.time())
    for row in rows[start:]:
        key = (row["sid"], row["event_id"])
        checkpoint(c, scope, *key, replay["targets"].get(target))
        if row["sid"] == sid and row["instance"] == instance:
            c.execute(
                """UPDATE course_checkpoint SET excluded_at=?,reason=?,actor=?
                WHERE owner=? AND student=? AND unit=? AND sid=? AND event_id=?""",
                (now, reason, actor, *scope, *key),
            )
        elif not row["excluded_at"]:
            apply(replay, row, seen_misses)
    state = replay["targets"].get(target)
    if state:
        progress["targets"][target] = state
    else:
        progress["targets"].pop(target, None)
    return target


def review_results(c, scope, since, track=None):
    """Use the first different graded task after difficulty, once per concept.

    Retries, an unanswered invitation and a skipped exercise are not transfer tests.
    Recompute from retained evidence so an exclusion takes effect immediately.
    """
    origin = {}
    tested = {}
    relapse = 0
    help_requests = 0
    for row in c.execute(
        EVIDENCE + " AND e.created>=? AND p.excluded_at IS NULL ORDER BY e.rowid",
        (*scope, since),
    ):
        point = focus.identify(row["target"], row["variant"], track)
        key, outcome = (row["target"], point), row["outcome"]
        if outcome == "support" and row["issue"] == "help":
            help_requests += 1
        previous = json.loads(row["prior"]) or {} if row["prior"] else {}
        if point:
            previous = previous.get("points", {}).get(point, {})
        if outcome in ("miss", "failed"):
            relapse += int(bool(previous.get("mastered")))
        variant = evidence.test_id(row["variant"], track)
        if (
            outcome in FINAL
            and key in origin
            and variant != origin[key]
            and evidence.counts_as_review(
                row["target"],
                row["variant"],
                outcome,
                row["issue"],
                track,
                previous.get("last_error"),
            )
        ):
            tested.setdefault(key, outcome)
        if outcome in ("miss", "failed", "assisted", "revised"):
            origin.setdefault(key, variant)
    return {
        "targets": len(origin),
        "reviewed": len(tested),
        "independent": sum(outcome == "independent" for outcome in tested.values()),
        "relapses": relapse,
        "help_requests": help_requests,
    }


def records(c, scope, targets, before, limit, since, track=None):
    # Page by immutable ordering within a read. No raw text or account identifiers.
    rows = c.execute(
        EVIDENCE
        + DECISION
        + " AND e.created>=? AND e.rowid<? ORDER BY e.rowid DESC LIMIT ?",
        (*scope, since, before, limit),
    ).fetchall()
    positions = {}
    for sid in {r["sid"] for r in rows}:
        saved = c.execute(
            "SELECT snapshot FROM agent_session WHERE owner=? AND student=? AND id=?",
            (*scope[:2], sid),
        ).fetchone()
        if saved:
            counts = {True: 0, False: 0}
            snapshot = json.loads(saved[0])
            for attempt in snapshot.get("rounds", []):
                required = attempt.get("required_id")
                counts[required is not None] += 1
                positions[(sid, attempt["instance"])] = (
                    counts[required is not None],
                    required,
                )
            if snapshot.get("task") and not snapshot.get("graded"):
                required = snapshot.get("required_id")
                positions[(sid, snapshot["task"])] = (
                    counts[required is not None] + 1,
                    required,
                )
    return [
        {
            "seq": r["seq"],
            "number": positions.get((r["sid"], r["instance"]), (None, None))[0],
            "required_id": positions.get((r["sid"], r["instance"]), (None, None))[1],
            "sid": r["sid"],
            "instance": r["instance"],
            "outcome": r["outcome"],
            "label": evidence.label(
                focus.label(targets, r["target"], r["variant"], track),
                r["target"],
                r["variant"],
                r["outcome"],
                r["issue"],
                track,
            ),
            "target": r["target"],
            "issue": r["issue"],
            "revision": r["revision"],
            "created": r["created"],
            "excluded_at": r["excluded_at"],
            "reason": r["reason"],
            "actor": r["actor"],
        }
        for r in rows
    ]
