"""Freeze the existing question bank, speaking cards and writing steps at import."""

from dataclasses import asdict

from .... import speaking_workshop, workshop
from .curriculum import TARGETS

SPEAKING_TARGETS = {
    "meet": "destination",
    "access": "access",
    "priority": "preference",
    "recap": "preference",
    "start": "start",
    "stairs": "access",
    "options": "access",
    "point": "via",
    "time": "units",
    "distance": "units",
    "choice": "comparison",
    "repair": "via",
    "switch": "ask_route",
    "follow": "access",
    "details": "details",
    "echo": "via",
    "detour": "detour",
    "impact": "units",
    "brief": "via",
    "verify": "verify",
}


def pin(content, track):
    if track == "speaking":
        content["cards"] = {
            scenario: [
                {
                    **asdict(card),
                    "stage": speaking_workshop.STAGES[i // 4],
                    "target": SPEAKING_TARGETS[card.key],
                    "point": speaking_workshop.target(
                        {"scenarioId": scenario}, card.key
                    ),
                }
                for i, card in enumerate(speaking_workshop.cards(scenario))
            ]
            for scenario in content["scenarios"]
        }
    elif track == "writing":
        # The final 'finish' step is the review/export screen, not a question.
        content["steps"] = [
            {
                "id": key,
                "target": node["id"],
                "title": node["titleZh"],
                "question": content["lines"]["read_task" if key == "start" else key],
            }
            for key, node in zip(
                workshop.CUES[:-1], content["knowledgeGraph"], strict=True
            )
        ]
    for scenario in content.get("cards") or [None]:
        tasks = required(content, track, scenario)
        if (
            not tasks
            or len({row["id"] for row in tasks}) != len(tasks)
            or any(row["target"] not in TARGETS for row in tasks)
        ):
            raise ValueError("incomplete textbook chapter")
    content["required_count"] = len(tasks)
    return content


def required(book, track, scenario):
    if track == "listening":
        return [
            {"id": q["id"], "target": q["knowledgeIds"][0]} for q in book["quizBank"]
        ]
    if track == "speaking":
        return [
            {"id": card["key"], "target": card["target"]}
            for card in book["cards"][scenario]
        ]
    return [{"id": row["id"], "target": row["target"]} for row in book["steps"]]
