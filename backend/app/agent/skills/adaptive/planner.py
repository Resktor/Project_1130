"""An immutable textbook sequence, plus bounded, evidence-driven extra practice."""

import time
from dataclasses import dataclass

from . import evidence, focus

MAX_EXTRA = 6
MAX_PER_TARGET = 2


@dataclass(frozen=True)
class Plan:
    target: str
    level: str
    reason: str
    required_id: str | None = None
    extra_index: int | None = None
    point: str = ""
    issue: str = ""
    source_item: str = ""


def enqueue(agenda, target, after, reason, issue, point="", source_item=""):
    # Never drop or replace a textbook task. A full extension budget only
    # defers reinforcement to the student's next class.
    related = [
        r for r in agenda if r["target"] == target and r.get("point", "") == point
    ]
    if (
        len(agenda) >= MAX_EXTRA
        or len(related) >= MAX_PER_TARGET
        or any(not row["done"] for row in related)
    ):
        return
    agenda.append(
        {
            "target": target,
            "after": after,
            "point": point,
            "source_item": source_item,
            "reason": reason,
            "issue": issue,
            "done": False,
        }
    )


def due(state, now):
    return bool(
        not state.get("mastered")
        and state.get("review_at") is not None
        and state["review_at"] <= now
    )


def initial_extras(syllabus, learner, *, now=None):
    now = time.time() if now is None else now
    agenda = []
    first = {}
    for i, entry in enumerate(syllabus, 1):
        key = entry["target"]
        point = focus.identify(key, entry["id"], learner.get("track"))
        # An impact card's metric depends on the scenario. The two fixed
        # comparison cards already anchor both metrics, never the aggregate.
        if point or not focus.grouped(key, learner.get("track")):
            first.setdefault((key, point), i)
    # A retained older supplementary term can lack a mandatory question of
    # its own. Anchor it after the first relevant lesson item, not another unit.
    for (key, _), pos in list(first.items()):
        for point in learner.get("targets", {}).get(key, {}).get("points", {}):
            if point in focus.OBJECTIVES and focus.OBJECTIVES[point].group == key:
                first.setdefault((key, point), pos)

    def order(pair):
        state = focus.get(learner, *pair)
        return not state.get("priority"), not due(state, now), first[pair]

    for key, point in sorted(first, key=order):
        state = focus.get(learner, key, point)
        if state.get("mastered"):
            continue
        if state.get("priority") or state.get("needs_review") or due(state, now):
            if state.get("priority"):
                reason = "这个知识点多次出错，换一题复练"
            elif state.get("needs_review"):
                reason = "上次还需要帮助，这次再独立试试"
            else:
                reason = "上次已经独立完成，到了换个情境复测的时间"
            enqueue(
                agenda,
                key,
                first[key, point],
                reason,
                state.get("last_error", "review"),
                point,
                state.get("last_error_item", ""),
            )
    return agenda


def finish(agenda, choice, outcome, completed, issue, track=None):
    if choice["extra_index"] is not None:
        agenda[choice["extra_index"]]["done"] = True
    if outcome not in ("failed", "revised", "assisted"):
        return
    reason = {
        "failed": "刚才的难点还没解决，换一个情境再试",
        "assisted": "刚才看过提示，换一道题试试独立完成",
        "revised": "刚才自行修正了，再换个情境巩固",
    }[outcome]
    delay = 1 if choice["extra_index"] is not None else 0
    enqueue(
        agenda,
        choice["target"],
        completed + delay,
        reason,
        issue,
        focus.identify(choice["target"], choice.get("item", ""), track),
        choice.get("item", ""),
    )


def reconcile(agenda, learner):
    """Only remove unissued practice. Historical rounds and required IDs stay intact."""
    agenda[:] = [
        row
        for row in agenda
        if row["done"]
        or not focus.get(learner, row["target"], row.get("point", "")).get("mastered")
    ]


def refresh_totals(snap):
    """Keep the completion flag in sync when unissued practice is retired."""
    snap["extra_total"] = len(snap["extras"])
    snap["total"] = snap["mandatory_total"] + snap["extra_total"]
    snap["completed"] = (
        snap["graded"]
        and snap["mandatory_done"] == snap["mandatory_total"]
        and all(row["done"] for row in snap["extras"])
    )


def plan(
    syllabus,
    agenda,
    learner,
    rounds,
    *,
    remaining=None,
    prerequisites=None,
    changing=False,
):
    done = [r["required_id"] for r in rounds if r["required_id"] is not None]
    if done != [e["id"] for e in syllabus[: len(done)]]:
        raise ValueError("textbook progression is inconsistent")
    next_index = len(done)
    reconcile(agenda, learner)
    # Estimate only to move optional work later. Never discard a mandatory task.
    short = remaining is not None and remaining < max(
        90, 45 * (len(syllabus) - next_index)
    )
    postpone = short and next_index < len(syllabus) and not changing
    for index, extra in enumerate(agenda):
        if (
            not postpone
            and not extra["done"]
            and (extra["after"] <= next_index or next_index == len(syllabus))
        ):
            level = "easy" if extra["issue"] not in ("review", "support") else "normal"
            return Plan(
                extra["target"],
                level,
                extra["reason"],
                extra_index=index,
                point=extra.get("point", ""),
                issue=(
                    "direction"
                    if extra["target"] == "units"
                    and learner.get("track") == "speaking"
                    and focus.get(learner, "units", extra.get("point", "")).get(
                        "last_error"
                    )
                    == "direction"
                    else extra["issue"]
                ),
                source_item=extra.get("source_item", ""),
            )
    if next_index == len(syllabus):
        return None
    entry = syllabus[next_index]
    target = entry["target"]
    point = focus.identify(target, entry["id"], learner.get("track"))
    skill = focus.get(learner, target, point)
    last = next((r for r in reversed(rounds) if not r.get("excluded")), {})
    weak = next(
        (
            name
            for key, name in (prerequisites or {}).get(target, ())
            if learner.get("targets", {}).get(key, {}).get("priority")
        ),
        None,
    )
    if weak:
        reason, level = f"这题要用到「{weak}」，它是之前的重点，先分清再回答", "easy"
    elif short:
        reason, level = "本次剩余时间有限，先按顺序完成教材原题，加练留在后面", "normal"
    elif skill.get("priority"):
        reason, level = "上次的重点出现在本题，先做教材原题，再换题巩固", "easy"
    elif last.get("outcome") in ("failed", "assisted", "revised"):
        reason, level = "继续教材任务，遇到困难可以随时问我", "easy"
    elif skill.get("mastered"):
        reason, level = "这个知识点已掌握，按教材完成原题即可", "hard"
    elif last.get("extra_index") is not None:
        reason, level = "加练结束，回到下一道教材题", "normal"
    elif not rounds:
        reason, level = "先从本章第一项教材任务开始", "normal"
    else:
        reason, level = "按教材顺序继续，答得顺利就不加练", "normal"
    return Plan(
        target,
        level,
        reason,
        entry["id"],
        point=point,
        issue=skill.get("last_error", ""),
    )


def empty_state():
    return {
        "errors": 0,
        "attempts": 0,
        "independent": 0,
        "priority": False,
        "mastered": False,
    }


def grouped(points):
    """Compatible counters for old readers. Only a specific point can be mastered."""
    # Two unit swaps are related enough to trigger review, but each
    # quantity still needs its own evidence to leave review.
    if all(
        points.get(k, {}).get("last_error") == "wrong_unit"
        for k in ("time", "distance")
    ):
        for key in ("time", "distance"):
            points[key]["priority"] = True
    values = points.values()
    return {
        # A previous server can read these counters, but cannot attribute
        # every new oral variant. Its next write omits this marker and the
        # current server then replays the retained item IDs once.
        "objective_version": 2,
        "points": points,
        "attempts": sum(s["attempts"] for s in values),
        "independent": sum(s["independent"] for s in values),
        "errors": max((s["errors"] for s in values), default=0),
        "priority": any(s["priority"] for s in values),
        "needs_review": any(s.get("needs_review") for s in values),
        "mastered": False,
    }


def unassigned(state):
    # Preserve old totals and unresolved difficulty without assigning any
    # unrelated success or mistake to a known word.
    unknown = {**empty_state(), **state, "mastered": False}
    unknown.pop("last_success", None)
    return unknown


def revalidate(group, state, track=None):
    """An expired detail must not let a stale checkpoint bypass the current rubric."""
    if not state:
        return state
    if "points" in state:
        return grouped(
            {
                key: revalidate(group, point, track) if key else unassigned(point)
                for key, point in state["points"].items()
            }
        )
    prior = state.get("last_success")
    if (
        track in (None, "writing")
        and prior
        and (variant := evidence.writing_id(prior["item"])) != prior["item"]
    ):
        # Replaying retained grades may confirm two genuinely different tasks.
        # If only this checkpoint remains, it proves one independent answer.
        updated = {**state, "last_success": {**prior, "item": variant}}
        if state.get("mastered"):
            updated.update(mastered=False, needs_review=True)
        return updated
    if prior and evidence.basis(group, prior["item"], track) != prior.get("basis"):
        updated = {**state, "mastered": False}
        updated.pop("last_success")
        if state.get("mastered"):
            updated["needs_review"] = True
        return updated
    return state


def learn(learner, result, sid, *, now=None):
    if result["outcome"] in ("support", "skipped"):
        return
    now = int(time.time()) if now is None else int(now)
    group = result["target"]
    states = learner.setdefault("targets", {})
    track = learner.get("track")
    point = focus.identify(group, result["item"], track)
    if focus.grouped(group, track) or "points" in states.get(group, {}):
        previous = states.get(group, {})
        points = previous.get("points", {})
        if previous and "points" not in previous:
            points[""] = unassigned(previous)
        state = points.setdefault(point, empty_state())
        _update(state, result, sid, now, track)
        states[group] = grouped(points)
    else:
        _update(states.setdefault(group, empty_state()), result, sid, now, track)


def _update(state, result, sid, now, track):
    outcome = result["outcome"]
    if outcome != "miss":
        state["attempts"] += 1
    if outcome in ("miss", "failed"):
        if state.get("mastered"):
            state["relapses"] = state.get("relapses", 0) + 1
        state["errors"] += 1
        # A later arithmetic slip must not weaken a pending direction test.
        if not (
            track == "speaking"
            and result["target"] == "units"
            and state.get("last_error") == "direction"
        ):
            state["last_error"] = result["issue"]
        state["last_error_item"] = result["item"]
        state["mastered"] = False
        state.update(needs_review=True, review_at=now, spacing_step=0)
        state.pop("last_success", None)
        state["priority"] = state["errors"] >= 2
    elif outcome == "independent":
        state["independent"] += 1
        if not evidence.eligible(
            result["target"],
            result["item"],
            result["issue"],
            track,
            state.get("last_error"),
        ):
            # The task is complete. No new proof for this specific objective.
            return
        prior = state.get("last_success")
        needs_transfer = (
            state.get("needs_review") or state.get("priority") or "review_at" in state
        )
        state["needs_review"] = False
        if (
            prior
            and prior["sid"] != sid
            and evidence.test_id(prior["item"], track)
            != evidence.test_id(result["item"], track)
        ):
            state.update(priority=False, mastered=True, errors=0)
            state.pop("last_error", None)
            state.pop("last_error_item", None)
            state.pop("review_at", None)
            state.pop("spacing_step", None)
        elif (
            needs_transfer
            and not state.get("mastered")
            and (not prior or prior["sid"] != sid)
        ):
            # This is a provisional interval for transfer after help. A priority
            # is always eligible at the next lesson, even before this due date.
            step = min(state.get("spacing_step", 0), 3)
            if not prior or due(state, now):
                state.update(
                    review_at=now + (1, 3, 7, 14)[step] * 86400, spacing_step=step + 1
                )
        if prior and not state["mastered"]:
            # Keep the original evidence until BOTH the lesson and the task
            # differ. Repeating the original at the start of a new lesson must
            # not mask a later transfer within that lesson.
            return
        state["last_success"] = {
            "sid": sid,
            "item": evidence.writing_id(result["item"])
            if track in (None, "writing")
            else result["item"],
        }
        if basis := evidence.basis(result["target"], result["item"], track):
            state["last_success"]["basis"] = basis
    else:
        state.update(needs_review=True, mastered=False, review_at=now, spacing_step=0)
        state.pop("last_success", None)
