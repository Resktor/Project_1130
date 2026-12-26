"""Upgrade derived material in unfinished lessons without replaying student work."""

import json

from ...store import dump
from .curriculum import TARGETS, Exercise
from .materials import INTERESTS
from .writing import preview


def _restore_preview(snap, facts):
    step = facts.get("step")
    portfolio = snap.get("portfolio")
    if (
        not isinstance(portfolio, dict)
        or not all(isinstance(v, str) for v in portfolio.values())
        or not isinstance(step, str)
        or step != snap.get("required_id")
        or (step == "revise" and (snap.get("attempts") or "revise" in portfolio))
    ):
        return False
    # The old composer took the last line of each field. Only replace a
    # byte-for-byte match, never an edited revision or an unknown draft.
    previous = preview(step, {k: v.split("\n")[-1] for k, v in portfolio.items()})
    if previous is None or previous != facts.get("draft"):
        return False
    current = preview(step, portfolio)
    if current == previous:
        return False
    facts["draft"] = current
    return True


def _restore_material(snap, interest):
    item = Exercise.model_validate(snap["exercise"])
    if snap["track"] == "writing" and item.facts.get("kind") == "writing":
        return _restore_preview(snap, snap["exercise"]["facts"])
    if (
        snap["track"] != "speaking"
        or item.target != "destination"
        or item.origin != "model"
        or "prompt" not in item.facts
    ):
        return False
    # Old free-text prompts could point at a different goal. Keep the
    # original textbook question, task ID and previous attempts.
    item.facts.pop("prompt")
    group = INTERESTS.get(interest, INTERESTS["campus"])[1]
    item.facts["scene"] = f"You are helping a new member of {group}."
    clue = TARGETS[item.target].clue
    for field in ("feedback", "clarification"):
        if snap.get(field) == item.hint:
            snap[field] = clue
    robot = snap.get("robot")
    if isinstance(robot, dict) and robot.get("line") == item.hint:
        robot["line"] = clue
    item.hint = clue
    item.origin = "textbook"
    item.notice = "已按教材校正本题提示，本题答对后按受助完成记录。"
    snap.update(exercise=item.model_dump(), assisted=True)
    return True


def recover_materials(c):
    rows = c.execute(
        """SELECT id, version, snapshot, json_extract(config,'$.course.interest')
           FROM agent_session WHERE status='paused'
           AND json_extract(config,'$.skill')='textbook'
           AND json_extract(snapshot,'$.graded')=0
           AND json_extract(snapshot,'$.track') IN ('speaking','writing')"""
    ).fetchall()
    for sid, version, raw, interest in rows:
        try:
            snap = json.loads(raw)
            if not _restore_material(snap, interest):
                continue
        except (KeyError, TypeError, ValueError):
            # An unfamiliar legacy exercise cannot block unrelated courses.
            continue
        c.execute(
            """UPDATE agent_session SET snapshot=?,version=version+1
               WHERE id=? AND version=? AND status='paused'""",
            (dump(snap), sid, version),
        )
