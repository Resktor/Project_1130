"""Chapter memory reads, audited exclusions and explicit chapter-level erasure."""

import json
import time

from fastapi import HTTPException

from ...store import dump
from . import catalog, focus, history, planner

LESSONS = """SELECT id,status,snapshot FROM agent_session
             WHERE owner=? AND student=? AND json_extract(config,'$.skill')='textbook'
             AND json_extract(config,'$.course.unit')=?"""


def _targets(c, memory, unit):
    row = c.execute(
        "SELECT track FROM course_book WHERE unit=? ORDER BY current DESC LIMIT 1",
        (unit,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "章节不存在")
    definition = memory.courses.by_key.get(row[0])
    return definition.targets if definition else {}


def listing(memory, scope, before=2**63 - 1, limit=40):
    with memory.store.transaction() as c:
        c.execute("BEGIN")
        targets = _targets(c, memory, scope[2])
        revision, _, progress = catalog.learner(c, scope)
        since = int(time.time()) - 90 * 86400
        rows = history.records(
            c, scope, targets, before, limit, since, progress.get("track")
        )
        return {
            "revision": revision,
            "learning": catalog.summary(progress, targets),
            "review": history.review_results(c, scope, since, progress.get("track")),
            "invitations": progress.get("invitations", {"offered": 0, "dismissed": 0}),
            "records": rows,
            "next": rows[-1]["seq"] if len(rows) == limit else None,
        }


def _guard(c, scope, expected):
    c.execute("BEGIN IMMEDIATE")
    revision, _, progress = catalog.learner(c, scope)
    if revision != expected:
        raise HTTPException(409, "学习记录有更新，请重新打开后核对。")
    return progress


def _refresh(snap, target, instance, progress, learning):
    for saved in snap.get("form_attempts", {}).values():
        if saved.get("task") == instance:
            # A later attempt needs its own reversible decision. The old
            # instance belongs exclusively to the excluded evidence.
            saved.pop("task")
            saved["attempts"] = 0
            saved["last_issue"] = ""
            saved.pop("retry_prior", None)
    for row in snap["rounds"]:
        if row["instance"] == instance:
            row["excluded"] = True
    if snap["task"] == instance and snap["graded"]:
        snap.update(outcome="withdrawn", feedback="本题判定已排除，不再影响复习。")
        snap.pop("example", None)
    # Already displayed practice stays in place. Only withdraw pending work
    # that no longer has supporting evidence. Retain the exact active index.
    current = snap.get("extra_index") if not snap["graded"] else None
    active = snap["extras"][current] if current is not None else None

    def keep(e):
        if e is active or e["done"] or e["target"] != target:
            return True
        state = focus.get(progress, target, e.get("point", ""))
        return (
            state.get("priority")
            or state.get("needs_review")
            or planner.due(state, time.time())
        )

    snap["extras"] = [e for e in snap["extras"] if keep(e)]
    if active is not None:
        snap["extra_index"] = next(
            i for i, e in enumerate(snap["extras"]) if e is active
        )
    planner.refresh_totals(snap)
    snap["learning"] = learning
    snap["repeat_errors"] = focus.for_item(progress, snap["exercise"]).get("errors", 0)


def exclude(memory, scope, body, actor):
    with memory.store.transaction() as c:
        progress = _guard(c, scope, body.revision)
        targets = _targets(c, memory, scope[2])
        target = history.exclude(
            c, scope, progress, body.sid, body.instance, body.reason, actor
        )
        learning = catalog.summary(progress, targets)
        c.execute(
            """UPDATE course_student SET progress=?, revision=revision+1, updated=?
                     WHERE owner=? AND student=? AND unit=?""",
            (dump(progress), int(time.time()), *scope),
        )
        for row in c.execute(
            LESSONS + " AND (id=? OR status IN ('running','paused'))",
            (*scope, body.sid),
        ):
            snap = json.loads(row["snapshot"])
            if not snap:
                continue
            _refresh(snap, target, body.instance, progress, learning)
            status = (
                "completed"
                if snap["completed"] and row["status"] != "stopped"
                else row["status"]
            )
            c.execute(
                "UPDATE agent_session SET snapshot=?, status=?,version=version+1 WHERE id=?",
                (dump(snap), status, row["id"]),
            )
    return {"revision": body.revision + 1, "learning": learning, "target": target}


def _purge_kv(c, scope, tasks):
    """Remove only generic summaries/episodes attributable to this unit."""

    def belongs(entry):
        return (
            entry.get("task") in tasks
            and entry.get("skill", "textbook") == "textbook"
            and entry.get("unit", scope[2]) == scope[2]
        )

    for row in c.execute(
        "SELECT key,value FROM agent_memory WHERE owner=? AND student=? AND key IN ('progress','last_textbook','episodes')",
        scope[:2],
    ).fetchall():
        key = row["key"]
        value = json.loads(row["value"])
        if key == "episodes":
            kept = [r for r in value if not belongs(r)]
            if len(kept) == len(value):
                continue
            if kept:
                c.execute(
                    "UPDATE agent_memory SET value=? WHERE owner=? AND student=? AND key=?",
                    (dump(kept), *scope[:2], key),
                )
                continue
        elif (
            key == "progress"
            and not belongs(value)
            or key == "last_textbook"
            and value.get("unit") != scope[2]
        ):
            continue
        c.execute(
            "DELETE FROM agent_memory WHERE owner=? AND student=? AND key=?",
            (*scope[:2], key),
        )


def clear(memory, scope, expected, *, include_work):
    """Erasure is scoped to the authenticated learner. Never discard a resumable lesson."""
    with memory.store.transaction() as c:
        _guard(c, scope, expected)
        rows = c.execute(LESSONS, scope).fetchall()
        if any(row["status"] in {"running", "paused"} for row in rows):
            raise HTTPException(409, "本章还有未结束的课堂，请先完成或结束课堂。")
        tasks = set()
        for row in rows:
            sid = row["id"]
            # Changing an extra after a miss can leave an episode without
            # a final round. Committed progress retains the task ID even
            # after detailed evidence expires. Read it before chapter erasure.
            tasks.update(
                task
                for (task,) in c.execute(
                    """SELECT DISTINCT json_extract(detail,'$.task')
                       FROM agent_trace WHERE sid=? AND kind='lesson.progress.updated'""",
                    (sid,),
                )
                if task
            )
            snap = json.loads(row["snapshot"])
            if snap:
                tasks.add(snap["task"])
                tasks.update(r["instance"] for r in snap["rounds"])
            if include_work:
                for table in (
                    "agent_trace",
                    "agent_job",
                    "course_dispatch",
                    "course_capture",
                ):
                    c.execute(f"DELETE FROM {table} WHERE sid=?", (sid,))
                c.execute("DELETE FROM agent_session WHERE id=?", (sid,))
            elif snap:
                snap.pop("retry_prior", None)
                snap.pop("form_attempts", None)
                snap["learning"] = catalog.summary({})
                snap["repeat_errors"] = 0
                c.execute(
                    "UPDATE agent_session SET snapshot=?,version=version+1 WHERE id=?",
                    (dump(snap), sid),
                )
        _purge_kv(c, scope, tasks)
        catalog.retire_revision(c, scope, expected)
        for table in ("course_evidence", "course_checkpoint", "course_student"):
            c.execute(
                f"DELETE FROM {table} WHERE owner=? AND student=? AND unit=?", scope
            )
    return {"cleared": True, "works_removed": include_work}
