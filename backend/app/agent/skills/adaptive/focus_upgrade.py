"""Rebuild specific objectives from the old grouped history, without regrading."""

import json
from copy import deepcopy

from ...store import dump
from . import focus, history, planner


def _partition(group, state):
    if not state or "points" in state or group not in focus.GROUPS:
        return planner.revalidate(group, state)
    return planner.grouped({"": planner.unassigned(state)})


def _recover(c, scope, group, current):
    rows = c.execute(
        history.EVIDENCE + " AND target=? ORDER BY e.rowid", (*scope, group)
    ).fetchall()
    prior = json.loads(rows[0]["prior"]) if rows and rows[0]["prior"] else None
    if not rows or prior == history.INCOMPLETE:
        return _partition(group, current)
    base = _partition(group, prior)
    replay = {"targets": {group: base} if base else {}}
    checkpoints = []
    seen_misses = set()
    for row in rows:
        previous = replay["targets"].get(group)
        checkpoints.append(deepcopy(previous))
        if row["excluded_at"] is None:
            history.apply(replay, row, seen_misses)
    result = replay["targets"].get(group, {})
    if not result or any(
        result.get(k) != current.get(k) for k in ("attempts", "independent")
    ):
        # A missing prefix is not evidence about any individual word.
        return _partition(group, current)
    for row, previous in zip(rows, checkpoints, strict=True):
        if row["prior"] and json.loads(row["prior"]) == history.INCOMPLETE:
            continue
        history.checkpoint(c, scope, row["sid"], row["event_id"], previous)
    return result


def _resume(snap, progress):
    from .catalog import summary
    from .curriculum import TARGETS

    task = snap["exercise"]
    snap["learning"] = summary(progress)
    snap["repeat_errors"] = focus.for_item(progress, task).get("errors", 0)
    snap["target"] = focus.label(TARGETS, task["target"], task["item"])
    retry = snap.get("retry_prior")
    if retry and retry["prior"] != history.INCOMPLETE:
        retry["prior"] = _partition(task["target"], retry["prior"])
    if snap["track"] == "writing":
        # Only the identity of an old variant changed. Preserve the actual
        # ongoing assignment, draft, answer order and already issued tasks.
        return
    # Keep the exact live question (including an old, unrelated practice
    # card). Replace only unissued plans that had no word identity.
    agenda = snap["extras"]
    index = snap.get("extra_index")
    active = agenda[index] if index is not None and not snap["graded"] else None
    # A historical index can be stale if a different unissued practice was
    # removed. Match completed entries in order within the same target.
    issued = [e for e in agenda if e["done"]]
    for row in snap["rounds"]:
        row["label"] = focus.label(TARGETS, row["target"], row["item"])
        if row.get("extra_index") is None:
            continue
        old = next((e for e in issued if e["target"] == row["target"]), None)
        if old is not None:
            issued.remove(old)
            old["point"] = focus.identify(row["target"], row["item"])
    if active is not None:
        active["point"] = focus.identify(task["target"], task["item"])
    agenda[:] = [
        e for e in agenda if e is active or e["done"] or e["target"] not in focus.GROUPS
    ]
    if active is not None:
        snap["extra_index"] = next(i for i, e in enumerate(agenda) if e is active)
    for extra in planner.initial_extras(snap["syllabus"], progress):
        if extra["target"] not in focus.GROUPS:
            continue
        if any(
            (e["target"], e.get("point")) == (extra["target"], extra["point"])
            for e in agenda
        ):
            continue
        if len(agenda) < planner.MAX_EXTRA:
            agenda.append(extra)
    planner.refresh_totals(snap)


def migrate(c):
    """Once per affected learner and chapter in the normal startup transaction."""
    rows = c.execute(
        """SELECT owner,student,unit,progress FROM course_student s
           WHERE EXISTS (SELECT 1 FROM course_book b
                         WHERE b.unit=s.unit AND b.track IN ('listening','speaking','writing'))"""
    ).fetchall()
    for owner, student, unit, raw in rows:
        scope = (owner, student, unit)
        progress = json.loads(raw)
        states = progress["targets"]
        changed = False
        for group, current in states.items():
            if current == _partition(group, current):
                continue
            states[group] = _recover(c, scope, group, current)
            changed = True
        if not changed:
            continue
        c.execute(
            "UPDATE course_student SET revision=revision+1,progress=? WHERE "
            + history.SCOPE,
            (dump(progress), *scope),
        )
        for sid, raw_snap in c.execute(
            """SELECT id,snapshot FROM agent_session
               WHERE owner=? AND student=? AND status='paused'
               AND json_extract(config,'$.course.unit')=?
               AND json_extract(config,'$.skill')='textbook'
               AND json_extract(snapshot,'$.track') IN ('listening','speaking','writing')""",
            scope,
        ).fetchall():
            snap = json.loads(raw_snap)
            _resume(snap, progress)
            c.execute(
                "UPDATE agent_session SET version=version+1,snapshot=?,status=? WHERE id=?",
                (dump(snap), "completed" if snap["completed"] else "paused", sid),
            )
