"""An immutable textbook sequence, plus bounded, evidence-driven extra practice."""

import time
from dataclasses import dataclass

MAX_EXTRA = 6
MAX_PER_TARGET = 2


@dataclass(frozen=True)
class Plan:
    target: str
    level: str
    reason: str
    required_id: str | None = None
    extra_index: int | None = None


def enqueue(agenda, target, after, reason, issue):
    # Never drop or replace a textbook task. A full extension budget only
    # defers reinforcement to the student's next class.
    if (
        len(agenda) >= MAX_EXTRA
        or sum(row["target"] == target for row in agenda) >= MAX_PER_TARGET
        or any(row["target"] == target and not row["done"] for row in agenda)
    ):
        return
    agenda.append(
        {
            "target": target,
            "after": after,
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
    skills = learner.get("targets", {})
    first = {}
    for i, entry in enumerate(syllabus, 1):
        first.setdefault(entry["target"], i)
    for key in sorted(
        first,
        key=lambda k: (
            not skills.get(k, {}).get("priority"),
            not due(skills.get(k, {}), now),
            first[k],
        ),
    ):
        state = skills.get(key, {})
        if state.get("mastered"):
            continue
        if state.get("priority") or state.get("needs_review") or due(state, now):
            if state.get("priority"):
                reason = "这个知识点多次出错，换一题复练"
            elif state.get("needs_review"):
                reason = "上次还需要帮助，这次再独立试试"
            else:
                reason = "上次已经独立完成，到了换个情境复测的时间"
            enqueue(agenda, key, first[key], reason, state.get("last_error", "review"))
    return agenda


def finish(agenda, choice, outcome, completed, issue):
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
    enqueue(agenda, choice["target"], completed + delay, reason, issue)


def reconcile(agenda, learner):
    """Only remove unissued practice. Historical rounds and required IDs stay intact."""
    states = learner.get("targets", {})
    agenda[:] = [
        row
        for row in agenda
        if row["done"] or not states.get(row["target"], {}).get("mastered")
    ]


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
            return Plan(extra["target"], level, extra["reason"], extra_index=index)
    if next_index == len(syllabus):
        return None
    entry = syllabus[next_index]
    target = entry["target"]
    skill = learner.get("targets", {}).get(target, {})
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
    return Plan(target, level, reason, entry["id"])


def learn(learner, result, sid, *, now=None):
    now = int(time.time()) if now is None else int(now)
    outcome = result["outcome"]
    if outcome in ("support", "skipped"):
        return
    state = learner.setdefault("targets", {}).setdefault(
        result["target"],
        {
            "errors": 0,
            "attempts": 0,
            "independent": 0,
            "priority": False,
            "mastered": False,
        },
    )
    if outcome != "miss":
        state["attempts"] += 1
    if outcome in ("miss", "failed"):
        if state.get("mastered"):
            state["relapses"] = state.get("relapses", 0) + 1
        state["errors"] += 1
        state["last_error"] = result["issue"]
        state["mastered"] = False
        state.update(needs_review=True, review_at=now, spacing_step=0)
        state.pop("last_success", None)
        state["priority"] = state["errors"] >= 2
    elif outcome == "independent":
        state["independent"] += 1
        prior = state.get("last_success")
        needs_transfer = (
            state.get("needs_review") or state.get("priority") or "review_at" in state
        )
        state["needs_review"] = False
        if prior and prior["sid"] != sid and prior["item"] != result["item"]:
            state.update(priority=False, mastered=True, errors=0)
            state.pop("last_error", None)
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
        state["last_success"] = {"sid": sid, "item": result["item"]}
    else:
        state.update(needs_review=True, mastered=False, review_at=now, spacing_step=0)
        state.pop("last_success", None)
