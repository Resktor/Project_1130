"""Accept only newly committed, independently verifiable workshop answers."""

import os

from .... import speaking_workshop as course
from ...personalization.repository import Assessment, Scope, record

CONCEPTS = {
    "meet": "destination.ask",
    "repair": "route.via",
    "echo": "route.via",
    "brief": "route.via",
    "time": "comparison.time",
    "distance": "comparison.distance",
    "point": "route.point",
    "detour": "route.detour",
}


def answers(state):
    return state["snapshot"].get("lesson", {}).get("workshop", {}).get("answers", [])


def capture(c, state, event, previous, now):
    if state["config"]["skill"] != "speaking":
        return
    if event.type not in ("text", "voice") or event.confidence < 0.7:
        return
    lesson = state["snapshot"].get("lesson", {})
    source = lesson.get("source")
    mode = os.getenv("PERSONALIZATION_MODE", "off")
    if (mode, source, state["config"]["mode"]) not in (
        ("shadow", "simulated", "full"),
        ("active", "real", "full"),
        ("sandbox", "simulated", "practice"),
    ):
        return
    rows = answers(state)
    if len(rows) != previous + 1:
        return
    answer = rows[-1]
    key = answer["key"]
    concept = CONCEPTS.get(key)
    if not concept or not course.matches(
        dict(lesson, activePointing=answer["point"]), key, event.text
    ):
        return
    fact = Assessment(
        item_id=lesson["scenarioId"] + "_" + key,
        result="assisted_correct" if answer["assisted"] else "independent_correct",
        revised=answer["revised"],
    )
    return record(
        c,
        Scope(state["owner"], state["student"], source),
        state["id"],
        event.event_id,
        f"{lesson['sessionId']}_{previous}",
        concept,
        fact,
        now,
    )
