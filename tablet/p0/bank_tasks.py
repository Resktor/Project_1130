"""Enumerate only textbook tasks and bounded practice variants. No learner state."""
from copy import deepcopy

from app import kb_service
from app.agent.skills.adaptive import focus, materials, syllabus
from app.agent.skills.adaptive.mandatory import textbook_task
from app.agent.skills.adaptive.planner import Plan

UNITS = (("unit-1", "listening"), ("unit-speaking-welcome", "speaking"), ("unit-3", "writing"))


def plans(track, targets):
    # Trace changes of wording, not each possible numeric answer.
    for target in sorted(targets):
        yield Plan(target, "normal", "")
        if track == "listening":
            yield Plan(target, "hard", "")
    if track == "listening":
        for key, obj in focus.POINTS.items():
            yield Plan(obj.group, "normal", "", point=key)
    if track == "speaking":
        for key, obj in focus.ORAL.items():
            yield Plan(obj.group, "normal", "", point=key)
        yield Plan("units", "normal", "", issue="direction")


def tasks():
    for unit, track in UNITS:
        book = syllabus.pin(deepcopy(kb_service.load_kb(unit)), track)
        targets = set()
        for scene in ("A", "B") if track == "speaking" else ("A",):
            for row in syllabus.required(book, track, scene):
                targets.add(row["target"])
                task = textbook_task(track, book, row["id"], {"interest": "campus"}, {"scenario": scene})
                yield track, task
        for plan in plans(track, targets):
            for interest in materials.INTERESTS:
                # select() exhausts unused IDs before repeating any candidate.
                recent = []
                while True:
                    task = materials.supplement(track, book, plan, {"interest": interest}, recent)
                    if task.item in recent:
                        break
                    recent.append(task.item)
                    yield track, task
